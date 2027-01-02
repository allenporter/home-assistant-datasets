"""Tests to validate the datamodel parsers."""

import os
import pathlib
import re
from unittest.mock import patch

import pytest
from syrupy.assertion import SnapshotAssertion

from home_assistant_datasets.models import (
    MODEL_CONFIG_DIR,
    MODELS_DIR_ENV,
    ModelConfig,
    get_models_dir,
    read_model,
    read_models,
)
from home_assistant_datasets.scrape import SCRAPE_CONTEXT_FILE
from home_assistant_datasets.yaml_loaders import yaml_decode


def test_models(snapshot: SnapshotAssertion) -> None:
    """Test the data_model model card parsing."""
    read_models.cache_clear()
    with patch("home_assistant_datasets.secrets.get_secret", return_value="SECRET"):
        model_cards = read_models()

    # Pick an arbitrary model to validate
    assert len(model_cards.models) > 5
    model = next(
        iter(
            model for model in model_cards.models if model.model_id == "gemini-2.5-pro"
        )
    )
    assert model == snapshot


def test_read_model_missing_does_not_leak_secrets() -> None:
    """Ensure missing model errors list IDs without exposing resolved secrets."""
    read_models.cache_clear()
    with patch(
        "home_assistant_datasets.secrets.get_secret", return_value="TOP_SECRET_KEY"
    ):
        with pytest.raises(ValueError) as exc_info:
            read_model("does-not-exist")
    assert "does-not-exist" in str(exc_info.value)
    assert "TOP_SECRET_KEY" not in str(exc_info.value)


def test_report_models_have_config() -> None:
    """Test that every evaluated model in reports has a model configuration file."""
    model_ids = set()
    with patch("home_assistant_datasets.secrets.get_secret", return_value="SECRET"):
        for model_file in sorted(MODEL_CONFIG_DIR.glob("**/*.yaml")):
            with model_file.open() as fd:
                model_ids.add(yaml_decode(fd, ModelConfig).model_id)

    missing = []
    for model_dir in sorted(pathlib.Path("reports").glob("*/*/*")):
        if not model_dir.is_dir():
            continue
        # Ignore directories with no actual results, such as aborted scrapes
        # that only wrote the scrape context.
        if not any(path.name != SCRAPE_CONTEXT_FILE for path in model_dir.iterdir()):
            continue
        if model_dir.name not in model_ids:
            missing.append(str(model_dir))

    assert not missing, (
        "Missing model configuration for report directories: "
        + ", ".join(missing)
        + ". Add a models/<model_id>.yaml file for each evaluated model."
    )


def test_merge_overrides_options_model() -> None:
    """Test merging dataset data, options, and system prompt on an options-based model."""
    base = ModelConfig(
        model_id="llama3.1",
        domain="ollama",
        description="Test model",
        config_entry_data={"url": "http://localhost:11434", "model": "llama3.1"},
        config_entry_options={"llm_hass_api": "assist", "num_ctx": 8192},
    )

    merged = base.merge_overrides(
        data={"extra": "value"},
        options={"llm_hass_api": "", "max_tokens": 4096},
        system_prompt="You are a blueprint generator.",
    )

    assert merged.config_entry_data == {
        "url": "http://localhost:11434",
        "model": "llama3.1",
        "extra": "value",
    }
    assert merged.config_entry_options == {
        "llm_hass_api": "",
        "num_ctx": 8192,
        "max_tokens": 4096,
        "prompt": "You are a blueprint generator.",
    }
    assert merged.subentries_data is None
    # Original config is not mutated
    assert base.config_entry_data == {
        "url": "http://localhost:11434",
        "model": "llama3.1",
    }
    assert base.config_entry_options == {"llm_hass_api": "assist", "num_ctx": 8192}


def test_merge_overrides_subentries_model() -> None:
    """Test merging dataset options and system prompt into conversation subentries."""
    base = ModelConfig(
        model_id="gemini-3.8-flash",
        domain="google_generative_ai_conversation",
        description="Test subentry model",
        config_entry_data={"api_key": "SECRET"},
        subentries_data=[
            {
                "subentry_type": "ai_task_data",
                "title": "Mock Title",
                "data": {
                    "chat_model": "models/gemini-3.8-flash",
                    "llm_hass_api": "assist",
                    "max_tokens": 3000,
                },
            },
            {
                "subentry_type": "conversation",
                "title": "Mock Title",
                "data": {
                    "chat_model": "models/gemini-3.8-flash",
                    "llm_hass_api": "assist",
                    "max_tokens": 3000,
                },
            },
        ],
    )

    merged = base.merge_overrides(
        options={"llm_hass_api": "", "max_tokens": 4096},
        system_prompt="Generate YAML.",
    )

    assert merged.config_entry_data == {"api_key": "SECRET"}
    assert merged.config_entry_options == {}
    assert merged.subentries_data is not None
    # ai_task_data subentry is untouched
    assert merged.subentries_data[0]["data"] == {
        "chat_model": "models/gemini-3.8-flash",
        "llm_hass_api": "assist",
        "max_tokens": 3000,
    }
    # conversation subentry receives overrides + prompt
    assert merged.subentries_data[1]["data"] == {
        "chat_model": "models/gemini-3.8-flash",
        "llm_hass_api": "",
        "max_tokens": 4096,
        "prompt": "Generate YAML.",
    }
    # Original subentries_data is not mutated
    assert base.subentries_data is not None
    assert base.subentries_data[1]["data"] == {
        "chat_model": "models/gemini-3.8-flash",
        "llm_hass_api": "assist",
        "max_tokens": 3000,
    }


def _write_model_yaml(directory: pathlib.Path, model_id: str, description: str) -> None:
    """Write a minimal valid model config YAML into directory."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{model_id}.yaml").write_text(
        f"---\nmodel_id: {model_id}\ndomain: homeassistant\ndescription: {description}\n"
    )


def test_get_models_dir_precedence(tmp_path: pathlib.Path) -> None:
    """Explicit path overrides MODELS_DIR, which overrides default MODEL_CONFIG_DIR."""
    explicit_dir = tmp_path / "explicit"
    env_dir = tmp_path / "env"
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop(MODELS_DIR_ENV, None)
        assert get_models_dir() == MODEL_CONFIG_DIR
        assert get_models_dir(explicit_dir) == explicit_dir

    with patch.dict(os.environ, {MODELS_DIR_ENV: ""}, clear=False):
        assert get_models_dir() == MODEL_CONFIG_DIR

    with patch.dict(os.environ, {MODELS_DIR_ENV: str(env_dir)}, clear=False):
        assert get_models_dir() == env_dir
        assert get_models_dir(explicit_dir) == explicit_dir


def test_read_models_explicit_dir_and_env_isolation(tmp_path: pathlib.Path) -> None:
    """Custom models_dir and MODELS_DIR env var load independently without cache collisions."""
    dir_a = tmp_path / "archive" / "models_a"
    dir_b = tmp_path / "models_b"
    _write_model_yaml(dir_a, "model-a", "Model A")
    _write_model_yaml(dir_b, "model-b", "Model B")
    _write_model_yaml(dir_b / "archive", "archived-model", "Should be skipped")

    models_a = read_models(models_dir=dir_a)
    assert [m.model_id for m in models_a.models] == ["model-a"]
    assert read_model("model-a", models_dir=dir_a).description == "Model A"

    # Switching MODELS_DIR must not serve cached entries from another directory.
    with patch.dict(os.environ, {MODELS_DIR_ENV: str(dir_b)}, clear=False):
        models_b = read_models()
        assert [m.model_id for m in models_b.models] == ["model-b"]
        assert read_model("model-b").description == "Model B"
        assert read_model("model-a", models_dir=dir_a).description == "Model A"


def test_read_models_missing_dir_and_missing_model_errors(
    tmp_path: pathlib.Path,
) -> None:
    """Missing directory and model errors report the resolved directory path."""
    missing_dir = tmp_path / "does-not-exist"
    with pytest.raises(ValueError, match=re.escape(str(missing_dir))):
        read_models(models_dir=missing_dir)

    with patch.dict(os.environ, {MODELS_DIR_ENV: str(missing_dir)}, clear=False):
        with pytest.raises(ValueError, match=re.escape(str(missing_dir))):
            read_model("any-model")

    existing_file = tmp_path / "not-a-dir.yaml"
    existing_file.write_text("---\n")
    with pytest.raises(ValueError, match=re.escape(str(existing_file))):
        read_models(models_dir=existing_file)

    custom_dir = tmp_path / "custom"
    _write_model_yaml(custom_dir, "present-model", "Present")
    with pytest.raises(ValueError) as exc_info:
        read_model("absent-model", models_dir=custom_dir)
    error_message = str(exc_info.value)
    assert str(custom_dir) in error_message
    assert "absent-model" in error_message
    assert "present-model" in error_message
