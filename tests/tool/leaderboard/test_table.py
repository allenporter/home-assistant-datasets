"""Functions for testing the internals of the leaderboard tables."""

import pytest

from home_assistant_datasets.models import Cost, ModelConfig
from home_assistant_datasets.tool.leaderboard import table
from home_assistant_datasets.tool.leaderboard.eval_cost import EvalCost


def test_table() -> None:
    """Test creating a color map for a set of values."""

    assert (
        table.table(
            ["col 1", "col 2"],
            [
                ["a", "b"],
                ["c", "d"],
            ],
        )
        == """| col 1 | col 2 |
| --- | --- |
| a | b |
| c | d |"""
    )


@pytest.mark.parametrize(
    ("notes", "expected_tail"),
    [
        (None, "2.00/1M tokens\n\n\nMore information:"),
        ("", "2.00/1M tokens\n\n\nMore information:"),
        ("   ", "2.00/1M tokens\n\n\nMore information:"),
        (
            "Free tier is available",
            "2.00/1M tokens\n\nFree tier is available\n\n\nMore information:",
        ),
    ],
)
def test_format_model_card_notes(notes: str | None, expected_tail: str) -> None:
    """Test model card omits absent/blank notes and includes non-empty notes."""
    model_card = ModelConfig(
        model_id="test-model",
        domain="openai",
        description="Test description.",
        urls=["https://example.com"],
    )
    eval_cost = EvalCost(
        input_tokens=1_000_000,
        output_tokens=500_000,
        avg_latency_ms=250,
        model_rates=Cost(input_tokens=1.0, output_tokens=2.0, notes=notes),
    )

    rendered = table.format_model_card(model_card, eval_cost)
    assert "None" not in rendered
    assert expected_tail in rendered
