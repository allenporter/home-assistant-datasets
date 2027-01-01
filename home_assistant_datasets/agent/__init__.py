"""Conversation agent module.

This module is a thin wrapper around the Conversation Agent process service,
tied to a simple interface to handle things like rate limiting, timing,
and retries.

This module is primarily used during data collection / scraping.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from . import rate_limit, retryable, service_call, timing, trace_events
    from .agent import ConversationAgent

__all__ = [
    "ConversationAgent",
    "create_default_agent",
    "trace_events",
    "service_call",
    "rate_limit",
    "retryable",
    "timing",
]

_LAZY_SUBMODULES = frozenset(
    {"rate_limit", "retryable", "service_call", "timing", "trace_events"}
)


def __getattr__(name: str) -> Any:
    """Lazily import submodules to avoid pulling in Home Assistant for trace_events."""
    if name == "ConversationAgent":
        from .agent import ConversationAgent

        return ConversationAgent
    if name in _LAZY_SUBMODULES:
        return importlib.import_module(f"{__name__}.{name}")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def create_default_agent(
    conversation_agent_id: str, rpm: int | None = None
) -> ConversationAgent:
    """Create the conversation agent client id.

    Note that this should be long lived in order for rate limiting to be effective.
    """
    from . import rate_limit, retryable, service_call, timing

    agent = service_call.create_agent(conversation_agent_id)
    agent = timing.timed_agent(agent)
    if rpm:
        agent = rate_limit.wrap_rate_limit(agent, rpm)
    agent = retryable.wrap_retryable(agent)
    return agent
