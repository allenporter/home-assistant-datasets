"""Tests for the blueprint module."""

import textwrap

import pytest

from home_assistant_datasets.blueprint import (
    VALID_BLUEPRINT,
    BlueprintContent,
    extract_blueprint_content,
)


def test_extract_yaml_from_markdown():
    """Test extracting yaml from markdown."""
    response = textwrap.dedent(
        """
    Here is some text
    ```yaml
    key: value
    ```
    And some more text
    """
    )
    with extract_blueprint_content(response) as content:
        assert content.status.valid
        assert content.yaml_content == "key: value"
        assert content.filename is not None


def test_extract_first_yaml_block() -> None:
    """Test extracting the first yaml block when multiple blocks are present."""
    response = textwrap.dedent(
        """
    First draft:
    ```yaml
    first: 1
    ```
    Second draft:
    ```yaml
    second: 2
    ```
    """
    )
    with extract_blueprint_content(response) as content:
        assert content.status.valid
        assert content.yaml_content == "first: 1"
        assert content.filename is not None


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ("```yaml\nkey: value```", "key: value"),
        ("```yaml key: value```", "key: value"),
        ("```yaml\n\n  key: value  \n\n```", "key: value"),
        ("```yaml```", ""),
    ],
)
def test_extract_yaml_edge_cases(response: str, expected: str) -> None:
    """Test compact, single-line, whitespace-padded, and empty fenced blocks."""
    with extract_blueprint_content(response) as content:
        assert content.status.valid
        assert content.yaml_content == expected
        assert content.filename is not None


def test_unclosed_whitespace_fence_fails_without_backtracking() -> None:
    """Test that a long unclosed fence with whitespace fails quickly."""
    response = "```yaml" + " " * 50000
    with extract_blueprint_content(response) as content:
        assert not content.status.valid
        assert content.yaml_content is None
        assert content.filename is None


def test_invalid_markdown():
    """Test invalid markdown."""
    response = textwrap.dedent(
        """
    Here is some text
    And some more text
    """
    )
    with extract_blueprint_content(response) as content:
        assert not content.status.valid
        assert (
            content.status.error_details
            == "Could not extract YAML from model response:  Here is some text And some more text "
        )
        assert content.yaml_content is None
        assert content.filename is None


def test_validate_inputs_present_valid_with_input_tags() -> None:
    """Test valid blueprint YAML containing !input tags passes validation."""
    yaml_content = textwrap.dedent(
        """
        blueprint:
          name: Door light
          domain: automation
          input:
            door_sensor:
              selector:
                entity:
                  domain: binary_sensor
            light_target:
              selector:
                target:
        trigger:
          - platform: state
            entity_id: !input door_sensor
        action:
          - service: light.turn_on
            target: !input light_target
        """
    )
    BlueprintContent(
        status=VALID_BLUEPRINT, filename=None, yaml_content=yaml_content
    ).validate_inputs_present(["door_sensor", "light_target"])


@pytest.mark.parametrize(
    ("yaml_content", "expected_inputs", "match"),
    [
        (None, ["door_sensor"], "Blueprint content is not available"),
        ("blueprint: [unclosed", ["door_sensor"], "Blueprint was not valid yaml:"),
        ("", ["door_sensor"], "Blueprint yaml must be a mapping"),
        ("- item1\n- item2", ["door_sensor"], "Blueprint yaml must be a mapping"),
        ("just a scalar", ["door_sensor"], "Blueprint yaml must be a mapping"),
        ("trigger: []", ["door_sensor"], "did not contain a 'blueprint:' mapping"),
        ("blueprint: null", ["door_sensor"], "did not contain a 'blueprint:' mapping"),
        ("blueprint: []", ["door_sensor"], "did not contain a 'blueprint:' mapping"),
        ("blueprint:\n  name: Test", ["door_sensor"], "non-empty 'input:' mapping"),
        ("blueprint:\n  input: {}", [], "non-empty 'input:' mapping"),
        (
            "blueprint:\n  input:\n    - door_sensor",
            ["door_sensor"],
            "non-empty 'input:' mapping",
        ),
        (
            "blueprint:\n  input:\n    other_input: {}",
            ["door_sensor"],
            "Required input 'door_sensor' missing from blueprint",
        ),
    ],
)
def test_validate_inputs_present_errors(
    yaml_content: str | None,
    expected_inputs: list[str],
    match: str,
) -> None:
    """Test validate_inputs_present raises AssertionError on invalid blueprints."""
    with pytest.raises(AssertionError, match=match):
        BlueprintContent(
            status=VALID_BLUEPRINT, filename=None, yaml_content=yaml_content
        ).validate_inputs_present(expected_inputs)
