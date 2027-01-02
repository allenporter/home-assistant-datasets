"""Tests for eval cost token stats loading."""

import pathlib
from unittest.mock import patch

import pytest
import yaml

from home_assistant_datasets.models import Cost, ModelConfig, Models
from home_assistant_datasets.tool.leaderboard.eval_cost import (
    TOKEN_STATS_FILE,
    EvalCost,
    compute_model_eval_cost,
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


def _write_token_stats(
    stats_dir: pathlib.Path,
    model_id: str,
    *,
    input_tokens: int = 100,
    output_tokens: int = 10,
    duration_ms: float = 100.0,
) -> None:
    stats_dir.mkdir(parents=True, exist_ok=True)
    (stats_dir / TOKEN_STATS_FILE).write_text(
        yaml.safe_dump(
            [
                {
                    "model_id": model_id,
                    "token_sum": {
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                    },
                    "token_avg": {"duration_ms": duration_ms},
                }
            ]
        )
    )


@pytest.mark.parametrize(
    "payload",
    [
        "",
        "key: value\n",
        "scalar\n",
    ],
)
def test_token_stats_skips_empty_and_non_list_files(
    tmp_path: pathlib.Path, payload: str
) -> None:
    """token_stats skips empty or non-list YAML files without crashing."""
    stats_file = tmp_path / TOKEN_STATS_FILE
    stats_file.write_text(payload)

    assert list(token_stats(tmp_path)) == []


def test_token_stats_orders_versions_semantically(tmp_path: pathlib.Path) -> None:
    """token_stats sorts report directories by parsed version, not lexicographically."""
    labels = [
        "2026.11.3",
        "2026.2.3",
        "2026.10.4",
        "2026.9.4",
        "2026.2.0",
        "2026.2",
        "2026.2.0b10",
        "2026.2.0b2",
        "2026.2.0b1",
        "2026.2.0a1",
        "2026.2.0a1.dev0",
        "2026.2.0rc1",
        "2026.2.0.dev0",
        "2026.2.1",
        "2026.2.0.post1",
        "2026.2.0.post1.dev0",
        "zzz-custom",
    ]
    for label in labels:
        _write_token_stats(tmp_path / label, label)

    assert [model_id for model_id, *_ in token_stats(tmp_path)] == [
        "zzz-custom",
        "2026.2.0.dev0",
        "2026.2.0a1.dev0",
        "2026.2.0a1",
        "2026.2.0b1",
        "2026.2.0b2",
        "2026.2.0b10",
        "2026.2.0rc1",
        "2026.2",
        "2026.2.0",
        "2026.2.0.post1.dev0",
        "2026.2.0.post1",
        "2026.2.1",
        "2026.2.3",
        "2026.9.4",
        "2026.10.4",
        "2026.11.3",
    ]


def test_compute_model_eval_cost_prefers_latest_version(
    tmp_path: pathlib.Path,
) -> None:
    """compute_model_eval_cost keeps stats from the newest version, not lexicographically last."""
    runs = {
        "2026.2.3": (200, 20, 200.0),
        "2026.9.4": (900, 90, 900.0),
        "2026.10.4": (1000, 100, 1000.0),
        "2026.11.3": (1100, 110, 1100.0),
    }
    for version, (input_tokens, output_tokens, duration_ms) in runs.items():
        _write_token_stats(
            tmp_path / version,
            "test-model",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            duration_ms=duration_ms,
        )

    models = Models(
        models=[
            ModelConfig(
                model_id="test-model",
                domain="test",
                description="Test model",
                cost=Cost(input_tokens=2.0, output_tokens=10.0),
            )
        ]
    )
    with patch(
        "home_assistant_datasets.tool.leaderboard.eval_cost.read_models",
        return_value=models,
    ):
        costs = compute_model_eval_cost(tmp_path)

    assert costs["test-model"] == EvalCost(
        input_tokens=1100,
        output_tokens=110,
        avg_latency_ms=1100,
        model_rates=Cost(input_tokens=2.0, output_tokens=10.0),
    )


def test_eval_cost_total_eval_cost() -> None:
    """total_eval_cost computes dollars from $/1M input and output token rates."""
    eval_cost = EvalCost(
        input_tokens=2_000_000,
        output_tokens=500_000,
        avg_latency_ms=350,
        model_rates=Cost(input_tokens=1.5, output_tokens=6.0),
    )

    assert eval_cost.total_eval_cost == pytest.approx(6.0)
