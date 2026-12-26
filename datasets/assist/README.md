# Evaluation dataset for Home Assistant assist actions

This is a dataset for the Home Assistant LLM API ([blog post](https://developers.home-assistant.io/blog/2024/05/20/llm-api/)).

Running an evaluation consists of two steps:

- Collecting data by scraping model outputs
- Evaluating the scraped outputs against the ground truth results and summarizing metrics

The scraping and evaluation are implemented using `pytest` tests that write results
to local output files.

## Dataset details

This section contains information about the dataset format used by `assist`,
`assist-mini`, `questions`, and `intents`. You can use the existing definitions
or define your own.

### Inventory

The evaluation sets up one synthetic home inventory file to configure the
devices in the expected state and test the conversation agent against it. You
can either use existing synthetic homes from the common datasets or create your
own by hand, depending on the device types you want to exercise.

The inventory should be placed in `_fixtures.yaml` in the dataset subdirectory.

A synthetic home may include a broader set of devices in the house than
specifically what is being tested in order to make it more realistic. This also
helps include distractors useful for evaluating the model, such as additional
devices not under test.

See [synthetic_home](https://github.com/allenporter/synthetic-home) for more about
an inventory definition or [home-assistant-synthetic-home](https://github.com/allenporter/home-assistant-synthetic-home)
for the custom component.

### Dataset Eval Tasks

See [`home_assistant_datasets/datasets/assist_data_loader.py`](../../home_assistant_datasets/datasets/assist_data_loader.py)
and [`home_assistant_datasets/datasets/assist_eval_task.py`](../../home_assistant_datasets/datasets/assist_eval_task.py)
for the dataclasses that define the evaluation records (`Record`, `Action`,
`ToolCall`) and expanded tasks (`EvalTask`).

#### Record

| Property                 | Description                                                                                     |
| ------------------------ | ----------------------------------------------------------------------------------------------- |
| `category`               | Category (or list of categories) used for slicing performance statistics.                       |
| `tests.sentences`        | List of conversation inputs, e.g. `Please turn on the light`.                                   |
| `tests.setup`            | Initial inventory entity states to override in addition to the device fixture.                  |
| `tests.expect_changes`   | Differences in inventory entity states that are expected to change during the test.             |
| `tests.ignore_changes`   | Entity attributes (or keyword `state`) to ignore when calculating changes.                      |
| `tests.expect_response`  | Expected substring (or list of acceptable substrings) in the conversation agent's response.     |
| `tests.expect_tool_call` | Expected LLM tool call (`tool_name` and optional `tool_args`) independent of state outcomes.    |
| `tests.context_device`   | Synthetic home device ID providing area/device context for the conversation request.            |
| `tests.context_now`      | Fixed timestamp (`datetime`) to use as the current time during the test.                        |

These dataclasses are populated from YAML files in the dataset subdirectories.

## Running an Evaluation

See [docs/eval.md](../../docs/eval.md) for full setup, model configuration,
scraping, evaluation, and leaderboard submission instructions.

For a quick run of this dataset once your environment and model are configured:

```bash
DATASET_NAME=assist MODEL=llama3.1 ./script/eval_collect_assist.sh
DATASET_NAME=assist ./script/eval_metrics_assist.sh
```

See [script/README.md](../../script/README.md) for details on human annotation
workflows when tasks require manual review.
