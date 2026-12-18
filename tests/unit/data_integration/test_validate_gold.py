"""Regression tests for the Faktencheck gold files and their validation command."""

import json
from pathlib import Path

import pytest

from kibad_llm.config import INTERIM_DATA_DIR
from kibad_llm.data_integration.validate_gold import main


def test_corrected_core_gold() -> None:
    """Keep the corrected development set complete, valid and free of duplicate ecosystems."""
    path = INTERIM_DATA_DIR / "faktencheck-db" / "faktenscheck_core_corrected.jsonl"
    assert main([str(path)]) == 0
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 100
    core_fields = {"habitat", "biodiversity_level", "ecosystem_type", "taxa"}
    for row in rows:
        assert core_fields <= row.keys(), row["zotitem_ptr_id"]
        ecosystems = row["ecosystem_type"]
        assert all(ecosystems.count(item) == 1 for item in ecosystems), row["zotitem_ptr_id"]
    assert sum(row[field] == [] for row in rows for field in core_fields) == 57


def test_reports_all_errors_with_context(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check multiple fields, optional enums, malformed JSON and subsequent files."""
    first = tmp_path / "first.jsonl"
    first.write_text(
        '{"zotitem_ptr_id":"A","habitat":"Wald","biodiversity_level":null}\n'
        "bad json\n"
        '{"zotitem_ptr_id":"B","ecosystem_type":[{"category":"VI Weitere","term":"unknown"}]}\n',
        encoding="utf-8",
    )
    second = tmp_path / "second.jsonl"
    second.write_text(
        '{"zotitem_ptr_id":"C","taxa":[{"species_group":"Säuger"}],"habitat":["Forest"]}\n',
        encoding="utf-8",
    )
    assert main([str(first), str(second)]) == 1
    errors = capsys.readouterr().err
    assert "first.jsonl:1 A $.habitat: 'Wald'" in errors
    assert "first.jsonl:1 A $.biodiversity_level:" in errors
    assert "first.jsonl:2 invalid JSON" in errors
    assert "first.jsonl:3 B $.ecosystem_type[0].term: 'unknown'" in errors
    assert "second.jsonl:1 C $.taxa[0].species_group: 'Säuger'" in errors
    assert "second.jsonl:1 C $.habitat[0]: 'Forest'" in errors


def test_extensible_fields(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Allow free text while still checking the type and adjacent fixed categories."""
    path = tmp_path / "gold.jsonl"
    path.write_text(
        '{"zotitem_ptr_id":"A","soil":[{"name":"Local soil"}],"project":"New project",'
        '"ecosystem_type":[{"category":"VI Weitere","term":null,"description":"Free text"}]}\n',
        encoding="utf-8",
    )
    assert main(["--schema", "all", str(path)]) == 0
    path.write_text(
        '{"zotitem_ptr_id":"B","soil":[{"name":5,"depth":"unknown"}]}\n',
        encoding="utf-8",
    )
    assert main(["--schema", "all", str(path)]) == 1
    errors = capsys.readouterr().err
    assert "B $.soil[0].name" in errors
    assert "B $.soil[0].depth: 'unknown'" in errors


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "empty gold file"),
        ("[]", "expected a JSON object"),
        ("{}", "zotitem_ptr_id"),
        ('{"zotitem_ptr_id":"A"}\n{"zotitem_ptr_id":"A"}', "duplicate zotitem_ptr_id"),
        ('{"zotitem_ptr_id":"A","habtiat":[]}', "habtiat"),
        ('{"zotitem_ptr_id":"A","ecosystem_type":[{"term":null}]}', "category"),
    ],
)
def test_invalid_records(
    content: str, message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject invalid JSONL records even when there is no invalid enum."""
    path = tmp_path / "gold.jsonl"
    path.write_text(content, encoding="utf-8")
    assert main([str(path)]) == 1
    assert message in capsys.readouterr().err
