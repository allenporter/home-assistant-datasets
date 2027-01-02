"""Test library for converting intents."""

import datetime
import pathlib
import tempfile
from collections.abc import Generator
from unittest.mock import MagicMock, call, patch

import pytest
import yaml
from syrupy import SnapshotAssertion

from home_assistant_datasets.datasets.convert import intents

TESTDATA = pathlib.Path("tests/datasets/convert/testdata/intents")


@pytest.fixture(name="tmpdir")
def tmpdir_fixture() -> Generator[pathlib.Path]:
    """Fixture to produce a temporary directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield pathlib.Path(tmpdir)


@pytest.mark.parametrize(
    ("filename", "expected_domain", "expected_intent"),
    [
        ("cover_HassTurnOn.yaml", "cover", "HassTurnOn"),
        (
            "shopping_list_HassShoppingListAddItem.yaml",
            "shopping_list",
            "HassShoppingListAddItem",
        ),
    ],
)
def test_fixture_filename_parts(
    filename: pathlib.Path, expected_domain: str, expected_intent: str
) -> None:
    """Tests for fixture_filename_parts."""
    assert intents.fixture_filename_parts(pathlib.Path(filename)) == (
        expected_domain,
        expected_intent,
    )


def test_fixture_filename_parts_rejects_missing_underscore() -> None:
    """Underscore-free filenames raise ValueError."""
    with pytest.raises(ValueError, match="README.md"):
        intents.fixture_filename_parts(pathlib.Path("README.md"))


def test_supported_files_without_fixture_and_non_intent_files(
    tmp_path: pathlib.Path,
) -> None:
    """supported_files handles missing _fixtures.yaml, non-YAML files, and underscore-free YAML."""
    (tmp_path / "README.md").write_text("docs")
    (tmp_path / "notes.yaml").write_text("note: hello\n")
    (tmp_path / "nested_dir").mkdir()
    (tmp_path / "cover_HassTurnOn.yaml").write_text("tests: []\n")

    unknown_domains: set[str] = set()
    unknown_intents: set[str] = set()
    fixture, found_intents = intents.supported_files(
        tmp_path, unknown_domains, unknown_intents
    )

    assert fixture is None
    assert found_intents == ["cover_HassTurnOn.yaml"]
    assert unknown_domains == set()
    assert unknown_intents == set()


@pytest.mark.parametrize(
    "payload",
    [
        "tests: !!python/object/apply:os.system ['echo hi']\n",
        "tests: !include_text /etc/passwd\n",
    ],
)
def test_convert_intent_test_rejects_unsafe_yaml_tags(
    tmp_path: pathlib.Path, payload: str
) -> None:
    """convert_intent_test rejects Python object and custom loader tags."""
    bad_file = tmp_path / "cover_HassTurnOn.yaml"
    bad_file.write_text(payload)

    with pytest.raises(yaml.constructor.ConstructorError):
        intents.convert_intent_test(bad_file)


def test_convert_intent_tests_resets_progress_between_loops(
    tmp_path: pathlib.Path,
) -> None:
    """convert_intent_tests resets progress total for the second loop."""
    progress = MagicMock()
    with patch("home_assistant_datasets.datasets.convert.intents.now") as mock_now:
        mock_now.return_value = datetime.datetime(2025, 4, 20, 17, 20)
        intents.convert_intent_tests(TESTDATA, tmp_path, progress=progress)

    progress.reset.assert_called_once_with(total=1)
    assert call.set_description("Copying intents") in progress.mock_calls


def test_convert_intent_tests(
    tmpdir: pathlib.Path, snapshot: SnapshotAssertion
) -> None:
    """Test converting the intent tests to assist datasets."""
    FIXED_DATE = datetime.datetime(2025, 4, 20, 17, 20)

    with patch("home_assistant_datasets.datasets.convert.intents.now") as mock_now:
        mock_now.return_value = FIXED_DATE
        intents.convert_intent_tests(TESTDATA, tmpdir)
    found_files = [
        file for file in sorted(list(tmpdir.glob("**"))) if not file.is_dir()
    ]
    assert [file.relative_to(tmpdir) for file in found_files] == snapshot

    for found_file in found_files:
        assert found_file.read_text() == snapshot
