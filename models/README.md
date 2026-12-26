# Models

This directory contains the model configuration files used by
`home-assistant-datasets` for running evaluations. Each YAML file is parsed as a
`ModelConfig` ([`home_assistant_datasets/models.py`](../home_assistant_datasets/models.py))
and used to create a Home Assistant `ConfigEntry` (and optional `subentries_data`)
for either a core integration or a custom component.

- Required fields are `model_id`, `domain`, and `description`.
- For modern subentry-based integrations (`openai_conversation`,
  `google_generative_ai_conversation`, `anthropic`, `local_openai`, etc.), each
  entry in `subentries_data` must set `title: Mock Title` so the test harness
  can invoke `conversation.mock_title` / `ai_task.mock_title`.
- Model files under `models/archive/` are ignored when loading active models.

Some models reference local secrets such as API keys or URLs using
`!secret <key>` (for example `!secret openai_api_key`). Define the keys needed
for your model(s) in a gitignored `secrets.yaml` file in the repository root
(or set the `SECRETS_FILE` environment variable).

See [docs/eval.md](../docs/eval.md) for complete configuration examples and
instructions on running evaluations.
