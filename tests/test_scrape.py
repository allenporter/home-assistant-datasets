"""Tests for ScrapeContext serialization and deserialization."""

import datetime
import pathlib
import sys
from unittest.mock import patch

import pytest
import yaml

from home_assistant_datasets.scrape import (
    SCRAPE_CONTEXT_FILE,
    ScrapeConfig,
    read_scrape_context,
    write_scrape_context,
)

LEGACY_SCRAPE_CONTEXT = pathlib.Path(
    "tests/metrics/testdata/model-name/_scrape_context.yaml"
)


def test_write_and_read_scrape_context_round_trip(tmp_path: pathlib.Path) -> None:
    """ScrapeContext serializes as plain YAML without python object tags and reloads cleanly."""
    scrape_config = ScrapeConfig(
        dataset="automations",
        dataset_path="datasets/automations",
        dataset_version="v1",
        model_id="test-model",
        model_output_path=str(tmp_path),
    )

    with (
        patch("home_assistant_datasets.scrape.version", return_value="2025.4.2"),
        patch.object(sys, "argv", ["pytest", "--models=test-model"]),
    ):
        write_scrape_context(scrape_config)

    context_file = scrape_config.scrape_output_path / SCRAPE_CONTEXT_FILE
    raw_text = context_file.read_text()
    assert "!!python/object" not in raw_text

    loaded = read_scrape_context(context_file)
    assert loaded.version == "2025.4.2"
    assert isinstance(loaded.timestamp, datetime.datetime)
    assert loaded.scrape_config == scrape_config
    assert loaded.context["argv"] == ["pytest", "--models=test-model"]


def test_read_legacy_scrape_context_with_yaml_datetime() -> None:
    """read_scrape_context accepts legacy files whose unquoted timestamp parses as datetime."""
    loaded = read_scrape_context(LEGACY_SCRAPE_CONTEXT)

    assert loaded.uuid == "6615c11a-ab39-4543-aeab-225f570a3c51"
    assert loaded.timestamp == datetime.datetime(2025, 4, 20, 15, 20, 31, 827295)
    assert loaded.version == "2025.4.2"
    assert loaded.context["user"] == "vscode"
    assert loaded.context["argv"] == [
        "/workspaces/home-assistant-datasets/.venv/bin/pytest",
        "home_assistant_datasets/tool/automation/collect",
        "--model_output_dir=testdata/model-name/automations",
        "--dataset=datasets/automations",
        "--models=gemini-1.5-flash",
        "--count=1",
    ]


def test_read_scrape_context_rejects_custom_yaml_tags(tmp_path: pathlib.Path) -> None:
    """read_scrape_context uses tag-free safe loading and rejects !include/!secret."""
    context_file = tmp_path / SCRAPE_CONTEXT_FILE
    context_file.write_text("notes: !secret api_key\n")
    with pytest.raises(yaml.constructor.ConstructorError):
        read_scrape_context(context_file)
