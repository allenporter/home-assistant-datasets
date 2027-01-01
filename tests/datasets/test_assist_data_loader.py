"""Unit tests for assist_data_loader metadata preservation."""

import pathlib

import pytest
from mashumaro.exceptions import ExtraKeysError, InvalidFieldValue

from home_assistant_datasets.datasets.assist_data_loader import (
    Action,
    Record,
    ToolCall,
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
    assert record.to_dict(omit_none=False)["metadata"] is None


def test_record_and_action_capture_undeclared_yaml_keys(
    tmp_path: pathlib.Path,
) -> None:
    """Undeclared YAML keys on Record and Action are preserved in metadata."""
    record_file = tmp_path / "custom.yaml"
    record_file.write_text(
        """category: light
world_seed: 42
task_slice: multi_step
optional_tag: null
tests:
  - sentences:
      - Turn on the light
    expect_world_diff: true
    expect_tools:
      - HassTurnOn
    forbid_mutations: false
    nested:
      level: 2
"""
    )

    record = read_record(record_file)

    assert record.metadata == {
        "world_seed": 42,
        "task_slice": "multi_step",
        "optional_tag": None,
    }
    assert record.tests is not None
    assert record.tests[0].metadata == {
        "expect_world_diff": True,
        "expect_tools": ["HassTurnOn"],
        "forbid_mutations": False,
        "nested": {"level": 2},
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
    # Caller's input dict must not be mutated.
    assert "world_seed" in raw
    assert raw["metadata"] == {"task_slice": "explicit", "from_meta": 1}


def test_empty_metadata_omitted_on_serialize() -> None:
    """Empty metadata dicts are omitted even when omit_none=False."""
    action = Action(sentences=["Hi"], metadata={})
    record = Record(category="light", tests=[action], metadata={})

    assert "metadata" not in action.to_dict(omit_none=False)
    assert "metadata" not in record.to_dict(omit_none=False)
    assert "metadata" not in record.to_dict(omit_none=False)["tests"][0]


def test_invalid_metadata_type_with_extra_keys_fails_validation() -> None:
    """Non-mapping metadata is still rejected even when undeclared keys are present."""
    with pytest.raises(InvalidFieldValue):
        Action.from_dict(
            {
                "sentences": ["Hi"],
                "metadata": "not-a-dict",
                "world_seed": 1,
            }
        )


def test_non_dict_input_fails_cleanly() -> None:
    """Non-mapping YAML documents bypass metadata capture and raise normally."""
    with pytest.raises(ValueError, match="should be a dict instance"):
        yaml_decode("- not\n- a\n- mapping\n", Record)


def test_tool_call_still_forbids_extra_keys() -> None:
    """ToolCall continues to reject undeclared keys."""
    with pytest.raises(ExtraKeysError, match="unexpected"):
        ToolCall.from_dict({"tool_name": "HassTurnOn", "unexpected": True})
