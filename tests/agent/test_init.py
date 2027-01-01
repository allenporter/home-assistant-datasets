"""Tests for the agent module."""

from unittest.mock import AsyncMock, patch

from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError

from home_assistant_datasets.agent import create_default_agent

RESPONSE = {"response": {"speech": {"plain": {"speech": "Paris."}}}}


async def test_create_default_agent() -> None:
    """Tests for the default conversation agent."""

    agent = create_default_agent("mock_agent_id")

    mock_hass = AsyncMock()
    mock_hass.services.async_call.return_value = RESPONSE

    response = await agent.async_process(mock_hass, "What is the capital of france?")

    assert response == "Paris."

    # Just ensure it can run without failing
    agent.trace_context()


async def test_create_default_agent_error() -> None:
    """Tests for the default conversation agent."""

    agent = create_default_agent("mock_agent_id")

    mock_hass = AsyncMock()
    mock_hass.services.async_call.side_effect = HomeAssistantError("Fail")

    response = await agent.async_process(mock_hass, "What is the capital of france?")

    assert response == "Fail"

    # Just ensure it can run without failing
    agent.trace_context()


async def test_create_default_agent_forwards_context() -> None:
    """Verify context forwards through retry, rate limit, timing, and service call."""
    context = Context(user_id="admin-user-id")

    mock_hass = AsyncMock()
    mock_hass.services.async_call.return_value = RESPONSE

    with patch("home_assistant_datasets.agent.rate_limit.Limiter") as mock_limiter:
        mock_limiter.return_value.try_acquire_async = AsyncMock()
        agent = create_default_agent("mock_agent_id", rpm=60)
        response = await agent.async_process(
            mock_hass, "What is the capital of france?", context=context
        )

    assert response == "Paris."
    mock_limiter.return_value.try_acquire_async.assert_awaited_once_with("item")
    mock_hass.services.async_call.assert_awaited_once_with(
        "conversation",
        "process",
        {"agent_id": "mock_agent_id", "text": "What is the capital of france?"},
        blocking=True,
        context=context,
        return_response=True,
    )
