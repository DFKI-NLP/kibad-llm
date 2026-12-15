"""Determine which nested fields a prediction and a reference can compare."""

from collections.abc import Iterable
from typing import Any, TypeAlias, get_args, get_origin

from pydantic import BaseModel

from kibad_llm.schema import types

# Field names follow the saved JSON keys. Lists share the fields of their items.
Fields: TypeAlias = dict[str, dict[str, Any]]


def _model_fields(model: type[BaseModel]) -> Fields:
    """Read the fields of a prediction model, including its compound records."""
    fields: Fields = {}
    for name, field in model.model_fields.items():
        annotation = field.annotation
        if get_origin(annotation) is list:
            (annotation,) = get_args(annotation)
        fields[name] = (
            _model_fields(annotation)
            if isinstance(annotation, type) and issubclass(annotation, BaseModel)
            else {}
        )
    return fields


PREDICTION_SCHEMAS: dict[str, Fields] = {
    "faktencheck-core": _model_fields(types.EcosystemStudyFeaturesCoreFields),
    # Runs 034 and 035 predate the addition of ecosystem_type.description in #667.
    "faktencheck-core-legacy": {
        "habitat": {},
        "biodiversity_level": {},
        "taxa": {"scientific_name": {}, "german_name": {}, "species_group": {}},
        "ecosystem_type": {"category": {}, "term": {}},
    },
    "faktencheck-all": _model_fields(types.EcosystemStudyFeaturesAll),
    "faktencheck-environment": _model_fields(types.EcosystemStudyFeaturesEnvironment),
    "faktencheck-spatial": _model_fields(types.EcosystemStudyFeaturesSpatial),
    "faktencheck-temporal": _model_fields(types.EcosystemStudyFeaturesTemporal),
    "faktencheck-study": _model_fields(types.EcosystemStudyFeaturesStudy),
    "faktencheck-biodiversity": _model_fields(types.EcosystemStudyFeaturesBiodiversity),
    "faktencheck-drivers": _model_fields(types.EcosystemStudyFeaturesDrivers),
    "faktencheck-measures": _model_fields(types.EcosystemStudyFeaturesMeasures),
    "organism-trends": _model_fields(types.EcosystemStudyOrganismTrendsV1),
}


def annotated_fields(rows: Iterable[dict[str, Any]]) -> Fields:
    """Collect all keys in a JSONL reference, including keys with null or empty values."""
    fields: Fields = {}

    def collect(value: Any, target: Fields) -> None:
        """Combine keys across records and documents without retaining list indices."""
        if isinstance(value, dict):
            for name, child in value.items():
                collect(child, target.setdefault(name, {}))
        elif isinstance(value, list):
            for item in value:
                collect(item, target)

    for row in rows:
        collect(row, fields)
    return fields


def select_fields(value: Any, fields: Fields) -> Any:
    """Keep selected keys in a schema or record, preserving list order and duplicates."""
    if isinstance(value, dict):
        return {k: select_fields(v, fields[k]) for k, v in value.items() if k in fields}
    if isinstance(value, list):
        return [select_fields(item, fields) for item in value]
    return value
