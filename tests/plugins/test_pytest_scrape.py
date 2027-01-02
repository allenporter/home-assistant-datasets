"""Tests for the pytest_scrape plugin."""

import pathlib
from unittest.mock import MagicMock

import pytest

from home_assistant_datasets.datasets.assist_eval_task import EvalTask
from home_assistant_datasets.plugins import pytest_scrape


@pytest.fixture(name="dataset_dir")
def dataset_dir_fixture(tmp_path: pathlib.Path) -> pathlib.Path:
    """Create a minimal dataset directory with four tasks across three categories."""
    dataset_dir = tmp_path / "dataset"
    dataset_dir.mkdir()
    (dataset_dir / "dataset_card.yaml").write_text(
        "---\nname: test-ds\ndescription: Test dataset\nurls: []\n"
    )
    (dataset_dir / "light_task.yaml").write_text(
        "---\n"
        "category: light\n"
        "tests:\n"
        "  - sentences:\n"
        "      - Turn on the kitchen light\n"
        "      - Turn off the kitchen light\n"
    )
    (dataset_dir / "climate_task.yaml").write_text(
        "---\ncategory: climate\ntests:\n  - sentences:\n      - Set thermostat to 72\n"
    )
    (dataset_dir / "cover_task.yaml").write_text(
        "---\ncategory: cover\ntests:\n  - sentences:\n      - Open the blinds\n"
    )
    return dataset_dir


def _generate_eval_tasks(
    dataset_dir: pathlib.Path,
    output_dir: pathlib.Path,
    *,
    categories: str | None = None,
    sample: int | None = None,
) -> list[EvalTask]:
    """Invoke pytest_generate_tests and return the parametrized EvalTasks."""
    options: dict[str, object] = {
        "dataset": dataset_dir.as_posix(),
        "categories": categories,
        "count": None,
        "sample": sample,
        "models": "assistant",
        "model_output_dir": output_dir.as_posix(),
    }
    metafunc = MagicMock()
    metafunc.config.getoption.side_effect = options.get

    pytest_scrape.pytest_generate_tests(metafunc)

    for call in metafunc.parametrize.call_args_list:
        if call.args[0] == "eval_task":
            return [param.values[0] for param in call.args[1]]
    raise AssertionError("eval_task was not parametrized")


def test_sample_smaller_than_task_count(
    dataset_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Sampling fewer tasks than available selects the requested count."""
    all_tasks = _generate_eval_tasks(dataset_dir, tmp_path / "all_out")
    sampled = _generate_eval_tasks(dataset_dir, tmp_path / "sample_out", sample=2)

    assert len(all_tasks) == 4
    assert len(sampled) == 2
    assert {task.task_id for task in sampled} <= {task.task_id for task in all_tasks}


@pytest.mark.parametrize("sample", [4, 10])
def test_sample_at_or_above_task_count_returns_all_tasks(
    dataset_dir: pathlib.Path, tmp_path: pathlib.Path, sample: int
) -> None:
    """Sampling >= len(tasks) clamps safely and returns all tasks without ValueError."""
    all_tasks = _generate_eval_tasks(dataset_dir, tmp_path / "all_out")
    sampled = _generate_eval_tasks(dataset_dir, tmp_path / "sample_out", sample=sample)

    assert [task.task_id for task in sampled] == [task.task_id for task in all_tasks]


def test_sample_zero_returns_empty(
    dataset_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Sampling zero tasks returns an empty parameter list."""
    sampled = _generate_eval_tasks(dataset_dir, tmp_path / "out", sample=0)

    assert sampled == []


def test_sample_with_empty_task_list_returns_empty(
    dataset_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Sampling a positive count when no tasks match preserves an empty list."""
    sampled = _generate_eval_tasks(
        dataset_dir, tmp_path / "out", categories="nonexistent", sample=5
    )

    assert sampled == []


def test_sample_negative_raises_value_error(
    dataset_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Negative --sample raises ValueError."""
    with pytest.raises(ValueError, match="--sample must be >= 0"):
        _generate_eval_tasks(dataset_dir, tmp_path / "out", sample=-1)


@pytest.mark.parametrize(
    ("categories", "expected_categories"),
    [
        ("light, climate", {"light", "climate"}),
        (" light , , climate , ", {"light", "climate"}),
        ("light,", {"light"}),
        (" , ", {"light", "climate", "cover"}),
    ],
)
def test_categories_strips_whitespace_and_ignores_empty_items(
    dataset_dir: pathlib.Path,
    tmp_path: pathlib.Path,
    categories: str,
    expected_categories: set[str],
) -> None:
    """Whitespace around commas and trailing/empty category items are normalized."""
    tasks = _generate_eval_tasks(dataset_dir, tmp_path / "out", categories=categories)

    assert {task.category for task in tasks} == expected_categories
