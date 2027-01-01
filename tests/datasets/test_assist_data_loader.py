"""Unit tests for assist_data_loader metadata preservation."""

import pathlib

from home_assistant_datasets.datasets.assist_data_loader import (
    Action,
    Record,
    read_record,
)
from home_assistant_datasets.yaml_loaders import yaml_decode


def test_record_and_action_without_metadata_omit_key(tmp_path: pathlib.Path) -> None:
    """Records and actions without extra fields decode to None and omit metadata on dump."""
    record_file = tmp_path / "plain.yaml"
    record_file.write_text(
        "category: light\ntests:\n  - sentences:\n      - Turn on the light\n"
    )

    record = read_record(record_file)

    assert record.metadata is None
    assert record.tests is not None
    assert record.tests[0].metadata is None
    dumped = record.to_dict()
    assert "metadata" not in dumped
    assert "metadata" not in dumped["tests"][0]
    assert "metadata:" not in record.to_yaml()


def test_record_and_action_capture_undeclared_yaml_keys(
    tmp_path: pathlib.Path,
) -> None:
    """Undeclared YAML keys on Record and Action are preserved in metadata."""
    record_file = tmp_path / "custom.yaml"
    record_file.write_text(
        """category: light
world_seed: 42
task_slice: multi_step
tests:
  - sentences:
      - Turn on the light
    expect_world_diff: true
    expect_tools:
      - HassTurnOn
    forbid_mutations: false
"""
    )

    record = read_record(record_file)

    assert record.metadata == {
        "world_seed": 42,
        "task_slice": "multi_step",
    }
    assert record.tests is not None
    assert record.tests[0].metadata == {
        "expect_world_diff": True,
        "expect_tools": ["HassTurnOn"],
        "forbid_mutations": False,
    }

    round_tripped = yaml_decode(record.to_yaml(), Record)
    assert round_tripped.metadata == record.metadata
    assert round_tripped.tests is not None
    assert round_tripped.tests[0].metadata == record.tests[0].metadata


def test_explicit_metadata_merges_and_wins_over_extra_keys() -> None:
    """Explicit metadata entries merge with undeclared keys and win on conflict."""
    raw = {
        "sentences": ["Check status"],
        "metadata": {"task_slice": "explicit", "from_meta": 1},
        "task_slice": "extra",
        "world_seed": 9,
    }

    action = Action.from_dict(raw)

    assert action.metadata == {
        "task_slice": "explicit",
        "from_meta": 1,
        "world_seed": 9,
    }
    assert "world_seed" in raw
    assert raw["metadata"] == {"task_slice": "explicit", "from_meta": 1}
