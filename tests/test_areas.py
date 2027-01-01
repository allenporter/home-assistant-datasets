"""Tests to validate the format of the area datasets."""

import pathlib

import pytest
import yaml

AREA_FILES = [
    *sorted(pathlib.Path("datasets/areas/").glob("*.yaml")),
    *sorted(pathlib.Path("datasets/areas-v2/").glob("*.yaml")),
]


@pytest.mark.parametrize(
    ("filename"),
    [(filename) for filename in AREA_FILES],
    ids=(str(filename) for filename in AREA_FILES),
)
def test_areas(filename: pathlib.Path) -> None:
    """Test that the area datasets are formatted properly."""

    document = yaml.load(filename.read_text(), Loader=yaml.SafeLoader)
    assert "name" in document

    # All homes have at least one area
    assert "areas" in document
    assert len(document["areas"]) > 0
