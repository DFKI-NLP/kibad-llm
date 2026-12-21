"""Check Faktencheck reference JSONL files and report all invalid records."""

import argparse
from collections.abc import Iterator
import json
from pathlib import Path
import sys

from pydantic import ValidationError

from kibad_llm.dataset.compression import open_text
from kibad_llm.schema.reference import (
    FaktencheckCoreReference,
    FaktencheckReference,
    ReferencePaper,
)

SCHEMAS = {"core": FaktencheckCoreReference, "all": FaktencheckReference}


def _field_errors(error: ValidationError) -> Iterator[str]:
    """Format nested field paths, omitting long enum lists and complete rows for missing keys."""
    for issue in error.errors(include_url=False):
        field = "$" + "".join(
            f"[{key}]" if isinstance(key, int) else f".{key}" for key in issue["loc"]
        )
        if issue["type"] == "missing":
            yield f"{field}: missing required field"
        elif issue["type"] == "enum":
            yield f"{field}: {issue['input']!r} is outside the fixed vocabulary"
        else:
            yield f"{field}: {issue['input']!r} {issue['msg']}"


def _errors(path: Path, model: type[ReferencePaper]) -> Iterator[str]:
    """Report each invalid field and duplicate Zotero ID in one file."""
    seen: set[str] = set()
    number = 0
    with open_text(path) as source:
        for number, line in enumerate(source, start=1):
            location = f"{path}:{number}"
            doc_id: str | None
            try:
                doc_id = model.model_validate_json(line).zotitem_ptr_id
            except ValidationError as error:
                # A failed validation has no model from which to read the paper ID.
                try:
                    row = json.loads(line)
                except ValueError as invalid:
                    yield f"{location} invalid JSON: {invalid}"
                    continue
                if not isinstance(row, dict):
                    yield f"{location} expected a JSON object"
                    continue
                key = row.get("zotitem_ptr_id")
                doc_id = key if isinstance(key, str) else None
                context = f"{location} {doc_id}" if doc_id else location
                for message in _field_errors(error):
                    yield f"{context} {message}"

            if doc_id:
                if doc_id in seen:
                    yield f"{location} duplicate zotitem_ptr_id {doc_id!r}"
                seen.add(doc_id)
    if not number:
        yield f"{path} empty gold file"


def main(argv: list[str] | None = None) -> int:
    """Validate one or more files without modifying them.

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
    failed = False
    for path in args.files:
        try:
            for error in _errors(path, SCHEMAS[args.schema]):
                print(error, file=sys.stderr)
                failed = True
        except (OSError, UnicodeDecodeError) as error:
            print(f"{path}: {error}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
