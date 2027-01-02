"""Tests for the timing conversation agent wrapper."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from home_assistant_datasets.agent.timing import TimedAgent


async def test_timed_agent_uses_monotonic_clock() -> None:
    """TimedAgent measures elapsed milliseconds with time.monotonic."""
    inner = MagicMock()
    inner.async_process = AsyncMock(return_value="ok")
    inner.trace_context.return_value = {}
    agent = TimedAgent(inner)
    hass = AsyncMock()

    with patch(
        "home_assistant_datasets.agent.timing.time.monotonic",
        side_effect=[10.0, 10.25],
    ):
        response = await agent.async_process(hass, "hello")

    assert response == "ok"
    assert agent.trace_context()["duration_ms"] == 250.0


async def test_timed_agent_records_duration_on_error() -> None:
    """TimedAgent records elapsed duration even when the wrapped agent raises."""
    inner = MagicMock()
    inner.async_process = AsyncMock(side_effect=RuntimeError("boom"))
    inner.trace_context.return_value = {}
    agent = TimedAgent(inner)
    hass = AsyncMock()

    with (
        patch(
            "home_assistant_datasets.agent.timing.time.monotonic",
            side_effect=[5.0, 5.1],
        ),
        pytest.raises(RuntimeError, match="boom"),
    ):
        await agent.async_process(hass, "hello")

    assert agent.trace_context()["duration_ms"] == pytest.approx(100.0)
