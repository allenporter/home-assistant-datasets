"""Tests for the conversation agent pytest plugin."""

import pathlib
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from syrupy import SnapshotAssertion

from home_assistant_datasets.models import ModelConfig, read_model
from home_assistant_datasets.plugins.pytest_agent import (
    _configured_llm_api_ids,
    _requires_admin_context,
)

# Loading these has the effect of caching them so the calls work inside of
# pytesster. This is a bit of a hack, but leaving since its less code than
# copy all the files into the environment.
with patch("home_assistant_datasets.secrets.get_secret", return_value="SECRET"):
    _MODEL_CONFIG = read_model("assistant")

PYTEST_ARGS = []
PLUGINS = [
    "home_assistant_datasets.plugins.pytest_agent",
]
PYTEST_INI = """
[pytest]
asyncio_mode = auto
asyncio_default_fixture_loop_scope = function
"""

TEST_FILE_CONTENTS = """
    import pytest

    from homeassistant.core import HomeAssistant

    from home_assistant_datasets.agent import ConversationAgent

    @pytest.fixture(name="model_id", scope="module")
    def model_id_fixture() -> str:
        return "assistant"

    async def test_agent(hass: HomeAssistant, agent: ConversationAgent) -> None:
        response = await agent.async_process(hass, "What is the capital of France?")
        assert response
"""


def test_pytest_agent(pytester: pytest.Pytester, snapshot: SnapshotAssertion) -> None:
    """Exercise the report plugin."""

    pytester.makepyfile(TEST_FILE_CONTENTS)
    pytester.makeini(PYTEST_INI)

    result = pytester.runpytest(*PYTEST_ARGS, plugins=PLUGINS)
    stdout = "\n".join(result.stdout.lines)
    assert "1 passed" in stdout


@pytest.mark.parametrize("option_name", ["--models-dir", "--models_dir"])
def test_pytest_agent_custom_models_dir(
    pytester: pytest.Pytester,
    tmp_path: pathlib.Path,
    option_name: str,
) -> None:
    """Exercise loading a model config from a custom directory via pytest option."""
    custom_models_dir = tmp_path / "custom_models"
    custom_models_dir.mkdir()
    (custom_models_dir / "custom-assistant.yaml").write_text(
        "---\n"
        "model_id: custom-assistant\n"
        "domain: homeassistant\n"
        "description: Custom test assistant\n"
    )

    pytester.makepyfile(
        """
        import pytest

        from home_assistant_datasets.models import ModelConfig

        @pytest.fixture(name="model_id", scope="module")
        def model_id_fixture() -> str:
            return "custom-assistant"

        def test_custom_model_config(model_config: ModelConfig) -> None:
            assert model_config.model_id == "custom-assistant"
            assert model_config.description == "Custom test assistant"
        """
    )
    pytester.makeini(PYTEST_INI)

    result = pytester.runpytest(
        f"{option_name}={custom_models_dir}",
        plugins=PLUGINS,
    )
    result.assert_outcomes(passed=1)


GEMINI_CONFTEST = """
from unittest.mock import AsyncMock, patch

import pytest

@pytest.fixture(name="mock_gemini_client", autouse=True)
def mock_gemini_client_fixture():
    with patch(
        "homeassistant.components.google_generative_ai_conversation.Client"
    ) as mock_client:
        mock_client.return_value.aio = AsyncMock()
        yield
"""


@pytest.mark.parametrize(
    ("domain", "options", "subentries_data", "expected"),
    [
        ("conv", {"llm_hass_api": "homeassistant"}, None, {"homeassistant"}),
        (
            "conv",
            {"llm_hass_api": ["assist", "homeassistant"]},
            None,
            {"assist", "homeassistant"},
        ),
        ("conv", {"llm_hass_api": ""}, None, set()),
        ("conv", {"llm_hass_api": None}, None, set()),
        (
            "conv",
            {"llm_hass_api": "homeassistant"},
            [
                {"subentry_type": "conversation", "data": {"llm_hass_api": "assist"}},
                {
                    "subentry_type": "ai_task_data",
                    "data": {"llm_hass_api": ["homeassistant"]},
                },
            ],
            {"assist"},
        ),
        ("conv", {"llm_hass_api": ["homeassistant"]}, [], {"homeassistant"}),
        ("homeassistant", {"llm_hass_api": ["homeassistant"]}, None, set()),
    ],
)
def test_configured_llm_api_ids(
    domain: str,
    options: dict[str, Any] | None,
    subentries_data: list[dict[str, Any]] | None,
    expected: set[str],
) -> None:
    """Verify configured LLM API id extraction and merge_overrides precedence."""
    config = ModelConfig(
        model_id="test-model",
        domain=domain,
        description="Test model",
        config_entry_options=options,
        subentries_data=subentries_data,
    )
    assert _configured_llm_api_ids(config) == expected


async def test_requires_admin_context_uses_registered_api_flag(
    hass: HomeAssistant,
) -> None:
    """Verify admin detection inspects api.requires_admin on registered LLM APIs."""
    assert await async_setup_component(hass, "llm", {})

    class CustomAdminAPI(llm.API):
        async def async_get_api_instance(
            self, llm_context: llm.LLMContext
        ) -> llm.APIInstance:
            raise NotImplementedError

    llm.async_register_api(
        hass,
        CustomAdminAPI(
            hass=hass, id="custom_admin", name="Custom Admin", requires_admin=True
        ),
    )

    def _model(api: Any) -> ModelConfig:
        return ModelConfig(
            model_id="m",
            domain="conv",
            description="d",
            config_entry_options={"llm_hass_api": api},
        )

    assert _requires_admin_context(hass, _model("homeassistant")) is True
    assert _requires_admin_context(hass, _model(["assist", "custom_admin"])) is True
    assert _requires_admin_context(hass, _model("assist")) is False
    assert _requires_admin_context(hass, _model("unregistered_api")) is False


def _write_model_yaml(
    models_dir: pathlib.Path,
    model_id: str,
    api_section: str,
) -> None:
    (models_dir / f"{model_id}.yaml").write_text(
        f"---\n"
        f"model_id: {model_id}\n"
        f"domain: google_generative_ai_conversation\n"
        f"description: Test model {model_id}\n"
        f"config_entry_data:\n"
        f"  api_key: test-key\n"
        f"{api_section}"
    )


def test_pytest_agent_admin_context_and_rate_limiter_reuse(
    pytester: pytest.Pytester,
    tmp_path: pathlib.Path,
) -> None:
    """Admin context is created per test while rate_limited_agent stays module-scoped."""
    custom_models_dir = tmp_path / "admin_models"
    custom_models_dir.mkdir()
    _write_model_yaml(
        custom_models_dir,
        "admin-model",
        "config_entry_options:\n  llm_hass_api:\n    - homeassistant\n",
    )
    pytester.makeconftest(GEMINI_CONFTEST)
    pytester.makepyfile(
        """
        from unittest.mock import Mock, patch

        import pytest
        from homeassistant.components import conversation
        from homeassistant.core import Context, HomeAssistant
        from homeassistant.helpers import llm
        from homeassistant.setup import async_setup_component

        from home_assistant_datasets.agent import ConversationAgent

        _SEEN_AGENTS: list[ConversationAgent] = []

        @pytest.fixture(name="model_id", scope="module")
        def model_id_fixture() -> str:
            return "admin-model"

        @pytest.fixture(name="mock_handle_chat_log")
        async def mock_handle_chat_log_fixture(hass: HomeAssistant):
            with patch(
                "homeassistant.components.google_generative_ai_conversation.entity.GoogleGenerativeAILLMBaseEntity._async_handle_chat_log"
            ) as mock_handler:
                assert await async_setup_component(
                    hass, "google_generative_ai_conversation", {}
                )
                yield mock_handler

        async def test_first_admin_call(
            hass: HomeAssistant,
            agent: ConversationAgent,
            rate_limited_agent: ConversationAgent,
            conversation_context: Context | None,
            mock_handle_chat_log: Mock,
        ) -> None:
            assert conversation_context is not None and conversation_context.user_id
            user = await hass.auth.async_get_user(conversation_context.user_id)
            assert user is not None and user.is_admin
            _SEEN_AGENTS.append(rate_limited_agent)
            seen_api_id: str | None = None

            async def fake_chat(chat_log: conversation.ChatLog, *args, **kwargs):
                nonlocal seen_api_id
                assert chat_log.llm_api is not None
                seen_api_id = chat_log.llm_api.api.id
                async for _ in chat_log.async_add_assistant_content(
                    conversation.AssistantContent(
                        agent_id="conversation.mock_title", content="ok"
                    )
                ):
                    pass

            mock_handle_chat_log.side_effect = fake_chat
            assert await agent.async_process(hass, "hi") == "ok"
            assert seen_api_id == llm.LLM_API_HOME_ASSISTANT

        async def test_second_test_reuses_rate_limited_agent(
            hass: HomeAssistant,
            rate_limited_agent: ConversationAgent,
            conversation_context: Context | None,
        ) -> None:
            assert conversation_context is not None and conversation_context.user_id
            user = await hass.auth.async_get_user(conversation_context.user_id)
            assert user is not None and user.is_admin
            assert _SEEN_AGENTS == [rate_limited_agent]

        async def test_explicit_context_overrides_fixture_context(
            hass: HomeAssistant,
            agent: ConversationAgent,
            mock_handle_chat_log: Mock,
        ) -> None:
            assert await agent.async_process(hass, "hi", context=Context()) == (
                "Error preparing LLM API"
            )
        """
    )
    pytester.makeini(PYTEST_INI)

    result = pytester.runpytest(
        f"--models-dir={custom_models_dir.as_posix()}",
        plugins=PLUGINS,
    )
    result.assert_outcomes(passed=3)


def test_pytest_agent_dataset_card_override_controls_admin_context(
    pytester: pytest.Pytester,
    tmp_path: pathlib.Path,
) -> None:
    """DatasetCard overrides enable or disable admin context and leave assist unchanged."""
    custom_models_dir = tmp_path / "override_models"
    custom_models_dir.mkdir()
    subentry_tpl = (
        "subentries_data:\n"
        "  - subentry_type: conversation\n"
        "    title: Mock Title\n"
        "    data:\n"
        "      llm_hass_api: {api}\n"
    )
    _write_model_yaml(
        custom_models_dir, "assist-model", subentry_tpl.format(api="assist")
    )
    _write_model_yaml(
        custom_models_dir, "admin-model", subentry_tpl.format(api="[homeassistant]")
    )
    pytester.makeconftest(GEMINI_CONFTEST)
    pytester.makepyfile(
        test_enable_override="""
        import pytest
        from homeassistant.core import Context, HomeAssistant
        from home_assistant_datasets.agent import ConversationAgent
        from home_assistant_datasets.datasets.dataset_card import DatasetCard

        @pytest.fixture(name="model_id", scope="module")
        def model_id_fixture() -> str:
            return "assist-model"

        @pytest.fixture(name="dataset_card")
        def dataset_card_fixture() -> DatasetCard:
            return DatasetCard(
                name="admin-ds",
                description="Admin dataset",
                urls=[],
                config_entry_options={"llm_hass_api": ["homeassistant"]},
            )

        async def test_enabled_by_dataset_card(
            hass: HomeAssistant,
            agent: ConversationAgent,
            rate_limited_agent: ConversationAgent,
            conversation_context: Context | None,
        ) -> None:
            assert conversation_context is not None and conversation_context.user_id
            user = await hass.auth.async_get_user(conversation_context.user_id)
            assert user is not None and user.is_admin
            assert agent is not rate_limited_agent
        """,
        test_disable_override="""
        import pytest
        from homeassistant.core import Context
        from home_assistant_datasets.agent import ConversationAgent
        from home_assistant_datasets.datasets.dataset_card import DatasetCard

        @pytest.fixture(name="model_id", scope="module")
        def model_id_fixture() -> str:
            return "admin-model"

        @pytest.fixture(name="dataset_card")
        def dataset_card_fixture() -> DatasetCard:
            return DatasetCard(
                name="assist-ds",
                description="Assist dataset",
                urls=[],
                config_entry_options={"llm_hass_api": "assist"},
            )

        def test_disabled_by_dataset_card(
            agent: ConversationAgent,
            rate_limited_agent: ConversationAgent,
            conversation_context: Context | None,
        ) -> None:
            assert conversation_context is None
            assert agent is rate_limited_agent
        """,
        test_assist_unchanged="""
        import pytest
        from homeassistant.core import Context
        from home_assistant_datasets.agent import ConversationAgent

        @pytest.fixture(name="model_id", scope="module")
        def model_id_fixture() -> str:
            return "assist-model"

        def test_assist_model_has_no_admin_context(
            agent: ConversationAgent,
            rate_limited_agent: ConversationAgent,
            conversation_context: Context | None,
        ) -> None:
            assert conversation_context is None
            assert agent is rate_limited_agent
        """,
    )
    pytester.makeini(PYTEST_INI)

    result = pytester.runpytest(
        f"--models-dir={custom_models_dir.as_posix()}",
        plugins=PLUGINS,
    )
    result.assert_outcomes(passed=3)


def test_pytest_agent_dataset_card_components(pytester: pytest.Pytester) -> None:
    """DatasetCard.components are set up before agent creation and omitted safely."""
    pytester.makeconftest(
        """
        import pytest

        @pytest.fixture(name="model_id", scope="module")
        def model_id_fixture() -> str:
            return "assistant"
        """
    )
    pytester.makepyfile(
        test_with_components="""
        import pytest
        from homeassistant.core import HomeAssistant
        from home_assistant_datasets.agent import ConversationAgent
        from home_assistant_datasets.datasets.dataset_card import DatasetCard

        @pytest.fixture(name="dataset_card", scope="module")
        def dataset_card_fixture() -> DatasetCard:
            return DatasetCard(
                name="components-ds",
                description="Dataset requesting extra components",
                urls=[],
                components=["conversation", "zone", "persistent_notification", "zone"],
            )

        @pytest.fixture(name="conversation_context")
        def spy_context(configure_prerequisites: None, hass: HomeAssistant) -> None:
            # Must run after configure_prerequisites and before agent creation.
            assert {"zone", "persistent_notification"} <= hass.config.components

        def test_extra_components_loaded(
            hass: HomeAssistant, agent: ConversationAgent
        ) -> None:
            assert {"homeassistant", "conversation", "zone", "persistent_notification"} <= (
                hass.config.components
            )
        """,
        test_without_components="""
        import pytest
        from homeassistant.core import HomeAssistant
        from home_assistant_datasets.agent import ConversationAgent
        from home_assistant_datasets.datasets.dataset_card import DatasetCard

        @pytest.fixture(name="dataset_card")
        def dataset_card_fixture() -> DatasetCard:
            return DatasetCard(name="default-ds", description="Default", urls=[])

        def test_only_default_components_loaded(
            hass: HomeAssistant, agent: ConversationAgent
        ) -> None:
            assert {"homeassistant", "conversation"} <= hass.config.components
            assert "zone" not in hass.config.components
        """,
        test_without_dataset_card="""
        from homeassistant.core import HomeAssistant
        from home_assistant_datasets.agent import ConversationAgent

        def test_no_dataset_card_loads_defaults(
            hass: HomeAssistant, agent: ConversationAgent
        ) -> None:
            assert {"homeassistant", "conversation"} <= hass.config.components
            assert "zone" not in hass.config.components
        """,
        test_broken_dataset_card="""
        import pytest
        from homeassistant.core import HomeAssistant
        from home_assistant_datasets.agent import ConversationAgent

        @pytest.fixture(name="dataset_card")
        def dataset_card_fixture(nonexistent_helper_fixture):
            return nonexistent_helper_fixture

        def test_broken_fixture_not_masked(
            hass: HomeAssistant, agent: ConversationAgent
        ) -> None:
            pass
        """,
    )
    pytester.makeini(PYTEST_INI)

    result = pytester.runpytest(plugins=PLUGINS)
    result.assert_outcomes(passed=3, errors=1)
    assert "fixture 'nonexistent_helper_fixture' not found" in (
        "\n".join(result.stdout.lines)
    )


def test_pytest_agent_invalid_dataset_card_component(
    pytester: pytest.Pytester,
) -> None:
    """An invalid entry in DatasetCard.components fails setup loudly."""
    pytester.makepyfile(
        """
        import pytest
        from home_assistant_datasets.agent import ConversationAgent
        from home_assistant_datasets.datasets.dataset_card import DatasetCard

        @pytest.fixture(name="model_id", scope="module")
        def model_id_fixture() -> str:
            return "assistant"

        @pytest.fixture(name="dataset_card")
        def dataset_card_fixture() -> DatasetCard:
            return DatasetCard(
                name="bad-ds",
                description="Invalid component",
                urls=[],
                components=["nonexistent_component_xyz"],
            )

        def test_invalid_component_fails(agent: ConversationAgent) -> None:
            pass
        """
    )
    pytester.makeini(PYTEST_INI)

    result = pytester.runpytest(plugins=PLUGINS)
    result.assert_outcomes(errors=1)
    assert "Failed to set up component 'nonexistent_component_xyz'" in (
        "\n".join(result.stdout.lines)
    )
