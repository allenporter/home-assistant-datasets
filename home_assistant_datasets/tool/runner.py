"""Shared subprocess runner and dataset resolution for CLI eval commands."""

from __future__ import annotations

import argparse
import concurrent.futures
import logging
import pathlib
import shlex
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version

import yaml

from home_assistant_datasets.datasets.dataset_card import (
    DEFAULT_COLLECT_PATH,
    DEFAULT_EVAL_PATH,
    DatasetCard,
    read_dataset_card,
)
from home_assistant_datasets.scrape import SCRAPE_CONTEXT_FILE
from home_assistant_datasets.tool.leaderboard.config import DATASETS

_LOGGER = logging.getLogger(__name__)

_TOOL_DIR = pathlib.Path(__file__).resolve().parent
DEFAULT_DATASETS_DIR = pathlib.Path("datasets")
DEFAULT_REPORTS_DIR = pathlib.Path("reports")
COLLECT_TEST_PATH = (_TOOL_DIR / "collect").as_posix()
EVAL_TEST_PATH = (_TOOL_DIR / "eval").as_posix()
ALL_DATASETS = "all"
FAILURE_LOG_TAIL_LINES = 20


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


def _resolve_tool_path(
    target_path: str,
    default_path: str,
    builtin_path: str,
    dataset_path: pathlib.Path | None = None,
) -> str:
    """Resolve a pytest target path via package default, dataset directory, or fallback."""
    if not target_path:
        return target_path
    candidate = pathlib.Path(target_path)
    if candidate.as_posix() == default_path:
        return builtin_path
    if not candidate.is_absolute() and dataset_path is not None:
        dataset_relative = dataset_path / candidate
        if dataset_relative.exists():
            return dataset_relative.as_posix()
    return candidate.as_posix()


def resolve_collect_path(
    collect_path: str, dataset_path: pathlib.Path | None = None
) -> str:
    """Resolve a collect path via package default, dataset directory, or fallback."""
    return _resolve_tool_path(
        collect_path, DEFAULT_COLLECT_PATH, COLLECT_TEST_PATH, dataset_path
    )


def resolve_eval_path(eval_path: str, dataset_path: pathlib.Path | None = None) -> str:
    """Resolve an eval path via package default, dataset directory, or fallback."""
    return _resolve_tool_path(
        eval_path, DEFAULT_EVAL_PATH, EVAL_TEST_PATH, dataset_path
    )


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
                return resolve_eval_path(
                    read_dataset_card(dataset_path).eval_path, dataset_path
                )
        except Exception as err:
            _LOGGER.warning("Could not infer eval path from %s: %s", context_file, err)
    return resolve_eval_path(DEFAULT_EVAL_PATH)


def normalize_pytest_args(pytest_args: list[str] | None) -> list[str]:
    """Validate and strip the required leading '--' separator from passthrough args."""
    if not pytest_args:
        return []
    if pytest_args[0] != "--":
        raise ValueError(
            f"Unrecognized arguments: {shlex.join(pytest_args)}. "
            "Pass --dataset=<name> for datasets, or prefix extra pytest arguments with '--'."
        )
    return list(pytest_args[1:])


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
        help="Additional arguments forwarded to pytest (must be prefixed with '--').",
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
    # Match pytest.ini defaults so collect/eval work in external repos and wheel
    # installs (respx fails to import httpcore under httpx2; no-op if absent).
    return [
        sys.executable,
        "-m",
        "pytest",
        "-p",
        "no:respx",
        "-o",
        "asyncio_mode=auto",
        "-o",
        "asyncio_default_fixture_loop_scope=function",
        *pytest_args,
    ]


def _terminate_proc(proc: subprocess.Popen[bytes]) -> None:
    """Terminate a single child process if it is still running."""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def _terminate_processes(
    procs: set[subprocess.Popen[bytes]], lock: threading.Lock
) -> None:
    """Terminate and reap all tracked child processes on cancellation."""
    with lock:
        active = list(procs)
    for proc in active:
        if proc.poll() is None:
            proc.terminate()
    for proc in active:
        if proc.poll() is None:
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def _run_popen(
    task: PytestTask,
    procs: set[subprocess.Popen[bytes]],
    lock: threading.Lock,
    log_file: pathlib.Path | None = None,
) -> int:
    """Run a task via Popen while registering it for interrupt cleanup."""
    if log_file is None:
        proc: subprocess.Popen[bytes] = subprocess.Popen(task.command)
        with lock:
            procs.add(proc)
        try:
            return proc.wait()
        except BaseException:
            _terminate_proc(proc)
            raise
        finally:
            with lock:
                procs.discard(proc)

    with log_file.open("wb") as fd:
        proc = subprocess.Popen(task.command, stdout=fd, stderr=subprocess.STDOUT)
        with lock:
            procs.add(proc)
        try:
            return proc.wait()
        except BaseException:
            _terminate_proc(proc)
            raise
        finally:
            with lock:
                procs.discard(proc)


def _print_log_tail(log_file: pathlib.Path) -> None:
    """Print the tail of a failed parallel task's log to stderr."""
    try:
        lines = log_file.read_text(errors="replace").splitlines()
    except OSError:
        return
    tail = lines[-FAILURE_LOG_TAIL_LINES:]
    if tail:
        print(f"--- Last {len(tail)} lines of {log_file} ---", file=sys.stderr)
        for line in tail:
            print(line, file=sys.stderr)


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
            print(f"[dry-run] {task.name}: {shlex.join(task.command)}")
        return 0

    concurrency = resolve_concurrency(parallel, len(tasks))
    failures: list[tuple[str, int, pathlib.Path | None]] = []
    active_procs: set[subprocess.Popen[bytes]] = set()
    procs_lock = threading.Lock()

    if concurrency == 1:
        try:
            for task in tasks:
                print(f"==> {task.name}: {shlex.join(task.command)}")
                rc = _run_popen(task, active_procs, procs_lock)
                if rc not in accept_exit_codes:
                    failures.append((task.name, rc, None))
        except KeyboardInterrupt:
            _terminate_processes(active_procs, procs_lock)
            raise
    else:
        log_dir = pathlib.Path(tempfile.mkdtemp(prefix="ha-datasets-"))
        print(
            f"==> Running {len(tasks)} datasets (concurrency={concurrency}, logs={log_dir})"
        )
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=concurrency)
        try:
            future_map: dict[
                concurrent.futures.Future[int], tuple[PytestTask, pathlib.Path]
            ] = {}
            for task in tasks:
                log_file = log_dir / f"{task.name.replace('/', '_')}.log"
                future = pool.submit(
                    _run_popen, task, active_procs, procs_lock, log_file
                )
                future_map[future] = (task, log_file)

            for future in concurrent.futures.as_completed(future_map):
                task, log_file = future_map[future]
                rc = future.result()
                ok = rc in accept_exit_codes
                status = "OK" if ok else f"FAILED (exit {rc})"
                print(f"  [{status}] {task.name}")
                if not ok:
                    failures.append((task.name, rc, log_file))
        except KeyboardInterrupt:
            _terminate_processes(active_procs, procs_lock)
            pool.shutdown(wait=False, cancel_futures=True)
            raise
        else:
            pool.shutdown(wait=True)
        print(f"==> Logs written to {log_dir}")

    if failures:
        for name, rc, log_file in failures:
            print(
                f"Error: dataset '{name}' failed with exit code {rc}", file=sys.stderr
            )
            if log_file is not None:
                _print_log_tail(log_file)
        return 1
    return 0
