"""Tests for the trace_events module."""

import dataclasses
import subprocess
import sys
from unittest.mock import patch

from homeassistant.components.conversation import trace
from syrupy import SnapshotAssertion

from home_assistant_datasets.metrics.trace_events import (
    AGENT_DETAIL_EVENT_TYPE,
    TOOL_CALL_EVENT_TYPES,
    TokenStats,
    TokenStatsBank,
    token_stats_from_context,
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
