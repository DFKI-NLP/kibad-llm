"""Prepare the viewer's JSON from saved prediction rows and source texts."""

from collections.abc import Hashable, Iterator, Mapping
from hashlib import sha256
from typing import Any

from kibad_llm.extractors.base import (
    _find_anchor_match_spans,
    _is_wrapper_dict,
    strip_metadata,
)
from kibad_llm.inspection.comparison import build_comparison
from kibad_llm.inspection.references import DocumentReference, References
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
    """Return embedded text or look up the source text by filename."""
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
    """Find anchored metadata wrappers and their paths in the unwrapped extraction."""
    if isinstance(node, dict):
        if _is_wrapper_dict(node, WRAPPED_CONTENT_KEY):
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
    reference: DocumentReference | None,
    *,
    text_hash_mismatch: bool,
) -> dict[str, Any]:
    """Match evidence in the saved request range, clipping it if the source changed."""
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
    evidence = []
    for path, node in _evidence_nodes(wrapped):
        anchor = node["evidence_anchor"]
        leaf = {
            "path": list(path),
            "anchor": anchor,
            "spans": _find_anchor_match_spans(chunk, anchor),
        }
        if node.get("confidence") is not None:
            leaf["confidence"] = node["confidence"]
        if reference is not None:
            match = reference.matches(extraction, path)
            if match is not None:
                leaf["reference_match"] = match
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
    """Split saved request columns into per-call rows without dropping extra fields."""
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


def prepare_inspection(
    predictions: Rows, source_texts: Rows | None = None, references: References | None = None
) -> dict[str, Any]:
    """Build inspection JSON without reading files or calling an extraction backend.

    Args:
        predictions: Raw prediction rows indexed by filename.
        source_texts: Optional source rows indexed by filename.
        references: Optional reference dataset loaded for these predictions.

    Returns:
        Versioned inspection data with inspectable documents and skipped filenames.

    Raises:
        ValueError: If a prediction needs a source archive or contains invalid data.
    """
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
        reference_fields = reference.fields if reference is not None else None
        try:
            requests = [
                _request(text, request, reference, text_hash_mismatch=text_hash_mismatch)
                for request in _request_rows(row)
            ]
        except ValueError as exc:
            raise ValueError(f"{filename}: {exc}") from exc

        document: dict[str, Any] = {
            "file_name": filename,
            "text": text,
            "prediction": prediction,
            "requests": requests,
            "comparison": build_comparison(prediction, reference_fields),
        }
        if text_hash_mismatch:
            document["text_hash_mismatch"] = True
        if reference_fields is not None:
            document["reference"] = reference_fields
        documents.append(document)

    return {"version": 2, "skipped": skipped, "documents": documents}
