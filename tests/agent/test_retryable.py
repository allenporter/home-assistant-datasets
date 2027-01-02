"""Tests for the retryable conversation agent wrapper."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError

from home_assistant_datasets.agent.retryable import MAX_TRIES, RetryableAgent


def _make_inner(side_effect: BaseException) -> MagicMock:
    inner = MagicMock()
    inner.async_process = AsyncMock(side_effect=side_effect)
    inner.trace_context.return_value = {}
    return inner


async def test_cancelled_error_propagates_without_retry() -> None:
    """External task cancellation must propagate instead of retrying."""
    inner = _make_inner(asyncio.CancelledError())
    agent = RetryableAgent(inner)
    hass = AsyncMock()

    with pytest.raises(asyncio.CancelledError):
        await agent.async_process(hass, "hello")

    assert inner.async_process.await_count == 1
    assert agent.trace_context()["tries"] == 1


async def test_type_error_propagates_without_retry() -> None:
    """Programmer TypeError must propagate rather than becoming response text."""
    inner = _make_inner(TypeError("bad argument"))
    agent = RetryableAgent(inner)
    hass = AsyncMock()

    with pytest.raises(TypeError, match="bad argument"):
        await agent.async_process(hass, "hello")

    assert inner.async_process.await_count == 1
    assert agent.trace_context()["tries"] == 1


async def test_timeout_error_retries_up_to_max_tries() -> None:
    """TimeoutError retries up to MAX_TRIES and returns timeout summary."""
    inner = _make_inner(TimeoutError())
    agent = RetryableAgent(inner)
    hass = AsyncMock()

    response = await agent.async_process(hass, "hello")

    assert response == f"Timeout (after {MAX_TRIES} tries)"
    assert inner.async_process.await_count == MAX_TRIES
    assert agent.trace_context()["tries"] == MAX_TRIES


async def test_home_assistant_error_returns_text_without_retry() -> None:
    """HomeAssistantError is returned as text without retrying."""
    inner = _make_inner(HomeAssistantError("boom"))
    agent = RetryableAgent(inner)
    hass = AsyncMock()

    response = await agent.async_process(hass, "hello")

    assert response == "boom"
    assert inner.async_process.await_count == 1
    assert agent.trace_context()["tries"] == 1


async def test_retryable_agent_preserves_context_across_retries() -> None:
    """RetryableAgent forwards the same Context on every retry attempt."""
    inner = _make_inner(TimeoutError())
    agent = RetryableAgent(inner)
    hass = AsyncMock()
    context = Context(user_id="admin-user-id")

    response = await agent.async_process(hass, "hello", context=context)

    assert response == f"Timeout (after {MAX_TRIES} tries)"
    assert inner.async_process.await_count == MAX_TRIES
    for call in inner.async_process.await_args_list:
        assert call.kwargs["context"] is context
