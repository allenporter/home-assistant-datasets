"""Unit tests for the home-assistant-datasets collect and eval CLI subcommands."""

from __future__ import annotations

import contextlib
import pathlib
import subprocess
from collections.abc import Callable
from unittest.mock import MagicMock, patch

import pytest

from home_assistant_datasets.datasets.dataset_card import (
    DEFAULT_COLLECT_PATH,
    DEFAULT_EVAL_PATH,
)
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
            "kitchen or bedroom",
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
        "-p",
        "no:respx",
        "-o",
        "asyncio_mode=auto",
        "-o",
        "asyncio_default_fixture_loop_scope=function",
        runner.COLLECT_TEST_PATH,
        "--models=llama3.1,gpt-5.4-mini",
        "--dataset=datasets/assist",
        f"--model_output_dir={tmp_path}",
        "--categories=light",
        "--count=2",
        "--sample=5",
        "-k",
        "kitchen or bedroom",
        "-vv",
    ]


def test_collect_rejects_bare_positional_args_without_separator() -> None:
    """Stray positional args (like forgetting '--dataset=') must fail loudly."""
    args = cli.get_arguments(["collect", "--models=assistant", "assist"])
    with pytest.raises(ValueError, match="prefix extra pytest arguments with '--'"):
        collect_cmd.build_tasks(args)


@pytest.mark.parametrize(
    ("extra_args", "error_match"),
    [
        (["--models="], "Invalid --models"),
        (["--models=assistant,"], "Invalid --models"),
        (["--models=nonexistent-model-xyz"], "did not contain model_id"),
        (["--models=assistant", "--count=0"], "--count must be >= 1"),
        (["--models=assistant", "--sample=0"], "--sample must be >= 1"),
    ],
)
def test_collect_validates_models_count_and_sample(
    extra_args: list[str], error_match: str
) -> None:
    """Collect fails fast on invalid --models, --count, or --sample values."""
    args = cli.get_arguments(["collect", "--dataset=assist", *extra_args])
    with pytest.raises(ValueError, match=error_match):
        collect_cmd.build_tasks(args)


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
    expected_eval = runner.resolve_eval_path(DEFAULT_EVAL_PATH)
    assert by_name["assist"].command[-2] == expected_eval
    assert by_name["assist-mini"].command[-2] == expected_eval
    assert by_name["questions"].command[-2] == expected_eval
    assert by_name["automations"].command[-2] == "datasets/automations"
    assert by_name["assist"].command[-4:-2] == ["-p", "no:homeassistant"]
    assert "no:homeassistant" not in by_name["automations"].command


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
    assert tasks[0].command[-2] == "datasets/automations"
    assert "no:homeassistant" not in tasks[0].command

    empty_dir = tmp_path / "default_eval"
    empty_dir.mkdir()
    default_tasks = eval_cmd.build_tasks(
        cli.get_arguments(["eval", f"--model-output-dir={empty_dir}"])
    )
    assert len(default_tasks) == 1
    assert default_tasks[0].command[-2] == runner.resolve_eval_path(DEFAULT_EVAL_PATH)
    assert default_tasks[0].command[-4:-2] == ["-p", "no:homeassistant"]


def test_eval_missing_dirs_behavior(tmp_path: pathlib.Path) -> None:
    """Eval errors when all dirs are missing (even with --dataset=all) and skips partial misses."""
    missing_single = cli.get_arguments(["eval", "--dataset=assist"])
    with patch.object(runner, "DEFAULT_REPORTS_DIR", tmp_path):
        with pytest.raises(ValueError, match="does not exist"):
            eval_cmd.build_tasks(missing_single)

    missing_all = cli.get_arguments(["eval", "--dataset=all"])
    with (
        patch.object(runner, "DEFAULT_REPORTS_DIR", tmp_path),
        patch.object(runner, "get_ha_version", return_value="2026.12.4"),
    ):
        with pytest.raises(ValueError, match="No model output directories found"):
            eval_cmd.build_tasks(missing_all)

        (tmp_path / "assist" / "2026.12.4").mkdir(parents=True)
        tasks = eval_cmd.build_tasks(missing_all)
    assert [t.name for t in tasks] == ["assist"]


def test_eval_verifies_reports_yaml_and_prints_summary(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Eval fails if reports.yaml is missing after pytest exit 1, and prints it when present."""
    task = runner.PytestTask(name="assist", command=["pytest"], output_dir=tmp_path)
    assert eval_cmd._verify_and_print_reports([task]) == 1
    assert "did not produce reports.yaml" in capsys.readouterr().err

    (tmp_path / "reports.yaml").write_text("- model_id: assistant\n  good: 3\n")
    assert eval_cmd._verify_and_print_reports([task]) == 0
    out = capsys.readouterr().out
    assert "model_id: assistant" in out


def test_main_prints_clean_error_on_value_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI main() catches ValueError and prints a clean error message instead of a traceback."""
    rc = cli.main(["collect", "--models=nonexistent-model-xyz", "--dataset=assist"])
    assert rc == 1
    assert "Error:" in capsys.readouterr().err


def test_run_tasks_dry_run_quoting_and_parallel(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """run_tasks properly shell-quotes dry-run commands and surfaces parallel failure logs."""
    quoted_task = runner.PytestTask(
        name="assist", command=["pytest", "-k", "kitchen or bedroom"]
    )
    assert runner.run_tasks([quoted_task], dry_run=True) == 0
    assert "'kitchen or bedroom'" in capsys.readouterr().out

    tasks = [
        runner.PytestTask(name="assist", command=["pytest", "a"]),
        runner.PytestTask(name="questions", command=["pytest", "q"]),
    ]

    def _fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        stdout = kwargs.get("stdout")
        if stdout is not None and hasattr(stdout, "write"):
            stdout.write(b"simulated pytest failure detail\n")  # type: ignore[union-attr]
        proc = MagicMock()
        proc.wait.return_value = 1
        proc.poll.return_value = 1
        return proc

    with patch.object(subprocess, "Popen", side_effect=_fake_popen):
        assert (
            runner.run_tasks(
                tasks, parallel=2, accept_exit_codes=eval_cmd.EVAL_SUCCESS_EXIT_CODES
            )
            == 0
        )
        assert (
            runner.run_tasks(tasks, parallel=2, accept_exit_codes=frozenset({0})) == 1
        )
    err = capsys.readouterr().err
    assert "simulated pytest failure detail" in err


def test_run_tasks_terminates_children_on_keyboard_interrupt() -> None:
    """KeyboardInterrupt terminates tracked Popen child processes."""
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    mock_proc.wait.side_effect = [KeyboardInterrupt, 0]

    task = runner.PytestTask(name="assist", command=["pytest", "a"])
    with patch.object(subprocess, "Popen", return_value=mock_proc):
        with pytest.raises(KeyboardInterrupt):
            runner.run_tasks([task], parallel=1)

    mock_proc.terminate.assert_called_once()


def test_main_runs_outside_repo_root(
    tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI main() and package paths work from a CWD without requirements_dev.txt."""
    with contextlib.chdir(tmp_path):
        eval_path = runner.resolve_eval_path(DEFAULT_EVAL_PATH)
        assert cli.main(["eval", f"--model-output-dir={tmp_path}", "--dry-run"]) == 0
    for path_str in (runner.COLLECT_TEST_PATH, eval_path):
        path = pathlib.Path(path_str)
        assert path.is_absolute() and path.is_dir()
    assert eval_path in capsys.readouterr().out


def test_eval_collect_only_with_external_pytest_ini(tmp_path: pathlib.Path) -> None:
    """build_pytest_command collects eval tests under an external pytest.ini."""
    external_ini = tmp_path / "pytest.ini"
    external_ini.write_text("[pytest]\n")
    cmd = runner.build_pytest_command(
        [
            "-c",
            str(external_ini),
            runner.resolve_eval_path(DEFAULT_EVAL_PATH),
            f"--model_output_dir={tmp_path}",
            "--collect-only",
            "-q",
        ]
    )
    result = subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_resolve_eval_path_relative_and_existing(tmp_path: pathlib.Path) -> None:
    """resolve_eval_path prefers dataset-relative paths and preserves fallbacks."""
    dataset_dir = tmp_path / "my_dataset"
    dataset_tests = dataset_dir / "tests"
    dataset_tests.mkdir(parents=True)
    (tmp_path / "tests").mkdir()

    with contextlib.chdir(tmp_path):
        assert (
            runner.resolve_eval_path("tests", dataset_dir) == dataset_tests.as_posix()
        )
        assert runner.resolve_eval_path(".", dataset_dir) == dataset_dir.as_posix()
        assert (
            runner.resolve_eval_path(str(tmp_path), dataset_dir) == tmp_path.as_posix()
        )
        assert runner.resolve_eval_path("other", dataset_dir) == "other"


def test_resolve_collect_path_default_relative_and_fallback(
    tmp_path: pathlib.Path,
) -> None:
    """resolve_collect_path handles default, dataset-relative, repo-relative, and fallback paths."""
    dataset_dir = tmp_path / "my_dataset"
    dataset_collect = dataset_dir / "collect"
    dataset_collect.mkdir(parents=True)
    (tmp_path / "collect").mkdir()
    (tmp_path / "repo_collect").mkdir()

    with contextlib.chdir(tmp_path):
        assert runner.resolve_collect_path(DEFAULT_COLLECT_PATH) == (
            runner.COLLECT_TEST_PATH
        )
        assert runner.resolve_collect_path(DEFAULT_COLLECT_PATH, dataset_dir) == (
            runner.COLLECT_TEST_PATH
        )
        assert (
            runner.resolve_collect_path(f"{DEFAULT_COLLECT_PATH}/", dataset_dir)
            == runner.COLLECT_TEST_PATH
        )
        assert (
            runner.resolve_collect_path("collect", dataset_dir)
            == dataset_collect.as_posix()
        )
        assert runner.resolve_collect_path(".", dataset_dir) == dataset_dir.as_posix()
        assert (
            runner.resolve_collect_path("repo_collect", dataset_dir) == "repo_collect"
        )
        assert (
            runner.resolve_collect_path(str(tmp_path), dataset_dir)
            == tmp_path.as_posix()
        )
        assert runner.resolve_collect_path("other", dataset_dir) == "other"
        assert runner.resolve_collect_path("", dataset_dir) == ""


@pytest.mark.parametrize(
    ("collect_path_yaml", "expected_target"),
    [
        (
            "collect_path: custom_collect\n",
            lambda ds: (ds / "custom_collect").as_posix(),
        ),
        (
            "collect_path: collectors/custom\n",
            lambda _ds: "collectors/custom",
        ),
        ("", lambda _ds: runner.COLLECT_TEST_PATH),
    ],
    ids=["dataset-relative", "repo-relative", "default"],
)
def test_collect_build_tasks_uses_configured_collect_path(
    tmp_path: pathlib.Path,
    collect_path_yaml: str,
    expected_target: Callable[[pathlib.Path], str],
) -> None:
    """Collect dispatches to dataset-relative, repo-relative, or default collect_path."""
    dataset_dir = tmp_path / "external_dataset"
    (dataset_dir / "custom_collect").mkdir(parents=True)
    (tmp_path / "collectors" / "custom").mkdir(parents=True)
    (dataset_dir / "dataset_card.yaml").write_text(
        f"name: external\ndescription: External dataset\nurls: []\n{collect_path_yaml}"
    )
    out_dir = tmp_path / "out"
    models_dir = pathlib.Path("models").resolve().as_posix()
    args = cli.get_arguments(
        [
            "collect",
            "--models=assistant",
            f"--dataset={dataset_dir}",
            f"--model-output-dir={out_dir}",
            f"--models-dir={models_dir}",
        ]
    )
    with contextlib.chdir(tmp_path):
        tasks = collect_cmd.build_tasks(args)
    assert len(tasks) == 1
    assert tasks[0].command == runner.build_pytest_command(
        [
            expected_target(dataset_dir),
            "--models=assistant",
            f"--dataset={dataset_dir}",
            f"--model_output_dir={out_dir}",
            f"--models_dir={models_dir}",
        ]
    )
