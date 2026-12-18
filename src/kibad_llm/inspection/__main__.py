"""Command-line entry point for exporting an inspection JSON file."""

import argparse
from difflib import get_close_matches
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from pydantic import TypeAdapter, ValidationError

from kibad_llm.dataset.json import read_and_preprocess
from kibad_llm.inspection.comparison import RecordIdentities
from kibad_llm.inspection.fields import PREDICTION_SCHEMA_NAMES
from kibad_llm.inspection.references import REFERENCE_FORMATS, load_references


def _prediction_schema(name: str) -> str:
    """Suggest a close match without listing every model in an argument error."""
    if name in PREDICTION_SCHEMA_NAMES:
        return name
    matches = get_close_matches(name, PREDICTION_SCHEMA_NAMES, n=1, cutoff=0.85)
    hint = (
        f"Did you mean {matches[0]!r}?" if matches else "Use a class from kibad_llm.schema.types."
    )
    raise argparse.ArgumentTypeError(f"Unknown prediction schema {name!r}. {hint}")


def _record_identities(value: str) -> RecordIdentities:
    """Parse ordered groups of identifying fields for each record list."""
    try:
        return TypeAdapter(RecordIdentities).validate_json(value, strict=True)
    except ValidationError as exc:
        raise argparse.ArgumentTypeError(
            "Expected a JSON object mapping list names to arrays of field groups, "
            'e.g. {"taxa":[["scientific_name"],["german_name"]]}'
        ) from exc


def _write_json(output: Path, inspection: dict) -> None:
    """Replace the output file after serialization completes.

    Args:
        output: Destination file in an existing directory.
        inspection: The exported document records and format metadata.

    Raises:
        OSError: If the temporary file cannot be written or moved into place.
        TypeError: If a value cannot be serialized as JSON.
        ValueError: If a value is nonfinite or a container has a circular reference.
    """
    temporary_path = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output.parent, delete=False
        ) as file:
            temporary_path = Path(file.name)
            json.dump(inspection, file, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            file.write("\n")
        temporary_path.replace(output)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main() -> None:
    """Load local artifacts and write the standalone viewer's input file.

    Raises:
        SystemExit: If argument parsing exits or an input or output error occurs.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path, help="Prediction JSONL file from predict.py")
    parser.add_argument(
        "--texts", type=Path, help="Source JSONL file if text is stored separately"
    )
    parser.add_argument("--reference", type=Path, help="Optional evaluation reference file")
    parser.add_argument(
        "--reference-format", choices=REFERENCE_FORMATS, help="Reference dataset format"
    )
    parser.add_argument(
        "--include-full-reference",
        action="store_true",
        help="Save all loaded reference fields without changing matching or grading",
    )
    parser.add_argument(
        "--prediction-schema",
        type=_prediction_schema,
        metavar="SCHEMA",
        help="Prediction class in kibad_llm.schema.types (e.g. EcosystemStudyFeaturesCoreFields) "
        "or faktencheck-core-legacy for Core runs before #667",
    )
    parser.add_argument(
        "--record-identities",
        type=_record_identities,
        metavar="JSON",
        help='Replace matching rules for named lists, e.g. {"taxa":[["scientific_name"]]} '
        'or {"taxa":[]} for exact taxon matches only',
    )
    parser.add_argument("--output", type=Path, required=True, help="Inspection JSON destination")
    args = parser.parse_args()
    comparison = (args.reference, args.reference_format, args.prediction_schema)
    if any(comparison) and not all(comparison):
        parser.error(
            "--reference, --reference-format and --prediction-schema must be supplied together"
        )
    if args.record_identities is not None and args.reference is None:
        parser.error(
            "--record-identities requires --reference, --reference-format and --prediction-schema"
        )
    if args.include_full_reference and args.reference is None:
        parser.error("--include-full-reference requires --reference")
    inputs = (args.predictions, args.texts, args.reference)
    if any(path is not None and args.output.resolve() == path.resolve() for path in inputs):
        parser.error("--output must be separate from the input files")

    from kibad_llm.inspection.export import prepare_inspection

    try:
        predictions = read_and_preprocess(args.predictions, id_key="file_name")
        texts = (
            read_and_preprocess(args.texts, id_key="file_name") if args.texts is not None else None
        )
        references = (
            load_references(args.reference, args.reference_format)
            if args.reference is not None
            else None
        )
        inspection = prepare_inspection(
            predictions,
            texts,
            references,
            prediction_schema=args.prediction_schema,
            record_identities=args.record_identities,
            include_full_reference=args.include_full_reference,
        )
        skipped = inspection["skipped"]
        if skipped:
            print(
                f"Warning: skipped {len(skipped)} predictions without matching source text: "
                + ", ".join(skipped),
                file=sys.stderr,
            )
        if not inspection["documents"]:
            parser.error(
                "No inspectable predictions. Check the prediction file and source archive."
            )
        _write_json(args.output, inspection)
    except (OSError, EOFError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
