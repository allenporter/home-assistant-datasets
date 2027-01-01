"""Home Assistant Datasets command line tools."""

import argparse
import importlib
import logging
import sys
import types
from collections.abc import Mapping
from pathlib import Path

from . import collect, convert, leaderboard
from . import eval as eval_cmd

_LOGGER = logging.getLogger(__name__)

SUBCMDS: Mapping[str, types.ModuleType] = {
    "collect": collect,
    "eval": eval_cmd,
    "leaderboard": leaderboard,
    "convert": convert,
}


def create_arguments(
    parser: argparse._SubParsersAction,
    subcmds: Mapping[str, types.ModuleType],
) -> None:
    """Add subcommands and arguments to the parser."""
    for name, module in subcmds.items():
        cmd_parser = parser.add_parser(name)
        if hasattr(module, "SUBCMDS"):
            subparsers = cmd_parser.add_subparsers(
                dest="subaction", help="Sub Action", required=True
            )
            for inner_name, inner_module in module.SUBCMDS.items():
                inner_module.create_arguments(subparsers.add_parser(inner_name))
        else:
            module.create_arguments(cmd_parser)


def get_base_arg_parser() -> argparse.ArgumentParser:
    """Get a base argument parser."""
    parser = argparse.ArgumentParser(description="Home Assistant Datasets Utility")
    parser.add_argument("--debug", action="store_true", help="Enable log output")
    subparsers = parser.add_subparsers(dest="action", help="Action", required=True)
    create_arguments(subparsers, SUBCMDS)

    return parser


def get_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Get parsed passed in arguments."""
    return get_base_arg_parser().parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run a CLI subcommand."""
    if not Path("requirements_dev.txt").is_file():
        print("Run from project root")
        return 1

    args = get_arguments(argv)

    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO)

    if getattr(args, "subaction", None):
        module_name = f".{args.action}.{args.subaction}"
    else:
        module_name = f".{args.action}"

    module = importlib.import_module(module_name, "home_assistant_datasets.tool")
    _LOGGER.debug("Running action %s", module_name)
    try:
        result: int = module.run(args)
    except ValueError as err:
        if args.debug:
            raise
        print(f"Error: {err}", file=sys.stderr)
        return 1
    return result


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print()
        print("Aborted!")
        sys.exit(2)
