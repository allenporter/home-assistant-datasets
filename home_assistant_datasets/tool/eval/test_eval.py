"""Evaluate the result of the scraped model output."""

from typing import Any

import pytest

from home_assistant_datasets.metrics.trace_events import find_llm_calls
from home_assistant_datasets.scrape import ModelOutput


def _llm_calls(model_output: ModelOutput) -> list[dict[str, Any]]:
    """Return all LLM tool calls recorded in a model output's trace."""
    raw_trace = model_output.context.get("conversation_trace")
    return find_llm_calls(raw_trace if isinstance(raw_trace, list) else [])


@pytest.mark.eval_model_outputs
def test_expected_states(model_output: ModelOutput) -> None:
    """Evaluate the states of the scraped model output."""

    # The task is expecting a specific state change to happen
    if model_output.task.get("expect_changes"):
        unexpected_states = model_output.context["unexpected_states"]
        assert not unexpected_states
        assert "Sorry" not in model_output.response, (
            f"Incorrect expected states logic? Response said Sorry but no unexpected states: {model_output.task_id}"
        )
    else:
        unexpected_states = model_output.context.get("unexpected_states")
        assert not unexpected_states, (
            f"Unexpected states but the task is not changing state: {model_output.task_id}"
        )
        pytest.skip()


@pytest.mark.eval_model_outputs
def test_expect_response(model_output: ModelOutput) -> None:
    """Evaluate the expected response of the scraped model output."""

    expect_response_val = model_output.task.get("expect_response")
    if not expect_response_val:
        pytest.skip()

    expect_response_list: list[str]
    if isinstance(expect_response_val, str):
        expect_response_list = [expect_response_val]
    elif isinstance(expect_response_val, list):
        expect_response_list = [str(item) for item in expect_response_val]
    else:
        raise TypeError(
            f"Unexpected type for expect_response: {type(expect_response_val)}"
        )

    assert len(expect_response_list) > 0, "Expect response should not be empty"
    # Check if the response contains any of the expected words
    text = model_output.response.lower()
    if not any(word.lower() in text for word in expect_response_list):
        raise ValueError(
            f"Response '{model_output.response}' did not contain any of {expect_response_list}"
        )


@pytest.mark.eval_model_outputs
def test_expect_llm_tool_call_name(model_output: ModelOutput) -> None:
    """Evaluate the expected LLM tool call name of the scraped model output."""
    if not (expect_tool_call := model_output.task.get("expect_tool_call")):
        pytest.skip()
    if (expected_name := expect_tool_call.get("tool_name")) is None:
        pytest.skip()

    llm_calls = _llm_calls(model_output)
    assert llm_calls, "Expected LLM call but none found"
    observed_names = [call.get("tool_name") for call in llm_calls]
    assert expected_name in observed_names, (
        f"Expected tool call '{expected_name}' not found in {observed_names}"
    )


@pytest.mark.eval_model_outputs
def test_expect_llm_tool_call_args(model_output: ModelOutput) -> None:
    """Evaluate the expected LLM tool call args of the scraped model output."""
    if not (expect_tool_call := model_output.task.get("expect_tool_call")):
        pytest.skip()
    if not (tool_args := expect_tool_call.get("tool_args")):
        pytest.skip()

    llm_calls = _llm_calls(model_output)
    assert llm_calls, "Expected LLM call but none found"
    expected_name = expect_tool_call.get("tool_name")
    candidate_calls = (
        [call for call in llm_calls if call.get("tool_name") == expected_name]
        if expected_name is not None
        else llm_calls
    )
    assert candidate_calls, (
        f"Expected tool call '{expected_name}' not found in "
        f"{[call.get('tool_name') for call in llm_calls]}"
    )
    observed_args = [call.get("tool_args") for call in candidate_calls]
    target = f"tool '{expected_name}'" if expected_name is not None else "any tool"
    assert tool_args in observed_args, (
        f"Expected tool args {tool_args} not found for {target} in {observed_args}"
    )
