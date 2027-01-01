"""Tests for the eval report generation pytest plugin."""

import pathlib
import tempfile

import pytest
from syrupy import SnapshotAssertion

PLUGINS = ["home_assistant_datasets.plugins.pytest_metrics"]
PYTEST_INI = """
[pytest]
asyncio_mode = auto
asyncio_default_fixture_loop_scope = function
"""

MODEL_OUTPUT_YAML = """---
uuid: e489d6b0-0f5f-4c49-aced-b9abe1c5104f
task_id: urban_loft_au_light-how_many_lights_are_currently_on_please_respond_with_a_number
model_id: example-model
category: light
task:
  input_text: How many lights are currently on? Please respond with a number.
  expect_changes: {}
  expect_response:
  - 4
response: |-
  Based on the current state of the devices in the home, I can provide you with the number of lights that are currently on.

  4
context:
  unexpected_states: {}
  conversation_trace: {}
  tries: 0
  duration_ms: 3582.574
"""

TEST_FILE_CONTENTS_FORMAT = """
    from dataclasses import dataclass
    from typing import Any

    import pytest

    from home_assistant_datasets.metrics.trace_events import TokenStats
    from home_assistant_datasets.metrics.report import ScrapeRecord

    @pytest.mark.eval_model_outputs
    def test_success_1(scrape_record: Any) -> None:
        assert True

    @pytest.mark.eval_model_outputs
    def test_success_2() -> None:
        assert True

    @pytest.mark.eval_model_outputs
    def test_fail() -> None:
        assert False, "Failed test case"

    @pytest.mark.eval_model_outputs
    def test_skip() -> None:
        pytest.skip()

    @pytest.mark.eval_model_outputs
    @pytest.mark.parametrize(
        "exc",
        [
            None,
            ValueError("This is a test"),
            TimeoutError("This is a test"),
            TypeError("This is a test"),
            AssertionError("This is a test"),
        ],
    )
    def test_exception_repr(exc: Exception | None) -> None:
        if exc is not None:
            raise exc
"""


@pytest.fixture(name="tmpdir")
def tmpdir_fixture() -> str:
    with tempfile.TemporaryDirectory() as tmpdir:
        yield str(tmpdir)


REPORT_OUTPUT_PREFIX = "Generated eval report:"


def parse_report_filenames(tmpdir: str, stdout_list: str) -> list[pathlib.Path]:
    """Parse report filenames from test result stdout.

    Parse the output lines for "Generated eval report" filenames.
    """
    report_files: list[pathlib.Path] = []
    for line in stdout_list:
        if REPORT_OUTPUT_PREFIX not in line or tmpdir not in line:
            continue
        line = line[line.find(tmpdir) :]
        line = line[: line.find(" ")]
        report_files.append(pathlib.Path(line))
    return report_files


def test_verify_report_output_files(
    pytester: pytest.Pytester, tmpdir: str, snapshot: SnapshotAssertion
) -> None:
    """Exercise the report plugin."""

    pytester.makepyfile(
        test_verify_report_output_files=TEST_FILE_CONTENTS_FORMAT.format(tmpdir=tmpdir)
    )
    pytester.makeini(PYTEST_INI)

    # Prepare a fake scraped model output file in the model output directory.
    model_output_path = pathlib.Path(tmpdir)
    (model_output_path / "model-1").mkdir()
    (model_output_path / "model-1" / "model-1-output.yaml").write_text(
        MODEL_OUTPUT_YAML
    )

    pytester.plugins.extend(PLUGINS)
    result = pytester.runpytest_subprocess(
        "--model_output_dir",
        tmpdir,
        "-p",
        "no:homeassistant",
        "-p",
        "no:respx",
    )

    # Parse the output lines for "Generated eval report" filenames
    report_files = parse_report_filenames(tmpdir, result.stdout.lines)

    # Snapshot the contents of the generated reports
    assert [
        (report_file.name, report_file.read_text()) for report_file in report_files
    ] == snapshot


def test_setup_failure_recorded_in_metrics(
    pytester: pytest.Pytester, tmpdir: str
) -> None:
    """Verify fixture setup failures on marked eval tests are recorded as failures."""
    pytester.makepyfile(
        test_setup_failure="""
import pytest


@pytest.fixture
def broken_fixture() -> None:
    raise RuntimeError("fixture setup boom")


@pytest.mark.eval_model_outputs
def test_passing() -> None:
    assert True


@pytest.mark.eval_model_outputs
def test_broken_setup(broken_fixture: None) -> None:
    assert True
"""
    )
    pytester.makeini(PYTEST_INI)

    model_output_path = pathlib.Path(tmpdir)
    (model_output_path / "model-1").mkdir()
    (model_output_path / "model-1" / "model-1-output.yaml").write_text(
        MODEL_OUTPUT_YAML
    )

    pytester.plugins.extend(PLUGINS)
    pytester.runpytest_subprocess(
        "--model_output_dir",
        tmpdir,
        "-p",
        "no:homeassistant",
        "-p",
        "no:respx",
    )

    reports_yaml = (model_output_path / "reports.yaml").read_text()
    assert "good: 1" in reports_yaml
    assert "total: 2" in reports_yaml
    assert "good_percent: 50.0%" in reports_yaml

    report_csv = (model_output_path / "report.csv").read_text()
    assert "RuntimeError: fixture setup boom" in report_csv


def test_unmarked_tests_coexist_with_eval_tests(
    pytester: pytest.Pytester, tmpdir: str
) -> None:
    """Verify unmarked tests in the same module pass without polluting eval metrics."""
    pytester.makepyfile(
        test_mixed="""
import pytest


def test_unmarked_helper() -> None:
    assert True


@pytest.mark.eval_model_outputs
def test_marked_eval() -> None:
    assert True
"""
    )
    pytester.makeini(PYTEST_INI)

    model_output_path = pathlib.Path(tmpdir)
    (model_output_path / "model-1").mkdir()
    (model_output_path / "model-1" / "model-1-output.yaml").write_text(
        MODEL_OUTPUT_YAML
    )

    pytester.plugins.extend(PLUGINS)
    result = pytester.runpytest_subprocess(
        "--model_output_dir",
        tmpdir,
        "-p",
        "no:homeassistant",
        "-p",
        "no:respx",
    )
    assert result.ret == 0

    reports_yaml = (model_output_path / "reports.yaml").read_text()
    assert "good: 1" in reports_yaml
    assert "total: 1" in reports_yaml
