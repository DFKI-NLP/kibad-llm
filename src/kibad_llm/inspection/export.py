"""Prepare the viewer's JSON from saved prediction rows and their exact source texts."""

from collections.abc import Hashable, Iterator, Mapping
from hashlib import sha256
from typing import Any

from kibad_llm.extractors.base import (
    _find_anchor_match_spans,
    _is_wrapper_dict,
    strip_metadata,
)
from kibad_llm.inspection.references import DocumentReference, References
from kibad_llm.schema.utils import WRAPPED_CONTENT_KEY

Rows = Mapping[Hashable, dict[str, Any]]


def _text_for_prediction(
    filename: str, row: dict[str, Any], source_texts: Rows | None
) -> str | None:
    """Return embedded text or verify external text against the prediction hash."""
    embedded = row.get("text")
    expected = row.get("text_hash")
    if embedded is not None:
        if not isinstance(embedded, str):
            raise ValueError(f"{filename}: embedded text must be a string")
        if expected is not None and sha256(embedded.encode("utf-8")).hexdigest() != expected:
            raise ValueError(f"{filename}: embedded text does not match its text_hash")
        return embedded

    if source_texts is None:
        raise ValueError(
            f"{filename}: source text is missing. Supply a source archive with --texts."
        )

    text = source_texts.get(filename, {}).get("text")
    if isinstance(text, str) and sha256(text.encode("utf-8")).hexdigest() == expected:
        return text
    return None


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
    start: int,
    end: int,
    wrapped: Any,
    reasoning: str | None,
    reference: DocumentReference | None,
) -> dict[str, Any]:
    """Match evidence in the exact request slice and retain the extraction behind it."""
    if type(start) is not int or type(end) is not int or not 0 <= start <= end <= len(text):
        raise ValueError(f"invalid request character range [{start}, {end})")
    chunk = text[start:end]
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
    if reasoning is not None:
        request["reasoning"] = reasoning
    return request


def _request_inputs(
    row: dict[str, Any], text_length: int
) -> Iterator[tuple[int, int, Any, str | None]]:
    """Read single-call metadata or the aligned lists saved by multi-call extractors."""
    if "structured_with_metadata_list" not in row:
        if "structured_with_metadata" not in row:
            raise ValueError("expected structured_with_metadata or structured_with_metadata_list")
        yield (
            row.get("character_start", 0),
            row.get("character_end", text_length),
            row["structured_with_metadata"],
            row.get("reasoning_content"),
        )
        return

    wrapped = row["structured_with_metadata_list"]
    if not isinstance(wrapped, list):
        raise ValueError("structured_with_metadata_list must be a list")
    count = len(wrapped)
    starts = row.get("character_start_list")
    ends = row.get("character_end_list")
    if starts is None and ends is None:
        starts, ends = [0] * count, [text_length] * count
    reasoning = row.get("reasoning_content_list")
    if reasoning is None:
        reasoning = [None] * count
    if not isinstance(starts, list) or len(starts) != count:
        raise ValueError("character_start_list must align with structured_with_metadata_list")
    if not isinstance(ends, list) or len(ends) != count:
        raise ValueError("character_end_list must align with structured_with_metadata_list")
    if not isinstance(reasoning, list) or len(reasoning) != count:
        raise ValueError("reasoning_content_list must align with structured_with_metadata_list")
    yield from zip(starts, ends, wrapped, reasoning)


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

        prediction = row.get("structured")
        if prediction is not None and not isinstance(prediction, dict):
            raise ValueError(f"{filename}: structured prediction must be a JSON object or null")

        reference = references.for_document(filename) if references is not None else None
        try:
            requests = [
                _request(text, start, end, wrapped, reasoning, reference)
                for start, end, wrapped, reasoning in _request_inputs(row, len(text))
            ]
        except ValueError as exc:
            raise ValueError(f"{filename}: {exc}") from exc

        document: dict[str, Any] = {
            "file_name": filename,
            "text": text,
            "prediction": prediction,
            "requests": requests,
        }
        if reference is not None:
            document["reference"] = reference.fields
        documents.append(document)

    return {"version": 1, "skipped": skipped, "documents": documents}
