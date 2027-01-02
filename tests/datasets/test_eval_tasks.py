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
    generate_assist_eval_tasks,
)
from home_assistant_datasets.datasets.dataset_card import read_dataset_card

DATASETS = [
    "assist",
    "assist-mini",
    "questions",
    "automations",
]


DATASET_PATH = pathlib.Path("datasets/")
IGNORE_FILES = {"__pycache__"}
DATASET_PATHS = [DATASET_PATH / dataset for dataset in DATASETS]


@pytest.mark.parametrize(
    "dataset", DATASET_PATHS, ids=[str(path) for path in DATASET_PATHS]
)
def test_eval_tasks(dataset: pathlib.Path) -> None:
    """Test the format of the record files."""
    seen: set[str] = set()
    for record in read_dataset_records(read_dataset_card(dataset)):
        for eval_task in generate_assist_eval_tasks(record):
            assert eval_task.input_text
            assert eval_task.category
            assert eval_task.task_num is None
            assert eval_task.task_id not in seen, (
                f"Duplicate task ID: {eval_task.task_id}"
            )
            seen.add(eval_task.task_id)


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
        ({"world_seed": 42}, None, {"world_seed": 42}),
        (None, {"task_slice": "single"}, {"task_slice": "single"}),
        (
            {"world_seed": 0, "task_slice": "base", "flag": False},
            {"task_slice": "override", "expect_world_diff": True},
            {
                "world_seed": 0,
                "task_slice": "override",
                "flag": False,
                "expect_world_diff": True,
            },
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


def test_case_id_is_independent_of_order() -> None:
    """Adding, removing or reordering cases must not rename another case."""
    record = Record(
        category="light",
        record_source=RecordSource(
            record_id="home", record_path=pathlib.Path("light.yaml")
        ),
    )
    off = Action(sentences=["Lights!"], case_id="from_off")
    on = Action(sentences=["lights\nplease"], case_id="from_on")
    other = Action(sentences=["Other"])

    def ids(*actions: Action) -> dict[tuple[str | None, int | None], str]:
        record.tests = list(actions)
        return {
            (task.action.case_id, task.task_num): task.task_id
            for task in generate_assist_eval_tasks(record, 2)
        }

    all_cases = ids(on, off, other)
    assert all_cases == ids(other, off, on)
    assert all_cases[("from_off", 0)] == "home-lights-case_from_off-0"
    assert ids(on, other) == {
        ("from_on", 0): "home-lights-case_from_on-0",
        ("from_on", 1): "home-lights-case_from_on-1",
        (None, 0): "home-other-0",
        (None, 1): "home-other-1",
    }
    assert ids(on, other).items() < all_cases.items()


def test_case_id_is_not_metadata() -> None:
    """Keep the task label separate from custom evaluator metadata."""
    action = Action.from_dict(
        {"sentences": ["Lights"], "case_id": "from_on", "world_seed": 42}
    )
    assert action.case_id == "from_on"
    assert action.metadata == {"world_seed": 42}


@pytest.mark.parametrize("case_id", [None, "from_on"])
def test_duplicate_task_id(case_id: str | None) -> None:
    """Reject duplicate normalized first lines even when repeated runs are enabled."""
    record = Record(
        category="light",
        record_source=RecordSource(
            record_id="home", record_path=pathlib.Path("light.yaml")
        ),
        tests=[
            Action(sentences=["Lights!"], case_id=case_id),
            Action(sentences=["lights\nplease"], case_id=case_id),
        ],
    )
    with pytest.raises(ValueError, match="Duplicate task ID"):
        list(generate_assist_eval_tasks(record, 2))


def test_empty_case_id() -> None:
    """Reject explicit labels that normalize to an empty slug."""
    record = Record(
        category="light",
        record_source=RecordSource(
            record_id="home", record_path=pathlib.Path("light.yaml")
        ),
        tests=[Action(sentences=["Lights"], case_id="?!")],
    )
    with pytest.raises(ValueError, match="case_id must have a non-empty slug"):
        list(generate_assist_eval_tasks(record))
