"""Tests for the service_call module.

We pick an arbitrary LLM provider to mock out to test the service call.
"""

import logging
from collections.abc import Awaitable, Callable, Generator
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.components import conversation
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component

from home_assistant_datasets.agent import ConversationAgent
from home_assistant_datasets.agent.service_call import ServiceCall

_LOGGER = logging.getLogger(__name__)

pytest_plugins = [
    "home_assistant_datasets.plugins.pytest_agent",
]


@pytest.fixture(name="mock_gemini_client", autouse=True)
async def mock_gemini_client_fixture() -> Generator[None, None, None]:
    """Mock out any calls to the real Gemini Client"""
    with patch(
        "homeassistant.components.google_generative_ai_conversation.Client",
    ) as mock_gemini_client:
        mock_gemini_client.return_value.aio = AsyncMock()
        yield


@pytest.fixture(name="mock_handle_chat_log")
async def mock_handle_chat_log_fixture(
    hass: HomeAssistant,
) -> Generator[Mock, None, None]:
    """Mock out the chat log handler to return a fixed response."""
    with patch(
        "homeassistant.components.google_generative_ai_conversation.entity.GoogleGenerativeAILLMBaseEntity._async_handle_chat_log"
    ) as mock_handle_chat_log:
        assert await async_setup_component(
            hass, "google_generative_ai_conversation", {}
        )

        yield mock_handle_chat_log


@pytest.fixture(name="model_id", scope="module")
def model_id_fixture() -> str:
    return "gemini-2.5-flash"


async def test_agent(
    hass: HomeAssistant, agent: ConversationAgent, mock_handle_chat_log: Mock
) -> None:
    """Test the service call agent."""

    async def fake_text_response(chat_log: conversation.ChatLog, *args, **kwargs):
        async for tool_call_result in chat_log.async_add_assistant_content(
            conversation.AssistantContent(
                agent_id="conversation.mock_title",
                content="Hello there!",
            )
        ):
            _LOGGER.debug("Ignoring tool calls in mock handler: %s", tool_call_result)

    mock_handle_chat_log.side_effect = fake_text_response

    service_call = ServiceCall(agent_id="conversation.mock_title")
    result = await service_call.async_process(hass, "Hello, World!")
    assert result == "Hello there!"


async def _run_api_check(
    hass: HomeAssistant,
    mock_handle_chat_log: Mock,
    check_api: Callable[[llm.LLMContext], Awaitable[None]],
    *,
    context: Context | None = None,
) -> str:
    async def fake_text_response(chat_log: conversation.ChatLog, *args, **kwargs):
        assert chat_log.llm_api is not None
        await check_api(chat_log.llm_api.llm_context)
        async for _ in chat_log.async_add_assistant_content(
            conversation.AssistantContent(
                agent_id="conversation.mock_title", content="Done"
            )
        ):
            pass

    mock_handle_chat_log.side_effect = fake_text_response
    return await ServiceCall(agent_id="conversation.mock_title").async_process(
        hass, "Check system", context=context
    )


async def test_agent_admin_context_authorizes_home_assistant_api(
    hass: HomeAssistant, agent: ConversationAgent, mock_handle_chat_log: Mock
) -> None:
    """Test that an admin Context authorizes LLM_API_HOME_ASSISTANT."""
    admin_user = await hass.auth.async_create_user(
        "test-admin", group_ids=[GROUP_ID_ADMIN]
    )
    authorized_api: llm.APIInstance | None = None

    async def check_api(llm_context: llm.LLMContext) -> None:
        nonlocal authorized_api
        authorized_api = await llm.async_get_api(
            hass, llm.LLM_API_HOME_ASSISTANT, llm_context
        )

    assert (
        await _run_api_check(
            hass,
            mock_handle_chat_log,
            check_api,
            context=Context(user_id=admin_user.id),
        )
        == "Done"
    )
    assert authorized_api is not None
    assert authorized_api.api.id == llm.LLM_API_HOME_ASSISTANT


async def test_agent_without_context_unauthorized_for_home_assistant_api(
    hass: HomeAssistant, agent: ConversationAgent, mock_handle_chat_log: Mock
) -> None:
    """Test that missing Context raises Unauthorized for LLM_API_HOME_ASSISTANT."""
    checked = False

    async def check_api(llm_context: llm.LLMContext) -> None:
        nonlocal checked
        with pytest.raises(Unauthorized):
            await llm.async_get_api(hass, llm.LLM_API_HOME_ASSISTANT, llm_context)
        checked = True

    assert await _run_api_check(hass, mock_handle_chat_log, check_api) == "Done"
    assert checked


async def test_agent_non_admin_context_unauthorized_for_home_assistant_api(
    hass: HomeAssistant, agent: ConversationAgent, mock_handle_chat_log: Mock
) -> None:
    """Test that a non-admin Context raises Unauthorized for LLM_API_HOME_ASSISTANT."""
    # First created user automatically becomes owner (and thus admin) in HA.
    await hass.auth.async_create_user("test-owner", group_ids=[GROUP_ID_ADMIN])
    user = await hass.auth.async_create_user("test-user", group_ids=[])
    assert not user.is_admin
    checked = False

    async def check_api(llm_context: llm.LLMContext) -> None:
        nonlocal checked
        with pytest.raises(Unauthorized):
            await llm.async_get_api(hass, llm.LLM_API_HOME_ASSISTANT, llm_context)
        checked = True

    assert (
        await _run_api_check(
            hass, mock_handle_chat_log, check_api, context=Context(user_id=user.id)
        )
        == "Done"
    )
    assert checked
