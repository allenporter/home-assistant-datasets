"""A wrapper that records conversation agent call duration."""

import logging
import time
from typing import Any

from homeassistant.core import Context, HomeAssistant

from .agent import ConversationAgent

__all__ = [
    "timed_agent",
]


_LOGGER = logging.getLogger(__name__)


class TimedAgent(ConversationAgent):
    """A conversation agent wrapper that tracks called durations."""

    def __init__(self, agent: ConversationAgent) -> None:
        """Initialize the agent."""
        self._agent = agent
        self._elapsed_ms: float | None = None

    async def async_process(
        self,
        hass: HomeAssistant,
        text: str,
        *,
        structure: Any | None = None,
        context: Context | None = None,
    ) -> str:
        """Process a text input and return the response."""
        start = time.monotonic()
        try:
            return await self._agent.async_process(
                hass, text, structure=structure, context=context
            )
        finally:
            self._elapsed_ms = (time.monotonic() - start) * 1000.0

    def trace_context(self) -> dict[str, Any]:
        """Record any relevant trace context captured during the requests."""
        context = self._agent.trace_context()
        if self._elapsed_ms is not None:
            context["duration_ms"] = self._elapsed_ms
        return context


def timed_agent(agent: ConversationAgent) -> ConversationAgent:
    """Factory function that wraps the conversation agent with the timer."""
    return TimedAgent(agent)
