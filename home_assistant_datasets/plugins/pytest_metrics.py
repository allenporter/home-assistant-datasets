"""Pytest plugin for scoring scraped ModelOutput files and writing eval reports.

Enable the plugin in an eval module or `conftest.py` (no Home Assistant import
required, so offline runs can pass `-p no:homeassistant -p no:respx`):

    pytest_plugins = ["home_assistant_datasets.plugins.pytest_metrics"]

Run pytest with `--model_output_dir=<path>`, where `<path>` contains
`<model_id>/*.yaml` files serialized as `ModelOutput` (`_scrape_context.yaml`
is ignored). Mark each scoring test with `@pytest.mark.eval_model_outputs`
(optionally `@pytest.mark.eval_model_outputs(task_id="<prefix>")` to filter
files matching `<prefix>*.yaml`). Marked tests skip when `--model_output_dir`
is omitted; unmarked tests in the same module coexist without affecting reports;
fixture setup failures on marked tests are recorded as task failures.

Provided fixtures (module-scoped):
    - `model_output_file` (`str`): Path to the scraped YAML output file.
    - `model_output` (`ModelOutput`): Deserialized prediction record.
    - `scrape_record` (`ScrapeRecord`): Extracted `token_stats`, `tool_stats`,
      `context`, and CSV `extra_data` (deduplicated per `uuid` across tests).

Generated reports in `--model_output_dir`:
    - `reports.yaml`, `reports-by-model-test-name.yaml`,
      `reports-by-model-category.yaml`: Pass-rate summaries (groups with only
      skipped results are omitted).
    - `report.csv`: Per-task pass/fail details.
    - `reports-token-stats.yaml`: Per-model `token_avg`/`token_sum`/
      `token_input_cache_ratio`, multi-turn `tool_stats` extracted from
      `context["conversation_trace"]` (plus optional integer
      `context["total_tools_registered"]`), and `metrics_avg` averaged from
      finite numeric entries in `context["metrics"]`. Models without token
      stats omit token fields so leaderboard cost calculation skips them; runs
      with no token/tool/metric signal leave `reports-token-stats.yaml` empty.
"""

import logging
import pathlib
from collections.abc import Generator
from typing import Any

import pytest
from pytest import CallInfo, CollectReport, FixtureRequest, Item, TestReport

from home_assistant_datasets.metrics import (
    ScrapeRecord,
    TaskResult,
)
from home_assistant_datasets.metrics.report_suite import (
    ReportSuite,
    ReportSuiteConfig,
    exception_repr,
    extract_task_name,
)
from home_assistant_datasets.metrics.scrape_reader import (
    model_output_files,
    read_model_output,
    scrape_record_from_output,
)
from home_assistant_datasets.scrape import ModelOutput

__all__ = []

_LOGGER = logging.getLogger(__name__)

SUITE_STASH_KEY = pytest.StashKey[ReportSuite]()
SCRAPE_RECORD_STASH_KEY = pytest.StashKey[ScrapeRecord]()
SEEN_RECORDS_STASH_KEY = pytest.StashKey[set[str]]()


def pytest_addoption(parser: pytest.Parser) -> None:
    """Pytest arguments passed."""
    parser.addoption(
        "--model_output_dir",
        help="Path to scraped model outputs used for evaluation.",
    )


def pytest_configure(config: pytest.Config) -> None:
    """Fixture to register the ReportSuitePlugin."""
    _LOGGER.debug("pytest_configure")

    config.addinivalue_line(
        "markers",
        "eval_model_outputs(task_id=None): This test is used to score model outputs, optionally filtered to a task_id prefix.",
    )

    model_output_dir = config.getoption("model_output_dir")
    if not model_output_dir:
        return
    suite = ReportSuite(
        ReportSuiteConfig(output_dir=pathlib.Path(model_output_dir)),
    )
    plugin = ReportSuitePlugin(suite)
    config.pluginmanager.register(plugin)

    config.stash[SUITE_STASH_KEY] = suite


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Generate test parameters for a test.

    Assist tests are parameterized by each model output.
    """
    markers = list(metafunc.definition.iter_markers(name="eval_model_outputs"))
    if not markers:
        return
    if not metafunc.config.getoption("model_output_dir"):
        pytest.skip("Test requires --model_output_dir")
    task_id = markers[0].kwargs.get("task_id")

    model_output_dir = metafunc.config.getoption("model_output_dir")
    model_output_path = pathlib.Path(model_output_dir)
    output_files = model_output_files(
        model_output_path,
        task_id=task_id,
    )
    if "model_output_file" not in metafunc.fixturenames:
        metafunc.fixturenames.append("model_output_file")
    metafunc.parametrize(
        "model_output_file",
        [pytest.param(str(task)) for task in output_files],
        ids=[str(task.relative_to(model_output_path)) for task in output_files],
        scope="module",
    )


@pytest.fixture(name="model_output", scope="module")
def model_output_fixture(model_output_file: str) -> ModelOutput:
    """Fixture to read the ModelOutput from a scraped output file."""
    return read_model_output(pathlib.Path(model_output_file))


@pytest.fixture(name="scrape_record", scope="module")
def scrape_record_fixture(model_output: ModelOutput) -> ScrapeRecord:
    """Fixture to read the ScrapeRecord from a ModelOutput."""
    return scrape_record_from_output(model_output)


@pytest.fixture(name="consume_scrape_record", autouse=True)
def consume_scrape_record_fixture(request: FixtureRequest) -> Generator[None]:
    """Fixture to process the scrape record report for marked eval tests."""
    if (
        request.node.get_closest_marker("eval_model_outputs") is None
        or SUITE_STASH_KEY not in request.config.stash
    ):
        yield
        return

    scrape_record: ScrapeRecord = request.getfixturevalue("scrape_record")
    report_suite = request.config.stash[SUITE_STASH_KEY]
    seen_records = request.session.stash.setdefault(SEEN_RECORDS_STASH_KEY, set())
    if scrape_record.uuid not in seen_records:
        seen_records.add(scrape_record.uuid)
        report_suite.scrape_record(scrape_record)

    # Hold on to the ScrapeRecord for info needed for computing/grouping the per-task results
    request.session.stash[SCRAPE_RECORD_STASH_KEY] = scrape_record
    try:
        yield
    finally:
        if SCRAPE_RECORD_STASH_KEY in request.session.stash:
            del request.session.stash[SCRAPE_RECORD_STASH_KEY]


class ReportSuitePlugin:
    """Class for writing the summarized eval metric results."""

    def __init__(self, suite: ReportSuite) -> None:
        """Initialize report."""
        self._suite = suite

    @pytest.hookimpl(trylast=True)
    def pytest_sessionstart(self, session: Any) -> None:
        """Invoked at the start of the session."""
        self._suite.open()

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: Any) -> None:
        """Invoked when all tests in the session have completed."""
        self._suite.finish()

    @pytest.hookimpl(tryfirst=True, hookwrapper=True)
    def pytest_runtest_makereport(
        self, item: Item, call: CallInfo[None]
    ) -> Generator[None, CollectReport, None]:
        """Invoked at the end of each test phase to record the outcome."""
        _LOGGER.debug("pytest_runtest_makereport")
        outcome = yield
        report = outcome.get_result()
        is_eval_result = report.when == "call" or (
            report.when == "setup" and report.failed
        )
        if not is_eval_result:
            return
        if item.get_closest_marker("eval_model_outputs") is None:
            return
        scrape_record = item.session.stash.get(SCRAPE_RECORD_STASH_KEY, None)
        if scrape_record is None:
            return
        report.task_result_args = (
            scrape_record,
            TaskResult(
                task_name=extract_task_name(item.nodeid),
                passed=(not report.failed),
                skipped=report.skipped,
                detail=exception_repr(report.longreprtext) if report.failed else "",
            ),
        )

    @pytest.hookimpl(trylast=True)
    def pytest_runtest_logreport(self, report: TestReport) -> None:
        """Invoked at the completion of a test phase."""
        _LOGGER.debug("pytest_runtest_logreport: %s %s", report.when, report.outcome)
        if (task_result_args := getattr(report, "task_result_args", None)) is None:
            return
        self._suite.task_result(*task_result_args)

    @pytest.hookimpl(trylast=True)
    def pytest_terminal_summary(self, terminalreporter: Any) -> None:
        """Invoked at the end of the test run to output the test summary."""
        _LOGGER.debug("pytest_terminal_summary")
        for report_file in self._suite.report_paths:
            terminalreporter.write_sep(
                "-",
                f"Generated eval report: {str(report_file)}",
            )
