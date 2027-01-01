"""Test for running the assist eval end to end command."""

import pathlib
import tempfile

from syrupy import SnapshotAssertion

from . import run_cmd


def test_assist(snapshot: SnapshotAssertion) -> None:
    """Run the assist eval."""
    with tempfile.TemporaryDirectory() as tmpdir:
        run_cmd(
            [
                "pytest",
                "home_assistant_datasets/tool/collect",
                "--models=assistant",
                "--dataset=./datasets/assist",
                f"--model_output_dir={tmpdir}",
                "--categories=light",
                "--count=1",
                # Arbitrarily chosen eval questions (covering pass and fail cases) to keep the test fast
                "-k",
                "kitchen_light_off or shut_off_the_upstairs_lights_please or turn_off_the_light",
            ]
        )
        # Ensure the scrape succeeded before proceeding
        assert (pathlib.Path(tmpdir) / "assistant" / "_scrape_context.yaml").exists()

        run_cmd(
            [
                "pytest",
                "home_assistant_datasets/tool/eval",
                f"--model_output_dir={tmpdir}",
                "-p",
                "no:homeassistant",  # Disabled to speed up tests
            ]
        )
        output_files = sorted(list(pathlib.Path(tmpdir).glob("*.*")))
        assert [output.name for output in output_files] == snapshot
        for output in output_files:
            assert (output.name, output.read_text()) == snapshot
