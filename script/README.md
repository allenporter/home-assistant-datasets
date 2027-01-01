# Scripts

This directory contains development scripts. Run all scripts from the
repository root.

- `./script/bootstrap`: Set up the environment, install dependencies, clone and symlink `custom_components/synthetic_home`, and install pre-commit hooks.
- `./script/setup` (or `source ./script/setup`): Run bootstrap and activate `.venv` when sourced.
- `./script/update`: Pull repository and custom component updates, then re-run bootstrap.
- `./script/lint`: Run pre-commit linters across all files.
- `./script/test`: Run the pytest unit test suite.

For running evaluations (`home-assistant-datasets collect` / `eval`), see
[docs/eval.md](../docs/eval.md).
