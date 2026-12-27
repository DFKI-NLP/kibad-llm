"""Align saved predictions and references for inspection."""

from collections.abc import Callable, Hashable
from typing import Any, TypeAlias

from kibad_llm.inspection.fields import Fields, select_fields

RecordIdentities: TypeAlias = dict[str, tuple[tuple[str, ...], ...]]

_ORGANISM_IDENTITY = ("Hauptgruppe_RoteListen", "Lebensraum", "Antwortvariable")
_SERVICE_IDENTITY = ("ÖSL", "Biodiv_Facette")
DEFAULT_RECORD_IDENTITIES: RecordIdentities = {
    "ecosystem_type": (("term",),),
    "taxa": (("scientific_name",), ("german_name",)),
    "organism_trends": ((*_ORGANISM_IDENTITY, "Trend"), _ORGANISM_IDENTITY),
    "ecosystem_service_trends": ((*_SERVICE_IDENTITY, "Einfluss"), _SERVICE_IDENTITY),
}
_Path = tuple[str | int, ...]


def _record_key(value: Any, *, normalize: bool = True) -> Hashable:
    """Build a hashable key for comparing structured JSON values.

    Args:
        value: JSON value from a prediction or reference.

    Keyword Args:
        normalize: Sort object keys and omit null-valued fields when enabled.

    Returns:
        A recursive key that preserves array order and distinguishes booleans from numbers.
    """
    if isinstance(value, dict):
        fields = (
            sorted(key for key, child in value.items() if child is not None)
            if normalize
            else value
        )
        return (
            "object",
            tuple((key, _record_key(value[key], normalize=normalize)) for key in fields),
        )
    if isinstance(value, list):
        return ("array", tuple(_record_key(child, normalize=normalize) for child in value))
    return ("boolean" if isinstance(value, bool) else "scalar", value)


def _identity_key(value: Any, fields: tuple[str, ...]) -> Hashable | None:
    """Read the fields that identify a record for list alignment.

    Args:
        value: Candidate list entry.
        fields: Ordered field names that form the identity.

    Returns:
        The combined identity, or `None` if the entry lacks a nonempty value for any field.
    """
    if not isinstance(value, dict):
        return None
    parts = [value.get(field) for field in fields]
    return (
        _record_key(parts, normalize=False)
        if all(part not in (None, "", [], {}) for part in parts)
        else None
    )


def _positions_by_key(
    items: dict[int, Any], key_for: Callable[[Any], Hashable | None]
) -> dict[Hashable, list[int]]:
    """Index the candidates by their match keys.

    Args:
        items: Candidate values keyed by their original list indices.
        key_for: Function returning a match key or `None` to skip an entry.

    Returns:
        Original indices grouped by key in encounter order.
    """
    positions: dict[Hashable, list[int]] = {}
    for index, value in items.items():
        key = key_for(value)
        if key is not None:
            positions.setdefault(key, []).append(index)
    return positions


def prediction_paths(extraction: Any, prediction: dict[str, Any] | None) -> dict[_Path, _Path]:
    """Link request leaves to their original paths in the saved prediction.

    Aggregation can reorder lists, drop entries, or collapse duplicates. Match whole
    records so that a shared scalar in two conflicting records cannot link them.

    Args:
        extraction: One request's unwrapped extraction.
        prediction: The final saved prediction, if available.

    Returns:
        Paths for non-null scalars with an identifiable prediction.
    """
    paths: dict[_Path, _Path] = {}

    def link(value: Any, final: Any, source: _Path, target: _Path) -> None:
        """Follow matching fields and pair equal list entries in occurrence order."""
        if value is None or final is None:
            return
        if isinstance(value, list) and isinstance(final, list):
            requested = _positions_by_key(dict(enumerate(value)), _record_key)
            predicted = _positions_by_key(dict(enumerate(final)), _record_key)
            for key, indices in requested.items():
                matches = predicted.get(key, [])
                if len(matches) == 1:
                    # Several occurrences can contribute to one deduplicated entry.
                    matches = matches * len(indices)
                if len(matches) == len(indices):
                    for i, j in zip(indices, matches):
                        link(value[i], final[j], (*source, i), (*target, j))
        elif isinstance(value, dict) and isinstance(final, dict):
            if source and _record_key(value) != _record_key(final):
                return
            for name, child in value.items():
                link(child, final.get(name), (*source, name), (*target, name))
        elif _record_key(value) == _record_key(final):
            paths[source] = target

    link(extraction, prediction, (), ())
    return paths


def _align_items(
    prediction: list[Any], reference: list[Any], identities: tuple[tuple[str, ...], ...]
) -> list[tuple[int | None, int | None]]:
    """Pair equal entries first, then use unambiguous record identities.

    Args:
        prediction: List entries from the saved prediction.
        reference: List entries from the available reference.
        identities: Ordered groups of fields to try for unpaired records.

    Returns:
        Pairs of original indices in prediction order, followed by reference-only entries.
        An absent side has index `None`.
    """
    left = dict(enumerate(prediction))
    right = dict(enumerate(reference))
    matched: dict[int, int] = {}

    def match(key_for: Callable[[Any], Hashable | None], *, unique: bool) -> None:
        """Pair remaining entries with the same key and consume both matches.

        Args:
            key_for: Function returning a match key or `None` to skip an entry.

        Keyword Args:
            unique: Require each matched key to occur once on each side.
        """
        references = _positions_by_key(right, key_for)
        for key, predicted in _positions_by_key(left, key_for).items():
            expected = references.get(key, [])
            if unique and (len(predicted) != 1 or len(expected) != 1):
                continue
            for prediction_index, reference_index in zip(predicted, expected):
                matched[prediction_index] = reference_index
                del right[reference_index]
                del left[prediction_index]

    match(_record_key, unique=False)
    for fields in identities:
        match(lambda value: _identity_key(value, fields), unique=True)

    return [(index, matched.get(index)) for index in range(len(prediction))] + [
        (None, index) for index in right
    ]


def _child_path(path: _Path | None, key: str | int | None) -> _Path | None:
    """Extend the original path when both the parent and child are present."""
    return (*path, key) if path is not None and key is not None else None


def _compare(
    prediction: Any,
    reference: Any,
    has_reference: bool,
    prediction_path: _Path | None,
    reference_path: _Path | None,
    fields: Fields | None,
    record_identities: RecordIdentities,
) -> dict[str, Any]:
    """Align the children at one location or assign a status to its leaf.

    Args:
        prediction: Saved value at this location, or `None` if absent.
        reference: Aligned reference value, or `None` if absent.
        has_reference: Whether the reference covers this part of the prediction.
        prediction_path: Original path on the prediction side, or None if absent.
        reference_path: Original path on the reference side, or None if absent.
        fields: Comparable fields at this level, or None for unrestricted comparison.
        record_identities: Ordered matching rules by record list name.

    Returns:
        A comparison node with child nodes or a leaf value and status.
    """
    value = prediction if prediction is not None else reference
    missing_side = prediction is None or reference is None
    paths = {
        key: list(path)
        for key, path, source in (
            ("prediction_path", prediction_path, prediction),
            ("reference_path", reference_path, reference),
        )
        if path is not None and (source is not None or value is None)
    }

    if isinstance(value, list) and (missing_side or isinstance(reference, list)):
        left_items: list[Any] = prediction or []
        right_items: list[Any] = reference or []
        path = prediction_path or reference_path
        # Match using only annotated fields. Keep the original records for display and evidence.
        comparable = select_fields(left_items, fields) if fields is not None else left_items
        name = path[-1] if path else None
        identities = record_identities.get(name, ()) if isinstance(name, str) else ()
        pairs = _align_items(comparable, right_items, identities)
        items = [
            _compare(
                left_items[left_index] if left_index is not None else None,
                right_items[right_index] if right_index is not None else None,
                has_reference,
                _child_path(prediction_path, left_index),
                _child_path(reference_path, right_index),
                fields,
                record_identities,
            )
            for left_index, right_index in pairs
        ]
        return {"kind": "array", "items": items, **({} if items else paths)}

    if isinstance(value, dict) and (missing_side or isinstance(reference, dict)):
        left: dict[str, Any] = prediction or {}
        right: dict[str, Any] = reference or {}
        children = {
            key: _compare(
                left.get(key),
                right.get(key),
                has_reference and (fields is None or key in fields),
                _child_path(prediction_path, key if key in left else None),
                _child_path(reference_path, key if key in right else None),
                fields.get(key) if fields is not None else None,
                record_identities,
            )
            for key in dict.fromkeys((*left, *right))
        }
        return {"kind": "object", "fields": children, **({} if children else paths)}

    if (
        prediction is not None
        and reference is not None
        and _record_key(prediction) != _record_key(reference)
    ):
        return {
            "kind": "alternatives",
            "prediction": _compare(
                prediction, None, has_reference, prediction_path, None, fields, record_identities
            ),
            "reference": _compare(
                None, reference, has_reference, None, reference_path, fields, record_identities
            ),
        }

    status = "ungraded"
    if has_reference and value is not None:
        if prediction is None:
            status = "missing-prediction"
        elif reference is None:
            status = "missing-reference"
        else:
            status = "correct"
    return {"kind": "leaf", "value": value, "status": status, **paths}


def compare(
    prediction: dict[str, Any] | None,
    reference: dict[str, Any] | None,
    *,
    fields: Fields | None = None,
    record_identities: RecordIdentities | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Pair records on shared fields and keep the full prediction for review.

    Args:
        prediction: Saved prediction, or None when no final prediction is available.
        reference: Loaded reference for the document, or None if unavailable.

    Keyword Args:
        fields: Fields shared by the schema and dataset. Omit to compare all fields.
        record_identities: Override the default identities for each named list. An empty
            sequence keeps only exact matches for that list.

    Returns:
        The reference restricted to comparable fields and a comparison tree with
        paths into the original records. Both are None when neither input is available.
    """
    if prediction is None and reference is None:
        return None, None
    selected_reference = select_fields(reference, fields) if fields is not None else reference
    comparison = _compare(
        prediction,
        selected_reference,
        reference is not None,
        () if prediction is not None else None,
        () if reference is not None else None,
        fields,
        DEFAULT_RECORD_IDENTITIES | (record_identities or {}),
    )
    return selected_reference, comparison
