"""Tests the CSV report writer."""

import csv
import io

from home_assistant_datasets.metrics import ScrapeRecord, TaskResult
from home_assistant_datasets.metrics.report_csv import create_csv_writer


def test_csv_report_writer() -> None:
    """Test a csv report writer."""
    buf = io.StringIO()
    writer = create_csv_writer(fd=buf)
    writer.start()
    writer.row(
        ScrapeRecord(
            uuid="1234",
            task_id="task-id",
            model_id="model_id",
            extra_data={
                "some_value": "val",
            },
        ),
        TaskResult(
            task_name="test",
            passed=True,
        ),
    )
    writer.finish()

    assert (
        buf.getvalue()
        == """task_id,model_id,some_value,task_name,label,details
"task-id","model_id","val","test","Good",""
"""
    )


def test_csv_report_writer_quotes_and_varying_keys() -> None:
    """Embedded quotes use RFC 4180 escaping, CR/LF stay single-line, and missing keys are empty."""
    buf = io.StringIO()
    writer = create_csv_writer(fd=buf)
    writer.start()
    writer.row(
        ScrapeRecord(
            uuid="1",
            task_id="task-1",
            model_id="model_id",
            extra_data={
                "response": 'She said "hi"\r\nline 2',
                "only_first": "present",
            },
        ),
        TaskResult(task_name="test", passed=True),
    )
    writer.row(
        ScrapeRecord(
            uuid="2",
            task_id="task-2",
            model_id="model_id",
            extra_data={
                "response": 'No extra "key"',
            },
        ),
        TaskResult(task_name="test", passed=False, detail="err"),
    )
    writer.finish()

    raw = buf.getvalue()
    assert len(raw.splitlines()) == 3
    assert '"She said ""hi""\\r\\nline 2"' in raw
    rows = list(csv.reader(io.StringIO(raw, newline="")))
    assert rows == [
        [
            "task_id",
            "model_id",
            "response",
            "only_first",
            "task_name",
            "label",
            "details",
        ],
        [
            "task-1",
            "model_id",
            'She said "hi"\\r\\nline 2',
            "present",
            "test",
            "Good",
            "",
        ],
        ["task-2", "model_id", 'No extra "key"', "", "test", "Bad", "err"],
    ]
