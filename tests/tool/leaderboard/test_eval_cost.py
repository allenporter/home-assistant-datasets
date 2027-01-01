"""Tests for eval cost token stats loading."""

import pathlib

import pytest
import yaml

from home_assistant_datasets.tool.leaderboard.eval_cost import (
    TOKEN_STATS_FILE,
    token_stats,
)


def test_token_stats_reads_metrics(tmp_path: pathlib.Path) -> None:
    """token_stats yields model token totals and average latency."""
    stats_file = tmp_path / TOKEN_STATS_FILE
    stats_file.write_text(
        "---\n"
        "- model_id: test-model\n"
        "  token_sum:\n"
        "    input_tokens: 1200\n"
        "    output_tokens: 300\n"
        "  token_avg:\n"
        "    duration_ms: 450.7\n"
    )

    assert list(token_stats(tmp_path)) == [("test-model", 1200, 300, 450)]


@pytest.mark.parametrize(
    "payload",
    [
        "!!python/object/apply:os.system ['echo hi']\n",
        "!include_text /etc/passwd\n",
    ],
)
def test_token_stats_rejects_unsafe_yaml_tags(
    tmp_path: pathlib.Path, payload: str
) -> None:
    """token_stats rejects Python object and custom loader tags."""
    stats_file = tmp_path / TOKEN_STATS_FILE
    stats_file.write_text(payload)

    with pytest.raises(yaml.constructor.ConstructorError):
        list(token_stats(tmp_path))


def test_token_stats_skips_tool_stats_only_entries(tmp_path: pathlib.Path) -> None:
    """token_stats ignores rows without token_sum/token_avg."""
    stats_file = tmp_path / TOKEN_STATS_FILE
    stats_file.write_text(
        "---\n"
        "- model_id: tool-only\n"
        "  tool_stats:\n"
        "    max_tools_sent_avg: 5.0\n"
        "- model_id: billed-model\n"
        "  token_sum:\n"
        "    input_tokens: 100\n"
        "    output_tokens: 25\n"
        "  token_avg:\n"
        "    duration_ms: 200.0\n"
    )

    assert list(token_stats(tmp_path)) == [("billed-model", 100, 25, 200)]
