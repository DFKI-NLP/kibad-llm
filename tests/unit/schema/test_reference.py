"""Check the generated JSON Schemas for Faktencheck reference records."""

import json

from jsonschema import Draft202012Validator
from pydantic import BaseModel
import pytest

from kibad_llm.config import INTERIM_DATA_DIR
from kibad_llm.schema.reference import FaktencheckCoreReference, FaktencheckReference

REFERENCE_DIR = INTERIM_DATA_DIR / "faktencheck-db"


@pytest.mark.parametrize(
    ("model", "filename"),
    [
        (FaktencheckCoreReference, "faktenscheck_core_corrected.jsonl"),
        (FaktencheckReference, "faktencheck-db-converted_2025-11-05.jsonl"),
    ],
)
def test_required_columns(model: type[BaseModel], filename: str) -> None:
    """Require every top-level column, including those whose values may be null."""
    schema = model.model_json_schema(by_alias=False)
    Draft202012Validator.check_schema(schema)
    with (REFERENCE_DIR / filename).open(encoding="utf-8") as source:
        line = next(source)
    row = json.loads(line)
    model.model_validate_json(line, strict=True, by_alias=False, by_name=True)
    assert set(schema["required"]) == row.keys()
    validator = Draft202012Validator(schema)
    assert validator.is_valid(row)
    assert not validator.is_valid({**row, "unexpected": []})
    assert not validator.is_valid({**row, "zotitem_ptr_id": " "})


def test_core_lists() -> None:
    """An empty annotation is explicit, and even a single label needs a list."""
    validator = Draft202012Validator(FaktencheckCoreReference.model_json_schema(by_alias=False))
    row = {"zotitem_ptr_id": "A", "biodiversity_level": [], "ecosystem_type": [], "taxa": []}
    assert not validator.is_valid(row)
    assert validator.is_valid({**row, "habitat": []})
    assert validator.is_valid({**row, "habitat": ["Wald"]})
    ecosystem = {"category": "VI Weitere", "term": None}
    assert validator.is_valid({**row, "habitat": [], "ecosystem_type": [ecosystem]})
    for invalid in (None, "Wald", ["Forest"]):
        assert not validator.is_valid({**row, "habitat": invalid})


def test_database_fields() -> None:
    """Check database cardinalities, controlled measures and optional GBIF metadata."""
    validator = Draft202012Validator(FaktencheckReference.model_json_schema(by_alias=False))
    path = REFERENCE_DIR / "faktencheck-db-converted_2025-11-05.jsonl"
    with path.open(encoding="utf-8") as source:
        row = json.loads(next(source))
    taxon = {
        "german_name": "Luchs",
        "scientific_name": "Lynx lynx",
        "collective_term": False,
        "species_group": "Säugetiere",
    }
    row.update(
        habitat=None,
        direct_driver=[{"category": "Klimawandel", "details": None}],
        transformation_potential="Lebensraumübergreifender Wandlungsprozess",
        measure=["Managementmaßnahme"],
        soil=[{"name": "Local soil", "depth": "Oberboden"}],
        taxa=[taxon],
    )
    assert validator.is_valid(row)
    assert not validator.is_valid({**row, "transformation_potential": []})
    assert not validator.is_valid({**row, "measure": ["unknown"]})
    assert not validator.is_valid({**row, "direct_driver": [{"category": "Klimawandel"}]})
    ecosystem = {"category": "VI Weitere", "description": None, "term": None}
    assert not validator.is_valid({**row, "ecosystem_type": [ecosystem]})
    assert not validator.is_valid({**row, "taxa": [{**taxon, "collective_term": "false"}]})

    taxon["gbif_normalized"] = {"classification": {"GENUS": "Lynx"}}
    assert validator.is_valid(row)
    taxon["gbif_normalized"] = {"diagnostics": {"confidence": 101}}
    assert not validator.is_valid(row)
