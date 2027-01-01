"""Unit tests for preserving EvalTask metadata in ModelOutput.task."""

import pathlib
from unittest.mock import AsyncMock, MagicMock

import pytest

from home_assistant_datasets.datasets.assist_data_loader import Action, RecordSource
from home_assistant_datasets.datasets.assist_eval_task import EvalTask
from home_assistant_datasets.datasets.dataset_card import (
    OBSERVE_STATE_ENTITY,
    OBSERVE_STATE_NONE,
    DatasetCard,
)
from home_assistant_datasets.scrape import ModelOutput
from home_assistant_datasets.tool.collect import test_collect as collect_module


async def _run_collect(
    observe_state: str, metadata: dict[str, object] | None
) -> ModelOutput:
    agent = MagicMock()
    agent.async_process = AsyncMock(return_value="Done")
    agent.trace_context.return_value = {}
    writer = MagicMock()
    diff = MagicMock()
    diff.get_unexpected_changes.return_value = {}
    card = DatasetCard(
        name="custom",
        description="Custom dataset",
        urls=[],
        observe_state=observe_state,
    )
    eval_task = EvalTask(
        record_source=RecordSource(
            record_id="sample", record_path=pathlib.Path("sample.yaml")
        ),
        category="light",
        input_text="Turn on the light",
        action=Action(sentences=["Turn on the light"], metadata=metadata),
        metadata=metadata,
    )
    await collect_module.test_collect(
        hass=MagicMock(),
        agent=agent,
        dataset_card=card,
        model_id="assistant",
        model_output_writer=writer,
        eval_task=eval_task,
        entity_state_diff=diff,
    )
    return writer.write.call_args.args[0]


@pytest.mark.parametrize("observe_state", [OBSERVE_STATE_ENTITY, OBSERVE_STATE_NONE])
async def test_collect_preserves_eval_task_metadata(observe_state: str) -> None:
    """Collection copies EvalTask.metadata into ModelOutput.task for offline graders."""
    metadata: dict[str, object] = {"world_seed": 42, "task_slice": "multi_step"}
    output = await _run_collect(observe_state, metadata)
    assert output.task["metadata"] == metadata


@pytest.mark.parametrize("observe_state", [OBSERVE_STATE_ENTITY, OBSERVE_STATE_NONE])
async def test_collect_omits_metadata_when_none(observe_state: str) -> None:
    """Collection omits task.metadata when EvalTask has no metadata."""
    output = await _run_collect(observe_state, None)
    assert "metadata" not in output.task
