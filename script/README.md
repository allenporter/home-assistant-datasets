# Scripts

This directory contains development, evaluation, and legacy human-annotation
scripts. Run all scripts from the repository root.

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

## Human Annotations (Legacy / Doccano)

Humans can annotate model outputs (e.g. `Good`, `Bad`, `Neutral`) using
[Doccano](https://doccano.github.io/doccano/).

### Doccano project setup

1. Create a new project, e.g. `Area Summary`.
2. Create labels such as `Good`, `Bad`, and `Neutral`.
3. Enable these project options:
   - Allow single label
   - Randomize document order
   - Share annotations across users

### Import dataset

Convert unlabeled model outputs into a single merged JSON file for blind rating
in Doccano:

```bash
cat model_outputs/area_summary/*/*.yaml | python3 script/import.py > model_outputs/area_summary/dataset.json
```

Label the dataset in Doccano and export the results as JSONL.

### Export ratings

Convert the labeled JSONL export into YAML:

```bash
cat model_outputs/area_summary_agent/annotations.jsonl | python3 script/export.py > model_outputs/area_summary_agent/annotations.yaml
```

The output file contains labeled task records that can be joined with the
original model outputs:

```yaml
---
uuid: e0fee440-e99d-4ecf-8dc9-8f686e51db3e
task_id: apartament4-bedroom-1-bedroom-1-light-on
label:
  - Good

---
uuid: c28639af-7184-42c6-a0e5-7de453e8413e
task_id: apartament4-bedroom-1-bedroom-1-light-off
label:
  - Neutral
```

### Compute human annotation metrics

Join the exported annotations with the model outputs to summarize ratings by
model:

```bash
python3 script/human_eval_metrics.py \
  --model_outputs model_outputs/area_summary/ \
  --annotations_file model_outputs/area_summary/annotations.yaml
```

For automated offline evaluation metrics on the active datasets, see
[docs/eval.md](../docs/eval.md).
