"""Tests for the trace_events module."""

import dataclasses
import subprocess
import sys
from unittest.mock import patch

import pytest
from homeassistant.components.conversation import trace
from syrupy import SnapshotAssertion

from home_assistant_datasets.metrics.trace_events import (
    AGENT_DETAIL_EVENT_TYPE,
    TOOL_CALL_EVENT_TYPES,
    TokenStats,
    TokenStatsBank,
    ToolStats,
    ToolStatsBank,
    find_llm_call,
    find_llm_calls,
    find_tool_stats,
    token_stats_from_context,
    tool_stats_from_context,
)


def test_token_stats_bank(snapshot: SnapshotAssertion) -> None:
    """Tests for TokenStatsBank."""

    bank = TokenStatsBank()
    bank.append(
        TokenStats(
            input_tokens=500,
            cached_input_tokens=100,
            output_tokens=250,
            duration_ms=150.0,
        )
    )
    bank.append(
        TokenStats(
            input_tokens=500,
            cached_input_tokens=100,
            output_tokens=250,
            duration_ms=105.0,
        )
    )
    assert bank.summary_data() == snapshot


def test_token_stats_bank_empty() -> None:
    """Empty TokenStatsBank returns zeroed stats without dividing by zero."""
    bank = TokenStatsBank()
    zero = TokenStats(
        input_tokens=0,
        cached_input_tokens=0,
        output_tokens=0,
        duration_ms=0,
        n_count=0,
    )
    assert bank.avg() == zero
    zero_dict = dataclasses.asdict(zero)
    assert bank.summary_data() == {
        "token_avg": zero_dict,
        "token_sum": zero_dict,
        "token_input_cache_ratio": 0.0,
    }


def test_token_stats_bank_zero_input_tokens() -> None:
    """TokenStatsBank returns 0.0 cache ratio when total input tokens is zero."""
    bank = TokenStatsBank()
    bank.append(
        TokenStats(
            input_tokens=0,
            cached_input_tokens=0,
            output_tokens=10,
            duration_ms=50.0,
        )
    )
    assert bank.summary_data()["token_input_cache_ratio"] == 0.0


def test_token_stats_from_context_missing_trace() -> None:
    """Missing conversation_trace defaults cleanly to an empty list."""
    with patch(
        "home_assistant_datasets.metrics.trace_events.find_token_stats",
        return_value=None,
    ) as mock_find:
        assert token_stats_from_context({}) is None
    mock_find.assert_called_once_with([], duration_ms=0)


def test_trace_event_type_constants_match_homeassistant() -> None:
    """Plain-string trace event constants stay in sync with Home Assistant."""
    assert AGENT_DETAIL_EVENT_TYPE == trace.ConversationTraceEventType.AGENT_DETAIL
    assert trace.ConversationTraceEventType.TOOL_CALL in TOOL_CALL_EVENT_TYPES


def test_pytest_metrics_does_not_import_homeassistant_or_agent() -> None:
    """Importing metrics and pytest_metrics must not pull in Home Assistant or agent."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys, home_assistant_datasets.plugins.pytest_metrics; "
                "bad = [m for m in sys.modules if m == 'homeassistant' "
                "or m.startswith('homeassistant.') "
                "or m == 'home_assistant_datasets.agent' "
                "or m.startswith('home_assistant_datasets.agent.')]; "
                "assert not bad, bad"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_find_llm_calls_and_first_call() -> None:
    """find_llm_calls extracts all tool_call and llm_tool_call events in order."""
    events = [
        {"event_type": "async_process", "data": {"text": "turn on lights"}},
        {
            "event_type": "tool_call",
            "data": {"tool_name": "search_tools", "tool_args": {"q": "light"}},
        },
        {"event_type": "tool_call", "data": None},
        {
            "event_type": "llm_tool_call",
            "data": {"tool_name": "HassTurnOn", "tool_args": {"name": "Lamp"}},
        },
    ]

    assert find_llm_calls(events) == [
        {"tool_name": "search_tools", "tool_args": {"q": "light"}},
        {"tool_name": None, "tool_args": None},
        {"tool_name": "HassTurnOn", "tool_args": {"name": "Lamp"}},
    ]
    assert find_llm_call(events) == {
        "tool_name": "search_tools",
        "tool_args": {"q": "light"},
    }
    assert find_llm_calls([]) == []
    assert find_llm_call([]) is None


def test_find_tool_stats_single_turn_with_tools() -> None:
    """Single-turn trace with one tools list and one stats event."""
    events = [
        {
            "event_type": "agent_detail",
            "data": {"tools": [{"name": "HassTurnOn"}, {"name": "HassTurnOff"}]},
        },
        {"event_type": "agent_detail", "data": {"stats": {"input_tokens": 100}}},
    ]

    stats = find_tool_stats(events)
    assert stats == ToolStats(
        tool_calls=[],
        tools_sent_per_turn=[2],
        round_trips=1,
        total_tools_registered=None,
    )
    assert stats.tools_called == []
    assert stats.max_tools_sent == 2
    assert stats.avg_tools_sent == 2.0


def test_find_tool_stats_multi_turn_deferred_search() -> None:
    """Deferred tool-search trace tracks expanding tools lists and repeated calls."""
    events = [
        {"event_type": "agent_detail", "data": {"tools": [{"name": "search_tools"}]}},
        {"event_type": "agent_detail", "data": {"stats": {"input_tokens": 120}}},
        {
            "event_type": "tool_call",
            "data": {"tool_name": "search_tools", "tool_args": {"q": "light"}},
        },
        {
            "event_type": "agent_detail",
            "data": {
                "tools": [
                    {"name": "search_tools"},
                    {"name": "HassTurnOn"},
                    {"name": "HassTurnOff"},
                ]
            },
        },
        {"event_type": "agent_detail", "data": {"stats": {"input_tokens": 240}}},
        {
            "event_type": "tool_call",
            "data": {"tool_name": "HassTurnOn", "tool_args": {"name": "Kitchen"}},
        },
        {
            "event_type": "agent_detail",
            "data": {
                "tools": [
                    {"name": "search_tools"},
                    {"name": "HassTurnOn"},
                    {"name": "HassTurnOff"},
                ]
            },
        },
        {
            "event_type": "tool_call",
            "data": {"tool_name": "search_tools", "tool_args": {"q": "fan"}},
        },
        {"event_type": "agent_detail", "data": {"stats": {"input_tokens": 300}}},
    ]

    stats = find_tool_stats(events, total_tools_registered=95)
    assert stats.tools_called == ["search_tools", "HassTurnOn", "search_tools"]
    assert stats.tools_sent_per_turn == [1, 3, 3]
    assert stats.max_tools_sent == 3
    assert stats.avg_tools_sent == 2.33
    assert stats.total_tools_registered == 95
    assert stats.round_trips == 3
    assert len(stats.tool_calls) == 3


def test_find_tool_stats_tools_none_vs_empty_and_malformed_data() -> None:
    """tools=None is ignored, tools=[] counts as 0, and empty tool names are excluded."""
    events = [
        {"event_type": "agent_detail", "data": {"tools": None}},
        {"event_type": "agent_detail", "data": {"tools": []}},
        {"event_type": "agent_detail", "data": None},
        {"event_type": "agent_detail", "data": {"stats": {"input_tokens": 50}}},
        {"event_type": "agent_detail", "data": {"stats": {"input_tokens": 60}}},
        {"event_type": "tool_call", "data": {"tool_name": "", "tool_args": {}}},
    ]

    stats = find_tool_stats(events)
    assert stats.tools_sent_per_turn == [0]
    assert stats.max_tools_sent == 0
    assert stats.avg_tools_sent == 0.0
    assert stats.tools_called == []
    assert stats.round_trips == 2


@pytest.mark.parametrize(
    "context",
    [
        {},
        {"conversation_trace": {}},
        {"conversation_trace": None},
        {
            "conversation_trace": [
                {"event_type": "agent_detail", "data": {"tools": None}},
                {
                    "event_type": "tool_call",
                    "data": {"intent_name": "HassTurnOff", "slots": {}},
                },
            ]
        },
        {"total_tools_registered": -1},
        {"total_tools_registered": True},
    ],
)
def test_tool_stats_from_context_returns_none_without_signal(
    context: dict[str, object],
) -> None:
    """Traces with no tool-stats signal (including NLP assistant) return None."""
    assert tool_stats_from_context(context) is None


def test_tool_stats_from_context_preserves_zero_registered() -> None:
    """An explicit total_tools_registered=0 is preserved."""
    stats = tool_stats_from_context({"total_tools_registered": 0})
    assert stats == ToolStats(
        tool_calls=[], tools_sent_per_turn=[], round_trips=0, total_tools_registered=0
    )


def test_tool_stats_bank_turn_weighted_average() -> None:
    """tools_sent_per_turn_avg is turn-weighted and omits unreported tool lists/pools."""
    bank = ToolStatsBank()
    bank.append(
        ToolStats(
            tool_calls=[
                {"tool_name": "search_tools", "tool_args": {}},
                {"tool_name": "HassTurnOn", "tool_args": {}},
            ],
            tools_sent_per_turn=[2, 6, 6],
            round_trips=3,
            total_tools_registered=95,
        )
    )
    bank.append(
        ToolStats(
            tool_calls=[{"tool_name": None, "tool_args": None}],
            tools_sent_per_turn=[2],
            round_trips=1,
        )
    )
    bank.append(
        ToolStats(
            tool_calls=[],
            tools_sent_per_turn=[],
            round_trips=1,
        )
    )
    assert bank.summary_data() == {
        "round_trips_avg": 1.67,
        "tool_calls_avg": 0.67,
        "tools_sent_per_turn_avg": 4.0,
        "max_tools_sent_avg": 4.0,
        "total_tools_registered_avg": 95.0,
    }
