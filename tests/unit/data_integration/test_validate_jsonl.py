"""Tests for validating JSONL files against Pydantic models."""

from datetime import date
import gzip
import json
from pathlib import Path

from pydantic import BaseModel, RootModel
import pytest

from kibad_llm.config import INTERIM_DATA_DIR
from kibad_llm.data_integration.validate_jsonl import iter_validation_errors, main
from kibad_llm.schema.reference import FaktencheckCoreReference

REFERENCE_DIR = INTERIM_DATA_DIR / "faktencheck-db"
CORE_MODEL = "kibad_llm.schema.reference.FaktencheckCoreReference"
CORE = {
    "zotitem_ptr_id": "A",
    "habitat": [],
    "taxa": [],
    "biodiversity_level": [],
    "ecosystem_type": [],
}


class Observation(BaseModel, strict=True, extra="forbid"):
    """Strict dates accept ISO strings in JSON and require date instances in Python."""

    dates: list[date]


def test_reference_files() -> None:
    """Check all stored records, allowing IDs to recur across separate files."""
    core = REFERENCE_DIR / "faktenscheck_core_corrected.jsonl"
    export = REFERENCE_DIR / "faktencheck-db-converted_2025-11-05.jsonl"
    normalized = export.with_stem(f"{export.stem}_scientific_name_normalized")
    args = ["--id-path", "zotitem_ptr_id", "--model"]
    assert main([*args, CORE_MODEL, str(core)]) == 0
    model = "kibad_llm.schema.reference.FaktencheckReference"
    assert main([*args, model, str(export), str(normalized)]) == 0


def test_reports_all_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Keep the paper ID and nested paths while continuing past bad lines and files."""
    first = tmp_path / "first.jsonl"
    row = {**CORE, "habitat": "Wald", "taxa": [{"species_group": "Säuger"}]}
    first.write_text("bad json\n" + json.dumps(row), encoding="utf-8")
    second = tmp_path / "second.jsonl"
    ecosystem = {"category": "VI Weitere", "term": "unknown"}
    second.write_text(json.dumps({**CORE, "ecosystem_type": [ecosystem]}), encoding="utf-8")

    args = ["--model", CORE_MODEL, "--id-path", "zotitem_ptr_id"]
    assert main([*args, str(first), str(second)]) == 1
    errors = capsys.readouterr().err
    assert "first.jsonl:1 invalid JSON" in errors
    assert "first.jsonl:2 [A] habitat: 'Wald'" in errors
    assert "first.jsonl:2 [A] taxa[0].species_group: 'Säuger'" in errors
    assert "second.jsonl:1 [A] ecosystem_type[0].term: 'unknown'" in errors


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "empty"),
        ("[]", "<root>"),
        (json.dumps({**CORE, "zotitem_ptr_id": " "}), "zotitem_ptr_id"),
        (json.dumps({k: v for k, v in CORE.items() if k != "habitat"}), "habitat"),
        (json.dumps({**CORE, "biodiversity_level": None}), "biodiversity_level"),
        (json.dumps({**CORE, "habtiat": []}), "habtiat"),
        (json.dumps({**CORE, "ecosystem_type": [{"term": None}]}), "ecosystem_type[0].category"),
        (
            json.dumps({**CORE, "ecosystem_type": [{"category": "VI Weitere", "term": None}] * 2}),
            "duplicate ecosystem",
        ),
    ],
)
def test_invalid_file(content: str, message: str, tmp_path: Path) -> None:
    """Each violation produces an error and leaves the input intact."""
    path = tmp_path / "gold.jsonl"
    path.write_text(content, encoding="utf-8")
    errors = list(iter_validation_errors(path, FaktencheckCoreReference))
    assert any(message in error for error in errors)
    assert path.read_text(encoding="utf-8") == content


def test_stored_predictions(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Validate stored field names even when the extraction model has German aliases."""
    path = tmp_path / "predictions.jsonl"
    path.write_text(
        '{"file_name":"A.pdf","structured":{"habitat":["Wald"]}}\n'
        '{"file_name":"B.pdf","structured":{"habitat":["Forest"]}}\n'
        '{"file_name":"C.pdf","structured":{"Lebensräume":["Wald"]}}\n',
        encoding="utf-8",
    )
    model = "kibad_llm.schema.types.EcosystemStudyFeaturesCoreFields"
    args = ["--model", model, "--data-path", "structured", "--id-path", "file_name"]
    assert main([*args, str(path)]) == 1
    errors = capsys.readouterr().err.splitlines()
    assert len(errors) == 1
    assert "predictions.jsonl:2 [B.pdf] structured.habitat[0]: 'Forest'" in errors[0]


def test_nested_data_and_id(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Both paths start at the JSON record, and the selected data retains JSON semantics."""
    path = tmp_path / "predictions.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as file:
        for key, value in [(0, "2024-01-01"), (1, "bad"), (0, "2024-01-02")]:
            row = {"meta": {"id": key}, "result": {"structured": {"dates": [value]}}}
            file.write(json.dumps(row) + "\n")

    args = ["--model", f"{__name__}.Observation", "--data-path", "result.structured"]
    assert main([*args, "--id-path", "meta.id", str(path)]) == 1
    errors = capsys.readouterr().err.splitlines()
    assert len(errors) == 2
    assert ":2 [1] result.structured.dates[0]" in errors[0]
    assert ":3 duplicate meta.id 0" in errors[1]


def test_optional_id(tmp_path: Path) -> None:
    """Duplicates only matter when ID checking is enabled, and the model sees the ID."""
    path = tmp_path / "labels.jsonl"
    path.write_text("\n".join([json.dumps(CORE)] * 2), encoding="utf-8")
    assert not list(iter_validation_errors(path, FaktencheckCoreReference))
    errors = list(iter_validation_errors(path, FaktencheckCoreReference, id_path="zotitem_ptr_id"))
    assert len(errors) == 1 and "duplicate" in errors[0]


def test_missing_paths_and_null(tmp_path: Path) -> None:
    """A missing path is an error even if the model accepts an explicit null."""
    path = tmp_path / "records.jsonl"
    path.write_text('{"id": 1, "data": null}\n{"id": 2}\n{"data": null}\n', encoding="utf-8")
    errors = list(
        iter_validation_errors(path, RootModel[int | None], data_path="data", id_path="id")
    )
    assert len(errors) == 2
    assert ":2 [2] data: missing" in errors[0]
    assert ":3 id: missing" in errors[1]


def test_invalid_ids(tmp_path: Path) -> None:
    """Unusable IDs cannot mask data errors or interrupt validation."""
    path = tmp_path / "records.jsonl"
    invalid_ids: list[object] = [None, " ", [], False]
    records = [{"id": key, "data": "bad"} for key in invalid_ids]
    path.write_text("\n".join(map(json.dumps, records)), encoding="utf-8")
    errors = list(iter_validation_errors(path, Observation, data_path="data", id_path="id"))
    assert sum(" id:" in error for error in errors) == len(records)
    assert sum(" data:" in error for error in errors) == len(records)


def test_damaged_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """An incomplete compressed file does not prevent validation of later files."""
    damaged = tmp_path / "truncated.jsonl.gz"
    damaged.write_bytes(gzip.compress(json.dumps(CORE).encode())[:-4])
    other = tmp_path / "other.jsonl"
    other.write_text("{}", encoding="utf-8")
    assert main(["--model", CORE_MODEL, str(damaged), str(other)]) == 1
    errors = capsys.readouterr().err
    assert "truncated.jsonl.gz" in errors
    assert "other.jsonl:1 habitat: missing" in errors


@pytest.mark.parametrize("model", ["builtins.str", "json.loads", "pydantic.NoSuchModel"])
def test_invalid_model(model: str, capsys: pytest.CaptureFixture[str]) -> None:
    """Reject unknown names and non-model objects before opening input files."""
    with pytest.raises(SystemExit) as exc:
        main(["--model", model, "unused.jsonl"])
    assert exc.value.code == 2
    assert "--model" in capsys.readouterr().err
