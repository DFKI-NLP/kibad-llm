"""Unit tests for the Hydra resolver registered by the evaluation entry point."""

from pathlib import Path

from omegaconf import OmegaConf
import pytest

# importing from the module registers the resolver
from kibad_llm.evaluate import evaluate  # noqa: F401

FILENAME = "job_return_value.json"


def _resolve(prediction_logs: str | list[str] | None) -> str:
    """Resolve the sweep value for `prediction_logs` like `configs/evaluate.yaml` does.

    Args:
        prediction_logs: Directories to search for prediction logs.

    Returns:
        The resolved sweep value.
    """
    cfg = OmegaConf.create(
        {
            "prediction_logs": prediction_logs,
            "sweep": "${get_directories_with_file:${prediction_logs}," + FILENAME + ",True}",
        }
    )
    return cfg.sweep


def test_get_directories_with_file_resolver_unset() -> None:
    """Unset paths result in a Hydra null value instead of an empty string."""
    assert _resolve(None) == "null"


@pytest.mark.parametrize("as_list", [False, True])
def test_get_directories_with_file_resolver(tmp_path: Path, as_list: bool) -> None:
    """Matching leaf directories are joined to a comma-separated sweep value."""
    for directory in [tmp_path, tmp_path / "0", tmp_path / "1"]:
        directory.mkdir(exist_ok=True)
        (directory / FILENAME).touch()

    paths = [str(tmp_path)] if as_list else str(tmp_path)
    assert _resolve(paths) == f"{tmp_path / '0'},{tmp_path / '1'}"


def test_get_directories_with_file_resolver_no_match(tmp_path: Path) -> None:
    """Paths without any matching directory raise an error that names the path."""
    with pytest.raises(Exception, match=f"No directories containing '{FILENAME}' found in") as e:
        _resolve(str(tmp_path))
    assert str(tmp_path) in str(e.value)
