"""Align saved predictions and references for inspection."""

from collections.abc import Callable, Hashable
from typing import Any

_TREND_IDENTITY = ("Hauptgruppe_RoteListen", "Lebensraum", "Antwortvariable")
_RECORD_IDENTITIES = {
    "ecosystem_type": (("term",),),
    "taxa": (("scientific_name",), ("german_name",)),
    "organism_trends": ((*_TREND_IDENTITY, "Trend"), _TREND_IDENTITY),
}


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
) -> list[tuple[Any, Any]]:
    """Pair equal entries first, then use unambiguous record identities.

    Args:
        prediction: List entries from the saved prediction.
        reference: List entries from the available reference.
        field: The list's enclosing key or index, if present.

    Returns:
        Pairs in prediction order followed by reference-only entries, with `None` for an absent side.
    """
    left = dict(enumerate(prediction))
    right = dict(enumerate(reference))
    matched: dict[int, Any] = {}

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
                matched[prediction_index] = right.pop(reference_index)
                del left[prediction_index]

    match(_record_key, unique=False)
    if isinstance(field, str):
        for fields in _RECORD_IDENTITIES.get(field, ()):
            match(lambda value: _identity_key(value, fields), unique=True)

    # Keep prediction indices and append reference-only entries.
    return [(value, matched.get(index)) for index, value in enumerate(prediction)] + [
        (None, value) for value in right.values()
    ]


def _compare(
    prediction: Any, reference: Any, has_reference: bool, path: tuple[str | int, ...]
) -> dict[str, Any]:
    """Align the children at one location or assign a status to its leaf.

    Args:
        prediction: Saved value at this location, or `None` if absent.
        reference: Aligned reference value, or `None` if absent.
        has_reference: Whether a reference was available for the document.
        path: Object keys and array indices from the root to this location.

    Returns:
        A comparison node with child nodes or a leaf value and status.
    """
    value = prediction if prediction is not None else reference
    missing_side = prediction is None or reference is None
    if isinstance(value, list) and (missing_side or isinstance(reference, list)):
        pairs = _align_items(prediction or [], reference or [], path[-1] if path else None)
        return {
            "kind": "array",
            "items": [
                _compare(left, right, has_reference, (*path, index))
                for index, (left, right) in enumerate(pairs)
            ],
        }

    if isinstance(value, dict) and (missing_side or isinstance(reference, dict)):
        left: dict[str, Any] = prediction or {}
        right: dict[str, Any] = reference or {}
        return {
            "kind": "object",
            "fields": {
                key: _compare(left.get(key), right.get(key), has_reference, (*path, key))
                for key in dict.fromkeys((*left, *right))
            },
        }

    if (
        prediction is not None
        and reference is not None
        and _record_key(prediction) != _record_key(reference)
    ):
        return {
            "kind": "alternatives",
            "prediction": _compare(prediction, None, has_reference, path),
            "reference": _compare(None, reference, has_reference, path),
        }

    status = "ungraded"
    if has_reference and value is not None:
        if prediction is None:
            status = "missing-prediction"
        elif reference is None:
            status = "missing-reference"
        else:
            status = "correct"
    leaf = {"kind": "leaf", "value": value, "status": status}
    if prediction is not None:
        leaf["prediction_path"] = list(path)
    return leaf


def build_comparison(
    prediction: dict[str, Any] | None, reference: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Build the review tree, preserving paths into the saved prediction.

    Args:
        prediction: Saved prediction, or None when no final prediction is available.
        reference: Reference records, or None when no reference is available.

    Returns:
        A JSON-ready comparison tree, or None when both inputs are unavailable.
    """
    if prediction is None and reference is None:
        return None
    return _compare(prediction, reference, reference is not None, ())
