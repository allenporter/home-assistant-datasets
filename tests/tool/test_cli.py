"""Unit tests for the home-assistant-datasets collect and eval CLI subcommands."""

from __future__ import annotations

import pathlib
import subprocess
from unittest.mock import patch

import pytest

from home_assistant_datasets.datasets.dataset_card import DEFAULT_EVAL_PATH
from home_assistant_datasets.tool import __main__ as cli
from home_assistant_datasets.tool import collect as collect_cmd
from home_assistant_datasets.tool import eval as eval_cmd
from home_assistant_datasets.tool import runner


def test_parse_unknown_flag_fails() -> None:
    """Misspelled flags should be rejected rather than silently ignored."""
    with pytest.raises(SystemExit) as exc_info:
        cli.get_arguments(["leaderboard", "build", "--not-a-real-flag"])
    assert exc_info.value.code == 2


def test_resolve_datasets_short_name_and_path() -> None:
    """resolve_datasets accepts short names, paths, and 'all'."""
    by_name = runner.resolve_datasets("assist")
    assert [c.name for c in by_name] == ["assist"]

    by_path = runner.resolve_datasets("datasets/automations")
    assert [c.name for c in by_path] == ["automations"]
    assert by_path[0].eval_path == "datasets/automations"

    all_cards = runner.resolve_datasets("all")
    assert [c.name for c in all_cards] == [
        "assist",
        "assist-mini",
        "questions",
        "automations",
    ]

    with pytest.raises(ValueError, match="Dataset not found"):
        runner.resolve_datasets("does-not-exist")


def test_collect_build_tasks_single_and_passthrough(tmp_path: pathlib.Path) -> None:
    """Collect builds the expected pytest command including filters and passthrough args."""
    args = cli.get_arguments(
        [
            "collect",
            "--models=llama3.1,gpt-5.4-mini",
            "--dataset=assist",
            f"--model-output-dir={tmp_path}",
            "--categories=light",
            "--count=2",
            "--sample=5",
            "--",
            "-k",
            "kitchen",
            "-vv",
        ]
    )
    tasks = collect_cmd.build_tasks(args)
    assert len(tasks) == 1
    task = tasks[0]
    assert task.name == "assist"
    assert task.command[1:] == [
        "-m",
        "pytest",
        runner.COLLECT_TEST_PATH,
        "--models=llama3.1,gpt-5.4-mini",
        "--dataset=datasets/assist",
        f"--model_output_dir={tmp_path}",
        "--categories=light",
        "--count=2",
        "--sample=5",
        "-k",
        "kitchen",
        "-vv",
    ]


def test_collect_build_tasks_all_datasets() -> None:
    """Collect with --dataset=all builds tasks for every leaderboard dataset."""
    args = cli.get_arguments(["collect", "--models=assistant", "--dataset=all"])
    with patch.object(runner, "get_ha_version", return_value="2026.12.4"):
        tasks = collect_cmd.build_tasks(args)
    assert [t.name for t in tasks] == [
        "assist",
        "assist-mini",
        "questions",
        "automations",
    ]
    assert tasks[0].output_dir == pathlib.Path("reports/assist/2026.12.4")
    assert tasks[-1].output_dir == pathlib.Path("reports/automations/2026.12.4")


def test_collect_rejects_output_dir_with_all_datasets(tmp_path: pathlib.Path) -> None:
    """--model-output-dir cannot be combined with --dataset=all."""
    args = cli.get_arguments(
        [
            "collect",
            "--models=assistant",
            "--dataset=all",
            f"--model-output-dir={tmp_path}",
        ]
    )
    with pytest.raises(ValueError, match="cannot be combined"):
        collect_cmd.build_tasks(args)


def test_eval_build_tasks_dispatches_per_dataset_card() -> None:
    """Eval uses each dataset card's declared eval_path without hardcoded classification."""
    args = cli.get_arguments(["eval", "--dataset=all", "--dry-run"])
    with patch.object(runner, "get_ha_version", return_value="2026.12.4"):
        tasks = eval_cmd.build_tasks(args)
    by_name = {t.name: t for t in tasks}
    assert by_name["assist"].command[3] == DEFAULT_EVAL_PATH
    assert by_name["assist-mini"].command[3] == DEFAULT_EVAL_PATH
    assert by_name["questions"].command[3] == DEFAULT_EVAL_PATH
    assert by_name["automations"].command[3] == "datasets/automations"


def test_eval_infers_eval_path_from_scrape_context(tmp_path: pathlib.Path) -> None:
    """Eval infers datasets/automations when only --model-output-dir is passed."""
    model_dir = tmp_path / "assistant"
    model_dir.mkdir()
    (model_dir / "_scrape_context.yaml").write_text(
        "---\n"
        "uuid: test-uuid\n"
        "timestamp: 2026-12-25T00:00:00\n"
        "version: 2026.12.4\n"
        "scrape_config:\n"
        "  dataset: automations\n"
        "  dataset_path: datasets/automations\n"
        "  model_id: assistant\n"
        f"  model_output_path: {tmp_path}\n"
    )
    args = cli.get_arguments(["eval", f"--model-output-dir={tmp_path}"])
    tasks = eval_cmd.build_tasks(args)
    assert len(tasks) == 1
    assert tasks[0].command[3] == "datasets/automations"


def test_eval_skips_missing_dirs_for_all_and_errors_for_single(
    tmp_path: pathlib.Path,
) -> None:
    """Eval skips missing output dirs under --dataset=all, but errors for an explicit single dataset."""
    missing_args = cli.get_arguments(["eval", "--dataset=assist"])
    with patch.object(runner, "DEFAULT_REPORTS_DIR", tmp_path):
        with pytest.raises(ValueError, match="does not exist"):
            eval_cmd.build_tasks(missing_args)

    all_args = cli.get_arguments(["eval", "--dataset=all"])
    with (
        patch.object(runner, "DEFAULT_REPORTS_DIR", tmp_path),
        patch.object(runner, "get_ha_version", return_value="2026.12.4"),
    ):
        (tmp_path / "assist" / "2026.12.4").mkdir(parents=True)
        tasks = eval_cmd.build_tasks(all_args)
    assert [t.name for t in tasks] == ["assist"]


def test_run_tasks_dry_run_and_parallel(capsys: pytest.CaptureFixture[str]) -> None:
    """run_tasks supports dry-run, sequential, parallel execution, and custom exit codes."""
    tasks = [
        runner.PytestTask(name="assist", command=["echo", "assist"]),
        runner.PytestTask(name="questions", command=["echo", "questions"]),
    ]

    assert runner.run_tasks(tasks, dry_run=True) == 0
    out = capsys.readouterr().out
    assert "[dry-run] assist: echo assist" in out
    assert "[dry-run] questions: echo questions" in out

    # Parallel execution with accepted exit code 1 (normal for eval with failed model tasks)
    with patch.object(
        subprocess,
        "run",
        side_effect=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1),
    ):
        assert (
            runner.run_tasks(
                tasks, parallel=2, accept_exit_codes=eval_cmd.EVAL_SUCCESS_EXIT_CODES
            )
            == 0
        )
        # Non-accepted exit code returns 1
        assert (
            runner.run_tasks(tasks, parallel=2, accept_exit_codes=frozenset({0})) == 1
        )
