"""Validate Faktencheck reference JSONL files without modifying them."""

import argparse
from collections.abc import Iterator
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator, ValidationError

from kibad_llm.dataset.compression import open_text
from kibad_llm.schema.reference import FaktencheckCoreReference, FaktencheckReference

SCHEMAS = {"core": FaktencheckCoreReference, "all": FaktencheckReference}


def _field_errors(error: ValidationError) -> Iterator[str]:
    """Report the offending field inside a nullable list or object."""
    if error.validator == "anyOf":
        # Nullable fields use anyOf. The null alternative adds no useful diagnostic.
        for cause in error.context:
            if cause.schema != {"type": "null"}:
                yield from _field_errors(cause)
    elif error.validator == "enum":
        # The type check already reports non-string values.
        if isinstance(error.instance, str):
            yield f"{error.json_path}: {error.instance!r} is outside the fixed vocabulary"
    else:
        yield f"{error.json_path}: {error.message}"


def _errors(path: Path, validator: Draft202012Validator) -> Iterator[str]:
    """Check every line and track duplicate document IDs within this file."""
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

            doc_id = row.get("zotitem_ptr_id")
            if isinstance(doc_id, str):
                if doc_id in seen:
                    yield f"{location} duplicate zotitem_ptr_id {doc_id!r}"
                seen.add(doc_id)

            for violation in validator.iter_errors(row):
                for message in _field_errors(violation):
                    yield f"{location} {doc_id} {message}"
    if not number:
        yield f"{path} empty gold file"


def main(argv: list[str] | None = None) -> int:
    """Check one or more reference files and return a nonzero status on errors.

    Args:
        argv: Command-line arguments, defaulting to the process arguments.

    Returns:
        Zero if all files pass, one otherwise.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="Reference JSONL files to validate")
    parser.add_argument(
        "--schema",
        choices=SCHEMAS,
        default="core",
        help="Corrected core labels (default) or all database export fields",
    )
    args = parser.parse_args(argv)

    validator = Draft202012Validator(SCHEMAS[args.schema].model_json_schema(by_alias=False))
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
