"""Evaluate scraped model outputs and generate metrics reports.

```
usage: home-assistant-datasets eval [-h] [--dataset DATASET]
                                    [--model-output-dir DIR]
                                    [--parallel [N]] [--dry-run] [-- ...]
```
"""

from __future__ import annotations

import argparse
import pathlib
import sys

from home_assistant_datasets.tool.runner import (
    ALL_DATASETS,
    PytestTask,
    add_runner_args,
    build_pytest_command,
    default_output_dir,
    infer_eval_path,
    normalize_pytest_args,
    resolve_datasets,
    run_tasks,
)

__all__ = [
    "create_arguments",
    "run",
]

# Pytest exits with 0 when all evaluated model tasks pass, and 1 when any
# evaluated model task fails (expected for imperfect models). Exit codes >= 2
# indicate pytest/harness errors.
EVAL_SUCCESS_EXIT_CODES = frozenset({0, 1})


def create_arguments(parser: argparse.ArgumentParser) -> None:
    """Register CLI arguments for the eval subcommand."""
    parser.add_argument(
        "--dataset",
        default=None,
        help=(
            "Dataset name (e.g. assist, automations), directory path, or 'all' "
            "for all leaderboard datasets (default: all when --model-output-dir is omitted)."
        ),
    )
    parser.add_argument(
        "--model-output-dir",
        "--model_output_dir",
        dest="model_output_dir",
        default=None,
        help=(
            "Directory containing scraped outputs (single dataset only; defaults "
            "to reports/<dataset>/<homeassistant_version>)."
        ),
    )
    add_runner_args(parser)


def build_tasks(args: argparse.Namespace) -> list[PytestTask]:
    """Build pytest eval tasks from parsed CLI arguments."""
    extra_args = normalize_pytest_args(args.pytest_args)

    if args.model_output_dir and args.dataset is None:
        output_dir = pathlib.Path(args.model_output_dir)
        if not args.dry_run and not output_dir.exists():
            raise ValueError(f"Model output directory does not exist: {output_dir}")
        eval_path = infer_eval_path(output_dir)
        pytest_args = [eval_path, f"--model_output_dir={output_dir}", *extra_args]
        return [
            PytestTask(
                name=output_dir.name or str(output_dir),
                command=build_pytest_command(pytest_args),
                output_dir=output_dir,
            )
        ]

    dataset_arg = args.dataset or ALL_DATASETS
    dataset_cards = resolve_datasets(dataset_arg)
    if args.model_output_dir and len(dataset_cards) > 1:
        raise ValueError(
            "--model-output-dir cannot be combined with multiple datasets (--dataset=all)"
        )

    tasks: list[PytestTask] = []
    for card in dataset_cards:
        output_dir = (
            pathlib.Path(args.model_output_dir)
            if args.model_output_dir
            else default_output_dir(card)
        )
        if not args.dry_run and not output_dir.exists():
            if len(dataset_cards) > 1:
                print(
                    f"Skipping '{card.name}': output directory does not exist ({output_dir})",
                    file=sys.stderr,
                )
                continue
            raise ValueError(f"Model output directory does not exist: {output_dir}")

        pytest_args = [
            card.eval_path,
            f"--model_output_dir={output_dir}",
            *extra_args,
        ]
        tasks.append(
            PytestTask(
                name=card.name,
                command=build_pytest_command(pytest_args),
                output_dir=output_dir,
            )
        )
    return tasks


def run(args: argparse.Namespace) -> int:
    """Execute the eval subcommand."""
    tasks = build_tasks(args)
    return run_tasks(
        tasks,
        parallel=args.parallel,
        dry_run=args.dry_run,
        accept_exit_codes=EVAL_SUCCESS_EXIT_CODES,
    )
