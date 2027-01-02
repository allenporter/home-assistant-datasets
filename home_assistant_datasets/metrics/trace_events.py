"""Helpers for parsing conversation trace events from scraped model outputs.

Used during evaluation and metrics reporting to extract token usage statistics
and LLM tool call details from serialized conversation traces.
"""

import dataclasses
from dataclasses import dataclass
from typing import Any

# Values from homeassistant.components.conversation.trace.ConversationTraceEventType,
# kept as plain strings so trace parsing and eval/metrics do not import homeassistant.
AGENT_DETAIL_EVENT_TYPE = "agent_detail"
TOOL_CALL_EVENT_TYPES = ("tool_call", "llm_tool_call")

__all__ = [
    "TokenStats",
    "TokenStatsBank",
    "ToolStats",
    "ToolStatsBank",
    "find_llm_call",
    "find_llm_calls",
    "find_token_stats",
    "find_tool_stats",
    "tool_stats_from_context",
]


@dataclass(frozen=True, kw_only=True)
class TokenStats:
    """Class for token stats."""

    input_tokens: int | float
    cached_input_tokens: int | float
    output_tokens: int | float
    duration_ms: float = 0
    n_count: int | float = 1
    """Total raw number of requests, which may be more than number of tasks."""


class TokenStatsBank:
    """Class for summarizing TokenStats across a bunch of runs."""

    def __init__(self) -> None:
        """Initialize report."""
        self.stats: list[TokenStats] = []

    def append(self, stats: TokenStats) -> None:
        """Append a token stats record."""
        self.stats.append(stats)

    def summary_data(self) -> dict[str, Any]:
        """Return a summary of the token stats as a dictionary."""
        token_sum = self.sum()
        return {
            "token_avg": dataclasses.asdict(self.avg()),
            "token_sum": dataclasses.asdict(token_sum),
            "token_input_cache_ratio": (
                round(token_sum.cached_input_tokens / token_sum.input_tokens, 2)
                if token_sum.input_tokens
                else 0.0
            ),
        }

    def avg(self) -> TokenStats:
        """Average the number of tokens across tasks."""
        if not self.stats:
            return self.sum()
        return TokenStats(
            input_tokens=round(
                sum(s.input_tokens for s in self.stats) / len(self.stats), 2
            ),
            cached_input_tokens=round(
                sum(s.cached_input_tokens for s in self.stats) / len(self.stats), 2
            ),
            output_tokens=round(
                sum(s.output_tokens or 0 for s in self.stats) / len(self.stats), 2
            ),
            duration_ms=round(
                sum(s.duration_ms for s in self.stats) / len(self.stats), 2
            ),
            n_count=round(sum(s.n_count for s in self.stats) / len(self.stats), 2),
        )

    def sum(self) -> TokenStats:
        """Sum the token stats across tasks."""
        return TokenStats(
            input_tokens=sum(s.input_tokens for s in self.stats),
            cached_input_tokens=sum(s.cached_input_tokens for s in self.stats),
            output_tokens=sum(s.output_tokens or 0 for s in self.stats),
            duration_ms=sum(s.duration_ms for s in self.stats),
            n_count=sum(s.n_count for s in self.stats),
        )


def _event_data(event: Any, event_types: tuple[str, ...]) -> dict[str, Any] | None:
    """Return an event's mapping payload when its type matches, else ``None``."""
    if not isinstance(event, dict) or event.get("event_type") not in event_types:
        return None
    raw_data = event.get("data")
    return raw_data if isinstance(raw_data, dict) else {}


def find_token_stats(
    trace_events: list[dict[str, Any]], duration_ms: float
) -> TokenStats | None:
    """Gets the agent detail that contains conversation agent statistics."""
    stats_data = [
        stats
        for event in trace_events
        if (data := _event_data(event, (AGENT_DETAIL_EVENT_TYPE,))) is not None
        and (stats := data.get("stats")) is not None
    ]
    if not stats_data:
        return None
    bank = TokenStatsBank()
    for stats in stats_data:
        bank.append(
            TokenStats(
                input_tokens=stats.get("input_tokens", 0),
                cached_input_tokens=stats.get("cached_input_tokens", 0),
                output_tokens=stats.get("output_tokens", 0),
                duration_ms=duration_ms,
            )
        )
        duration_ms = 0
    return bank.sum()


@dataclass(frozen=True, kw_only=True)
class ToolStats:
    """Multi-turn tool call and tool-pool stats extracted from a trace.

    ``round_trips`` is computed as ``max(stats_event_count, len(tools_sent_per_turn))``,
    which matches per-turn traces (deferred tool search, OpenAI, Anthropic) but
    overcounts providers like Home Assistant Gemini that emit multiple streaming
    ``agent_detail.stats`` events per LLM turn.
    """

    tool_calls: list[dict[str, Any]]
    tools_sent_per_turn: list[int]
    round_trips: int = 0
    total_tools_registered: int | None = None

    @property
    def tools_called(self) -> list[str]:
        """Non-empty tool names called in trace order (including duplicates)."""
        return [
            name
            for call in self.tool_calls
            if isinstance((name := call.get("tool_name")), str) and name
        ]

    @property
    def max_tools_sent(self) -> int:
        """Maximum number of tools sent in any single turn."""
        return max(self.tools_sent_per_turn, default=0)

    @property
    def avg_tools_sent(self) -> float:
        """Average number of tools sent across turns that reported a tool list."""
        return (
            round(sum(self.tools_sent_per_turn) / len(self.tools_sent_per_turn), 2)
            if self.tools_sent_per_turn
            else 0.0
        )


class ToolStatsBank:
    """Summarize ToolStats records across tasks for a model."""

    def __init__(self) -> None:
        """Initialize the stats bank."""
        self.stats: list[ToolStats] = []

    def append(self, stats: ToolStats) -> None:
        """Append a task tool stats record."""
        self.stats.append(stats)

    def summary_data(self) -> dict[str, Any]:
        """Return per-model tool stats averages for reporting.

        ``tools_sent_per_turn_avg`` is turn-weighted across reported tool turns;
        ``max_tools_sent_avg`` averages only over tasks that reported a tool list;
        ``tool_calls_avg`` counts named tool calls (``tools_called``), excluding
        unnamed intent markers; ``total_tools_registered_avg`` is omitted when
        no task reported ``total_tools_registered``.
        """
        n = len(self.stats)
        total_tools_sent = sum(sum(s.tools_sent_per_turn) for s in self.stats)
        total_tool_turns = sum(len(s.tools_sent_per_turn) for s in self.stats)
        max_tools_reported = [
            s.max_tools_sent for s in self.stats if s.tools_sent_per_turn
        ]
        registered = [
            s.total_tools_registered
            for s in self.stats
            if s.total_tools_registered is not None
        ]
        summary: dict[str, Any] = {
            "round_trips_avg": round(sum(s.round_trips for s in self.stats) / n, 2)
            if n
            else 0.0,
            "tool_calls_avg": round(sum(len(s.tools_called) for s in self.stats) / n, 2)
            if n
            else 0.0,
            "tools_sent_per_turn_avg": (
                round(total_tools_sent / total_tool_turns, 2)
                if total_tool_turns
                else 0.0
            ),
            "max_tools_sent_avg": (
                round(sum(max_tools_reported) / len(max_tools_reported), 2)
                if max_tools_reported
                else 0.0
            ),
        }
        if registered:
            summary["total_tools_registered_avg"] = round(
                sum(registered) / len(registered), 2
            )
        return summary


def _trace_events_from_context(context: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ``conversation_trace`` from context when it is a list, else ``[]``."""
    trace = context.get("conversation_trace")
    return trace if isinstance(trace, list) else []


def _non_negative_int(value: Any) -> int | None:
    """Return ``value`` if it is a non-negative non-bool integer, else ``None``."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def find_llm_calls(trace_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return all tool calls in trace order."""
    return [
        {
            "tool_name": data.get("tool_name"),
            "tool_args": data.get("tool_args"),
        }
        for event in trace_events
        if (data := _event_data(event, TOOL_CALL_EVENT_TYPES)) is not None
    ]


def find_llm_call(trace_events: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Gets the first llm call from the conversation trace."""
    calls = find_llm_calls(trace_events)
    return calls[0] if calls else None


def find_tool_stats(
    trace_events: list[dict[str, Any]],
    *,
    total_tools_registered: int | None = None,
) -> ToolStats:
    """Extract multi-turn tool calls, per-turn tool counts, and round trips.

    ``tools: None`` on ``agent_detail`` events (e.g., no LLM API attached) is
    ignored, while an explicit ``tools: []`` list is recorded as a turn with 0
    tools.
    """
    tools_sent_per_turn: list[int] = []
    stats_count = 0
    for event in trace_events:
        data = _event_data(event, (AGENT_DETAIL_EVENT_TYPE,))
        if data is None:
            continue
        tools = data.get("tools")
        if isinstance(tools, list):
            tools_sent_per_turn.append(len(tools))
        if data.get("stats") is not None:
            stats_count += 1

    return ToolStats(
        tool_calls=find_llm_calls(trace_events),
        tools_sent_per_turn=tools_sent_per_turn,
        round_trips=max(stats_count, len(tools_sent_per_turn)),
        total_tools_registered=total_tools_registered,
    )


def tool_stats_from_context(context: dict[str, Any]) -> ToolStats | None:
    """Extract ToolStats from ``ModelOutput.context`` when any signal exists.

    Reads optional non-negative integer ``total_tools_registered`` from
    ``context``. Returns ``None`` for traces with no tool lists, no named tool
    calls, no round trips, and no registered pool size (for example built-in NLP
    ``assistant`` runs) so ``reports-token-stats.yaml`` stays empty.
    """
    stats = find_tool_stats(
        _trace_events_from_context(context),
        total_tools_registered=_non_negative_int(context.get("total_tools_registered")),
    )
    if (
        not stats.tools_sent_per_turn
        and stats.round_trips == 0
        and not stats.tools_called
        and stats.total_tools_registered is None
    ):
        return None
    return stats


def token_stats_from_context(context: dict[str, Any]) -> TokenStats | None:
    """Extract the TokenStats from the collection context."""
    return find_token_stats(
        _trace_events_from_context(context), duration_ms=context.get("duration_ms", 0)
    )
