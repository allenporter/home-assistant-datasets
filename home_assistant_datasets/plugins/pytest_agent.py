"""Pytest plugin for loading and calling a Home Assistant conversation agent.

Enable the plugin in a test module or `conftest.py`:

    pytest_plugins = ["home_assistant_datasets.plugins.pytest_agent"]

Required input fixture:
    - `model_id` (module-scoped `str`): Model identifier in `models/`
      (or the directory configured via `--models-dir` / `MODELS_DIR`).

Optional fixtures tests or plugins may define/override to communicate with
this plugin:
    - `dataset_card` (`DatasetCard`): If present (for example via
      `pytest_scrape`), its `config_entry_data`, `config_entry_options`,
      and `system_prompt` are merged into `merged_model_config`, and its
      `components` are set up by `configure_prerequisites`.
    - `system_prompt` (`str | None`): Prompt override; takes precedence
      over `dataset_card.system_prompt`.
    - `configure_prerequisites`: Sets up prerequisite Home Assistant
      components (`homeassistant`, `conversation`, and any components
      listed in `dataset_card.components`).
    - `conversation_context` (`Context | None`): Home Assistant `Context`
      bound onto `agent` for each test. By default, an admin user `Context`
      is created automatically whenever any configured `llm_hass_api` has
      `api.requires_admin=True` (for example `llm.LLM_API_HOME_ASSISTANT`).
      Override this fixture to supply a custom user/context or return `None`
      to disable automatic admin provisioning.

Key provided fixtures:
    - `model_config` / `merged_model_config`: Raw and override-merged
      `ModelConfig`.
    - `conversation_agent_config_entry`: Loaded `MockConfigEntry` (or
      `None` for the built-in `homeassistant` NLP agent).
    - `rate_limited_agent`: Module-scoped `ConversationAgent` preserving
      RPM rate limiting across tests.
    - `agent`: Function-scoped `ConversationAgent` ready for
      `await agent.async_process(hass, text, context=...)` and
      `agent.trace_context()`. Passing an explicit `context=` argument
      overrides `conversation_context` for that call.
"""

import logging
import pathlib
import socket
from collections.abc import Generator
from typing import Any

import pytest
import pytest_socket
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_LLM_HASS_API
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from pytest_homeassistant import plugins as ha_plugins

from home_assistant_datasets.agent import (
    ConversationAgent,
    create_default_agent,
)
from home_assistant_datasets.datasets.dataset_card import (
    DatasetCard,
)
from home_assistant_datasets.models import (
    ModelConfig,
    read_model,
)

# TODO(#12): Support loading from the custom component or core development environment
# Ensure commonly used custom comcomponents are loaded first or else pytest_homeassistant
# overrides them all.
try:
    from custom_components import synthetic_home  # noqa: F401
except ImportError:
    pass
from pytest_homeassistant.common import MockConfigEntry

_LOGGER = logging.getLogger(__name__)


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register pytest options for the conversation agent plugin."""
    parser.addoption(
        "--models-dir",
        "--models_dir",
        dest="models_dir",
        default=None,
        help=(
            "Directory containing model configuration YAML files "
            "(defaults to the MODELS_DIR environment variable or models/)."
        ),
    )


@pytest.fixture(autouse=True)
def mock_allow_sockets(socket_enabled: Any) -> Generator[None, None, None]:
    """Remove all restrictions talking to sockets.

    This is needed when talking to external data sources
    like LLMs.

    Home Assistant's test harness restricts the network in two independent
    ways (see `pytest_homeassistant.plugins`):

    1. `pytest_socket.socket_allow_hosts(["127.0.0.1"])` plus `disable_socket()`
    2. since Home Assistant 2026.5.0, `socket.getaddrinfo`, `gethostbyname` and
       `gethostbyname_ex` are patched to reject any host that is not an IP
       literal, raising `RuntimeError("DNS resolution disabled in tests")`

    Lifting only (1) leaves every hostname unresolvable, which surfaces from
    the openai SDK as the generic `APIConnectionError("Connection error.")` and
    from Home Assistant as `ConfigEntryNotReady` - so the real cause never
    reaches the logs.
    """
    saved = (socket.getaddrinfo, socket.gethostbyname, socket.gethostbyname_ex)

    pytest_socket.pytest_runtest_teardown()

    real_getaddrinfo = ha_plugins._real_getaddrinfo

    def _gethostbyname(hostname: str, /) -> str:
        return str(real_getaddrinfo(hostname, None, socket.AF_INET)[0][4][0])

    def _gethostbyname_ex(hostname: str, /) -> tuple[str, list[str], list[str]]:
        return (hostname, [], [_gethostbyname(hostname)])

    setattr(socket, "getaddrinfo", real_getaddrinfo)
    setattr(socket, "gethostbyname", _gethostbyname)
    setattr(socket, "gethostbyname_ex", _gethostbyname_ex)
    try:
        yield
    finally:
        setattr(socket, "getaddrinfo", saved[0])
        setattr(socket, "gethostbyname", saved[1])
        setattr(socket, "gethostbyname_ex", saved[2])


@pytest.fixture(scope="module")
def model_config(model_id: str, request: pytest.FixtureRequest) -> ModelConfig:
    """Fixture to read the model config yaml."""
    models_dir_opt: str | None = request.config.getoption("models_dir")
    models_dir = pathlib.Path(models_dir_opt) if models_dir_opt else None
    try:
        return read_model(model_id, models_dir=models_dir)
    except Exception as err:
        pytest.exit(str(err))


@pytest.fixture(name="system_prompt")
def system_prompt_fixture() -> None:
    """Fixture to provide the system prompt or None to use the default."""
    return None


def _optional_dataset_card(request: pytest.FixtureRequest) -> DatasetCard | None:
    """Return the optional dataset_card fixture when defined."""
    # Optional fixture so the agent plugin can be used without pytest_scrape.
    try:
        dataset_card: DatasetCard | None = request.getfixturevalue("dataset_card")
    except pytest.FixtureLookupError as err:
        if err.argname != "dataset_card":
            raise
        return None
    return dataset_card


@pytest.fixture(name="merged_model_config")
def merged_model_config_fixture(
    model_config: ModelConfig,
    request: pytest.FixtureRequest,
    system_prompt: str | None,
) -> ModelConfig:
    """Fixture that merges in model settings from the DatasetCard."""
    dataset_card = _optional_dataset_card(request)
    effective_prompt = system_prompt or (
        dataset_card.system_prompt if dataset_card is not None else None
    )
    return model_config.merge_overrides(
        data=dataset_card.config_entry_data if dataset_card is not None else None,
        options=dataset_card.config_entry_options if dataset_card is not None else None,
        system_prompt=effective_prompt,
    )


@pytest.fixture(name="conversation_agent_config_entry")
async def mock_conversation_agent_config_entry(
    mock_allow_sockets: None,
    hass: HomeAssistant,
    merged_model_config: ModelConfig,
) -> MockConfigEntry | None:
    """Fixture to create a conversation agent config entry."""
    if merged_model_config.domain == "homeassistant":
        return None
    config_entry = MockConfigEntry(
        domain=merged_model_config.domain,
        data=merged_model_config.config_entry_data,
        options=merged_model_config.config_entry_options,
        version=merged_model_config.version or 1,
        minor_version=merged_model_config.minor_version or 0,
        subentries_data=merged_model_config.subentries_data,
    )
    _LOGGER.info("Config entry options=%s", config_entry.options)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state == ConfigEntryState.LOADED
    return config_entry


@pytest.fixture(name="conversation_agent_id", scope="module")
def mock_conversation_agent_id(model_config: ModelConfig) -> str:
    """Return the id for the conversation agent under test."""
    if model_config.domain == "homeassistant":
        return "conversation.home_assistant"
    return "conversation.mock_title"


@pytest.fixture(name="rate_limited_agent", scope="module")
def rate_limited_agent_fixture(
    conversation_agent_id: str,
    model_config: ModelConfig,
) -> ConversationAgent:
    """Create the conversation agent.

    This is a module level fixture to ensure the rate limit is respected across
    individual test runs.
    """
    return create_default_agent(conversation_agent_id, model_config.rpm)


def _configured_llm_api_ids(model_config: ModelConfig) -> set[str]:
    """Return configured llm_hass_api ids for the conversation agent."""
    if model_config.domain == "homeassistant":
        return set()
    # Match ModelConfig.merge_overrides precedence.
    if model_config.subentries_data:
        raw_values = [
            (subentry.get("data") or {}).get(CONF_LLM_HASS_API)
            for subentry in model_config.subentries_data
            if subentry.get("subentry_type") == "conversation"
        ]
    else:
        raw_values = [(model_config.config_entry_options or {}).get(CONF_LLM_HASS_API)]

    api_ids: set[str] = set()
    for value in raw_values:
        if isinstance(value, str) and value:
            api_ids.add(value)
        elif isinstance(value, list):
            api_ids.update(item for item in value if isinstance(item, str) and item)
    return api_ids


def _requires_admin_context(hass: HomeAssistant, model_config: ModelConfig) -> bool:
    """Return True when any configured LLM API requires an admin user."""
    if not (api_ids := _configured_llm_api_ids(model_config)):
        return False
    return any(
        api.requires_admin for api in llm.async_get_apis(hass) if api.id in api_ids
    )


class _ContextAgent(ConversationAgent):
    """Bind a default Home Assistant Context onto a ConversationAgent."""

    def __init__(self, agent: ConversationAgent, context: Context) -> None:
        self._agent = agent
        self._context = context

    async def async_process(
        self,
        hass: HomeAssistant,
        text: str,
        *,
        structure: Any | None = None,
        context: Context | None = None,
    ) -> str:
        """Process text, falling back to the fixture context when context is None."""
        return await self._agent.async_process(
            hass,
            text,
            structure=structure,
            context=context if context is not None else self._context,
        )

    def trace_context(self) -> dict[str, Any]:
        """Record any relevant trace context captured during the requests."""
        return self._agent.trace_context()


@pytest.fixture(name="configure_prerequisites")
async def configure_prerequisites_fixture(
    hass: HomeAssistant,
    request: pytest.FixtureRequest,
) -> None:
    """Load homeassistant, conversation, and any dataset_card.components."""
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    dataset_card = _optional_dataset_card(request)
    for component in (dataset_card.components or ()) if dataset_card else ():
        assert await async_setup_component(hass, component, {}), (
            f"Failed to set up component {component!r}"
        )


@pytest.fixture(name="conversation_context")
async def conversation_context_fixture(
    configure_prerequisites: Any,
    conversation_agent_config_entry: ConfigEntry | None,
    hass: HomeAssistant,
    merged_model_config: ModelConfig,
) -> Context | None:
    """Return an admin user Context when any configured LLM API requires admin."""
    if not _requires_admin_context(hass, merged_model_config):
        return None
    admin_user = await hass.auth.async_create_user(
        "home-assistant-datasets",
        group_ids=[GROUP_ID_ADMIN],
    )
    return Context(user_id=admin_user.id)


@pytest.fixture(name="agent")
def agent_fixture(
    configure_prerequisites: Any,
    rate_limited_agent: ConversationAgent,
    conversation_agent_config_entry: ConfigEntry,
    conversation_context: Context | None,
) -> ConversationAgent:
    """Fixture to ensure the conversation agent and config entry are loaded."""
    if conversation_context is not None:
        return _ContextAgent(rate_limited_agent, conversation_context)
    return rate_limited_agent
