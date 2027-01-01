"""Pytest plugin for loading dataset tasks and scraping model outputs."""

import datetime
import logging
import pathlib
import random
from collections.abc import Generator
from importlib.metadata import version
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from homeassistant.components.conversation import async_converse
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from home_assistant_datasets.datasets.assist_data_loader import read_dataset_records
from home_assistant_datasets.datasets.assist_eval_task import (
    EvalTask,
    generate_assist_eval_tasks,
)
from home_assistant_datasets.datasets.dataset_card import DatasetCard, read_dataset_card
from home_assistant_datasets.entity_state import EntityStateFixture
from home_assistant_datasets.entity_state.diff import EntityStateDiffFixture
from home_assistant_datasets.scrape import (
    ModelOutputWriter,
    ScrapeConfig,
    write_scrape_context,
)
from home_assistant_datasets.yaml_loaders import configure_encoders

_LOGGER = logging.getLogger(__name__)

pytest_plugins = [
    "home_assistant_datasets.plugins.pytest_synthetic_home",
    "home_assistant_datasets.plugins.pytest_agent",
]
DEFAULT_OUTPUT_DIR = pathlib.Path("reports")


def pytest_addoption(parser: pytest.Parser) -> None:
    """Pytest arguments passed from the `collect` action to the test."""
    parser.addoption(
        "--models",
        required=True,
        help="A comma separated list of models to scrape.",
    )
    parser.addoption(
        "--model_output_dir",
        required=False,
        help="The path where scraped outputs are written.",
    )
    parser.addoption(
        "--dataset",
        required=False,
        help="The path to the dataset to load for scraping.",
    )
    parser.addoption(
        "--categories",
        help="An optional comma separated list of categories to load from the dataset.",
    )
    parser.addoption(
        "--count",
        help="Override the default number of times to run each task in the dataset.",
    )
    parser.addoption(
        "--sample",
        type=int,
        help="If set, will sample this many records from the dataset.",
    )


def pytest_configure(config: pytest.Config) -> None:
    """Pytest configuration for this plugin."""
    # Ensure output formatting is as expected.
    configure_encoders()


def _get_output_dir(config: pytest.Config) -> str:
    """Get the output directory for the model outputs."""
    output_dir: str | None = config.getoption("model_output_dir")
    if not output_dir:
        dataset: str | None = config.getoption("dataset")
        if not dataset:
            raise ValueError(
                "Unable to determine output directory for model outputs. "
                "Please specify a model output directory with "
                "--model_output_dir"
            )
        home_assistant_version = version("homeassistant")
        if not home_assistant_version:
            raise ValueError(
                "Unable to determine home assistant version. "
                "Please specify a model output directory with --model_output_dir"
            )
        if not DEFAULT_OUTPUT_DIR.exists():
            raise ValueError(
                f"Default output directory {DEFAULT_OUTPUT_DIR} does not exist. "
                "Please create it or specify a different output directory with "
                "--model_output_dir"
            )
        dataset_path = pathlib.Path(dataset)
        dataset_card = read_dataset_card(dataset_path)
        output_path = DEFAULT_OUTPUT_DIR / dataset_card.name / home_assistant_version
        output_dir = str(output_path)
    return output_dir


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Generate test parameters for scraping from CLI flags."""
    dataset: str | None = metafunc.config.getoption("dataset")
    if not dataset:
        raise ValueError("No dataset path specified")
    metafunc.parametrize("dataset", [dataset], scope="module")

    # Expand dataset records into individual evaluation tasks.
    dataset_path = pathlib.Path(dataset)
    dataset_card = read_dataset_card(dataset_path)

    categories_str: str | None = metafunc.config.getoption("categories")
    categories = set(categories_str.split(",") if categories_str else {})
    if count_opt := metafunc.config.getoption("count"):
        count: int | None = int(count_opt)
    else:
        count = dataset_card.count

    tasks: list[EvalTask] = []
    for record in read_dataset_records(dataset_card, categories):
        assert record.record_source is not None
        try:
            eval_tasks = list(generate_assist_eval_tasks(record, count))
        except (ValueError, AttributeError, LookupError) as err:
            raise ValueError(
                f"Task record file '{str(record.record_source.record_path)}' was invalid: {err}"
            ) from err
        tasks.extend(eval_tasks)

    sample: int | None = metafunc.config.getoption("sample")
    if sample is not None:
        tasks = random.sample(tasks, sample)

    metafunc.parametrize(
        "eval_task", [pytest.param(task, id=task.task_id) for task in tasks]
    )

    models = metafunc.config.getoption("models").split(",")
    metafunc.parametrize("model_id", models, scope="module")

    output_dir = _get_output_dir(metafunc.config)
    pathlib.Path(output_dir).mkdir(parents=True, exist_ok=True)
    metafunc.parametrize("output_path", [output_dir], scope="module")


@pytest.hookimpl(trylast=True)
def pytest_terminal_summary(terminalreporter: Any) -> None:
    """Invoked at the end of the test run to output the test summary."""
    output_dir = _get_output_dir(terminalreporter.config)
    models = terminalreporter.config.getoption("models").split(",")
    for model_id in models:
        terminalreporter.write_sep(
            "-",
            f"Scraped model output: {str(pathlib.Path(output_dir) / model_id)}",
        )


@pytest.fixture(scope="module")
def dataset_card(dataset: str) -> DatasetCard:
    """Fixture to load the DatasetCard for the dataset under test."""
    return read_dataset_card(pathlib.Path(dataset))


@pytest.fixture(name="synthetic_home_yaml")
def mock_synthetic_home_content(eval_task: EvalTask) -> str:
    """Merge in synthetic home setup from the evaluation record contents."""
    fixture_path = eval_task.record_source.record_path.parent / "_fixtures.yaml"

    # Find the fixtures for this directory. States will be overridden below.
    synthetic_home_config = fixture_path.read_text()
    synthetic_home_yaml = yaml.safe_load(synthetic_home_config)

    # Override any state data
    entities = synthetic_home_yaml.get("entities", [])
    entities_dict = {entity["id"]: entity for entity in entities}
    for entity_id, entity_state in (eval_task.action.setup or {}).items():
        if (found_entity := entities_dict.get(entity_id)) is None:
            raise ValueError(
                f"Entity `setup` entity id '{entity_id}' not found in fixture {fixture_path}"
            )
        if entity_state.state is not None:
            found_entity["state"] = entity_state.state
        if entity_state.attributes is not None:
            found_entity["attributes"] = {
                **(found_entity.get("attributes", {})),
                **entity_state.attributes,
            }
        entities_dict[entity_id] = found_entity
    synthetic_home_yaml["entities"] = list(entities_dict.values())
    yaml_contents = yaml.dump(synthetic_home_yaml, explicit_start=True, sort_keys=False)
    return yaml_contents  # type: ignore[no-any-return]


@pytest.fixture(name="scrape_config", scope="module")
def scrape_config(model_id: str, dataset: str, output_path: str) -> ScrapeConfig:
    """Fixture to generate a scrape config."""
    dataset_path = pathlib.Path(dataset)
    dataset_card = read_dataset_card(dataset_path)
    return ScrapeConfig(
        dataset=dataset_card.name,
        dataset_path=str(dataset_path),
        dataset_version=dataset_card.version,
        model_id=model_id,
        model_output_path=str(output_path),
    )


@pytest.fixture(name="scrape_context", scope="module", autouse=True)
def scrape_context_fixture(scrape_config: ScrapeConfig) -> None:
    """Fixture to generate a scrape record."""
    write_scrape_context(scrape_config)


@pytest.fixture(name="model_output_writer")
def model_output_writer_fixture(
    scrape_config: ScrapeConfig,
    eval_task: EvalTask,
) -> ModelOutputWriter:
    """Fixture that prepares the eval output writer.

    This output file needs to be unique across the test instances to avoid overwriting. For
    example if you add a parameter based on the system prompt then this needs to create
    a separate file containing an id of the prompt.
    """
    return ModelOutputWriter(scrape_config.eval_task_output_path(eval_task.task_id))


@pytest.fixture(name="context_now", autouse=True)
def context_now_fixture(
    eval_task: EvalTask,
) -> Generator[datetime.datetime | None, None, None]:
    """Fixture to set "now" based on the eval task context."""
    if eval_task.action.context_now is None:
        yield None
        return

    with patch(
        "homeassistant.util.dt.now", return_value=eval_task.action.context_now
    ) as now_dt:
        yield now_dt


@pytest.fixture(name="context_device_id")
def context_device_id_fixture(
    synthetic_home_config_entry: Any,
    device_registry: dr.DeviceRegistry,
    eval_task: EvalTask,
) -> str | None:
    """Fixture to return the Home Assistant device id for the current context."""
    if eval_task.action.context_device is None:
        return None
    device_entries = dr.async_entries_for_config_entry(
        device_registry, synthetic_home_config_entry.entry_id
    )
    device_entry_map = {
        identifier[1]: device_entry
        for device_entry in device_entries
        for identifier in device_entry.identifiers
    }
    if context_device_entry := device_entry_map.get(eval_task.action.context_device):
        return context_device_entry.id
    raise ValueError(
        f"Could not find context device '{eval_task.action.context_device}' in synthetic home {synthetic_home_config_entry}: {device_entry_map}"
    )


@pytest.fixture(name="patch_device_id", autouse=True)
def patch_device_id_fixture(context_device_id: str | None) -> Generator[None]:
    """Fixture to insert the LLM context device_id argument to the start of the conversation."""

    if context_device_id is None:
        yield
        return

    original_function = async_converse

    async def add_device_id(*args: Any, **kwargs: Any) -> Any:
        kwargs["device_id"] = context_device_id
        return await original_function(*args, **kwargs)

    with (
        patch(
            "homeassistant.components.conversation.async_converse",
            side_effect=add_device_id,
        ),
        patch(
            "homeassistant.components.conversation.services.async_converse",
            side_effect=add_device_id,
            create=True,
        ),
        patch(
            "homeassistant.components.conversation.agent_manager.async_converse",
            side_effect=add_device_id,
            create=True,
        ),
    ):
        yield


@pytest.fixture(name="entity_state_diff")
def entity_state_diff_fixture(
    hass: HomeAssistant,
    synthetic_home_config_entry: ConfigEntry,
    entity_registry: er.EntityRegistry,
) -> EntityStateDiffFixture:
    """Fixture with a function call to change device state for evaluation."""
    get_state = EntityStateFixture(hass, synthetic_home_config_entry, entity_registry)
    return EntityStateDiffFixture(get_state)
