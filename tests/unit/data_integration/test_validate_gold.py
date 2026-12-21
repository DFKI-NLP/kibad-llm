"""Tests for the read-only Faktencheck reference validator."""

import json
from pathlib import Path

import pytest

from kibad_llm.config import INTERIM_DATA_DIR
from kibad_llm.data_integration.validate_gold import main

REFERENCE_DIR = INTERIM_DATA_DIR / "faktencheck-db"
CORE = {
    "zotitem_ptr_id": "A",
    "habitat": [],
    "taxa": [],
    "biodiversity_level": [],
    "ecosystem_type": [],
}


def test_reference_files() -> None:
    """Check all stored records, allowing IDs to recur across separate files."""
    assert main([str(REFERENCE_DIR / "faktenscheck_core_corrected.jsonl")]) == 0
    export = REFERENCE_DIR / "faktencheck-db-converted_2025-11-05.jsonl"
    normalized = export.with_stem(f"{export.stem}_scientific_name_normalized")
    assert main(["--schema", "all", str(export), str(normalized)]) == 0


def test_reports_all_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Keep the paper ID and nested paths while continuing past bad lines and files."""
    first = tmp_path / "first.jsonl"
    row = {**CORE, "habitat": "Wald", "taxa": [{"species_group": "Säuger"}]}
    first.write_text("bad json\n" + json.dumps(row), encoding="utf-8")
    second = tmp_path / "second.jsonl"
    ecosystem = {"category": "VI Weitere", "term": "unknown"}
    second.write_text(json.dumps({**CORE, "ecosystem_type": [ecosystem]}), encoding="utf-8")

    assert main([str(first), str(second)]) == 1
    errors = capsys.readouterr().err
    assert "first.jsonl:1 invalid JSON" in errors
    assert "first.jsonl:2 A $.habitat: 'Wald'" in errors
    assert "first.jsonl:2 A $.taxa[0].species_group: 'Säuger'" in errors
    assert "second.jsonl:1 A $.ecosystem_type[0].term: 'unknown'" in errors


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "empty gold file"),
        ("[]", "expected a JSON object"),
        (json.dumps({**CORE, "zotitem_ptr_id": " "}), "$.zotitem_ptr_id"),
        (json.dumps({k: v for k, v in CORE.items() if k != "habitat"}), "$.habitat"),
        (json.dumps({**CORE, "biodiversity_level": None}), "$.biodiversity_level"),
        (json.dumps({**CORE, "habtiat": []}), "$.habtiat"),
        (json.dumps({**CORE, "ecosystem_type": [{"term": None}]}), "$.ecosystem_type[0].category"),
        (
            json.dumps({**CORE, "ecosystem_type": [{"category": "VI Weitere", "term": None}] * 2}),
            "duplicate ecosystem",
        ),
        ("\n".join([json.dumps(CORE)] * 2), "duplicate zotitem_ptr_id"),
    ],
)
def test_invalid_file(
    content: str, message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each violation independently fails validation and leaves the input intact."""
    path = tmp_path / "gold.jsonl"
    path.write_text(content, encoding="utf-8")
    assert main([str(path)]) == 1
    assert message in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == content
