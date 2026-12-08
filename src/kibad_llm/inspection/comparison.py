"""Align saved predictions and references for inspection."""

from collections.abc import Callable, Hashable
from typing import Any

_TREND_IDENTITY = ("Hauptgruppe_RoteListen", "Lebensraum", "Antwortvariable")
_RECORD_IDENTITIES = {
    "ecosystem_type": (("term",),),
    "taxa": (("scientific_name",), ("german_name",)),
    "organism_trends": ((*_TREND_IDENTITY, "Trend"), _TREND_IDENTITY),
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
        if all(part not in (None, "") for part in parts)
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


def _align_items(
    prediction: list[Any], reference: list[Any], field: str | int | None
) -> list[tuple[int | None, int | None]]:
    """Pair equal entries first, then use unambiguous record identities.

    Args:
        prediction: List entries from the saved prediction.
        reference: List entries from the available reference.
        field: The list's enclosing key or index, if present.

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
    if isinstance(field, str):
        for fields in _RECORD_IDENTITIES.get(field, ()):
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
) -> dict[str, Any]:
    """Align the children at one location or assign a status to its leaf.

    Args:
        prediction: Saved value at this location, or `None` if absent.
        reference: Aligned reference value, or `None` if absent.
        has_reference: Whether a reference was available for the document.
        prediction_path: Original path on the prediction side, or None if absent.
        reference_path: Original path on the reference side, or None if absent.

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
        pairs = _align_items(left_items, right_items, path[-1] if path else None)
        items = [
            _compare(
                left_items[left_index] if left_index is not None else None,
                right_items[right_index] if right_index is not None else None,
                has_reference,
                _child_path(prediction_path, left_index),
                _child_path(reference_path, right_index),
            )
            for left_index, right_index in pairs
        ]
        return {"kind": "array", "items": items, **({} if items else paths)}

    if isinstance(value, dict) and (missing_side or isinstance(reference, dict)):
        left: dict[str, Any] = prediction or {}
        right: dict[str, Any] = reference or {}
        fields = {
            key: _compare(
                left.get(key),
                right.get(key),
                has_reference,
                _child_path(prediction_path, key if key in left else None),
                _child_path(reference_path, key if key in right else None),
            )
            for key in dict.fromkeys((*left, *right))
        }
        return {"kind": "object", "fields": fields, **({} if fields else paths)}

    if (
        prediction is not None
        and reference is not None
        and _record_key(prediction) != _record_key(reference)
    ):
        return {
            "kind": "alternatives",
            "prediction": _compare(prediction, None, has_reference, prediction_path, None),
            "reference": _compare(None, reference, has_reference, None, reference_path),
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


def build_comparison(
    prediction: dict[str, Any] | None, reference: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Build the review tree, preserving paths into both original sources.

    Args:
        prediction: Saved prediction, or None when no final prediction is available.
        reference: Reference records, or None when no reference is available.

    Returns:
        A JSON-ready comparison tree, or None when both inputs are unavailable.
    """
    if prediction is None and reference is None:
        return None
    return _compare(
        prediction,
        reference,
        reference is not None,
        () if prediction is not None else None,
        () if reference is not None else None,
    )
