"""Module for generating reports in csv format."""

import csv
import io
import sys
from typing import Any

from .report import ScrapeRecord, TaskResult, TaskResultWriter

__all__ = [
    "create_csv_writer",
]


class CsvWriter(TaskResultWriter):
    """Eval output writer that writes task results to CSV."""

    def __init__(self, fd: io.TextIOBase | None = None) -> None:
        """Initialize the csv writer."""
        self._cols: list[str] | None = None
        self._fd = fd

    def start(self) -> None:
        """Write the csv header."""

    def row(self, scrape: ScrapeRecord, result: TaskResult) -> None:
        """Dump the record in csv format."""
        result_data = result.as_report_data()
        if result_data is None:
            return
        item_row: dict[str, Any] = {**scrape.as_report_data(), **result_data}
        out = self._fd if self._fd is not None else sys.stdout

        # Print the header
        if self._cols is None:
            self._cols = list(item_row)
            csv.writer(out, quoting=csv.QUOTE_MINIMAL, lineterminator="\n").writerow(
                self._cols
            )

        vals = []
        for col in self._cols:
            raw_value = item_row.get(col)
            val = ""
            if raw_value is not None:
                if isinstance(raw_value, list):
                    val = ",".join(raw_value)
                else:
                    val = str(raw_value)
            # Escape CR/LF so each record stays on a single line.
            val = val.replace("\r", "\\r").replace("\n", "\\n")
            vals.append(val)
        csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\n").writerow(vals)

    def finish(self) -> None:
        """Finish writing the csv file."""


def create_csv_writer(fd: io.TextIOBase | None = None) -> TaskResultWriter:
    """Create a writer for the output type."""
    return CsvWriter(fd)
