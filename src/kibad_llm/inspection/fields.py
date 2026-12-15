"""Determine which nested fields a prediction and a reference can compare."""

from collections.abc import Iterable
from inspect import isabstract
from types import UnionType
from typing import Any, TypeAlias, Union, get_args, get_origin

from pydantic import BaseModel

from kibad_llm.schema import types

# Field names follow the saved JSON keys. Lists share the fields of their items.
Fields: TypeAlias = dict[str, dict[str, Any]]


_LEGACY_CORE = "faktencheck-core-legacy"
PREDICTION_SCHEMA_NAMES = {_LEGACY_CORE} | {
    name
    for name, model in vars(types).items()
    if isinstance(model, type)
    and issubclass(model, types.BaseEcosystemStudyFeatures)
    and model is not types.BaseEcosystemStudyFeatures
    and not isabstract(model)
}


def _collect_model_fields(annotation: Any, fields: Fields) -> None:
    """Merge fields at the same path across list items and union variants."""
    if get_origin(annotation) in (list, UnionType, Union):
        for item in get_args(annotation):
            _collect_model_fields(item, fields)
    elif isinstance(annotation, type) and issubclass(annotation, BaseModel):
        for name, field in annotation.model_fields.items():
            _collect_model_fields(field.annotation, fields.setdefault(name, {}))


def prediction_fields(schema: str) -> Fields:
    """Resolve the fields requested for a final document prediction.

    Args:
        schema: Prediction class name in `kibad_llm.schema.types` or `faktencheck-core-legacy`.

    Returns:
        Nested field names in the saved prediction, including all compound record variants.

    Raises:
        ValueError: If the name does not identify a prediction schema.
    """
    if schema == _LEGACY_CORE:
        # Runs 034 and 035 predate the addition of ecosystem_type.description in #667.
        return {
            "habitat": {},
            "biodiversity_level": {},
            "taxa": {"scientific_name": {}, "german_name": {}, "species_group": {}},
            "ecosystem_type": {"category": {}, "term": {}},
        }
    if schema not in PREDICTION_SCHEMA_NAMES:
        raise ValueError(f"Unknown prediction schema: {schema!r}")
    fields: Fields = {}
    _collect_model_fields(vars(types)[schema], fields)
    return fields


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
