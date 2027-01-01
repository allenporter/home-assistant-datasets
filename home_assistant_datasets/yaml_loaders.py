"""Initialize the yaml_loaders extensions."""

import enum
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Type, TypeVar

import yaml
import yaml.representer
from mashumaro.codecs.yaml import YAMLDecoder

from . import secrets

_LOGGER = logging.getLogger(__name__)

T = TypeVar("T")

_DEFAULT_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


class FastSafeLoader(_DEFAULT_LOADER):
    """The fastest available safe loader, either C or Python.

    This exists to support capturing the stream file name in the same way as the
    python yaml loader in order to support !include tags.
    """

    def __init__(self, stream: Any) -> None:
        """Initialize a safe line loader."""
        self.stream = stream

        # Set name in same way as the Python loader does in yaml.reader.__init__
        if isinstance(stream, str):
            self.name = "<unicode string>"
        elif isinstance(stream, bytes):
            self.name = "<byte string>"
        else:
            self.name = getattr(stream, "name", "<file>")

        super().__init__(stream)


def yaml_safe_load(stream: Any) -> Any:
    """Load a YAML document using the fastest safe loader without custom tags."""
    return yaml.load(stream, Loader=_DEFAULT_LOADER)


def _default_decoder(stream: Any) -> Any:
    """Decode a YAML document using the custom tag constructors."""
    return yaml.load(stream, Loader=FastSafeLoader)


@lru_cache(maxsize=None)
def _get_yaml_decoder(shape_type: Any) -> YAMLDecoder[Any]:
    """Return a cached Mashumaro YAMLDecoder for the given shape type."""
    return YAMLDecoder(shape_type, pre_decoder_func=_default_decoder)


def yaml_decode(stream: Any, shape_type: Type[T] | Any) -> T:
    """Decode a YAML document using the custom tag constructors.

    This function is comparable to the mashumaro.codecs.yaml.yaml_decode function,
    but accepts a stream rather than content string in order to implement
    custom tags based on the current filename.
    """
    try:
        decoder = _get_yaml_decoder(shape_type)
    except TypeError:
        decoder = YAMLDecoder(shape_type, pre_decoder_func=_default_decoder)
    return decoder.decode(stream)  # type: ignore[no-any-return]


def _include_file(loader: yaml.SafeLoader, node: yaml.nodes.ScalarNode) -> Path:
    path = Path(node.value)
    if not path.is_absolute():
        if not isinstance(loader.name, str):
            raise FileNotFoundError(
                f"Could not determine yaml file path from '{loader.name}'"
            )
        loader_path = Path(loader.name)
        if not loader_path.exists():
            raise FileNotFoundError(
                f"Could not determine yaml file path from '{loader_path}'"
            )
        path = loader_path.parent / path

    if not path.exists():
        raise FileNotFoundError(f"File '{path}' does not exist {str(node.start_mark)}")

    if not path.is_file():
        raise FileNotFoundError(f"File '{path}' is not a file {str(node.start_mark)}")
    return path


def _include_tag_constructor(
    loader: yaml.SafeLoader, node: yaml.nodes.ScalarNode
) -> Any:
    """Load a file from the filesystem."""
    path = _include_file(loader, node)
    with path.open() as include_file:
        return yaml.load(include_file, Loader=FastSafeLoader)


def _include_text_tag_constructor(
    loader: yaml.SafeLoader, node: yaml.nodes.ScalarNode
) -> Any:
    """Load a text file from the filesystem."""
    path = _include_file(loader, node)
    return path.read_text()


_missing_secrets: set[str] = set({})


def _get_secret_constructor(
    loader: yaml.SafeLoader, node: yaml.nodes.ScalarNode
) -> Any:
    """Load a file from the filesystem."""
    secret_name = node.value
    try:
        return secrets.get_secret(secret_name)
    except KeyError as err:
        if secret_name not in _missing_secrets:
            _LOGGER.warning("Unable to load secret, proceeding anyway: %s", err)
        _missing_secrets.add(secret_name)
        return None


class PrettySafeDumper(yaml.SafeDumper):
    """Safe YAML dumper with literal block strings, StrEnum, and plain dict mapping."""


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    """Represent multiline strings using literal block style."""
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


PrettySafeDumper.add_representer(str, _represent_str)
PrettySafeDumper.add_multi_representer(enum.StrEnum, _represent_str)
# Home Assistant trace payloads include dict subclasses (e.g. IntentResponseDict).
PrettySafeDumper.add_multi_representer(
    dict,
    yaml.representer.SafeRepresenter.represent_dict,
)


def yaml_dump(
    data: Any,
    *,
    sort_keys: bool = False,
    explicit_start: bool = True,
    allow_unicode: bool = True,
) -> str:
    """Serialize data to YAML with safe formatting defaults."""
    return yaml.dump(
        data,
        Dumper=PrettySafeDumper,
        sort_keys=sort_keys,
        explicit_start=explicit_start,
        allow_unicode=allow_unicode,
    )


# Register the custom tag constructors.
FastSafeLoader.add_constructor("!include", _include_tag_constructor)
FastSafeLoader.add_constructor("!include_text", _include_text_tag_constructor)
FastSafeLoader.add_constructor("!secret", _get_secret_constructor)
