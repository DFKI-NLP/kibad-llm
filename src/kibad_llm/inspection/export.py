"""Prepare the viewer's JSON from saved prediction rows and source texts."""

from collections.abc import Hashable, Iterator, Mapping
from hashlib import sha256
from typing import Any

from kibad_llm.inspection.comparison import RecordIdentities, compare, prediction_paths
from kibad_llm.inspection.fields import Fields, prediction_fields, select_fields
from kibad_llm.inspection.references import References
from kibad_llm.schema.metadata import (
    find_anchor_match_spans,
    is_metadata_wrapper,
    strip_metadata,
)
from kibad_llm.schema.utils import WRAPPED_CONTENT_KEY

Rows = Mapping[Hashable, dict[str, Any]]

_DOCUMENT_FIELDS = {"file_name", "text", "text_hash", "structured"}
_REQUEST_FIELDS = {
    "character_start",
    "character_end",
    "structured_with_metadata",
    "reasoning_content",
}


def _text_for_prediction(
    filename: str, row: dict[str, Any], source_texts: Rows | None
) -> str | None:
    """Prefer embedded source text, then look up the filename in the archive.

    Args:
        filename: Filename used as the prediction and source record ID.
        row: Raw prediction row.
        source_texts: Optional source rows indexed by filename.

    Returns:
        Source Markdown, or `None` if an archive was supplied without usable text for this file.

    Raises:
        ValueError: If embedded text is invalid or neither text nor an archive was supplied.
    """
    embedded = row.get("text")
    if embedded is not None:
        if not isinstance(embedded, str):
            raise ValueError(f"{filename}: embedded text must be a string")
        return embedded

    if source_texts is None:
        raise ValueError(
            f"{filename}: source text is missing. Supply a source archive with --texts."
        )

    text = source_texts.get(filename, {}).get("text")
    return text if isinstance(text, str) else None


def _evidence_nodes(
    node: Any, path: tuple[str | int, ...] = ()
) -> Iterator[tuple[tuple[str | int, ...], dict[str, Any]]]:
    """Find saved metadata wrappers with a nonblank evidence anchor.

    Args:
        node: Current value in the extraction with metadata.
        path: Location that the value will occupy after metadata is removed.

    Yields:
        The unwrapped extraction path and original metadata wrapper for each anchor.
    """
    if isinstance(node, dict):
        if is_metadata_wrapper(node, WRAPPED_CONTENT_KEY):
            anchor = node.get("evidence_anchor")
            if isinstance(anchor, str) and anchor.strip():
                yield path, node
        else:
            for key, child in node.items():
                yield from _evidence_nodes(child, (*path, key))
    elif isinstance(node, list):
        for index, child in enumerate(node):
            yield from _evidence_nodes(child, (*path, index))


def _request(
    text: str,
    row: dict[str, Any],
    prediction: dict[str, Any] | None,
    *,
    text_hash_mismatch: bool,
) -> dict[str, Any]:
    """Match request evidence within its portion of the source Markdown.

    Args:
        text: Full document source.
        row: Saved columns for one extraction request.
        prediction: Final document prediction for evidence navigation.

    Keyword Args:
        text_hash_mismatch: Allow clipping the saved range to a shorter source.

    Returns:
        Request offsets, the unwrapped extraction, evidence, and any saved reasoning and metadata.

    Raises:
        ValueError: If the saved range is invalid for the selected text.
        KeyError: If the request lacks its structured extraction with metadata.
    """
    start = row.get("character_start", 0)
    end = row.get("character_end", len(text))
    if (
        type(start) is not int
        or type(end) is not int
        or not 0 <= start <= end
        or (end > len(text) and not text_hash_mismatch)
    ):
        raise ValueError(f"invalid request character range [{start}, {end})")
    start, end = min(start, len(text)), min(end, len(text))
    chunk = text[start:end]
    wrapped = row["structured_with_metadata"]
    extraction = strip_metadata(wrapped, content_key=WRAPPED_CONTENT_KEY)
    links = prediction_paths(extraction, prediction)
    evidence = []
    for path, node in _evidence_nodes(wrapped):
        anchor = node["evidence_anchor"]
        leaf = {
            "extraction_path": list(path),
            "prediction_path": list(links[path]) if path in links else None,
            "anchor": anchor,
            "spans": find_anchor_match_spans(chunk, anchor),
        }
        if node.get("confidence") is not None:
            leaf["confidence"] = node["confidence"]
        evidence.append(leaf)

    request = {"start": start, "end": end, "extraction": extraction, "evidence": evidence}
    reasoning = row.get("reasoning_content")
    if reasoning is not None:
        request["reasoning"] = reasoning
    metadata = {field: value for field, value in row.items() if field not in _REQUEST_FIELDS}
    if metadata:
        request["metadata"] = metadata
    return request


def _request_rows(row: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Split the saved columns into per-request records.

    Args:
        row: Saved prediction in single- or multi-request form.

    Yields:
        Request rows in saved order, including extra request columns.

    Raises:
        ValueError: If the extraction column is missing or the request columns are misaligned.
    """
    if "structured_with_metadata_list" not in row:
        if "structured_with_metadata" not in row:
            raise ValueError("expected structured_with_metadata or structured_with_metadata_list")
        yield {field: value for field, value in row.items() if field not in _DOCUMENT_FIELDS}
        return

    wrapped = row["structured_with_metadata_list"]
    if not isinstance(wrapped, list):
        raise ValueError("structured_with_metadata_list must be a list")
    count = len(wrapped)
    starts = row.get("character_start_list")
    ends = row.get("character_end_list")
    if (starts is None) != (ends is None):
        missing = "character_start_list" if starts is None else "character_end_list"
        raise ValueError(f"{missing} must align with structured_with_metadata_list")

    columns: dict[str, list[Any]] = {}
    for column, values in row.items():
        if not column.endswith("_list"):
            continue
        if values is None and column in {"character_start_list", "character_end_list"}:
            continue
        if values is None:
            values = [None] * count
        if not isinstance(values, list) or len(values) != count:
            raise ValueError(f"{column} must align with structured_with_metadata_list")
        columns[column.removesuffix("_list")] = values
    for index in range(count):
        yield {field: values[index] for field, values in columns.items()}


def _validate_record_identities(
    overrides: RecordIdentities, schema: Fields, reference: Fields
) -> None:
    """Check explicit rules against dataset coverage before comparing any documents.

    Built-in rules can be unavailable for a particular dataset, such as taxon names
    in the corrected Core reference. Only explicit overrides require coverage.
    """
    for name, identities in overrides.items():
        if not schema.get(name):
            raise ValueError(f"{name!r} is not a record list in the prediction schema")
        if name not in reference:
            raise ValueError(f"Record list {name!r} is missing from the reference dataset")
        for identity in identities:
            if not identity:
                raise ValueError(f"Each identity for {name!r} must contain at least one field")
            if len(set(identity)) != len(identity):
                raise ValueError(f"Each identity for {name!r} must contain distinct field names")
            for field in identity:
                if field not in schema[name]:
                    raise ValueError(f"Unknown prediction schema field {name}.{field}")
                if field not in reference[name]:
                    raise ValueError(
                        f"Identity field {name}.{field} is missing from the reference dataset"
                    )


def prepare_inspection(
    predictions: Rows,
    source_texts: Rows | None = None,
    references: References | None = None,
    *,
    prediction_schema: str | None = None,
    record_identities: RecordIdentities | None = None,
    include_full_reference: bool = False,
) -> dict[str, Any]:
    """Build inspection JSON without reading files or calling an extraction backend.

    Args:
        predictions: Raw prediction rows indexed by filename.
        source_texts: Optional source rows indexed by filename.
        references: Optional reference dataset loaded for these predictions.

    Keyword Args:
        prediction_schema: Prediction class name or `faktencheck-core-legacy` for comparisons.
        record_identities: Optional per-list replacements for the default matching rules.
        include_full_reference: Save all loaded reference fields, including those outside
            the comparison. By default only comparable fields are saved.

    Returns:
        Versioned inspection data with inspectable documents and skipped filenames.

    Raises:
        ValueError: If source text is required or the prediction or comparison settings are invalid.
        KeyError: If a request lacks its structured extraction with metadata.
    """
    if (references is None) != (prediction_schema is None):
        raise ValueError("Supply the prediction schema and references together")
    fields = None
    if prediction_schema is not None and references is not None:
        schema = prediction_fields(prediction_schema)
        if record_identities is not None:
            _validate_record_identities(record_identities, schema, references.fields)
        fields = select_fields(schema, references.fields)
    elif record_identities is not None:
        raise ValueError("Record identities require a prediction schema and references")
    elif include_full_reference:
        raise ValueError(
            "Including the full reference requires a prediction schema and references"
        )
    documents: list[dict[str, Any]] = []
    skipped = []
    for filename, row in predictions.items():
        if not isinstance(filename, str):
            raise ValueError("prediction file_name must be a string")
        text = _text_for_prediction(filename, row, source_texts)
        if text is None:
            skipped.append(filename)
            continue
        expected_hash = row.get("text_hash")
        text_hash_mismatch = (
            expected_hash is not None and sha256(text.encode("utf-8")).hexdigest() != expected_hash
        )

        prediction = row.get("structured")
        if prediction is not None and not isinstance(prediction, dict):
            raise ValueError(f"{filename}: structured prediction must be a JSON object or null")

        reference = references.for_document(filename) if references is not None else None
        selected_reference, comparison = compare(
            prediction, reference, fields=fields, record_identities=record_identities
        )
        try:
            requests = [
                _request(text, request, prediction, text_hash_mismatch=text_hash_mismatch)
                for request in _request_rows(row)
            ]
        except ValueError as exc:
            raise ValueError(f"{filename}: {exc}") from exc

        document: dict[str, Any] = {
            "file_name": filename,
            "text": text,
            "prediction": prediction,
            "reference": reference if include_full_reference else selected_reference,
            "requests": requests,
            "comparison": comparison,
        }
        if text_hash_mismatch:
            document["text_hash_mismatch"] = True
        documents.append(document)

    return {"version": 1, "skipped": skipped, "documents": documents}
