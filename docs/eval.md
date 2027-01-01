# Evaluation

This guide provides step-by-step instructions for setting up the evaluation
environment, configuring a model, collecting outputs, scoring results, and
submitting results to the leaderboard.

## Prepare environment

### Bootstrap (recommended)

This repository requires Python 3.13+. From the repository root, run the
bootstrap script to install dependencies (including this package in editable
mode), set up the `synthetic_home` custom component, and install pre-commit
hooks:

```bash
./script/bootstrap
```

If you have `uv` installed, `./script/bootstrap` creates `.venv` automatically.
Activate it before running evaluation commands:

```bash
source .venv/bin/activate
```

You can also run `source ./script/setup` to bootstrap and activate `.venv` in
one step, and `./script/update` later to pull newer versions of this repository
and its custom component dependencies.

### Local Home Assistant (optional)

By default, `requirements_dev.txt` installs Home Assistant via
`pytest-homeassistant`. To evaluate against a local Home Assistant Core
checkout instead, install it in editable mode:

```bash
uv pip install -e /workspaces/core
```

### Synthetic Home and additional custom components

The [synthetic-home custom component](https://github.com/allenporter/home-assistant-synthetic-home)
is managed automatically by `./script/bootstrap`, which clones it into
`deps/home-assistant-synthetic-home` and creates a symlink at
`custom_components/synthetic_home`.

The workspace `pytest.ini` adds the repository root (`.`) to `pythonpath`, so
no manual `export PYTHONPATH` configuration is required.

To evaluate additional custom components (for example, `local_openai`,
`vicuna_conversation`, or `llama_cpp`), place or symlink them into
`custom_components/` (or add them to the `COMPONENTS` array in
`script/bootstrap`).

## Model setup

Models are configured as YAML files in `models/`, with one file per model and
integration combination (files under `models/archive/` are ignored). Each file
is deserialized into a `ModelConfig` (`home_assistant_datasets/models.py`) and
used to create a Home Assistant `ConfigEntry`.

Required fields:

- `model_id`: Unique model identifier passed to `--models` and used in reports.
- `domain`: Home Assistant integration domain (core integration or custom component).
- `description`: Description displayed on the leaderboard.

Common optional fields include `categories`, `urls`, `config_entry_data`,
`config_entry_options`, `subentries_data`, `version`, `minor_version`, `rpm`
(rate limit in requests per minute), and `cost` (`input_tokens` and
`output_tokens` per 1M tokens, plus optional `notes`).

### Subentry-based integrations (OpenAI, Google, Anthropic, Local OpenAI, etc.)

Modern Home Assistant conversation integrations configure conversation and AI
task agents via `subentries_data`.

> **Important:** Each subentry must set `title: Mock Title`. The pytest agent
> plugin (`home_assistant_datasets/plugins/pytest_agent.py`) invokes
> `conversation.mock_title`, which Home Assistant derives from the subentry
> title.

Example (`models/gpt-5.4-mini.yaml`):

```yaml
---
model_id: gpt-5.4-mini
domain: openai_conversation
description: OpenAI Conversation integration using gpt-5.4-mini.
urls:
  - https://developers.openai.com/api/docs/models/gpt-5.4-mini
categories:
  - openai
  - cloud
config_entry_data:
  api_key: !secret openai_api_key
subentries_data:
  - subentry_type: conversation
    title: Mock Title
    data:
      chat_model: gpt-5.4-mini
      llm_hass_api: assist
      max_tokens: 3000
  - subentry_type: ai_task_data
    title: Mock Title
    data:
      chat_model: gpt-5.4-mini
      llm_hass_api: assist
      max_tokens: 3000
rpm: 250
cost:
  input_tokens: 0.75
  output_tokens: 4.5
```

Some integrations also require `version` and `minor_version` to match their
current config entry schema (see `models/gemini-3.8-flash.yaml` for an example).

### Options-based integrations (e.g. Ollama)

Integrations that store model settings directly on the config entry use
`config_entry_data` and `config_entry_options`.

Example (`models/llama3.1.yaml`):

```yaml
---
model_id: llama3.1
domain: ollama
description: Llama 3.1 (8B) from Meta using Ollama with 8k context window.
categories:
  - meta
  - local
urls:
  - https://huggingface.co/meta-llama/Meta-Llama-3.1-8B-Instruct
  - https://ollama.com/library/llama3.1
config_entry_data:
  url: !secret ollama_url
  model: llama3.1:latest
config_entry_options:
  llm_hass_api: assist
  num_ctx: 8192
```

### Secrets (`secrets.yaml`)

Values tagged with `!secret <name>` are read from `secrets.yaml` in the
repository root (or from the file specified by the `SECRETS_FILE` environment
variable). `secrets.yaml` is gitignored.

```yaml
openai_api_key: sk-...
google_api_key: ...
anthropic_api_key: sk-ant-...
ollama_url: http://localhost:11434
```

You only need to define secrets for the model(s) you are evaluating. If
`secrets.yaml` or keys referenced by other models are missing, the loader logs
a warning and proceeds.

## Active datasets

The active datasets tracked on the leaderboard (`reports/README.md`) are:

- `assist` (`datasets/assist/`): Voice action corner cases in a medium-sized home.
- `assist-mini` (`datasets/assist-mini/`): Simpler tasks with fewer entities, aimed at smaller and local models.
- `questions` (`datasets/questions/`): Question-answering tasks that query device and home state.
- `automations` (`datasets/automations/`): Zero-shot Home Assistant blueprint and automation generation.

An additional assist-format dataset, `intents` (`datasets/intents/`), is derived
from the Home Assistant intents test suite and is not included on the
leaderboard.

## Running an evaluation

Evaluation has two phases:

1. **Scrape (`collect`)**: Runs the conversation agent against each dataset task
   in a synthetic home and writes raw model outputs to `reports/<dataset>/<ha_version>/<model_id>/`.
2. **Evaluate (`eval`)**: Scores the scraped outputs and writes aggregated
   reports (`reports.yaml`, `report.csv`, `reports-by-category.yaml`, etc.) to
   `reports/<dataset>/<ha_version>/`.

### Option 1: CLI subcommands (recommended)

The `home-assistant-datasets` CLI automatically detects the installed Home
Assistant version, selects each dataset's configured `eval_path` from
`dataset_card.yaml`, and runs `pytest` per dataset:

```bash
# Scrape all 4 leaderboard datasets (assist, assist-mini, questions, automations)
home-assistant-datasets collect --models=llama3.1 --dataset=all

# Evaluate all 4 leaderboard datasets
home-assistant-datasets eval --dataset=all
```

To run a single dataset (by short name or directory path) or pass extra filters:

```bash
# Scrape and evaluate a single dataset
home-assistant-datasets collect --models=llama3.1 --dataset=assist
home-assistant-datasets eval --dataset=assist

# Smoke test with sampling, parallel dataset execution, or dry-run preview
home-assistant-datasets collect --models=llama3.1 --dataset=all --count=1 --sample=5 --parallel
home-assistant-datasets collect --models=llama3.1 --dataset=assist --dry-run

# Forward additional pytest flags after '--'
home-assistant-datasets collect --models=llama3.1 --dataset=automations -- -k light_on_door -vv
```

### Option 2: Direct `pytest` commands

#### Scrape

Find the installed Home Assistant version to construct the output directory:

```bash
HA_VERSION=$(uv pip freeze | grep "^homeassistant==" | cut -d= -f3)
```

If you omit `--model_output_dir` during `collect`, it defaults to
`reports/<dataset>/<homeassistant_version>`.

To scrape any dataset (`assist`, `assist-mini`, `questions`, `intents`, or
`automations`):

```bash
DATASET="datasets/assist/"
MODEL="llama3.1"
OUTPUT_DIR="reports/assist/${HA_VERSION}"
pytest home_assistant_datasets/tool/collect \
  --models=${MODEL} \
  --dataset=${DATASET} \
  --model_output_dir=${OUTPUT_DIR}
```

Useful `collect` flags:

- `--models=<id1>,<id2>`: Comma-separated list of model IDs to scrape.
- `--categories=<cat1>,<cat2>`: Filter dataset records to specific categories.
- `--count=<n>`: Override the default repeat count from `dataset_card.yaml`.
- `--sample=<n>`: Randomly sample `n` tasks for a quick smoke test.
- `-k <expr>`: Standard `pytest` filter to run matching tasks only.

#### Evaluate

Score scraped outputs for assist-family datasets (`assist`, `assist-mini`,
`questions`, `intents`):

```bash
pytest home_assistant_datasets/tool/eval --model_output_dir=${OUTPUT_DIR}
```

Score scraped outputs for the `automations` dataset:

```bash
pytest datasets/automations/ --model_output_dir=${OUTPUT_DIR}
```

Each run writes summary reports (including `reports.yaml` and `report.csv`) to
`${OUTPUT_DIR}` for inspection and leaderboard generation.

## Using the `pytest_agent` plugin directly

External repositories and custom integration evaluations can reuse the
`home_assistant_datasets.plugins.pytest_agent` pytest plugin without going
through the `collect` CLI.

Enable the plugin in a test module or `conftest.py` and provide a module-scoped
`model_id` fixture:

```python
import pytest
from homeassistant.core import HomeAssistant

from home_assistant_datasets.agent import ConversationAgent

pytest_plugins = ["home_assistant_datasets.plugins.pytest_agent"]


@pytest.fixture(name="model_id", scope="module")
def model_id_fixture() -> str:
    return "assistant"


async def test_conversation(hass: HomeAssistant, agent: ConversationAgent) -> None:
    response = await agent.async_process(hass, "Turn on the kitchen light")
    trace = agent.trace_context()
    assert response
    assert "conversation_trace" in trace
```

Pass `--models-dir=<path>` (or set `MODELS_DIR`) to load model YAML files from a
custom directory instead of `models/`.

### Communicating with the plugin via fixtures

| Fixture | Direction | Scope | Purpose |
| :--- | :--- | :--- | :--- |
| `model_id` | Required input | `module` | Model ID to load from `models/` (or `--models-dir` / `MODELS_DIR`). |
| `dataset_card` | Optional input | `module` or `function` | If defined, its `config_entry_data`, `config_entry_options`, and `system_prompt` are merged into `merged_model_config`, and its `components` are set up by `configure_prerequisites`. |
| `system_prompt` | Optional override | `function` | Overrides the agent system prompt (takes precedence over `dataset_card.system_prompt`). |
| `configure_prerequisites` | Optional override | `function` | Loads prerequisite HA components (`homeassistant`, `conversation`, and any entries in `dataset_card.components`). Override to load additional tool-providing components before agent setup. |
| `conversation_context` | Optional override | `function` | Returns the Home Assistant `Context` (or `None`) bound to `agent`. Auto-provisions an admin user when any configured `llm_hass_api` has `requires_admin=True`. |
| `agent` | Provided | `function` | Ready-to-call `ConversationAgent` wrapping the module-scoped `rate_limited_agent` with `conversation_context` when set. |

### Admin LLM APIs and custom `Context`

Home Assistant's built-in `"homeassistant"` LLM API (`llm.LLM_API_HOME_ASSISTANT`)
and custom admin LLM APIs set `requires_admin=True`. When a model card or
`dataset_card` configures `llm_hass_api` with any registered API whose
`requires_admin` is `True`, `conversation_context` automatically creates a
per-test admin user (`hass.auth.async_create_user(..., group_ids=[GROUP_ID_ADMIN])`)
and binds `Context(user_id=admin_user.id)` onto `agent` while preserving
module-scoped rate limiting.

To test a custom user, non-admin authorization, or explicit `parent_id`, either
override `conversation_context` in your test/`conftest.py` or pass `context=` on
an individual call (per-call `context` takes precedence over the fixture):

```python
import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.core import Context, HomeAssistant

from home_assistant_datasets.agent import ConversationAgent


@pytest.fixture(name="conversation_context")
async def conversation_context_fixture(hass: HomeAssistant) -> Context:
    user = await hass.auth.async_create_user("eval-admin", group_ids=[GROUP_ID_ADMIN])
    return Context(user_id=user.id)


async def test_per_call_override(hass: HomeAssistant, agent: ConversationAgent) -> None:
    # Passing an explicit Context() overrides the bound fixture context for this call.
    response = await agent.async_process(hass, "Check system", context=Context())
    assert response
```

## Leaderboard

The official leaderboard in `reports/README.md` is automatically updated by
GitHub Actions when pull requests are merged to `main`.

When submitting a PR:

- Only commit your model configuration (e.g. `models/<model>.yaml`) and
  evaluation outputs (`reports/<dataset>/<version>/`).
- CI verifies that every model with evaluation outputs has a matching
  configuration file under `models/`.
- **Do not** commit changes to `reports/README.md` in your PR. CI enforces this
  check to prevent merge conflicts across concurrent submissions.
- When your PR is opened, GitHub Actions will validate the evaluation reports
  and render an updated leaderboard preview directly in the workflow summary.

To preview how your evaluation affects the leaderboard locally without
modifying files, run:

```bash
home-assistant-datasets leaderboard build --dry-run
```
