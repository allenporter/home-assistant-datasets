"""Tests to validate the datamodel parsers."""

from unittest.mock import patch

import pytest
from syrupy.assertion import SnapshotAssertion

from home_assistant_datasets.models import ModelConfig, read_model, read_models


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
