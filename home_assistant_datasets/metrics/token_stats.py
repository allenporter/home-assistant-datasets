"""Module for summarizing token, tool, and custom context metric statistics."""

import io
import math
from collections import defaultdict
from typing import Any

from home_assistant_datasets.yaml_loaders import yaml_dump

from .report import ScrapeRecord, ScrapeRecordWriter
from .trace_events import TokenStatsBank, ToolStatsBank

__all__ = [
    "ModelTokenStats",
]


def _extract_context_metrics(context: dict[str, Any]) -> dict[str, float]:
    """Return finite numeric entries from ``context['metrics']``."""
    raw_metrics = context.get("metrics")
    if not isinstance(raw_metrics, dict):
        return {}
    return {
        key: float(value)
        for key, value in raw_metrics.items()
        if isinstance(key, str)
        and not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    }


class ModelTokenStats(ScrapeRecordWriter):
    """Summarize token stats, tool stats, and custom numeric metrics per model.

    Each key under ``metrics_avg`` is averaged only over the tasks that
    reported it.
    """

    def __init__(self, fd: io.TextIOBase | None = None) -> None:
        """Initialize ReportWriter."""
        self._fd = fd
        self.token_stats: dict[str, TokenStatsBank] = {}
        self.tool_stats: dict[str, ToolStatsBank] = {}
        self.context_metrics: dict[str, dict[str, list[float]]] = {}

    def start(self) -> None:
        """Start recording model token stats."""
        pass

    def row(self, scrape: ScrapeRecord) -> None:
        """Collect token stats, tool stats, and context metrics for a model."""
        key = scrape.model_id
        if scrape.token_stats:
            self.token_stats.setdefault(key, TokenStatsBank()).append(
                scrape.token_stats
            )
        if scrape.tool_stats is not None:
            self.tool_stats.setdefault(key, ToolStatsBank()).append(scrape.tool_stats)
        if context_metrics := _extract_context_metrics(scrape.context):
            metrics = self.context_metrics.setdefault(key, defaultdict(list))
            for metric_name, value in context_metrics.items():
                metrics[metric_name].append(value)

    def finish(self) -> None:
        """Print the report summary."""
        sorted_keys = sorted(
            self.token_stats.keys()
            | self.tool_stats.keys()
            | self.context_metrics.keys()
        )
        items = []
        for model_id in sorted_keys:
            data: dict[str, Any] = {"model_id": model_id}
            # Omit token fields when no stats events exist so downstream cost
            # reporting skips tool-stats-only models instead of showing $0.00 / 0 ms.
            if model_id in self.token_stats:
                data.update(self.token_stats[model_id].summary_data())
            if model_id in self.tool_stats:
                data["tool_stats"] = self.tool_stats[model_id].summary_data()
            if model_id in self.context_metrics:
                # 4 decimals preserves precision for [0, 1] rates such as recall.
                data["metrics_avg"] = {
                    name: round(sum(values) / len(values), 4)
                    for name, values in sorted(self.context_metrics[model_id].items())
                }
            items.append(data)
        print(yaml_dump(items), file=self._fd)
