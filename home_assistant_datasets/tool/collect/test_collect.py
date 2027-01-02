"""Unified pytest collector for scraping model outputs across datasets."""

import dataclasses
import logging
import uuid
from typing import Any

import pytest
from homeassistant.core import HomeAssistant

from home_assistant_datasets.agent import ConversationAgent
from home_assistant_datasets.datasets.assist_eval_task import EvalTask
from home_assistant_datasets.datasets.dataset_card import (
    OBSERVE_STATE_ENTITY,
    OBSERVE_STATE_NONE,
    DatasetCard,
)
from home_assistant_datasets.entity_state.diff import EntityStateDiffFixture
from home_assistant_datasets.scrape import ModelOutput, ModelOutputWriter

_LOGGER = logging.getLogger(__name__)


@pytest.mark.parametrize("expected_lingering_timers", [True])
@pytest.mark.parametrize("expected_lingering_tasks", [True])
async def test_collect(
    hass: HomeAssistant,
    agent: ConversationAgent,
    dataset_card: DatasetCard,
    model_id: str,
    model_output_writer: ModelOutputWriter,
    eval_task: EvalTask,
    entity_state_diff: EntityStateDiffFixture,
) -> None:
    """Collect model responses for an evaluation task."""
    observe_state = dataset_card.observe_state
    if observe_state not in (OBSERVE_STATE_ENTITY, OBSERVE_STATE_NONE):
        raise ValueError(f"Unsupported observe_state: {observe_state}")

    task: dict[str, Any] = {"input_text": eval_task.input_text}
    if observe_state == OBSERVE_STATE_ENTITY:
        if eval_task.action.expect_changes:
            task["expect_changes"] = {
                k: dataclasses.asdict(v)
                for k, v in eval_task.action.expect_changes.items()
            }
        entity_state_diff.prepare(
            eval_task.action.expect_changes or {},
            eval_task.action.ignore_changes or {},
        )
        if eval_task.action.expect_response:
            task["expect_response"] = eval_task.action.expect_response
        if eval_task.action.expect_tool_call:
            task["expect_tool_call"] = eval_task.action.expect_tool_call.to_dict()
    if eval_task.metadata:
        task["metadata"] = eval_task.metadata

    # Run the conversation agent
    response = await agent.async_process(hass, eval_task.input_text)

    # Record the model output state
    context: dict[str, Any] = {}
    if observe_state == OBSERVE_STATE_ENTITY:
        context["unexpected_states"] = entity_state_diff.get_unexpected_changes()
    context.update(agent.trace_context())

    output = ModelOutput(
        uuid=str(uuid.uuid4()),
        model_id=model_id,
        task_id=eval_task.task_id,
        category=eval_task.category,
        task=task,
        response=response,
        context=context,
    )
    _LOGGER.debug("Collected model output: %s", output.task_id)
    model_output_writer.write(output)
