"""Integration tests that run the evaluation entry point from the command line."""

import json
from pathlib import Path
import subprocess  # nosec B404
import sys

import pytest

from kibad_llm.config import PROJ_ROOT

FIXTURES = PROJ_ROOT / "tests" / "fixtures"
PREDICTIONS_FILE = FIXTURES / "evaluation" / "predictions.jsonl"
PREDICTION_LOGS = FIXTURES / "dataset" / "load_with_metadata" / "logs"


def _run_evaluate_cli(save_dir: Path, *overrides: str) -> subprocess.CompletedProcess[str]:
    """Run the evaluation command line in a subprocess.

    In contrast to `compose`, this also applies the Hydra sweeper parameters from
    `configs/evaluate.yaml`. It uses a dataset and metric that do not require references.

    Args:
        save_dir: Directory to write the logs to.
        *overrides: Additional Hydra overrides.

    Returns:
        The completed process with captured output.
    """
    return subprocess.run(  # nosec B603
        [
            sys.executable,
            "-m",
            "kibad_llm.evaluate",
            "dataset=predictions_only",
            "metric=prediction_errors",
            f"paths.save_dir={save_dir}",
            *overrides,
        ],
        cwd=PROJ_ROOT,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "override, has_metadata",
    [
        (f"dataset.predictions.file={PREDICTIONS_FILE}", False),
        (f"prediction_logs={PREDICTION_LOGS}", True),
    ],
    ids=["file", "prediction_logs"],
)
def test_evaluate_cli(tmp_path: Path, override: str, has_metadata: bool) -> None:
    """Predictions can be passed on the command line as a file or as log directories."""
    process = _run_evaluate_cli(tmp_path, override)
    assert process.returncode == 0, process.stderr

    (result_file,) = tmp_path.glob("logs/default/evaluate/multiruns/*/0/job_return_value.json")
    result = json.loads(result_file.read_text())
    assert result["type"] == "ErrorCollector"
    # metadata is only available when loading from prediction logs
    assert ("prediction" in result) == has_metadata


def test_evaluate_cli_prediction_logs_without_match(tmp_path: Path) -> None:
    """Wrong `prediction_logs` fail, even if a predictions file is given as well."""
    missing = tmp_path / "missing"
    process = _run_evaluate_cli(
        tmp_path, f"prediction_logs={missing}", f"dataset.predictions.file={PREDICTIONS_FILE}"
    )
    assert process.returncode != 0
    assert f"No directories containing 'job_return_value.json' found in: {missing}" in (
        process.stderr
    )
