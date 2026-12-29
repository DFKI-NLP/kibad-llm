"""Command-line helpers for normalizing values in JSON Lines files.

Functions:
    process_json_lines_file: Normalize values in a JSON Lines file with a normalizer.
    main: Run the command-line interface.

Attributes:
    NORMALIZATION_METHODS: Registered providers keyed by CLI subcommand.
"""

import argparse
from collections.abc import Iterator
from functools import lru_cache
import json
import logging
from pathlib import Path
from typing import Any

from tqdm import tqdm

from . import gbif
from .types import NormalizationMethod, NormalizationResult, Normalizer

logger = logging.getLogger(__name__)

NORMALIZATION_METHODS: dict[str, NormalizationMethod] = {
    "gbif": gbif.METHOD,
}


def _iter_inputs(
    obj: object, parent_keys: list[str], read_key: str
) -> Iterator[tuple[dict[str, Any], list[str]]]:
    """Find input fields in a JSON value, traversing lists at any level.

    Skip missing and null fields and wrap scalar strings in one-item lists.

    Args:
        obj: Decoded JSON value to search.
        parent_keys: Path to the records, or an empty list for the root.
        read_key: Field containing a string or list of strings.

    Yields:
        Each record paired with its list of strings in input order.

    Raises:
        TypeError: If a non-null input is neither a string nor a list of strings.
    """
    if isinstance(obj, list):
        for item in obj:
            yield from _iter_inputs(item, parent_keys, read_key)
    elif isinstance(obj, dict):
        if parent_keys:
            yield from _iter_inputs(obj.get(parent_keys[0]), parent_keys[1:], read_key)
            return
        value = obj.get(read_key)
        if isinstance(value, str):
            yield obj, [value]
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            yield obj, value
        elif value is not None:
            raise TypeError("Values must be a string or a list of strings")


def _iter_saved_results(
    obj: object, parent_keys: list[str], read_key: str, write_key: str, method: str
) -> Iterator[tuple[str, NormalizationResult]]:
    """Pair each input with its saved result in the original order.

    Args:
        obj: Decoded JSON value from the reference file.
        parent_keys: Path to the records, or an empty list for the root.
        read_key: Field containing the original strings.
        write_key: Field containing results grouped by input field and method.
        method: Normalization method whose results to read.

    Yields:
        Each input string and its validated result at `write_key.read_key.method`.

    Raises:
        TypeError: If a non-null input is neither a string nor a list of strings.
        ValueError: If results are missing, invalid or do not correspond one-to-one
            with the inputs.
    """
    result_path = f"{write_key}.{read_key}.{method}"
    for record, values in _iter_inputs(obj, parent_keys, read_key):
        try:
            saved = record[write_key][read_key][method]
        except (KeyError, TypeError) as error:
            raise ValueError(f"Missing result at {result_path}") from error
        results = saved if isinstance(record[read_key], list) else [saved]
        if not isinstance(results, list) or len(results) != len(values):
            raise ValueError(f"Expected one result per input at {result_path}")
        for value, item in zip(values, results, strict=True):
            yield value, NormalizationResult.model_validate(item)


def _load_references(
    path: Path,
    *,
    parent_keys: list[str],
    read_key: str,
    write_key: str,
    method: str,
    encoding: str,
) -> dict[str, NormalizationResult]:
    """Index saved results by exact input string.

    Args:
        path: Normalized JSON Lines file to read.

    Keyword Args:
        parent_keys: Path to the reference records, or an empty list for the root.
        read_key: Field containing the original strings.
        write_key: Field containing results grouped by input field and method.
        method: Normalization method whose results to load.
        encoding: Text encoding of the reference file.

    Returns:
        One saved result per distinct input, including unresolved inputs.

    Raises:
        ValueError: If a line is malformed, a result is missing or invalid, the same
            input has conflicting results, or the file contains no matching inputs.
        OSError: If the file cannot be read.
    """
    references: dict[str, NormalizationResult] = {}
    with path.open(encoding=encoding) as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                for value, result in _iter_saved_results(
                    json.loads(line), parent_keys, read_key, write_key, method
                ):
                    if references.setdefault(value, result) != result:
                        raise ValueError(f"Conflicting results for {value!r}")
            except (TypeError, ValueError) as error:
                raise ValueError(f"{path}:{line_number}: {error}") from error
    if not references:
        field = ".".join([*parent_keys, read_key])
        raise ValueError(f"No reference results found for {field} in {path}")
    logger.info("Loaded %d distinct inputs from %s", len(references), path)
    return references


def _create_normalizer(args: argparse.Namespace) -> Normalizer:
    """Configure the selected CLI method for all input files.

    Args:
        args: Parsed method, provider and file options. Omitting `--reference-parent-keys`
            reuses `--parent-keys`. Passing it without keys selects the root.

    Returns:
        A normalizer that reuses saved results and caches lookups for missing inputs.

    Raises:
        ValueError: If the provider rejects its options or the references are invalid.
        OSError: If the reference file cannot be read.
    """
    method = NORMALIZATION_METHODS[args.method]
    lookup = lru_cache(maxsize=args.cache_size)(method.create_normalizer(args))
    if args.reference_path is None:
        return lookup

    parent_keys = args.reference_parent_keys
    if parent_keys is None:
        parent_keys = args.parent_keys
    references = _load_references(
        args.reference_path,
        parent_keys=parent_keys,
        read_key=args.read_key,
        write_key=args.write_key,
        method=args.method,
        encoding=args.encoding,
    )

    def normalize(name: str) -> NormalizationResult:
        """Look up one input by its exact spelling.

        Args:
            name: Original input string.

        Returns:
            The saved result, even if unresolved, or a provider result for a new input.
        """
        if name in references:
            return references[name]
        return lookup(name)

    return normalize


def process_json_lines_file(
    input_path: Path,
    output_path: Path,
    read_key: str,
    write_key: str,
    normalizer: Normalizer,
    parent_keys: list[str] | None = None,
    encoding: str = "utf-8",
    replace_input: bool = False,
    *,
    method: str,
) -> None:
    """Normalize each distinct input once and write results in input order.

    Missing and null fields are skipped. A list of inputs produces a list of
    results. Existing results for other input fields and methods are preserved.

    Args:
        input_path: Path to the input JSON Lines file.
        output_path: Destination for normalized records, or for the original file
            when `replace_input` is enabled. An existing file is overwritten.
        read_key: Field containing a string or list of strings.
        write_key: Field containing results grouped by input field and method.
        normalizer: Callable returning a
            [`NormalizationResult`][kibad_llm.normalization.types.NormalizationResult]
            for one string.
        parent_keys: Path to the records, traversing lists at any level. Defaults
            to the root of each JSON value.
        encoding: Text encoding for both files.
        replace_input: After normalization succeeds, move the original file to
            `output_path` and write the normalized records to `input_path`.

    Keyword Args:
        method: Method name under which to store results at `write_key.read_key`.

    Raises:
        ValueError: If the keys are identical, the paths refer to the same file,
            a line is invalid JSON or an existing field cannot hold the results.
        TypeError: If a non-null input is neither a string nor a list of strings.
        OSError: If a file cannot be read, moved or written.
    """
    logger.info(f"Normalizing values in JSON Lines file: {input_path}")
    if read_key == write_key:
        raise ValueError("The read and write keys must be different.")
    if output_path.exists() and output_path.samefile(input_path):
        raise ValueError("Input and output paths must be different.")
    if output_path.is_file():
        logger.warning(f"Output file {output_path} already exists. It will be overwritten.")

    all_unique_values: set[str] = set()
    with input_path.open(encoding=encoding) as input_file:
        for line in input_file:
            for obj, values in _iter_inputs(json.loads(line), parent_keys or [], read_key):
                existing = obj.get(write_key)
                if existing is not None and (
                    not isinstance(existing, dict)
                    or not isinstance(existing.get(read_key, {}), dict)
                ):
                    raise ValueError(f"Expected an object at {write_key}.{read_key}")
                all_unique_values.update(values)
    logger.info(
        f"Unique values found for key={read_key} and parent_keys={parent_keys}: {len(all_unique_values)}"
    )

    normalization_by_input = {
        value: normalizer(value) for value in tqdm(sorted(all_unique_values))
    }
    num_unique_normalized = sum(result.is_normalized for result in normalization_by_input.values())
    logger.info(f"Normalized values found: {num_unique_normalized}")

    if replace_input:
        input_path.replace(output_path)
        logger.info(f"Backup of the original input file was saved to: {output_path}")
        input_path, output_path = output_path, input_path

    num_processed, num_normalized, num_lines = 0, 0, 0
    with (
        input_path.open(encoding=encoding) as input_file,
        output_path.open("w", encoding=encoding) as output_file,
    ):
        for line in input_file:
            json_obj = json.loads(line)
            for obj, values in _iter_inputs(json_obj, parent_keys or [], read_key):
                results = [normalization_by_input[value] for value in values]
                saved = [result.model_dump() for result in results]
                if obj.get(write_key) is None:
                    obj[write_key] = {}
                methods = obj[write_key].setdefault(read_key, {})
                methods[method] = saved if isinstance(obj[read_key], list) else saved[0]
                num_processed += len(results)
                num_normalized += sum(result.is_normalized for result in results)
            output_file.write(json.dumps(json_obj, ensure_ascii=False) + "\n")
            num_lines += 1
    logger.info(
        f"Processed {num_lines} lines, normalized {num_normalized} values out of {num_processed} processed."
    )
    logger.info(f"Result was written to: {output_path}")


def _add_common_arguments(parser: argparse.ArgumentParser) -> None:
    """Register file, reference and cache options shared by all methods.

    Args:
        parser: Subcommand parser to extend with the shared options.
    """
    parser.add_argument(
        "--input-paths",
        required=True,
        type=Path,
        nargs="+",
        help="One or multiple paths to the input JSON Lines files.",
    )
    parser.add_argument(
        "--output-paths",
        default=None,
        type=Path,
        nargs="+",
        help="Path(s) to the output JSON Lines files. If provided, has to have the same number "
        "of paths as input files. If not provided, the output files will be written beside "
        "the input files as '{input_path.stem}_{read_key}_normalized.jsonl' or "
        "'{input_path.stem}_{read_key}_backup.jsonl' if --replace-input is enabled.",
    )
    parser.add_argument(
        "--replace-input",
        action="store_true",
        help="Replace the input files with the normalized output. If enabled, --output-paths is used "
        "to save a backup of the original input files.",
    )
    parser.add_argument(
        "--read-key",
        required=True,
        help="Key to read the value or list of values from each JSON object.",
    )
    parser.add_argument(
        "--write-key",
        default="normalized",
        help="Outer key for complete results stored under {write_key}.{read_key}.{method}.",
    )
    parser.add_argument(
        "--reference-path",
        type=Path,
        help="Read-only normalized JSONL file. Reuse saved results unchanged for exact input "
        "strings and normalize only missing inputs. Use the same normalization options "
        "for references and predictions.",
    )
    parser.add_argument(
        "--reference-parent-keys",
        nargs="*",
        help="Path to inputs in the reference file. Defaults to --parent-keys. "
        "Pass without keys to read from the root.",
    )
    parser.add_argument(
        "--parent-keys",
        nargs="*",
        default=[],
        help="Parent keys to navigate before reading a value. Each level may contain a nested "
        "dictionary or a list of nested dictionaries.",
    )
    parser.add_argument(
        "--encoding",
        default="utf-8",
        help="Encoding of the input and output JSON Lines files.",
    )
    parser.add_argument(
        "--cache-size",
        type=int,
        default=10_000,
        help="Maximum size of the LRU cache for the normalizer.",
    )


def main() -> None:
    """Parse the command line and normalize one or more JSON Lines files.

    All files share one normalizer and optional reference lookup. See
    [`process_json_lines_file`][kibad_llm.normalization.cli.process_json_lines_file]
    for per-file behavior and errors.

    Raises:
        SystemExit: If the parser displays help or rejects the command line.
        ValueError: If input and output counts differ, a write would overwrite
            the reference file, or provider options or reference data are invalid.
        OSError: If the reference file cannot be read.
    """
    parser = argparse.ArgumentParser(
        description="Normalize values in one or multiple JSON Lines files.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    method_parsers = parser.add_subparsers(
        dest="method", required=True, help="Normalization method to use."
    )
    for method_name, method in NORMALIZATION_METHODS.items():
        method_parser = method_parsers.add_parser(
            method_name,
            description=method.description,
            help=method.help,
            formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        )
        _add_common_arguments(method_parser)
        method.add_arguments(method_parser)

    args = parser.parse_args()

    if args.output_paths is not None:
        if len(args.input_paths) != len(args.output_paths):
            raise ValueError(
                "Number of input paths must match number of output paths if both are provided."
            )
        output_paths = args.output_paths
    else:
        if args.replace_input:
            output_paths = [
                input_path.with_name(f"{input_path.stem}_{args.read_key}_backup.jsonl")
                for input_path in args.input_paths
            ]
        else:
            output_paths = [
                input_path.with_name(f"{input_path.stem}_{args.read_key}_normalized.jsonl")
                for input_path in args.input_paths
            ]

    if args.reference_path is not None:
        write_paths = output_paths + args.input_paths if args.replace_input else output_paths
        if any(path.exists() and path.samefile(args.reference_path) for path in write_paths):
            raise ValueError("Cannot overwrite or replace the file specified by --reference-path.")

    normalizer = _create_normalizer(args)
    for input_path, output_path in zip(args.input_paths, output_paths):
        process_json_lines_file(
            input_path=input_path,
            read_key=args.read_key,
            output_path=output_path,
            write_key=args.write_key,
            method=args.method,
            parent_keys=args.parent_keys,
            normalizer=normalizer,
            encoding=args.encoding,
            replace_input=args.replace_input,
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
