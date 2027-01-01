"""Tests to validate the datamodel parsers."""

import pytest
from syrupy import SnapshotAssertion

from home_assistant_datasets.datasets.dataset_card import (
    DatasetCard,
    read_dataset_cards,
)
from home_assistant_datasets.yaml_loaders import yaml_decode, yaml_dump


def test_dataset_cards(snapshot: SnapshotAssertion) -> None:
    """Test the data_model dataset card parsing."""
    dataset_cards = read_dataset_cards()
    assert dataset_cards == snapshot


@pytest.mark.parametrize(
    ("components", "expect_key"),
    [
        (["zone", "persistent_notification"], True),
        (None, False),
    ],
)
def test_dataset_card_components_yaml(
    components: list[str] | None,
    expect_key: bool,
) -> None:
    """Verify optional components round-trip in YAML and are omitted when unset."""
    card = DatasetCard(name="test", description="Test", urls=[], components=components)
    dumped = yaml_dump(card.to_dict())
    assert ("components:" in dumped) is expect_key
    assert yaml_decode(dumped, DatasetCard).components == components
