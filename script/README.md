# Scripts

This directory contains development and evaluation scripts. Run all scripts from
the repository root.

## Development scripts

- `./script/bootstrap`: Set up the environment, install dependencies, clone and symlink `custom_components/synthetic_home`, and install pre-commit hooks.
- `./script/setup` (or `source ./script/setup`): Run bootstrap and activate `.venv` when sourced.
- `./script/update`: Pull repository and custom component updates, then re-run bootstrap.
- `./script/lint`: Run pre-commit linters across all files.
- `./script/test`: Run the pytest unit test suite.

## Evaluation scripts

Wrapper scripts for scraping and scoring the active leaderboard datasets
(`assist`, `assist-mini`, `questions`, and `automations`). See
[docs/eval.md](../docs/eval.md) for full setup and usage instructions.

- `MODEL=<model_id> ./script/eval_collect_all_datasets.sh`: Scrape all 4 active datasets.
- `DATASET_NAME=<dataset> MODEL=<model_id> ./script/eval_collect_assist.sh`: Scrape an assist-family dataset (`assist`, `assist-mini`, `questions`, or `intents`).
- `MODEL=<model_id> ./script/eval_collect_automations.sh`: Scrape the `automations` dataset.
- `./script/eval_metrics_all_datasets.sh`: Score all 4 active datasets.
- `DATASET_NAME=<dataset> ./script/eval_metrics_assist.sh`: Score an assist-family dataset.
- `./script/eval_metrics_automations.sh`: Score the `automations` dataset.
