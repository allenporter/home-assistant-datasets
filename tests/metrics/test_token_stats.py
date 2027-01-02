"""Tests for the token_stats report writer."""

import io

import yaml

from home_assistant_datasets.metrics import ScrapeRecord
from home_assistant_datasets.metrics.token_stats import ModelTokenStats
from home_assistant_datasets.metrics.trace_events import TokenStats, ToolStats


def test_model_token_stats_aggregates_tool_stats_and_filtered_metrics() -> None:
    """ModelTokenStats emits token stats, tool stats, and filtered context metrics."""
    buf = io.StringIO()
    writer = ModelTokenStats(fd=buf)
    writer.start()
    writer.row(
        ScrapeRecord(
            uuid="1",
            task_id="task-1",
            model_id="model-a",
            token_stats=TokenStats(
                input_tokens=200,
                cached_input_tokens=50,
                output_tokens=20,
                duration_ms=100.0,
            ),
            tool_stats=ToolStats(
                tool_calls=[{"tool_name": "search_tools", "tool_args": {}}],
                tools_sent_per_turn=[2, 6],
                round_trips=2,
                total_tools_registered=90,
            ),
            context={
                "metrics": {
                    "tool_discovery_recall": 1,
                    "unintended_mutation": 0.0,
                    "flag": True,
                    "nan_val": float("nan"),
                    "inf_val": float("inf"),
                    "label": "bad",
                    123: 0.5,
                }
            },
        )
    )
    writer.row(
        ScrapeRecord(
            uuid="2",
            task_id="task-2",
            model_id="model-a",
            tool_stats=ToolStats(
                tool_calls=[],
                tools_sent_per_turn=[2],
                round_trips=1,
                total_tools_registered=90,
            ),
            context={"metrics": {"tool_discovery_recall": 1.0 / 3.0}},
        )
    )
    writer.finish()

    data = yaml.safe_load(buf.getvalue())
    assert len(data) == 1
    row = data[0]
    assert row["model_id"] == "model-a"
    assert row["token_sum"]["input_tokens"] == 200
    assert row["tool_stats"]["tools_sent_per_turn_avg"] == 3.33
    assert row["tool_stats"]["total_tools_registered_avg"] == 90.0
    assert row["metrics_avg"] == {
        "tool_discovery_recall": 0.6667,
        "unintended_mutation": 0.0,
    }


def test_model_token_stats_tool_stats_only_omits_token_fields() -> None:
    """Models with tool_stats only omit token fields; empty/non-dict metrics stay omitted."""
    buf = io.StringIO()
    writer = ModelTokenStats(fd=buf)
    writer.start()
    writer.row(
        ScrapeRecord(
            uuid="1",
            task_id="task-1",
            model_id="tool-only",
            tool_stats=ToolStats(
                tool_calls=[{"tool_name": "HassTurnOff", "tool_args": {}}],
                tools_sent_per_turn=[5],
                round_trips=1,
            ),
            context={"metrics": ["not-a-dict"]},
        )
    )
    writer.row(ScrapeRecord(uuid="2", task_id="task-2", model_id="empty-model"))
    writer.finish()

    data = yaml.safe_load(buf.getvalue())
    assert len(data) == 1
    row = data[0]
    assert row["model_id"] == "tool-only"
    assert "token_sum" not in row
    assert "token_avg" not in row
    assert "metrics_avg" not in row
    assert row["tool_stats"]["max_tools_sent_avg"] == 5.0
