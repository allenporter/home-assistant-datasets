---
name: project_development
description: Use standardized scripts to manage the project environment, testing, and linting.
---

# Project Development Skill

This skill teaches you how to interact with the `home-assistant-datasets` codebase using standardized scripts, following the "Scripts to Rule Them All" pattern.

## Core Scripts

| Script             | When to use                                                         |
| :----------------- | :------------------------------------------------------------------ |
| `script/bootstrap` | After cloning, when `.venv/` is missing, or when deps change.       |
| `script/setup`     | When activating a virtual environment before development.           |
| `script/test`      | Before submitting changes or to verify functionality.               |
| `script/lint`      | Before committing to ensure code style and quality.                 |
| `script/update`    | When the repo is stale and there are changes to sync down from git. |

## Usage Patterns

### Standard Development Flow

1. **Initialize**: `./script/bootstrap` to create `.venv/`, install `requirements_dev.txt` and editable package deps, link `custom_components/synthetic_home`, and install pre-commit hooks.
2. **Setup**: `./script/setup` (or `source .venv/bin/activate`) to activate the virtual environment.
3. **Implement**: Make your changes to the code.
4. **Lint**: `./script/lint` to check for style, typing, YAML, and spelling issues.
5. **Test**: `./script/test` to run the test suite.

### Python, `uv`, and Worktree Invocation

- **Prefer `.venv/bin/<cmd>` or `uv run --no-project <cmd>`** (matching `script/test` and `script/lint`) instead of bare `python3` or bare `uv run` (which can rewrite `uv.lock`).
- **Bootstrap first if needed**: If `.venv/` or `custom_components/` is missing in a fresh clone or worktree, run `./script/bootstrap` first.
- **Worktree and out-of-tree `pytest` runs**: Run `.venv/bin/pytest -c pytest.ini <path>` from a bootstrapped repo root (not after `cd` into a bare worktree) so `custom_components/` symlinks resolve and `-c pytest.ini` applies `-p no:respx` (avoiding `ModuleNotFoundError: httpcore`). Prepend `.venv/bin` to `PATH` when running `tests/tool/`.
- **Format before running `./script/lint`**: Run `.venv/bin/ruff format <touched_files>` (and `.venv/bin/ruff check <touched_files>`) before `./script/lint` to avoid failing the `ruff-format` pre-commit hook and repeating a full lint pass.
- **Strict `ty` note for PyYAML**: Explicitly `import yaml.representer` (or `import yaml.dumper`) rather than accessing `yaml.representer` via top-level `import yaml`, which triggers `ty` `possibly-missing-submodule`.

### PR Review Fast Path

For large or evaluation PRs in `allenporter/home-assistant-datasets`:

- **Inspect metadata**: `gh pr view <N> --json title,body,mergeable,mergeStateStatus,statusCheckRollup` (`--json files` caps at 100 files, and `gh pr diff` rejects `-- <paths>` and returns HTTP 406 on PRs with >300 files).
- **List all changed files and patches**: `gh api repos/<owner>/<repo>/pulls/<N>/files --paginate` (or `git fetch origin pull/<N>/head` followed by `git diff --name-only origin/main...FETCH_HEAD`).
- **Run targeted verification**: `.venv/bin/pytest tests/test_models.py tests/test_secrets.py`, `pre-commit run yamllint --files <paths>` (or `yamllint -c .yaml-lint.yaml --strict`), and `./script/test` / `./script/lint` as appropriate.

### Notes

- All scripts are located in the `script/` directory at the project root.
- Scripts are designed to be run from the project root.
- The scripts will automatically use `uv` if it is installed, otherwise they will fall back to standard Python tools.
