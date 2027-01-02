"""Unit tests for collect CLI --models-dir and MODELS_DIR handling."""

from __future__ import annotations

import os
import pathlib
from unittest.mock import patch

import pytest

from home_assistant_datasets.models import MODELS_DIR_ENV
from home_assistant_datasets.tool import __main__ as cli
from home_assistant_datasets.tool import collect as collect_cmd


def _create_custom_models_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    """Create a temporary models directory with a single custom model."""
    models_dir = tmp_path / "custom_models"
    models_dir.mkdir()
    (models_dir / "custom-model.yaml").write_text(
        "---\n"
        "model_id: custom-model\n"
        "domain: homeassistant\n"
        "description: Custom model for CLI tests\n"
    )
    return models_dir


@pytest.mark.parametrize("option_name", ["--models-dir", "--models_dir"])
def test_collect_forwards_models_dir_and_validates_against_it(
    tmp_path: pathlib.Path,
    option_name: str,
) -> None:
    """Collect validates models against --models-dir and forwards --models_dir to pytest."""
    models_dir = _create_custom_models_dir(tmp_path)
    args = cli.get_arguments(
        [
            "collect",
            "--models=custom-model",
            "--dataset=assist",
            f"{option_name}={models_dir}",
        ]
    )
    tasks = collect_cmd.build_tasks(args)
    assert len(tasks) == 1
    assert f"--models_dir={models_dir}" in tasks[0].command


def test_collect_rejects_model_not_in_custom_models_dir(
    tmp_path: pathlib.Path,
) -> None:
    """Collect fails when the model exists in default models/ but not in --models-dir."""
    models_dir = _create_custom_models_dir(tmp_path)
    args = cli.get_arguments(
        [
            "collect",
            "--models=assistant",
            "--dataset=assist",
            f"--models-dir={models_dir}",
        ]
    )
    with pytest.raises(ValueError) as exc_info:
        collect_cmd.build_tasks(args)
    error_message = str(exc_info.value)
    assert str(models_dir) in error_message
    assert "did not contain model_id" in error_message
    assert "assistant" in error_message


def test_collect_omits_models_dir_flag_by_default() -> None:
    """Collect does not emit --models_dir when not explicitly provided."""
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop(MODELS_DIR_ENV, None)
        args = cli.get_arguments(
            [
                "collect",
                "--models=assistant",
                "--dataset=assist",
            ]
        )
        tasks = collect_cmd.build_tasks(args)
    assert len(tasks) == 1
    assert all(not part.startswith("--models_dir=") for part in tasks[0].command)


def test_collect_respects_models_dir_env_without_forwarding_flag(
    tmp_path: pathlib.Path,
) -> None:
    """Collect validates via MODELS_DIR env var without injecting --models_dir."""
    models_dir = _create_custom_models_dir(tmp_path)
    with patch.dict(os.environ, {MODELS_DIR_ENV: str(models_dir)}, clear=False):
        args = cli.get_arguments(
            [
                "collect",
                "--models=custom-model",
                "--dataset=assist",
            ]
        )
        tasks = collect_cmd.build_tasks(args)
    assert len(tasks) == 1
    assert all(not part.startswith("--models_dir=") for part in tasks[0].command)
