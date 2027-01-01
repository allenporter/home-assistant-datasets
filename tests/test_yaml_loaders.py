"""Tests for scoped YAML serialization via yaml_dump."""

import enum
from dataclasses import dataclass
from typing import Annotated

import pytest
import yaml
import yaml.emitter

from home_assistant_datasets import yaml_loaders


class _Color(enum.StrEnum):
    BLUE = "blue"
    MULTILINE = "first\nsecond\n"


class _CustomDict(dict[str, str]):
    """Minimal dict subclass mirroring Home Assistant's IntentResponseDict."""

    def __init__(self, data: dict[str, str], extra: str) -> None:
        super().__init__(data)
        self.extra = extra


def test_yaml_dump_formats_multiline_strenum_and_unicode() -> None:
    """yaml_dump uses block style for multiline str/StrEnum and preserves unicode."""
    output = yaml_loaders.yaml_dump(
        {
            "single": "hello",
            "multi": "line1\nline2\n",
            "color": _Color.BLUE,
            "multi_enum": _Color.MULTILINE,
            "unicode": "café",
        }
    )

    assert output == (
        "---\n"
        "single: hello\n"
        "multi: |\n"
        "  line1\n"
        "  line2\n"
        "color: blue\n"
        "multi_enum: |\n"
        "  first\n"
        "  second\n"
        "unicode: café\n"
    )
    assert yaml.safe_load(output) == {
        "single": "hello",
        "multi": "line1\nline2\n",
        "color": "blue",
        "multi_enum": "first\nsecond\n",
        "unicode": "café",
    }


def test_yaml_dump_leaves_global_pyyaml_untouched() -> None:
    """yaml_dump does not alter Emitter.prepare_tag or yaml.safe_dump."""
    original_prepare_tag = yaml.emitter.Emitter.prepare_tag

    yaml_loaders.yaml_dump({"multi": "a\nb", "color": _Color.BLUE})

    assert yaml.emitter.Emitter.prepare_tag is original_prepare_tag
    assert "multi: |" not in yaml.safe_dump({"multi": "a\nb"}, sort_keys=False)


def test_yaml_dump_serializes_dict_subclasses_as_plain_mappings() -> None:
    """dict subclasses serialize as plain YAML mappings without subclass attributes."""
    mapping = _CustomDict({"speech": "ok"}, extra="ignored")

    output = yaml_loaders.yaml_dump({"result": mapping})

    assert output == "---\nresult:\n  speech: ok\n"
    assert yaml.safe_load(output) == {"result": {"speech": "ok"}}


def test_yaml_dump_preserves_multiline_emoji_block_style() -> None:
    """yaml_dump keeps non-BMP Unicode emojis readable in literal block strings."""
    output = yaml_loaders.yaml_dump({"msg": "Hello 💡\nLine 2 🎉\n"})

    assert output == "---\nmsg: |\n  Hello 💡\n  Line 2 🎉\n"
    assert yaml_loaders.yaml_safe_load(output) == {"msg": "Hello 💡\nLine 2 🎉\n"}


def test_yaml_safe_load_rejects_custom_tags() -> None:
    """yaml_safe_load uses CSafeLoader/SafeLoader without enabling !include or !secret."""
    assert yaml_loaders.yaml_safe_load("a: 1\nb: [2, 3]\n") == {"a": 1, "b": [2, 3]}
    for tagged in ("secret: !secret api_key\n", "text: !include_text /etc/hosts\n"):
        with pytest.raises(yaml.constructor.ConstructorError):
            yaml_loaders.yaml_safe_load(tagged)


@dataclass
class _Item:
    name: str


def test_yaml_decode_caches_hashable_and_handles_unhashable_types() -> None:
    """yaml_decode reuses cached decoders and falls back cleanly on unhashable types."""
    assert yaml_loaders.yaml_decode("name: first\n", _Item) == _Item(name="first")
    assert yaml_loaders.yaml_decode("name: second\n", _Item) == _Item(name="second")

    unhashable_type = Annotated[_Item, {"meta": "unhashable"}]
    assert yaml_loaders.yaml_decode("name: annotated\n", unhashable_type) == _Item(
        name="annotated"
    )
