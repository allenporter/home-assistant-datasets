"""Unit tests for multi-turn tool call assertions in tool/eval/test_eval.py."""

from typing import Any

import pytest

from home_assistant_datasets.scrape import ModelOutput
from home_assistant_datasets.tool.eval import test_eval


def _make_model_output(
    *,
    expect_tool_call: dict[str, Any],
    context: dict[str, Any],
) -> ModelOutput:
    return ModelOutput(
        uuid="test-uuid",
        task_id="test-task",
        model_id="test-model",
        category="light",
        task={"expect_tool_call": expect_tool_call},
        response="Done",
        context=context,
    )


def _tool_event(
    tool_name: str, tool_args: dict[str, Any], event_type: str = "tool_call"
) -> dict[str, Any]:
    return {
        "event_type": event_type,
        "data": {"tool_name": tool_name, "tool_args": tool_args},
    }


@pytest.mark.parametrize(
    "trace",
    [
        pytest.param([_tool_event("HassTurnOn", {"name": "Lamp"})], id="single_turn"),
        pytest.param(
            [
                _tool_event("GetLiveContext", {}),
                _tool_event("HassTurnOn", {"name": "Lamp"}, event_type="llm_tool_call"),
            ],
            id="after_discovery_call",
        ),
    ],
)
def test_expect_llm_tool_call_matches(trace: list[dict[str, Any]]) -> None:
    """Single-turn and post-discovery matching calls pass both name and args checks."""
    output = _make_model_output(
        expect_tool_call={"tool_name": "HassTurnOn", "tool_args": {"name": "Lamp"}},
        context={"conversation_trace": trace},
    )

    test_eval.test_expect_llm_tool_call_name(output)
    test_eval.test_expect_llm_tool_call_args(output)


def test_expect_llm_tool_call_name_multi_turn_no_match() -> None:
    """Name assertion fails and lists observed tool names when none match."""
    output = _make_model_output(
        expect_tool_call={"tool_name": "HassTurnOn"},
        context={
            "conversation_trace": [
                _tool_event("GetLiveContext", {}),
                _tool_event("HassTurnOff", {"name": "Lamp"}),
            ],
        },
    )

    with pytest.raises(
        AssertionError,
        match=r"HassTurnOn.*\['GetLiveContext', 'HassTurnOff'\]",
    ):
        test_eval.test_expect_llm_tool_call_name(output)


@pytest.mark.parametrize(
    "trace",
    [
        pytest.param(
            [
                _tool_event("GetLiveContext", {}),
                _tool_event("HassTurnOn", {"name": "Kitchen"}),
            ],
            id="wrong_args",
        ),
        pytest.param(
            [
                _tool_event("HassTurnOff", {"name": "Lamp"}),
                _tool_event("HassTurnOn", {"name": "Kitchen"}),
            ],
            id="different_tool_has_expected_args",
        ),
    ],
)
def test_expect_llm_tool_call_name_passes_but_args_fails(
    trace: list[dict[str, Any]],
) -> None:
    """Matching tool name with wrong args passes name check and fails args check."""
    output = _make_model_output(
        expect_tool_call={"tool_name": "HassTurnOn", "tool_args": {"name": "Lamp"}},
        context={"conversation_trace": trace},
    )

    test_eval.test_expect_llm_tool_call_name(output)
    with pytest.raises(
        AssertionError,
        match=r"\{'name': 'Lamp'\}.*HassTurnOn.*\[\{'name': 'Kitchen'\}\]",
    ):
        test_eval.test_expect_llm_tool_call_args(output)


def test_expect_llm_tool_call_args_without_tool_name() -> None:
    """When tool_name is omitted, name check skips and any call matches args."""
    output = _make_model_output(
        expect_tool_call={"tool_args": {"name": "Lamp"}},
        context={
            "conversation_trace": [
                _tool_event("GetLiveContext", {}),
                _tool_event("HassTurnOn", {"name": "Lamp"}),
            ],
        },
    )

    with pytest.raises(pytest.skip.Exception):
        test_eval.test_expect_llm_tool_call_name(output)
    test_eval.test_expect_llm_tool_call_args(output)


@pytest.mark.parametrize("context", [{}, {"conversation_trace": []}])
def test_expect_llm_tool_call_missing_or_empty_trace(
    context: dict[str, Any],
) -> None:
    """Both name and args assertions fail clearly when no tool calls exist."""
    output = _make_model_output(
        expect_tool_call={"tool_name": "HassTurnOn", "tool_args": {"name": "Lamp"}},
        context=context,
    )

    with pytest.raises(AssertionError, match="Expected LLM call but none found"):
        test_eval.test_expect_llm_tool_call_name(output)
    with pytest.raises(AssertionError, match="Expected LLM call but none found"):
        test_eval.test_expect_llm_tool_call_args(output)
