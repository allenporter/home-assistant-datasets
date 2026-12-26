# Home Assistant Datasets

This package is a collection of datasets for evaluating AI Models in the context
of Home Assistant. The overall approach is:

- Synthetic Data Generation: Create synthetic datasets that represent a home
- Synthetic Home: Load the data into Home Assistant and exercise different device states (e.g. light on, off)
- Collect Model Outputs: Run the datasets with Home Assistant Conversation agents with different models (e.g. OpenAI, Google, local models) to generate model outputs (e.g. tool calls, responses)
- Evaluate Results: Evaluate the model outputs with the ground truth (e.g. is the action correct), or humans can annotate the results (e.g. great, ok, bad)
- Visualize Results: Track improvements over time with different models, prompts, tools, RAG, etc.

```mermaid
graph LR;
    A[Synthetic Data Generation]
    B[Dataset]
    C[Collect Model Outputs]
    D[Synthetic Home]
    F[Evaluate Results]
    G[Visualize Results]

    H[OpenAI]
    I[Conversation Agent]

    J[Local LM]
    K[Conversation Agent]

    L[Google]
    M[Conversation Agent]

    A --> B
    B --> D
    D --> C
    C --> F
    F --> G

    H --> I
    J --> K
    L --> M

    I --> C
    K --> C
    M --> C

    I --> D
    K --> D
    M --> D
```

## Usage

The `script/benchmark` tool provides a unified interface for running the full benchmark pipeline: collecting model outputs, evaluating results, and building the leaderboard.

### Quick start

The process consists of 3 phases:
1. Collect model outputs `script/benchmark collect`
2. Evaluate the outputs `script/benchmark eval`
3. Build the leaderboard `script/benchmark leaderboard`

They can all be run sequentially using `script/benchmark all`.

Below are a few examples on script usage:

```bash
# Run the full pipeline for a model (collect + eval + leaderboard)
script/benchmark all --model devstral-2512

# Preview what will run without executing
script/benchmark all --model devstral-2512 --dry-run
```

### Running individual phases

```bash
# Collect model outputs against all datasets
script/benchmark collect --model devstral-2512

# Evaluate collected outputs
script/benchmark eval

# Build the leaderboard
script/benchmark leaderboard
```

### Multilingual benchmarks

```bash
# Run all datasets for a specific language
script/benchmark collect --model devstral-2512 --language es
script/benchmark eval --language es

# Run a specific dataset
script/benchmark collect --model devstral-2512 --dataset assist-es
script/benchmark eval --dataset assist-es

# Available languages: es (Spanish), fr (French), de (German), nl (Dutch)
```

### Parallel execution

Datasets run one at a time by default. Use `--parallel` to run more than one at
once for faster results:

```bash
# Run every dataset for the language at the same time
script/benchmark all --model devstral-2512 --language es --parallel

# Run at most 2 datasets at the same time
script/benchmark all --model devstral-2512 --language es --parallel 2
```

Each dataset runs as a separate process. When more than one runs at a time the
output is written to log files and the console shows a progress table instead.

## Synthetic Datasets

See the [datasets README](datasets/README.md) for details on the available
datasets including Home descriptions, Area descriptions, Device descriptions
and summaries that can be performed on a home.

The device level datasets are defined using the [Synthetic Home](https://github.com/allenporter/home-assistant-synthetic-home/)
format including its device registry of synthetic devices.

### Synthetic Data Generation

See the [generation README](generation/README.md) for more details on how synthetic
data generation using LLMs works. The data is generated from a small amount of seed
example data and a prompt, then is persisted.

The synthetic data generation is run with Jupyter notebooks.

```mermaid

classDiagram
    direction LR
    Home <|-- Area
    Area <|-- Device
    Device <|-- EntityStates
    class Home{
        +String name
        +String country_code
        +String location
        +String type
    }
    class Area {
        +String name
    }
    class Device {
        +String name
        +String device_type
        +String model
        +String mfg
        +String sw_version
    }
    class EntityState {
        +String state
    }

```

## Collect Model Outputs

You can use the generated synthetic data in Home Assistant and with integrated
conversation agents to produce outputs for evaluation.

Model evaluation is currently performed with pytest, [Synthetic Home](https://github.com/allenporter/home-assistant-synthetic-home/), and any conversation agent (OpenAI, Google, custom components, etc).

See [docs/eval.md](docs/eval.md) for instructions on how to run an evaluation and contribute
to the leaderboard.

### Home Assistant Actions - Offline Evaluation

The most commonly used evaluation is for the Home Assistant conversation agent actions
for integrating with the assist pipeline. See [docs/eval.md](docs/eval.md) for running an
evaluation and the dataset files below for details on each dataset:

- [datasets/assist](datasets/assist/README.md) - Dataset with a set of corner cases meant to challenge models on voice actions, with a medium-sized home.
- [datasets/assist-mini](datasets/assist-mini/dataset_card.yaml) - A much simpler set of tasks for smaller models using a very limited number of entities.
- [datasets/questions](datasets/questions/dataset_card.yaml) - Dataset for question-answering tasks that query device and home state.
- [datasets/intents](datasets/intents/dataset_card.yaml) - A dataset based on the Home Assistant intents repository unit tests that are used for the NLP model. These have a very large home.

Models are configured in [models/](models/README.md).

### Home Assistant Automations - Offline Evaluation

We have an experimental dataset for zero-shot blueprint and automation creation,
set up in a similar style to a Software Engineer Benchmark. Each record contains
a README with a description of the problem and expected results and a test eval
that loads the blueprints generated by a model and exercises them to verify if the
solution is correct. See the dataset directory for more information:

- [datasets/automations](datasets/automations/README.md) - Dataset for blueprint and automation creation.

### Example Evaluation for Area Summaries

There are additional datasets for human evaluation of summarization tasks. These were the
initial use case for this repo. It works something like this:

- Configure the Synthetic Home and devices
- Configure the conversation agent and prompt ("summarize this area")
- Ask the conversation agent to summarize:
  - Each area of the home
  - For each interesting device state in the area (e.g. lights on, lights off)
- Record the results

These can be used for human evaluation to determine the model quality. In this phase, we take the model outputs from a human rater and use them for
evaluation.

Human rater (me) scores the result quality:

- 1: Low: Bad, incorrect, misleading, etc.
- 2: Medium: Solid, not incorrect, though perhaps a missed opportunity
- 3: High: Good

See [script/README.md](script/README.md) for more details on helper scripts and preparing data for
the human evaluation procedure using Doccano.
