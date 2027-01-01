"""Shared subprocess runner and dataset resolution for CLI eval commands."""

from __future__ import annotations

import argparse
import concurrent.futures
import logging
import pathlib
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version

import yaml

from home_assistant_datasets.datasets.dataset_card import (
    DEFAULT_EVAL_PATH,
    DatasetCard,
    read_dataset_card,
)
from home_assistant_datasets.scrape import SCRAPE_CONTEXT_FILE
from home_assistant_datasets.tool.leaderboard.config import DATASETS

_LOGGER = logging.getLogger(__name__)

DEFAULT_DATASETS_DIR = pathlib.Path("datasets")
DEFAULT_REPORTS_DIR = pathlib.Path("reports")
COLLECT_TEST_PATH = "home_assistant_datasets/tool/collect"
ALL_DATASETS = "all"


@dataclass(frozen=True)
class PytestTask:
    """A single pytest subprocess invocation for one dataset."""

    name: str
    command: list[str]
    output_dir: pathlib.Path | None = None


def get_ha_version() -> str:
    """Return the installed Home Assistant version, or 'dev' if unavailable."""
    try:
        return version("homeassistant")
    except PackageNotFoundError:
        return "dev"


def resolve_datasets(dataset_arg: str) -> list[DatasetCard]:
    """Resolve a dataset flag ('all', short name, or directory path) to DatasetCards."""
    if dataset_arg == ALL_DATASETS:
        return [read_dataset_card(DEFAULT_DATASETS_DIR / name) for name in DATASETS]

    candidate = pathlib.Path(dataset_arg)
    if candidate.is_dir():
        return [read_dataset_card(candidate)]

    named_candidate = DEFAULT_DATASETS_DIR / dataset_arg
    if named_candidate.is_dir():
        return [read_dataset_card(named_candidate)]

    raise ValueError(
        f"Dataset not found: '{dataset_arg}' "
        f"(pass '{ALL_DATASETS}', a directory path, or a name under '{DEFAULT_DATASETS_DIR}/')"
    )


def default_output_dir(dataset_card: DatasetCard) -> pathlib.Path:
    """Return the default report output directory for a dataset."""
    return DEFAULT_REPORTS_DIR / dataset_card.name / get_ha_version()


def infer_eval_path(output_dir: pathlib.Path) -> str:
    """Infer the pytest eval path from _scrape_context.yaml in output_dir, if present."""
    for context_file in sorted(output_dir.glob(f"*/{SCRAPE_CONTEXT_FILE}")):
        try:
            with context_file.open() as fd:
                data = yaml.safe_load(fd)
            if not isinstance(data, dict):
                continue
            scrape_config = data.get("scrape_config")
            if not isinstance(scrape_config, dict):
                continue
            dataset_path_str = scrape_config.get("dataset_path")
            if not isinstance(dataset_path_str, str):
                continue
            dataset_path = pathlib.Path(dataset_path_str)
            if dataset_path.is_dir():
                return read_dataset_card(dataset_path).eval_path
        except Exception as err:
            _LOGGER.debug("Could not infer eval path from %s: %s", context_file, err)
    return DEFAULT_EVAL_PATH


def normalize_pytest_args(pytest_args: list[str] | None) -> list[str]:
    """Strip an optional leading '--' separator from passthrough pytest args."""
    if not pytest_args:
        return []
    if pytest_args[0] == "--":
        return pytest_args[1:]
    return list(pytest_args)


def add_runner_args(parser: argparse.ArgumentParser) -> None:
    """Add common runner options (--parallel, --dry-run, pytest_args) to a parser."""
    parser.add_argument(
        "--parallel",
        nargs="?",
        type=int,
        const=0,
        default=1,
        metavar="N",
        help=(
            "Maximum number of datasets to run concurrently, or all datasets at once "
            "when passed without a value (default: 1)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print pytest commands without executing them.",
    )
    parser.add_argument(
        "pytest_args",
        nargs=argparse.REMAINDER,
        help="Additional arguments forwarded to pytest (prefix with '--').",
    )


def resolve_concurrency(parallel: int | None, num_tasks: int) -> int:
    """Compute bounded concurrency from the --parallel flag."""
    if num_tasks <= 1:
        return 1
    if parallel is None or parallel <= 0:
        return num_tasks
    return max(1, min(parallel, num_tasks))


def build_pytest_command(pytest_args: Iterable[str]) -> list[str]:
    """Build a pytest command using the active Python interpreter."""
    return [sys.executable, "-m", "pytest", *pytest_args]


def _run_captured(task: PytestTask, log_dir: pathlib.Path) -> tuple[PytestTask, int]:
    """Execute a task writing combined output to a per-dataset log file."""
    safe_name = task.name.replace("/", "_")
    log_file = log_dir / f"{safe_name}.log"
    with log_file.open("w") as fd:
        proc = subprocess.run(task.command, stdout=fd, stderr=subprocess.STDOUT)
    return task, proc.returncode


def run_tasks(
    tasks: list[PytestTask],
    *,
    parallel: int | None = 1,
    dry_run: bool = False,
    accept_exit_codes: frozenset[int] = frozenset({0}),
) -> int:
    """Run pytest tasks sequentially or concurrently and return 0 on success, 1 on failure."""
    if not tasks:
        return 0

    if dry_run:
        for task in tasks:
            print(f"[dry-run] {task.name}: {' '.join(task.command)}")
        return 0

    concurrency = resolve_concurrency(parallel, len(tasks))
    failures: list[tuple[str, int]] = []

    if concurrency == 1:
        for task in tasks:
            print(f"==> {task.name}: {' '.join(task.command)}")
            proc = subprocess.run(task.command)
            if proc.returncode not in accept_exit_codes:
                failures.append((task.name, proc.returncode))
    else:
        log_dir = pathlib.Path(tempfile.mkdtemp(prefix="ha-datasets-"))
        print(
            f"==> Running {len(tasks)} datasets (concurrency={concurrency}, logs={log_dir})"
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = [pool.submit(_run_captured, task, log_dir) for task in tasks]
            for future in concurrent.futures.as_completed(futures):
                task, rc = future.result()
                ok = rc in accept_exit_codes
                status = "OK" if ok else f"FAILED (exit {rc})"
                print(f"  [{status}] {task.name}")
                if not ok:
                    failures.append((task.name, rc))
        print(f"==> Logs written to {log_dir}")

    if failures:
        for name, rc in failures:
            print(
                f"Error: dataset '{name}' failed with exit code {rc}", file=sys.stderr
            )
        return 1
    return 0
