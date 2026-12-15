"""Check Faktencheck gold JSONL files against the core or full annotation schema."""

import argparse
from collections.abc import Iterator
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator

from kibad_llm.dataset.compression import open_text
from kibad_llm.schema.types import (
    EcosystemStudyFeaturesAll,
    EcosystemStudyFeaturesCoreFields,
    SoilNameEnum,
)


def _gold_validator(schema_name: str) -> Draft202012Validator:
    """Use the extraction schema with the Fragenkatalog's extensible soil names."""
    if schema_name == "core":
        schema = EcosystemStudyFeaturesCoreFields.model_json_schema(by_alias=False)
    else:
        schema = EcosystemStudyFeaturesAll.model_json_schema(by_alias=False)
        # Only soil.name combines an enum in the model with free text in the gold data.
        del schema["$defs"][SoilNameEnum.__name__]["enum"]
    return Draft202012Validator(schema)


def _errors(path: Path, validator: Draft202012Validator) -> Iterator[str]:
    """Report each bad line or field without losing later rows to an earlier error."""
    seen: set[str] = set()
    number = 0
    with open_text(path) as source:
        for number, line in enumerate(source, start=1):
            location = f"{path}:{number}"
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                yield f"{location} invalid JSON at column {error.colno}: {error.msg}"
                continue
            if not isinstance(row, dict):
                yield f"{location} expected a JSON object"
                continue

            doc_id = row.pop("zotitem_ptr_id", None)
            if not isinstance(doc_id, str) or not doc_id.strip():
                yield f"{location} expected a nonempty string for zotitem_ptr_id"
            elif doc_id in seen:
                yield f"{location} duplicate zotitem_ptr_id {doc_id!r}"
            else:
                seen.add(doc_id)

            for error in validator.iter_errors(row):
                # Non-string enum inputs already get a type error at the same path.
                if error.validator == "enum" and not isinstance(error.instance, str):
                    continue
                # Nullable enums wrap the enum error in an anyOf with null.
                if error.validator == "enum" or any(e.validator == "enum" for e in error.context):
                    message = f"{error.instance!r} is outside the fixed vocabulary"
                else:
                    message = error.message
                yield f"{location} {doc_id} {error.json_path}: {message}"
    if not number:
        yield f"{path} empty gold file"


def main(argv: list[str] | None = None) -> int:
    """Validate all requested files and return a nonzero exit status on any error.

    Args:
        argv: Command-line arguments, defaulting to the process arguments.

    Returns:
        Zero if all files pass, one otherwise.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="Gold JSONL files to validate")
    parser.add_argument(
        "--schema",
        choices=("core", "all"),
        default="core",
        help="Faktencheck schema (default: core)",
    )
    args = parser.parse_args(argv)

    validator = _gold_validator(args.schema)
    failed = False
    for path in args.files:
        try:
            for error in _errors(path, validator):
                print(error, file=sys.stderr)
                failed = True
        except (OSError, UnicodeDecodeError) as error:
            print(f"{path}: {error}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
