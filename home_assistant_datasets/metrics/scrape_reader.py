"""Module for reading scraped model outputs for evaluation."""

import pathlib

from home_assistant_datasets.scrape import SCRAPE_CONTEXT_FILE, ModelOutput

from . import ScrapeRecord
from .trace_events import (
    find_llm_call,
    token_stats_from_context,
    tool_stats_from_context,
)

__all__ = [
    "model_output_files",
    "read_model_output",
    "scrape_record_from_output",
]


def model_output_files(
    model_output_dir: pathlib.Path, task_id: str | None = None
) -> list[pathlib.Path]:
    """Return the list of model output files in the specified path."""
    file_glob = f"{task_id or ''}*.yaml"
    return [
        report_file
        for model in sorted(list(model_output_dir.glob("*")))
        for report_file in sorted(list(model.glob(file_glob)))
        if report_file.name != SCRAPE_CONTEXT_FILE
    ]


def read_model_output(model_output_file: pathlib.Path) -> ModelOutput:
    """Read a ModelOutput record from a file."""
    try:
        return ModelOutput.from_yaml(model_output_file.read_text())
    except Exception as err:
        raise ValueError(
            f"Error while reading model output file {model_output_file}: {err}"
        ) from err


def scrape_record_from_output(model_output: ModelOutput) -> ScrapeRecord:
    """Create a ScrapeRecord from a ModelOutput record."""
    raw_trace = model_output.context.get("conversation_trace")
    trace_events = raw_trace if isinstance(raw_trace, list) else []
    return ScrapeRecord(
        uuid=model_output.uuid,
        task_id=model_output.task_id,
        # TODO: Cleanup old records with no model_id
        model_id=model_output.model_id or "unknown",
        context=model_output.context,
        token_stats=token_stats_from_context(model_output.context),
        tool_stats=tool_stats_from_context(model_output.context),
        extra_data={
            "category": model_output.category,
            "text": model_output.task["input_text"],
            "tool_call": find_llm_call(trace_events),
            "response": model_output.response,
        },
    )
