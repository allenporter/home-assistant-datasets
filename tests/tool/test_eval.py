"""Unit tests for multi-turn tool call assertions in tool/eval/test_eval.py."""

from typing import Any

import pytest

from home_assistant_datasets.scrape import ModelOutput
from home_assistant_datasets.tool.eval import test_eval


def _make_model_output(
    *,
    expect_tool_call: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
) -> ModelOutput:
    task: dict[str, Any] = {}
    if expect_tool_call is not None:
        task["expect_tool_call"] = expect_tool_call
    return ModelOutput(
        uuid="test-uuid",
        task_id="test-task",
        model_id="test-model",
        category="light",
        task=task,
        response="Done",
        context={} if context is None else context,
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
                _tool_event("search_tools", {"q": "light"}),
                _tool_event("HassTurnOn", {"name": "Lamp"}, event_type="llm_tool_call"),
            ],
            id="after_discovery_calls",
        ),
        pytest.param(
            [
                _tool_event("HassTurnOn", {"name": "Kitchen"}),
                _tool_event("HassTurnOn", {"name": "Lamp"}),
            ],
            id="retry_with_expected_args",
        ),
    ],
)
def test_expect_llm_tool_call_matches(trace: list[dict[str, Any]]) -> None:
    """Single-turn, post-discovery, and retried matching calls pass both checks."""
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


@pytest.mark.parametrize(
    ("expect_tool_call", "trace", "error_pattern"),
    [
        pytest.param(
            {"tool_name": "HassTurnOn", "tool_args": {"name": "Lamp"}},
            [_tool_event("HassTurnOff", {"name": "Lamp"})],
            r"HassTurnOn.*\['HassTurnOff'\]",
            id="expected_tool_absent",
        ),
        pytest.param(
            {"tool_args": {"name": "Lamp"}},
            [_tool_event("HassTurnOn", {"name": "Kitchen"})],
            r"\{'name': 'Lamp'\}.*any tool.*\[\{'name': 'Kitchen'\}\]",
            id="omitted_tool_name_no_matching_args",
        ),
    ],
)
def test_expect_llm_tool_call_args_fails(
    expect_tool_call: dict[str, Any],
    trace: list[dict[str, Any]],
    error_pattern: str,
) -> None:
    """Args assertion reports missing expected tool or unmatched args for any tool."""
    output = _make_model_output(
        expect_tool_call=expect_tool_call,
        context={"conversation_trace": trace},
    )

    with pytest.raises(AssertionError, match=error_pattern):
        test_eval.test_expect_llm_tool_call_args(output)


def test_expect_llm_tool_call_args_without_tool_name_matches_any_call() -> None:
    """When tool_name is omitted, any call in the trace with matching args passes."""
    output = _make_model_output(
        expect_tool_call={"tool_args": {"name": "Lamp"}},
        context={
            "conversation_trace": [
                _tool_event("GetLiveContext", {}),
                _tool_event("HassTurnOn", {"name": "Lamp"}),
            ],
        },
    )

    test_eval.test_expect_llm_tool_call_args(output)


@pytest.mark.parametrize(
    "context",
    [
        {},
        {"conversation_trace": None},
        {"conversation_trace": {}},
        {"conversation_trace": []},
        {"conversation_trace": [{"event_type": "async_process", "data": {}}]},
    ],
)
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


@pytest.mark.parametrize(
    "expect_tool_call",
    [
        None,
        {"tool_args": {"name": "Lamp"}},
        {"tool_name": None, "tool_args": {"name": "Lamp"}},
    ],
)
def test_expect_llm_tool_call_name_skips_without_expected_name(
    expect_tool_call: dict[str, Any] | None,
) -> None:
    """Name assertion skips when expect_tool_call or tool_name is absent/None."""
    with pytest.raises(pytest.skip.Exception):
        test_eval.test_expect_llm_tool_call_name(
            _make_model_output(expect_tool_call=expect_tool_call)
        )


@pytest.mark.parametrize(
    "expect_tool_call",
    [
        None,
        {"tool_name": "HassTurnOn"},
        {"tool_name": "HassTurnOn", "tool_args": {}},
    ],
)
def test_expect_llm_tool_call_args_skips_without_expected_args(
    expect_tool_call: dict[str, Any] | None,
) -> None:
    """Args assertion skips when expect_tool_call or tool_args is absent/empty."""
    with pytest.raises(pytest.skip.Exception):
        test_eval.test_expect_llm_tool_call_args(
            _make_model_output(expect_tool_call=expect_tool_call)
        )
