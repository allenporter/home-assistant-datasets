"""Tests for ReportSuite handle lifecycle."""

import io
import pathlib
from unittest.mock import patch

import pytest

from home_assistant_datasets.metrics.report_suite import (
    DEFAULT_SCRAPE_REPORTS,
    DEFAULT_TASK_REPORTS,
    ReportSuite,
    ReportSuiteConfig,
)


def test_finish_closes_all_handles_when_writer_raises(tmp_path: pathlib.Path) -> None:
    """All writers finish and all file handles close even when one raises."""
    suite = ReportSuite(ReportSuiteConfig(output_dir=tmp_path))
    suite.open()
    opened_fds = list(suite._fd)
    assert opened_fds

    with (
        patch.object(
            suite._scrape_writers[0], "finish", side_effect=RuntimeError("boom")
        ),
        patch.object(suite._result_writers[0], "finish") as later_finish,
        pytest.raises(RuntimeError, match="boom"),
    ):
        suite.finish()

    later_finish.assert_called_once()
    assert all(fd.closed for fd in opened_fds)


def test_open_closes_opened_handles_when_writer_creation_fails(
    tmp_path: pathlib.Path,
) -> None:
    """Handles opened before and during a writer creation failure are closed."""
    suite = ReportSuite(ReportSuiteConfig(output_dir=tmp_path))

    def fail_writer(fd: io.TextIOBase) -> None:
        raise RuntimeError("writer init failed")

    with (
        patch(
            "home_assistant_datasets.metrics.report_suite.DEFAULT_TASK_REPORTS",
            [DEFAULT_TASK_REPORTS[0], ("broken.yaml", fail_writer)],
        ),
        pytest.raises(RuntimeError, match="writer init failed"),
    ):
        suite.open()

    assert len(suite._fd) == len(DEFAULT_SCRAPE_REPORTS) + 2
    assert all(fd.closed for fd in suite._fd)
    suite.finish()
