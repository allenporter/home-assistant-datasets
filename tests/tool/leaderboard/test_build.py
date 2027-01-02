"""Tests for leaderboard build command."""

import argparse
import pathlib
from unittest.mock import patch

import pytest
import yaml

from home_assistant_datasets.tool.leaderboard import build, config
from home_assistant_datasets.tool.leaderboard.build import ModelRecord
from home_assistant_datasets.tool.leaderboard.config import (
    ASSIST_DATASET,
    AVERAGE_SCORE,
    DATASETS,
)


@pytest.fixture
def parser() -> argparse.ArgumentParser:
    """Fixture for argument parser."""
    parser = argparse.ArgumentParser()
    build.create_arguments(parser)
    return parser


def test_create_arguments(parser: argparse.ArgumentParser) -> None:
    """Test argument parsing for leaderboard build."""
    args = parser.parse_args(
        ["--dry-run", "--check", "--output-summary-file", "summary.md"]
    )
    assert args.dry_run is True
    assert args.check is True
    assert args.output_summary_file == "summary.md"
    assert args.report_dir == "reports"


def test_build_check_up_to_date(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test leaderboard build check passes against a freshly built README.

    The checked in reports/README.md is regenerated on merge to main, so it
    is expected to be stale in pull requests that add new reports.
    """
    args = argparse.Namespace(
        report_dir="reports",
        dry_run=False,
        check=False,
        output_summary_file=None,
    )
    test_file = pathlib.Path("reports/UP_TO_DATE_README_TEST.md")
    try:
        monkeypatch.setattr(build, "LEADERBOARD_FILE", "UP_TO_DATE_README_TEST.md")
        assert build.run(args) == 0
        args.check = True
        assert build.run(args) == 0
    finally:
        if test_file.exists():
            test_file.unlink()


def test_build_dry_run_with_summary(tmp_path: pathlib.Path) -> None:
    """Test leaderboard build dry run and summary output."""
    summary_file = tmp_path / "summary.md"
    args = argparse.Namespace(
        report_dir="reports",
        dry_run=True,
        check=False,
        output_summary_file=str(summary_file),
    )
    assert build.run(args) == 0
    assert summary_file.exists()
    summary_content = summary_file.read_text()
    assert "## Home LLM Leaderboard Preview" in summary_content
    assert "| Model |" in summary_content


def test_build_check_out_of_date(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test leaderboard build check returns error when README is out of date."""
    args = argparse.Namespace(
        report_dir="reports",
        dry_run=False,
        check=True,
        output_summary_file=None,
    )
    test_file = pathlib.Path("reports/OUTDATED_README_TEST.md")
    test_file.write_text("outdated content")
    try:
        monkeypatch.setattr(build, "LEADERBOARD_FILE", "OUTDATED_README_TEST.md")
        assert build.run(args) == 1
    finally:
        if test_file.exists():
            test_file.unlink()


def _split_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip("|").split("|")]


def test_create_leaderboard_table_columns_and_max_samples() -> None:
    """Test table header/row alignment (including avg) and max sample count."""
    best_model_scores = {
        "model-a": {
            # Deliberately out of display_datasets order and missing two datasets.
            AVERAGE_SCORE: ModelRecord("model-a", AVERAGE_SCORE, AVERAGE_SCORE, 10, 10),
            "automations": ModelRecord("model-a", "automations", "", 0, 0),
            ASSIST_DATASET: ModelRecord("model-a", ASSIST_DATASET, "v1", 10, 10),
        },
        "model-b": {
            ASSIST_DATASET: ModelRecord("model-b", ASSIST_DATASET, "v1", 8, 10),
            "automations": ModelRecord("model-b", "automations", "v2", 4, 5),
            AVERAGE_SCORE: ModelRecord("model-b", AVERAGE_SCORE, AVERAGE_SCORE, 8, 10),
        },
    }

    rendered = build.create_leaderboard_table(best_model_scores)
    lines = rendered.splitlines()
    assert len(lines) == 4

    expected_col_count = len(DATASETS) + 2  # Model + DATASETS + avg
    for line in lines:
        assert len(_split_row(line)) == expected_col_count

    header_cells = _split_row(lines[0])
    assert "automations" in header_cells[4]
    assert "(n=5)" in header_cells[4]
    assert AVERAGE_SCORE in header_cells[5]
    assert "(n=10)" in header_cells[5]

    model_a_cells = _split_row(lines[2])
    model_b_cells = _split_row(lines[3])
    assert "100.0" in model_a_cells[1]
    assert model_a_cells[2:5] == ["", "", ""]
    assert "100.0" in model_a_cells[5]
    assert "\\textbf{80.0}" in model_b_cells[4]
    assert "*" in model_b_cells[4]


def test_create_leaderboard_table_empty() -> None:
    """Test empty leaderboard scores render header cleanly without StopIteration."""
    rendered = build.create_leaderboard_table({})
    lines = rendered.splitlines()
    assert len(lines) == 2

    header_cells = _split_row(lines[0])
    assert len(header_cells) == len(DATASETS) + 2
    assert AVERAGE_SCORE in header_cells[-1]
    for header_cell in header_cells[1:]:
        assert "(n=0)" in header_cell


@pytest.mark.parametrize(
    ("dataset", "records", "expected"),
    [
        (
            "automations",
            {
                "model-a": ModelRecord("model-a", "automations", "v1", 0, 10),
                "model-b": ModelRecord("model-b", "automations", "", 0, 0),
            },
            set(),
        ),
        (
            ASSIST_DATASET,
            {
                "model-a": ModelRecord("model-a", ASSIST_DATASET, "v1", 8, 10),
                "model-b": ModelRecord("model-b", ASSIST_DATASET, "v1", 8, 10),
                "model-c": ModelRecord("model-c", ASSIST_DATASET, "v1", 5, 10),
            },
            {"model-a", "model-b"},
        ),
    ],
)
def test_compute_best_dataset_scores(
    dataset: str,
    records: dict[str, ModelRecord],
    expected: set[str],
) -> None:
    """Test zero scores are ignored and genuine positive ties are all marked best."""
    best_model_scores = {model_id: {dataset: rec} for model_id, rec in records.items()}
    assert build.compute_best_dataset_scores(best_model_scores)[dataset] == expected


def test_select_chart_scores_sorts_by_dataset_and_limits_top_n() -> None:
    """Test chart selection ranks by dataset score, skips zero/missing, and caps at TOP_N."""
    best_model_scores: dict[str, dict[str, ModelRecord]] = {
        f"model-{i:02d}": {
            "automations": ModelRecord(f"model-{i:02d}", "automations", "v1", 10, 20),
        }
        for i in range(build.TOP_N + 1)
    }
    best_model_scores["zero-scored"] = {
        "automations": ModelRecord("zero-scored", "automations", "v1", 0, 10),
    }
    best_model_scores["zero-total"] = {
        "automations": ModelRecord("zero-total", "automations", "", 0, 0),
    }
    best_model_scores["missing-dataset"] = {}
    best_model_scores["automations-leader"] = {
        "automations": ModelRecord("automations-leader", "automations", "v1", 19, 20),
    }

    models, scores = build.select_chart_scores(best_model_scores, "automations")
    assert len(models) == build.TOP_N
    assert len(scores) == build.TOP_N
    assert models[0] == "automations-leader"
    assert scores[0] == pytest.approx(95.0)
    assert models[1:] == [f"model-{i:02d}" for i in range(build.TOP_N - 1)]
    assert scores[1:] == [pytest.approx(50.0)] * (build.TOP_N - 1)


def test_parse_model_reports_uses_safe_loader(tmp_path: pathlib.Path) -> None:
    """Test report parsing uses the safe loader without custom tag expansion."""
    report_dir = tmp_path / ASSIST_DATASET / "2026.1.0"
    report_dir.mkdir(parents=True)
    report_file = report_dir / config.REPORT_FILE
    report_file.write_text(
        "- model_id: model-a\n  good: 7\n  total: 10\n  good_percent: 70.0%\n",
        encoding="utf-8",
    )

    with patch.object(build.yaml, "load", wraps=yaml.load) as mock_load:
        parsed = build.parse_model_reports(tmp_path)

    mock_load.assert_called_once()
    assert mock_load.call_args.kwargs["Loader"] is build._YAML_LOADER
    assert parsed["model-a"][ASSIST_DATASET] == [
        ModelRecord(
            model_id="model-a",
            dataset=ASSIST_DATASET,
            dataset_label="2026.1.0",
            good=7,
            total=10,
            good_percent="70.0%",
        )
    ]

    report_file.write_text("- model_id: !secret leaked\n", encoding="utf-8")
    with pytest.raises(yaml.constructor.ConstructorError):
        build.parse_model_reports(tmp_path)


def test_eval_reports_skips_missing_dataset_dir(tmp_path: pathlib.Path) -> None:
    """Test eval_reports skips missing dataset subdirectories without crashing."""
    existing_dir = tmp_path / ASSIST_DATASET / "2026.1.0"
    existing_dir.mkdir(parents=True)

    reports = list(config.eval_reports(tmp_path, [ASSIST_DATASET, "automations"]))
    assert reports == [
        config.EvalReport(existing_dir, ASSIST_DATASET, "2026.1.0"),
    ]


def test_compute_latest_scores_selects_latest_ha_version() -> None:
    """Test selecting the latest HA version rather than the highest score."""
    model_scores = {
        "model-a": {
            "assist": [
                ModelRecord("model-a", "assist", "2026.9.4", 450, 460),
                ModelRecord("model-a", "assist", "2026.10.4", 393, 460),
                ModelRecord("model-a", "assist", "2026.12.4", 387, 460),
            ],
            "assist-mini": [
                ModelRecord("model-a", "assist-mini", "2026.2.3", 100, 200),
            ],
        }
    }

    latest = build.compute_latest_scores(model_scores)["model-a"]
    assert latest["assist"].dataset_label == "2026.12.4"
    assert latest["assist"].good == 387
    assert latest["assist-mini"].dataset_label == "2026.2.3"
    assert latest["avg"].good == 487
    assert latest["avg"].total == 660


@pytest.mark.parametrize(
    ("records", "expected_label", "expected_good"),
    [
        pytest.param(
            [
                ModelRecord("model", "assist", "2026.9.4", 450, 460),
                ModelRecord("model", "assist", "2026.10.4", 100, 460),
            ],
            "2026.10.4",
            100,
            id="semver",
        ),
        pytest.param(
            [
                ModelRecord("model", "assist", "2026.2.0a1", 450, 460),
                ModelRecord("model", "assist", "2026.2.0b1", 400, 460),
                ModelRecord("model", "assist", "2026.2.0rc1", 350, 460),
            ],
            "2026.2.0rc1",
            350,
            id="prerelease",
        ),
        pytest.param(
            [
                ModelRecord("model", "assist", "2026.2.0b1.dev0", 450, 460),
                ModelRecord("model", "assist", "2026.2.0b1", 400, 460),
            ],
            "2026.2.0b1",
            400,
            id="prerelease-dev",
        ),
        pytest.param(
            [
                ModelRecord("model", "assist", "2025.4.3", 450, 460),
                ModelRecord("model", "assist", "2025.5.0.dev0", 100, 460),
            ],
            "2025.5.0.dev0",
            100,
            id="dev",
        ),
        pytest.param(
            [
                ModelRecord("model", "assist", "cand-Z", 450, 460),
                ModelRecord("model", "assist", "2026.10.4", 100, 460),
            ],
            "2026.10.4",
            100,
            id="non-version",
        ),
        pytest.param(
            [
                ModelRecord("model", "assist", "2026.10.4", 393, 460),
                ModelRecord("model", "assist", "2026.12.4", 0, 0),
            ],
            "2026.10.4",
            393,
            id="total-zero",
        ),
    ],
)
def test_compute_latest_scores_orders_versions(
    records: list[ModelRecord],
    expected_label: str,
    expected_good: int,
) -> None:
    """Test version ordering for semver, pre-releases, non-version, and empty runs."""
    model_scores = {"model": {"assist": records}}
    latest = build.compute_latest_scores(model_scores)["model"]["assist"]
    assert latest.dataset_label == expected_label
    assert latest.good == expected_good


def test_compute_latest_scores_ignores_empty_runs_only() -> None:
    """Test a model with only empty runs renders as an empty dataset placeholder."""
    model_scores = {
        "model-a": {
            "assist": [ModelRecord("model-a", "assist", "2026.12.4", 0, 0)],
        }
    }

    latest = build.compute_latest_scores(model_scores)["model-a"]
    assert latest["assist"].dataset_label == ""
    assert latest["assist"].total == 0
    assert latest["avg"].total == 0


def test_create_leaderboard_table_shows_latest_run() -> None:
    """Test the rendered table displays the latest run's score and label."""
    model_scores = {
        "model-a": {
            "assist": [
                ModelRecord("model-a", "assist", "2026.10.4", 393, 460),
                ModelRecord("model-a", "assist", "2026.12.4", 387, 460),
            ]
        }
    }
    latest = build.compute_latest_scores(model_scores)

    leaderboard_table = build.create_leaderboard_table(latest)
    assert "84.1" in leaderboard_table
    assert "2026.12.4" in leaderboard_table
    assert "85.4" not in leaderboard_table
    assert "2026.10.4" not in leaderboard_table
