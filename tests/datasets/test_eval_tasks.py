"""Tests to validate the format of the eval tasks in datasets."""

import pathlib

import pytest

from home_assistant_datasets.datasets.assist_data_loader import (
    Action,
    Record,
    RecordSource,
    read_dataset_records,
)
from home_assistant_datasets.datasets.assist_eval_task import (
    EvalTask,
    generate_assist_eval_tasks,
)
from home_assistant_datasets.datasets.dataset_card import read_dataset_card

DATASETS = [
    "assist",
    "assist-mini",
    "automations",
]


DATASET_PATH = pathlib.Path("datasets/")
IGNORE_FILES = {"__pycache__"}
DATASET_PATHS = [DATASET_PATH / dataset for dataset in DATASETS]


@pytest.mark.parametrize(
    "dataset", DATASET_PATHS, ids=[str(path) for path in DATASET_PATHS]
)
def test_eval_tasks(dataset: str) -> None:
    """Test the format of the record files."""
    for record in read_dataset_records(read_dataset_card(dataset)):
        for eval_task in generate_assist_eval_tasks(record):
            assert eval_task.input_text
            assert eval_task.category
            assert eval_task.task_num is None


def test_assert_task_num() -> None:
    """Test that we can generate multiple tasks for a single record."""
    record = next(read_dataset_records(read_dataset_card(DATASET_PATHS[0])))
    task_iter = generate_assist_eval_tasks(record, 2)

    # Two instances of the first record in the dataset
    eval_task = next(task_iter)
    assert eval_task.task_num == 0
    eval_task = next(task_iter)
    assert eval_task.task_num == 1

    # Two instances of the second record in the dataset
    eval_task = next(task_iter)
    assert eval_task.task_num == 0
    eval_task = next(task_iter)
    assert eval_task.task_num == 1


@pytest.mark.parametrize(
    ("record_metadata", "action_metadata", "expected"),
    [
        (None, None, None),
        ({}, {}, None),
        ({"world_seed": 42}, None, {"world_seed": 42}),
        (None, {"task_slice": "single"}, {"task_slice": "single"}),
        (
            {"world_seed": 42, "task_slice": "base", "flag": False},
            {"task_slice": "override", "expect_world_diff": True},
            {
                "world_seed": 42,
                "task_slice": "override",
                "flag": False,
                "expect_world_diff": True,
            },
        ),
        (
            {"world_seed": 0, "nested": {"a": 1, "b": 2}},
            {"nested": {"a": 9}},
            {"world_seed": 0, "nested": {"a": 9}},
        ),
    ],
)
def test_eval_task_metadata_inheritance(
    record_metadata: dict[str, object] | None,
    action_metadata: dict[str, object] | None,
    expected: dict[str, object] | None,
) -> None:
    """EvalTask shallow-merges record and action metadata with action precedence."""
    record = Record(
        category="light",
        record_source=RecordSource(
            record_id="sample", record_path=pathlib.Path("sample.yaml")
        ),
        metadata=record_metadata,
        tests=[
            Action(
                sentences=["Turn on the light"],
                metadata=action_metadata,
            )
        ],
    )

    [eval_task] = list(generate_assist_eval_tasks(record))

    assert eval_task.metadata == expected
    assert eval_task.action.metadata == action_metadata
    assert record.metadata == record_metadata


def test_eval_task_metadata_not_shared_across_repeated_tasks() -> None:
    """Repeated eval tasks receive distinct merged metadata dicts."""
    record = Record(
        category="light",
        record_source=RecordSource(
            record_id="sample", record_path=pathlib.Path("sample.yaml")
        ),
        metadata={"world_seed": 7},
        tests=[Action(sentences=["Turn on the light"])],
    )

    first, second = list(generate_assist_eval_tasks(record, count=2))

    assert first.metadata == {"world_seed": 7}
    assert second.metadata == {"world_seed": 7}
    assert first.metadata is not second.metadata


@pytest.mark.parametrize("metadata", [None, {}])
def test_eval_task_omits_empty_metadata_on_serialize(
    metadata: dict[str, object] | None,
) -> None:
    """EvalTask omits empty/None metadata while preserving task_num serialization."""
    task = EvalTask(
        record_source=RecordSource(
            record_id="sample", record_path=pathlib.Path("sample.yaml")
        ),
        category="light",
        input_text="Turn on the light",
        action=Action(sentences=["Turn on the light"]),
        metadata=metadata,
    )

    dumped = task.to_dict()

    assert "metadata" not in dumped
    assert dumped["task_num"] is None
