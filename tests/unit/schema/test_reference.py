"""Check the Faktencheck reference schemas and their core annotation fields."""

import json

from jsonschema import Draft202012Validator
from pydantic import ValidationError
import pytest

from kibad_llm.schema.reference import (
    FaktencheckCoreReference,
    FaktencheckReference,
    ReferencePaper,
)


def _check_annotation_fields(model: type[ReferencePaper], row: dict[str, object]) -> None:
    """Both reference formats require the four keys and accept either empty representation."""
    validator = Draft202012Validator(model.model_json_schema())
    empty_values: tuple[None, list[object]] = (None, [])
    for key, label in (
        ("biodiversity_level", "Artenvielfalt"),
        ("ecosystem_type", "VI Weitere"),
        ("habitat", "Wald"),
        ("taxa", "Säugetiere"),
    ):
        for empty in empty_values:
            record = {**row, key: empty}
            validator.validate(record)
            paper = model.model_validate_json(json.dumps(record))
            assert getattr(paper, key) == empty

        missing = {k: v for k, v in row.items() if k != key}
        for invalid in (missing, {**row, key: label}):
            assert not validator.is_valid(invalid)
            with pytest.raises(ValidationError):
                model.model_validate_json(json.dumps(invalid))


def test_core_schema() -> None:
    """Core references require the paper ID and all four annotation fields."""
    schema = FaktencheckCoreReference.model_json_schema()
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    row: dict[str, object] = {
        "zotitem_ptr_id": "A",
        "habitat": ["Wald"],
        "taxa": [{"species_group": "Säugetiere"}],
        "biodiversity_level": [],
        "ecosystem_type": [{"category": "VI Weitere", "term": None}],
    }
    assert validator.is_valid(row)
    assert set(schema["required"]) == row.keys()
    _check_annotation_fields(FaktencheckCoreReference, row)


def test_database_schema() -> None:
    """Require all export keys, a single project or null, and the details key for each driver."""
    fields = FaktencheckReference.model_fields
    assert all(field.is_required() for field in fields.values())
    row: dict[str, object] = dict.fromkeys(fields)
    row.update(
        zotitem_ptr_id="A",
        status="abgeschlossen",
        bibtex_author="Author",
        bibtex_title="Study",
        bibtex_type="article",
        bibtex_year="2020",
    )
    _check_annotation_fields(FaktencheckReference, row)

    with pytest.raises(ValidationError, match="project"):
        FaktencheckReference.model_validate_json(json.dumps({**row, "project": ["KiBAd"]}))

    driver = {"category": "Klimawandel"}
    with pytest.raises(ValidationError, match="details"):
        FaktencheckReference.model_validate_json(json.dumps({**row, "direct_driver": [driver]}))
