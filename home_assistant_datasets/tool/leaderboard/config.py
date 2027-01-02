"""Configuration for the leaderboard."""

import logging
import pathlib
from collections.abc import Generator
from dataclasses import dataclass

from packaging.version import InvalidVersion, Version

_LOGGER = logging.getLogger(__name__)

REPORT_DIR = "reports"
ASSIST_DATASET = "assist"
ASSIST_FAMILY_DATASETS = [
    ASSIST_DATASET,
    "assist-mini",
    "questions",
]
DATASETS = [
    *ASSIST_FAMILY_DATASETS,
    "automations",
]
DATASETS_FOR_AVG = ASSIST_FAMILY_DATASETS

AVERAGE_SCORE = "avg"
SCORED_DATASETS = [
    AVERAGE_SCORE,
    *DATASETS,
]
REPORT_FILE = "reports.yaml"
CSV_FILE = "report.csv"


def version_sort_key(label: str) -> tuple[int, Version | str]:
    """Order report labels by Home Assistant version; non-version labels sort first."""
    try:
        return (1, Version(label))
    except InvalidVersion:
        return (0, label)


@dataclass
class EvalReport:
    directory: pathlib.Path
    dataset: str  # e.g. assist-mini
    dataset_label: str  # e.g. home assistant version

    @property
    def report_file(self) -> pathlib.Path:
        return self.directory / REPORT_FILE

    @property
    def csv_file(self) -> pathlib.Path:
        return self.directory / CSV_FILE


def eval_reports(
    report_dir: pathlib.Path, datasets: list[str]
) -> Generator[EvalReport, None, None]:
    """Generate the list of eval reports."""
    for dataset in datasets:
        dataset_dir = report_dir / dataset
        if not dataset_dir.is_dir():
            continue
        for filename in sorted(dataset_dir.iterdir()):
            if not filename.is_dir():
                continue

            dataset_label = filename.name

            yield EvalReport(filename, dataset, dataset_label)
