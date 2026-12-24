"""Check stored references against their documented formats and extraction vocabularies."""

import json

from jsonschema import Draft202012Validator
from pydantic import ValidationError
import pytest

from kibad_llm.config import INTERIM_DATA_DIR
from kibad_llm.schema.reference import (
    FaktencheckCoreReference,
    FaktencheckReference,
    ReferencePaper,
)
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
            fields = paper.model_dump(mode="json", exclude={"zotitem_ptr_id"})
            # The extraction schema represents empty annotations with lists.
            validator.validate(
                {key: [] if value is None else value for key, value in fields.items()}
            )


def _check_annotation_fields(model: type[ReferencePaper], row: dict[str, object]) -> None:
    """Both reference formats require the four keys and accept either empty representation."""
    validator = Draft202012Validator(model.model_json_schema())
    empty_values: tuple[None, list[object]] = (None, [])
    for key in EcosystemStudyFeaturesCoreFields.model_fields:
        for empty in empty_values:
            record = {**row, key: empty}
            validator.validate(record)
            paper = model.model_validate_json(json.dumps(record))
            assert getattr(paper, key) == empty

        missing = {k: v for k, v in row.items() if k != key}
        for invalid in (missing, {**row, key: "Wald"}):
            assert not validator.is_valid(invalid)
            with pytest.raises(ValidationError):
                model.model_validate_json(json.dumps(invalid))


def test_core_schema() -> None:
    """The core schema requires a paper ID and unique ecosystem entries."""
    schema = FaktencheckCoreReference.model_json_schema()
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    ecosystem = {"category": "VI Weitere", "term": None}
    row: dict[str, object] = {
        "zotitem_ptr_id": "A",
        "habitat": ["Wald"],
        "taxa": [{"species_group": "Säugetiere"}],
        "biodiversity_level": [],
        "ecosystem_type": [ecosystem],
    }
    assert validator.is_valid(row)
    assert not validator.is_valid({**row, "ecosystem_type": [ecosystem, ecosystem]})
    assert set(schema["required"]) == row.keys()
    _check_annotation_fields(FaktencheckCoreReference, row)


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
    _check_annotation_fields(FaktencheckReference, row)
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
