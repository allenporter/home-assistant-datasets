"""Tests for secrets loading and !secret YAML tag fallback."""

import logging
import pathlib
from collections.abc import Generator
from dataclasses import dataclass

import pytest

from home_assistant_datasets import secrets, yaml_loaders


@dataclass
class _Config:
    api_key: str | None = None
    port: str | None = None


@pytest.fixture(autouse=True)
def _reset_secrets_state() -> Generator[None, None, None]:
    """Ensure cached secrets and warned secret names do not leak across tests."""
    secrets._get_secrets.cache_clear()
    yaml_loaders._missing_secrets.clear()
    yield
    secrets._get_secrets.cache_clear()
    yaml_loaders._missing_secrets.clear()


def test_missing_secrets_file_returns_empty_and_falls_back(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Missing secrets.yaml is non-fatal and !secret falls back to None with a warning."""
    missing_file = tmp_path / "secrets.yaml"
    monkeypatch.setattr(secrets, "SECRETS_FILE", missing_file)

    assert secrets._get_secrets() == {}
    with pytest.raises(KeyError, match="missing_key"):
        secrets.get_secret("missing_key")

    with caplog.at_level(logging.WARNING):
        config = yaml_loaders.yaml_decode("api_key: !secret missing_key\n", _Config)

    assert config == _Config(api_key=None)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "Unable to load secret, proceeding anyway" in warnings[0].message


def test_empty_secrets_file_returns_empty(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty secrets.yaml file behaves the same as an empty dict."""
    empty_file = tmp_path / "secrets.yaml"
    empty_file.write_text("")
    monkeypatch.setattr(secrets, "SECRETS_FILE", empty_file)

    assert secrets._get_secrets() == {}
    with pytest.raises(KeyError, match="api_key"):
        secrets.get_secret("api_key")


def test_existing_secrets_file_loads_values_and_warns_once_for_missing_keys(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Configured secrets resolve as strings while missing keys fall back to None."""
    secrets_file = tmp_path / "secrets.yaml"
    secrets_file.write_text("openai_api_key: sk-test-123\nport: 11434\n")
    monkeypatch.setattr(secrets, "SECRETS_FILE", secrets_file)

    assert secrets.get_secret("openai_api_key") == "sk-test-123"
    assert secrets.get_secret("port") == "11434"

    with caplog.at_level(logging.WARNING):
        first = yaml_loaders.yaml_decode(
            "api_key: !secret openai_api_key\nport: !secret port\n", _Config
        )
        second = yaml_loaders.yaml_decode("api_key: !secret unknown_key\n", _Config)
        third = yaml_loaders.yaml_decode("api_key: !secret unknown_key\n", _Config)

    assert first == _Config(api_key="sk-test-123", port="11434")
    assert second == _Config(api_key=None)
    assert third == _Config(api_key=None)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "unknown_key" in warnings[0].message
