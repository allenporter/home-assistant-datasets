"""Module related to reading model configuration files."""

import dataclasses
import os
import pathlib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Self

from mashumaro.mixins.yaml import DataClassYAMLMixin

from home_assistant_datasets.yaml_loaders import yaml_decode

__all__ = [
    "MODELS_DIR_ENV",
    "Cost",
    "ModelConfig",
    "Models",
    "get_models_dir",
    "read_models",
    "read_model",
]


MODEL_CONFIG_DIR = pathlib.Path("models/")
MODELS_DIR_ENV = "MODELS_DIR"

ARCHIVE_LABEL = "archive"


def get_models_dir(models_dir: pathlib.Path | None = None) -> pathlib.Path:
    """Resolve the model configuration directory.

    Precedence: explicit `models_dir`, non-empty `MODELS_DIR` environment
    variable, then default `MODEL_CONFIG_DIR` (`models/`).
    """
    if models_dir is not None:
        return models_dir
    if env_dir := os.environ.get(MODELS_DIR_ENV):
        return pathlib.Path(env_dir)
    return MODEL_CONFIG_DIR


@dataclass
class Cost(DataClassYAMLMixin):
    """Cost metrics."""

    input_tokens: float
    """Cost for 1M input tokens."""

    output_tokens: float
    """Cost for 1M output tokens."""

    notes: str | None = None
    """Additional notes about model pricing."""


@dataclass
class ModelConfig:
    """The configuration for the conversation agent under evaluation."""

    model_id: str
    """Details about the model name being evaluated if the domain supports multiple models."""

    domain: str
    """The domain under evaluation."""

    description: str
    """A detailed description of the model tested."""

    urls: list[str] | None = None
    """A list of relevant urls for the model and its serving infrastructure."""

    config_entry_data: dict[str, Any] | None = field(default=None, repr=False)
    """The configuration entry data."""

    config_entry_options: dict[str, Any] | None = None
    """The configuration entry options."""

    subentries_data: list[dict[str, Any]] | None = None
    """The subentry data for the model."""

    version: int | None = None
    """The version number of the config entry."""

    minor_version: int | None = None
    """The minor version number of the config entry."""

    rpm: int | None = None
    """Requests per minute allowed for this model."""

    categories: list[str] = field(default_factory=list)
    """Arbitrary labels about this model."""

    cost: Cost | None = None
    """Cost metrics for the model entry."""

    def merge_overrides(
        self,
        *,
        data: dict[str, Any] | None = None,
        options: dict[str, Any] | None = None,
        system_prompt: str | None = None,
    ) -> Self:
        """Return a new ModelConfig with dataset and prompt overrides applied.

        For modern integrations configured via `subentries_data`, option
        overrides and `system_prompt` are merged into each `conversation`
        subentry's `data` dict. For legacy options-based integrations, they
        are merged into top-level `config_entry_options`.
        """
        merged_data: dict[str, Any] = dict(self.config_entry_data or {})
        if data:
            merged_data.update(data)

        option_overrides: dict[str, Any] = dict(options or {})
        if system_prompt:
            option_overrides["prompt"] = system_prompt

        if self.subentries_data:
            merged_subentries: list[dict[str, Any]] = []
            for subentry in self.subentries_data:
                subentry_copy = dict(subentry)
                subentry_data = dict(subentry.get("data") or {})
                if subentry.get("subentry_type") == "conversation":
                    subentry_data.update(option_overrides)
                subentry_copy["data"] = subentry_data
                merged_subentries.append(subentry_copy)
            return dataclasses.replace(
                self,
                config_entry_data=merged_data,
                config_entry_options=dict(self.config_entry_options or {}),
                subentries_data=merged_subentries,
            )

        merged_options: dict[str, Any] = dict(self.config_entry_options or {})
        merged_options.update(option_overrides)
        return dataclasses.replace(
            self,
            config_entry_data=merged_data,
            config_entry_options=merged_options,
        )


@dataclass
class Models(DataClassYAMLMixin):
    """The configuration for the full set of models in the config directory."""

    models: list[ModelConfig]
    """The list of models under configuration."""


@lru_cache
def _read_models_from_dir(models_dir: pathlib.Path) -> Models:
    if not models_dir.is_dir():
        raise ValueError(f"Could not find model configuration directory: {models_dir}")

    models = Models(models=[])
    for model_file in sorted(models_dir.glob("**/*.yaml")):
        if ARCHIVE_LABEL in model_file.relative_to(models_dir).parts:
            continue
        try:
            with model_file.open() as fd:
                model_config = yaml_decode(fd, ModelConfig)
        except Exception as err:
            raise ValueError(f"Error while loading {model_file}: {err}") from err
        models.models.append(model_config)

    return models


class _ReadModelsCallable:
    """Read models configuration from config files.

    This will load any needed secrets or includes.
    """

    def __call__(self, models_dir: pathlib.Path | None = None) -> Models:
        return _read_models_from_dir(get_models_dir(models_dir))

    def cache_clear(self) -> None:
        """Clear cached model configurations for all directories."""
        _read_models_from_dir.cache_clear()


# Key the cache on the Path returned by get_models_dir() without .resolve()
# so pre-cached relative paths survive CWD changes (e.g. pytester) while
# changing MODELS_DIR never serves stale data.
read_models = _ReadModelsCallable()


def read_model(
    model_id: str,
    models_dir: pathlib.Path | None = None,
) -> ModelConfig:
    """Read a specific model configuration from the config files."""
    target_dir = get_models_dir(models_dir)
    models = _read_models_from_dir(target_dir)
    for model in models.models:
        if model.model_id == model_id:
            return model

    available = [m.model_id for m in models.models]
    raise ValueError(
        f"Model config directory '{target_dir}' did not contain model_id: {model_id} (available: {available})"
    )
