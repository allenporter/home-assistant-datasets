# Automation Dataset

## Overview

A dataset for evaluating automation generation. The homes for this dataset were
synthetically generated using gpt-3.5. This dataset is in development and contains
just a few initial examples. Each benchmark creates a synthetic home fixture
and configures the entities with a particular state, then asks for an automation
for a specific set of devices. The benchmark contains an event that should
trigger the automation, and an expected end state.

## Inventory creation

The `_home.yaml` is a synthetic home in the format defined by
https://github.com/allenporter/synthetic-home copied from one of the homes in
`../devices-v3`.

The `_fixtures.yaml` is the actual inventory file format used by the evaluation.
You may update the inventory file from the home file with:

```bash
DATASET_DIR=datasets/automations
synthetic-home create_inventory ${DATASET_DIR}/light_on_door/_home.yaml > ${DATASET_DIR}/light_on_door/_fixtures.yaml
```

## Running an Evaluation

See [docs/eval.md](../../docs/eval.md) for environment setup, model
configuration, and leaderboard submission instructions.

Note that a model may be defined using any conversation agent, including custom
components.

Using the CLI from the repository root (with `.venv` activated):

```bash
home-assistant-datasets collect --models=llama3.1 --dataset=automations
home-assistant-datasets eval --dataset=automations
```

Or using `pytest` directly:

```bash
HA_VERSION=$(uv pip freeze | grep "^homeassistant==" | cut -d= -f3)
OUTPUT_DIR="reports/automations/${HA_VERSION}"

# Scrape solutions from a model (pass -k <problem> to filter to a single problem)
pytest home_assistant_datasets/tool/collect \
  --models=llama3.1 \
  --dataset=datasets/automations/ \
  --model_output_dir=${OUTPUT_DIR}

# Evaluate scraped solutions against the benchmark tests
pytest datasets/automations/ --model_output_dir=${OUTPUT_DIR}
```

To validate that all problem directories include the required files
(`DESCRIPTION.md`, `_fixtures.yaml`, `solution.yaml`):

```bash
pytest tests/test_automations.py
```

## Creating new Problems

You may create a new problem in the benchmark by writing a description, writing a solution
and test for it, then hooking it into the eval system:

1. Write a `DESCRIPTION.md` that describes the high-level problem, documents required inputs,
   and gives some example use cases.
2. Create a YAML file for the eval task, e.g. `light_on_door/light_on_door.yaml`. This YAML file describes the problem by including `DESCRIPTION.md` as a sentence.
3. Create `_fixtures.yaml` either manually or with the `synthetic-home create_inventory` command above. You can pick an existing home to use from `devices-v3` and copy it to `_home.yaml` as input.
4. Create `solution.yaml` that takes the inputs described in `DESCRIPTION.md`.
5. Create an empty `__init__.py` to allow tests to run.
6. Add a `test_blueprint.py` exercising the blueprint scenarios, and verify the problem directory passes `pytest tests/test_automations.py`.

You can then collect and evaluate predictions from models as shown above (using
`-k <problem>` with `pytest` to target a single problem during development).
