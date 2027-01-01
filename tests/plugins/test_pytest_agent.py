"""Tests for the conversation agent pytest plugin."""

import pathlib
from unittest.mock import patch

import pytest
from syrupy import SnapshotAssertion

from home_assistant_datasets.models import read_model

# Loading these has the effect of caching them so the calls work inside of
# pytesster. This is a bit of a hack, but leaving since its less code than
# copy all the files into the environment.
with patch("home_assistant_datasets.secrets.get_secret", return_value="SECRET"):
    _MODEL_CONFIG = read_model("assistant")

PYTEST_ARGS = []
PLUGINS = [
    "home_assistant_datasets.plugins.pytest_agent",
]
PYTEST_INI = """
[pytest]
asyncio_mode = auto
asyncio_default_fixture_loop_scope = function
"""

TEST_FILE_CONTENTS = """
    import pytest

    from homeassistant.core import HomeAssistant

    from home_assistant_datasets.agent import ConversationAgent

    @pytest.fixture(name="model_id", scope="module")
    def model_id_fixture() -> str:
        return "assistant"

    async def test_agent(hass: HomeAssistant, agent: ConversationAgent) -> None:
        response = await agent.async_process(hass, "What is the capital of France?")
        assert response
"""


def test_pytest_agent(pytester: pytest.Pytester, snapshot: SnapshotAssertion) -> None:
    """Exercise the report plugin."""

    pytester.makepyfile(TEST_FILE_CONTENTS)
    pytester.makeini(PYTEST_INI)

    result = pytester.runpytest(*PYTEST_ARGS, plugins=PLUGINS)
    stdout = "\n".join(result.stdout.lines)
    assert "1 passed" in stdout


@pytest.mark.parametrize("option_name", ["--models-dir", "--models_dir"])
def test_pytest_agent_custom_models_dir(
    pytester: pytest.Pytester,
    tmp_path: pathlib.Path,
    option_name: str,
) -> None:
    """Exercise loading a model config from a custom directory via pytest option."""
    custom_models_dir = tmp_path / "custom_models"
    custom_models_dir.mkdir()
    (custom_models_dir / "custom-assistant.yaml").write_text(
        "---\n"
        "model_id: custom-assistant\n"
        "domain: homeassistant\n"
        "description: Custom test assistant\n"
    )

    pytester.makepyfile(
        """
        import pytest

        from home_assistant_datasets.models import ModelConfig

        @pytest.fixture(name="model_id", scope="module")
        def model_id_fixture() -> str:
            return "custom-assistant"

        def test_custom_model_config(model_config: ModelConfig) -> None:
            assert model_config.model_id == "custom-assistant"
            assert model_config.description == "Custom test assistant"
        """
    )
    pytester.makeini(PYTEST_INI)

    result = pytester.runpytest(
        f"{option_name}={custom_models_dir}",
        plugins=PLUGINS,
    )
    result.assert_outcomes(passed=1)
