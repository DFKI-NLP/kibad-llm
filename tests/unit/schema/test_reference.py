"""Check stored references against their documented formats and extraction vocabularies."""

import json

from jsonschema import Draft202012Validator
from pydantic import ValidationError
import pytest

from kibad_llm.config import INTERIM_DATA_DIR
from kibad_llm.schema.reference import FaktencheckCoreReference, FaktencheckReference
from kibad_llm.schema.types import EcosystemStudyFeaturesCoreFields

REFERENCE_DIR = INTERIM_DATA_DIR / "faktencheck-db"


def test_core_extraction_compatibility() -> None:
    """Every corrected paper covers all core fields and uses extractable labels."""
    extraction = EcosystemStudyFeaturesCoreFields
    assert FaktencheckCoreReference.model_fields.keys() - {"zotitem_ptr_id"} == set(
        extraction.model_fields
    )
    validator = Draft202012Validator(extraction.model_json_schema(by_alias=False))
    with (REFERENCE_DIR / "faktenscheck_core_corrected.jsonl").open(encoding="utf-8") as source:
        for line in source:
            paper = FaktencheckCoreReference.model_validate_json(line)
            validator.validate(paper.model_dump(mode="json", exclude={"zotitem_ptr_id"}))


def test_core_schema() -> None:
    """The exported JSON Schema also requires explicit lists and unique ecosystems."""
    schema = FaktencheckCoreReference.model_json_schema()
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    ecosystem = {"category": "VI Weitere", "term": None}
    row = {
        "zotitem_ptr_id": "A",
        "habitat": ["Wald"],
        "taxa": [{"species_group": "Säugetiere"}],
        "biodiversity_level": [],
        "ecosystem_type": [ecosystem],
    }
    assert validator.is_valid(row)
    assert not validator.is_valid({**row, "ecosystem_type": [ecosystem, ecosystem]})
    for key in row:
        assert not validator.is_valid({k: v for k, v in row.items() if k != key})


def test_database_schema() -> None:
    """Require every export column and enforce the database cardinalities."""
    schema = FaktencheckReference.model_json_schema()
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    taxon = {
        "species_group": "Säugetiere",
        "german_name": "Luchs",
        "scientific_name": "Lynx lynx",
        "collective_term": False,
    }
    row: dict[str, object] = dict.fromkeys(FaktencheckReference.model_fields)
    row.update(
        zotitem_ptr_id="A",
        status="abgeschlossen",
        bibtex_author="Author",
        bibtex_title="Study",
        bibtex_type="article",
        bibtex_year="2020",
        direct_driver=[{"category": "Klimawandel", "details": None}],
        transformation_potential="Lebensraumübergreifender Wandlungsprozess",
        measure=["Managementmaßnahme"],
        soil=[{"name": "Local soil", "depth": "Oberboden"}],
        taxa=[{**taxon, "gbif_normalized": {"classification": {"GENUS": "Lynx"}}}],
    )
    assert set(schema["required"]) == row.keys()
    validator.validate(row)
    FaktencheckReference.model_validate_json(json.dumps(row))
    invalid_fields: list[dict[str, object]] = [
        {"start_year": 2020.0},
        {"taxa": [{**taxon, "collective_term": "false"}]},
        {"taxa": [{**taxon, "gbif_normalized": []}]},
        {"transformation_potential": []},
        {"measure": ["unknown"]},
        {"direct_driver": [{"category": "Klimawandel"}]},
        {"soil": [{"name": "Local soil", "depth": "unknown"}]},
        {"ecosystem_type": [{"category": "VI Weitere", "term": None, "description": None}]},
    ]
    for invalid in invalid_fields:
        with pytest.raises(ValidationError):
            FaktencheckReference.model_validate_json(json.dumps({**row, **invalid}))
