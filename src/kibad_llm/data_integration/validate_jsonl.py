"""Validate JSONL files against an importable Pydantic model."""

import argparse
from collections.abc import Iterator
import json
from lzma import LZMAError
from pathlib import Path
from pkgutil import resolve_name
import reprlib
import sys
from tarfile import TarError
from zipfile import BadZipFile

from pydantic import BaseModel, ValidationError

from kibad_llm.dataset.compression import open_text

_MISSING = object()


def _load_model(name: str) -> type[BaseModel]:
    """Resolve the CLI model once, before opening any files."""
    try:
        model = resolve_name(name)
    except (ImportError, AttributeError, ValueError) as error:
        raise argparse.ArgumentTypeError(f"cannot import {name!r}: {error}") from error
    if not isinstance(model, type) or not issubclass(model, BaseModel) or model is BaseModel:
        raise argparse.ArgumentTypeError(f"{name!r} must be a Pydantic BaseModel subclass")
    return model


def _lookup(record: object, path: str) -> object:
    """Follow dot-separated object keys, distinguishing a missing path from JSON null."""
    for key in path.split("."):
        if not isinstance(record, dict) or key not in record:
            return _MISSING
        record = record[key]
    return record


def _field_errors(error: ValidationError, data_path: str | None) -> Iterator[str]:
    """Show locations in the original record without dumping whole rows or enum lists."""
    for issue in error.errors(include_url=False):
        field = data_path or ""
        for key in issue["loc"]:
            if isinstance(key, int):
                field += f"[{key}]"
            else:
                field += f".{key}" if field else key
        field = field or "<root>"
        if issue["type"] == "missing":
            yield f"{field}: missing required field"
        elif issue["type"] == "json_invalid":
            yield f"{field}: {issue['msg']}"
        else:
            value = issue["input"]
            display = repr(value) if isinstance(value, str) else reprlib.repr(value)
            message = (
                "is outside the fixed vocabulary" if issue["type"] == "enum" else issue["msg"]
            )
            yield f"{field}: {display} {message}"


def iter_validation_errors(
    path: Path,
    model: type[BaseModel],
    *,
    data_path: str | None = None,
    id_path: str | None = None,
) -> Iterator[str]:
    """Validate one JSONL file, reading each line independently.

    Args:
        path: Plain or compressed JSONL file.
        model: Pydantic model for the selected JSON value. Field names are accepted
            alongside the model's aliases.
        data_path: Dot-separated keys selecting the value to validate, or the whole
            record when omitted.
        id_path: Dot-separated keys selecting a nonblank string or integer ID from
            the original record. Omit to skip ID lookup and duplicate detection.

    Yields:
        One diagnostic per error, including file, line and available record context.
    """
    lookup_needed = data_path is not None or id_path is not None
    seen: set[str | int] = set()
    number = 0
    with open_text(path) as source:
        for number, line in enumerate(source, start=1):
            location = f"{path}:{number}"
            try:
                record = json.loads(line) if lookup_needed else None
            except ValueError as error:
                yield f"{location} invalid JSON: {error}"
                continue

            if id_path is not None:
                record_id = _lookup(record, id_path)
                if record_id is _MISSING:
                    yield f"{location} {id_path}: missing ID"
                elif (isinstance(record_id, str) and record_id.strip()) or (
                    isinstance(record_id, int) and not isinstance(record_id, bool)
                ):
                    if record_id in seen:
                        yield f"{location} duplicate {id_path} {record_id!r}"
                    seen.add(record_id)
                    location += f" [{record_id}]"
                else:
                    yield f"{location} {id_path}: expected a nonblank string or integer ID"

            if data_path is not None:
                data = _lookup(record, data_path)
                if data is _MISSING:
                    yield f"{location} {data_path}: missing data"
                    continue
                # Keep JSON-mode validation for strict dates and enums in the selected value.
                line = json.dumps(data)

            try:
                model.model_validate_json(line, by_name=True)
            except ValidationError as error:
                for message in _field_errors(error, data_path):
                    yield f"{location} {message}"

    if not number:
        yield f"{path} empty JSONL file"


def main(argv: list[str] | None = None) -> int:
    """Validate one or more files without modifying them.

    Args:
        argv: Command-line arguments, defaulting to the process arguments.

    Returns:
        Zero if all files pass, one otherwise.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="JSONL files to validate")
    parser.add_argument(
        "--model", type=_load_model, required=True, help="Dotted import path of a Pydantic model"
    )
    parser.add_argument(
        "--data-path", help="Dot-separated keys from the record root (default: whole record)"
    )
    parser.add_argument(
        "--id-path", help="Dot-separated keys from the record root for unique IDs per file"
    )
    args = parser.parse_args(argv)
    failed = False
    for path in args.files:
        try:
            for error in iter_validation_errors(
                path, args.model, data_path=args.data_path, id_path=args.id_path
            ):
                print(error, file=sys.stderr)
                failed = True
        except (OSError, EOFError, ValueError, BadZipFile, TarError, LZMAError) as error:
            print(f"{path}: {error}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
