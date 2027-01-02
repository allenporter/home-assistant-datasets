"""Collect (scrape) model outputs across one or more datasets.

```
usage: home-assistant-datasets collect [-h] --models MODELS [--dataset DATASET]
                                       [--models-dir DIR]
                                       [--model-output-dir DIR]
                                       [--categories CATEGORIES] [--count COUNT]
                                       [--sample SAMPLE] [--parallel [N]]
                                       [--dry-run] [-- ...]
```
"""

from __future__ import annotations

import argparse
import pathlib

from home_assistant_datasets.models import read_model
from home_assistant_datasets.tool.runner import (
    ALL_DATASETS,
    COLLECT_TEST_PATH,
    PytestTask,
    add_runner_args,
    build_pytest_command,
    default_output_dir,
    normalize_pytest_args,
    resolve_datasets,
    resolve_pytest_path,
    run_tasks,
)

__all__ = [
    "create_arguments",
    "run",
]


def create_arguments(parser: argparse.ArgumentParser) -> None:
    """Register CLI arguments for the collect subcommand."""
    parser.add_argument(
        "--models",
        required=True,
        help="Comma-separated list of model IDs to scrape (e.g. llama3.1).",
    )
    parser.add_argument(
        "--dataset",
        default=ALL_DATASETS,
        help=(
            "Dataset name (e.g. assist, automations), directory path, or 'all' "
            "for all leaderboard datasets (default: all)."
        ),
    )
    parser.add_argument(
        "--models-dir",
        "--models_dir",
        dest="models_dir",
        default=None,
        help=(
            "Directory containing model configuration YAML files "
            "(defaults to the MODELS_DIR environment variable or models/)."
        ),
    )
    parser.add_argument(
        "--model-output-dir",
        "--model_output_dir",
        dest="model_output_dir",
        default=None,
        help=(
            "Directory to write scraped outputs (single dataset only; defaults "
            "to reports/<dataset>/<homeassistant_version>)."
        ),
    )
    parser.add_argument(
        "--categories",
        default=None,
        help="Comma-separated list of dataset categories to collect.",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=None,
        help="Override the repeat count from dataset_card.yaml (must be >= 1).",
    )
    parser.add_argument(
        "--sample",
        type=int,
        default=None,
        help="Randomly sample N tasks from the dataset (must be >= 1).",
    )
    add_runner_args(parser)


def _validate_models(
    models_arg: str,
    models_dir: pathlib.Path | None = None,
) -> str:
    """Validate comma-separated model IDs against the models registry."""
    raw_items = models_arg.split(",")
    model_ids = [item.strip() for item in raw_items]
    if not model_ids or any(not model_id for model_id in model_ids):
        raise ValueError(f"Invalid --models value: '{models_arg}'")
    for model_id in model_ids:
        read_model(model_id, models_dir=models_dir)
    return ",".join(model_ids)


def build_tasks(args: argparse.Namespace) -> list[PytestTask]:
    """Build pytest collect tasks from parsed CLI arguments."""
    models_dir = pathlib.Path(args.models_dir) if args.models_dir else None
    validated_models = _validate_models(args.models, models_dir=models_dir)
    if args.count is not None and args.count < 1:
        raise ValueError(f"--count must be >= 1, got {args.count}")
    if args.sample is not None and args.sample < 1:
        raise ValueError(f"--sample must be >= 1, got {args.sample}")

    dataset_cards = resolve_datasets(args.dataset)
    if args.model_output_dir and len(dataset_cards) > 1:
        raise ValueError(
            "--model-output-dir cannot be combined with multiple datasets (--dataset=all)"
        )

    extra_args = normalize_pytest_args(args.pytest_args)
    tasks: list[PytestTask] = []
    for card in dataset_cards:
        output_dir = (
            pathlib.Path(args.model_output_dir)
            if args.model_output_dir
            else default_output_dir(card)
        )
        collect_path = resolve_pytest_path(
            card.collect_path, COLLECT_TEST_PATH, card.dataset_path
        )
        pytest_args = [
            collect_path,
            f"--models={validated_models}",
            f"--dataset={card.dataset_path}",
            f"--model_output_dir={output_dir}",
        ]
        if args.models_dir:
            pytest_args.append(f"--models_dir={args.models_dir}")
        if args.categories:
            pytest_args.append(f"--categories={args.categories}")
        if args.count is not None:
            pytest_args.append(f"--count={args.count}")
        if args.sample is not None:
            pytest_args.append(f"--sample={args.sample}")
        pytest_args.extend(extra_args)

        tasks.append(
            PytestTask(
                name=card.name,
                command=build_pytest_command(pytest_args),
                output_dir=output_dir,
            )
        )
    return tasks


def run(args: argparse.Namespace) -> int:
    """Execute the collect subcommand."""
    tasks = build_tasks(args)
    return run_tasks(
        tasks,
        parallel=args.parallel,
        dry_run=args.dry_run,
    )
