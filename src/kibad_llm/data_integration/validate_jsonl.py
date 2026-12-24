"""Validate complete JSONL records or nested values with Pydantic.

Functions:
    iter_validation_errors: Yield errors for one file, optionally checking for duplicate IDs.
    main: Validate files from the command line and report errors on standard error.
"""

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
    """Resolve the model before opening any input files.

    Args:
        name: Import path supplied via `--model`.

    Returns:
        The Pydantic model class used to validate each selected value.

    Raises:
        argparse.ArgumentTypeError: The name cannot be resolved or does not identify a
            subclass of `pydantic.BaseModel`.
    """
    try:
        model = resolve_name(name)
    except (ImportError, AttributeError, ValueError) as error:
        raise argparse.ArgumentTypeError(f"cannot import {name!r}: {error}") from error
    if not isinstance(model, type) or not issubclass(model, BaseModel) or model is BaseModel:
        raise argparse.ArgumentTypeError(f"{name!r} must be a Pydantic BaseModel subclass")
    return model


def _lookup(record: object, path: str) -> object:
    """Follow object keys from the root of a JSON record.

    Args:
        record: Decoded JSON value for one line.
        path: Dot-separated keys such as `metadata.document.id`.

    Returns:
        The value at `path`, including `None` for JSON `null`, or `_MISSING` if lookup fails.
    """
    for key in path.split("."):
        if not isinstance(record, dict) or key not in record:
            return _MISSING
        record = record[key]
    return record


def _field_errors(error: ValidationError, data_path: str | None) -> Iterator[str]:
    """Format Pydantic errors relative to the original record.

    Omit the parent record for missing fields and the list of choices for enum errors.

    Args:
        error: Validation failure for the selected value.
        data_path: Path to that value, or `None` for a complete record.

    Yields:
        One message per issue with the full field path, such as `structured.habitat[0]`.
    """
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

    Both paths start at the record root. A missing path is an error. The model
    determines whether the selected value may be `null`. An empty file produces
    one error. A valid file produces no messages.

    Args:
        path: Plain or compressed JSONL file.
        model: Pydantic model class for the selected value. Validation accepts field
            names alongside the model's aliases.

    Keyword Args:
        data_path: Dot-separated keys selecting the value to validate. Omit to
            validate the entire record.
        id_path: Dot-separated keys selecting a nonblank string or integer ID.
            Omit to skip ID lookup and duplicate detection within the file.

    Yields:
        One message per error with the file path, line number and ID when available.

    Examples:
        Check each prediction's `structured` object and identify errors by PDF filename.

        ```python
        from pathlib import Path

        from kibad_llm.data_integration.validate_jsonl import iter_validation_errors
        from kibad_llm.schema.types import EcosystemStudyFeaturesCoreFields

        for error in iter_validation_errors(
            Path("predictions.jsonl"),
            EcosystemStudyFeaturesCoreFields,
            data_path="structured",
            id_path="file_name",
        ):
            print(error)
        ```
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
        argv: Command-line arguments without the program name. Defaults to the
            arguments passed to the process.

    Returns:
        Zero if every file passes, or one if any file fails validation or cannot be read.

    Raises:
        SystemExit: The argument parser displays help or rejects an argument.
    """
    parser = argparse.ArgumentParser(
        description="Validate JSONL files against an importable Pydantic model."
    )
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
