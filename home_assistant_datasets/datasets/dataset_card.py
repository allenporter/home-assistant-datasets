"""Module for reading datasets as part of scraping model outputs."""

import pathlib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from mashumaro.config import BaseConfig
from mashumaro.mixins.yaml import DataClassYAMLMixin

from home_assistant_datasets.yaml_loaders import yaml_decode

__all__ = [
    "DEFAULT_EVAL_PATH",
    "OBSERVE_STATE_ENTITY",
    "OBSERVE_STATE_NONE",
    "DatasetCard",
    "read_dataset_cards",
    "read_dataset_card",
]

DEFAULT_EVAL_PATH = "home_assistant_datasets/tool/eval"
OBSERVE_STATE_ENTITY = "entity_state"
OBSERVE_STATE_NONE = "none"

DATASET_CARD_FILE = "dataset_card.yaml"
DATASET_TASK_IGNORE_FILES = {
    "_fixtures.yaml",
    "_home.yaml",
    "solution.yaml",
    DATASET_CARD_FILE,
}


@dataclass(kw_only=True)
class DatasetCard(DataClassYAMLMixin):
    """A description of a dataset."""

    name: str
    """The name of the dataset."""

    description: str
    """A detailed description of the dataset."""

    urls: list[str]
    """More information about the dataset."""

    count: int | None = None
    """Number of times to run each task by default."""

    version: str | None = None
    """Current version of the dataset."""

    path: str | None = field(default=None)
    """Path to use for reading the dataset files, defaults to root directory."""

    config_entry_data: dict[str, Any] | None = field(default=None)
    """Additional config entry data to include in model entry configs for this dataset."""

    config_entry_options: dict[str, Any] | None = field(default=None)
    """Additional config entry options to include in model entry configs for this dataset."""

    system_prompt: str | None = field(default=None)
    """Optional system prompt override for models evaluated on this dataset."""

    observe_state: str | None = field(default=None)
    """State observer mode during collection ('entity_state' or 'none')."""

    eval_path: str | None = field(default=None)
    """Optional pytest path for evaluating scraped outputs; defaults to tool/eval."""

    @property
    def state_observer(self) -> str:
        """Return the effective state observer mode for collection."""
        return self.observe_state or OBSERVE_STATE_ENTITY

    @property
    def eval_test_path(self) -> str:
        """Return the pytest path used to evaluate scraped outputs."""
        return self.eval_path or DEFAULT_EVAL_PATH

    @property
    def dataset_path(self) -> pathlib.Path:
        """Path to use for reading dataset files."""
        if not self.path:
            raise ValueError(
                "Dataset Card was not loaded properly, use `read_dataset_card`"
            )
        return pathlib.Path(self.path)

    @property
    def dataset_files(self) -> list[pathlib.Path]:
        """Generate the list of dataset files in the dataset."""
        filenames = [
            filename
            for filename in sorted(list(self.dataset_path.glob("**/*.yaml")))
            if filename.name not in DATASET_TASK_IGNORE_FILES
        ]
        if not filenames:
            raise ValueError(
                f"Could not find any dataset files in path: {str(self.dataset_path)}"
            )
        return filenames

    class Config(BaseConfig):
        # code_generation_options = [TO_DICT_ADD_OMIT_NONE_FLAG]
        sort_keys = True
        omit_none = True


@lru_cache
def read_dataset_card(dataset_path: pathlib.Path) -> DatasetCard:
    """Read a single dataset configuration file."""
    dataset_card = dataset_path / DATASET_CARD_FILE
    with dataset_card.open() as fd:
        card: DatasetCard = yaml_decode(fd, DatasetCard)
    if card.path is None:
        card.path = str(dataset_path)
    return card


@lru_cache
def read_dataset_cards() -> list[DatasetCard]:
    """Read dataset configuration file."""
    card_files = sorted(list(pathlib.Path("datasets").glob(f"**/{DATASET_CARD_FILE}")))
    return [read_dataset_card(dataset_card.parent) for dataset_card in card_files]
