"""Aggregation functions for combining structured outputs from multiple extractions.

Classes:
    AggregationError: Raised when aggregation fails due to conflicts or type inconsistencies.

Functions:
    aggregate_majority_vote: Aggregate outputs by majority vote per key.
    aggregate_unanimous: Aggregate outputs by requiring unanimous agreement per key.
    aggregate_single_majority_vote_multi_union: Aggregate outputs with majority vote for
        single-valued fields and union for list fields.
    collect_values_and_type_per_key: Collect values and type per key across a list of outputs.
    make_hashable_simple: Recursively convert a value to a hashable representation.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Collection
from typing import Any, TypeAlias

# For now, just a type alias for the aggregation function signature, but could be extended
# to a class hierarchy if we want to support multiple aggregation strategies with shared code.
InputType: TypeAlias = list[dict[str, Any] | None]
OutputType: TypeAlias = dict[str, Any] | None
Aggregator: TypeAlias = Callable[[InputType], OutputType]


class AggregationError(ValueError):
    """Raised when aggregation of structured outputs fails due to conflicts or inconsistencies."""

    pass


def make_hashable_simple(value: Any) -> Any:
    """Takes any pyObj and recursively tries to make it hashable.

    list/ set: Are converted to sorted tuples, with their elements processed recursively.
    tuples: Stay tuples, with their elements processed recursively.
    dicts: Are converted to sorted tuples of (key, value) tuples, with the values processed recursively.
        The keys stay unchanged.

    Warning:
        Unhashable types that are not `list`, `set`, or `dict` are not handled and will cause the result to
        stay unhashable.

    Args:
        value: Obj to make hashable.

    Returns:
        Hashable version of the input value.
    """
    if isinstance(value, (list, set)):
        # sort and remove None values
        return tuple(sorted(make_hashable_simple(v) for v in value if v is not None))
    if isinstance(value, tuple):
        # keep order and None values
        return tuple(make_hashable_simple(v) for v in value)
    if isinstance(value, dict):
        # sort and remove None values
        return tuple(
            sorted((k, make_hashable_simple(v)) for k, v in value.items() if v is not None)
        )
    return value


def collect_values_and_type_per_key(
    structured_outputs: list[dict[str, Any] | None], skip_type_mismatches: bool = False
) -> tuple[dict[str, list[Any]], dict[str, type | None]]:
    """Collect values and types per key from structured outputs.

    Args:
        structured_outputs: list of structured outputs from multiple extractions
        skip_type_mismatches: If True, skips keys with inconsistent types across extractions
            instead of raising an error (default: False)

    Returns:
        tuple of:
            - dict mapping keys to list of values
            - dict mapping keys to their consistent type (or None if all values are None)
    Raises:
        AggregationError: If a key has inconsistent types and skip_type_mismatches is False.
    """
    # collect all keys to correctly handle missing entries
    all_keys: set[str] = set()
    for res in structured_outputs:
        if res is not None:
            all_keys.update(res.keys())
    values_per_key = defaultdict(list)
    type_per_key: dict[str, type | None] = dict()
    # get values and type per key
    for res in structured_outputs:
        # skip if complete structured_output is None (LLM query failed)
        if res is not None:
            for key in all_keys:
                value = res.get(key, None)
                values_per_key[key].append(value)
                if value is not None:
                    if key not in type_per_key:
                        type_per_key[key] = type(value)
                    else:
                        if type_per_key[key] != type(value):
                            if not skip_type_mismatches:
                                raise AggregationError(
                                    f"Inconsistent types for key '{key}': "
                                    f"{type_per_key[key]} vs {type(value)}"
                                )
                            else:
                                type_per_key[key] = None
    return values_per_key, type_per_key


def _majority_vote(values: list[Any], exclude_none: bool = False) -> Any:
    """Return the majority value from a list of values. Returns None on ties.

    Args:
        values: List of values from which to return the most common one. None on a tie.
        exclude_none: Whether to exclude None values before voting.

    Returns:
        The most common value found in list or None on a tie.

    Raises:
        AggregationError: If values is an empty list.
    """
    if len(values) == 0:
        raise AggregationError("Cannot perform majority vote on empty list")
    if exclude_none:
        values = [v for v in values if v is not None]
    if len(values) == 0:
        return None
    value_counts = Counter(values)
    most_common = value_counts.most_common()
    top_value, top_count = most_common[0]
    # Check for tie: any other value with same top_count
    if any(c == top_count for _, c in most_common[1:]):
        return None
    return top_value


def _without_subfields(item: Any, ignore_subfields: Collection[str]) -> Any:
    """Drop the given keys from a dictionary item.

    Args:
        item: Item to reduce. Anything other than a dictionary is returned unchanged.
        ignore_subfields: Keys to drop.

    Returns:
        A copy of the dictionary without the ignored keys, or the unchanged item.
    """
    if not isinstance(item, dict):
        return item
    return {k: v for k, v in item.items() if k not in ignore_subfields}


def _multi_entry_majority_vote(
    values: list[list[Any] | None], ignore_subfields: Collection[str] = ()
) -> list[Any]:
    """Return the majority items from a list of lists.

    An item is included in the result if it appears in more than half of the lists. Several
    occurrences within one list count as one vote.

    Works with lists of primitive types, and lists of dicts. Items that are None are ignored.

    Args:
        values: List of lists (or None).
        ignore_subfields: Keys of dict items that are not compared. Items that differ only in these
            keys count as the same item, which is returned in its most frequent version (the
            version seen first on a tie).

    Returns:
        List of majority items.
    """
    n = len(values)
    item_counts: Counter = Counter()
    # full versions of each compared item, and a mapping from hashable to original item
    versions: defaultdict[Any, Counter] = defaultdict(Counter)
    mapping: dict = dict()
    for vs in values:
        if vs is not None:
            compared_in_list = set()
            for item in vs:
                if item is not None:
                    item_hashable = make_hashable_simple(item)
                    compared = make_hashable_simple(_without_subfields(item, ignore_subfields))
                    versions[compared][item_hashable] += 1
                    mapping[item_hashable] = item
                    if compared not in compared_in_list:
                        compared_in_list.add(compared)
                        item_counts[compared] += 1
    return [
        mapping[versions[compared].most_common(1)[0][0]]
        for compared, count in item_counts.items()
        if count > n / 2
    ]


def aggregate_majority_vote(
    structured_outputs: InputType,
    skip_type_mismatches: bool = False,
    ignore_subfields: dict[str, list[str]] | None = None,
) -> OutputType:
    """Aggregate structured outputs from multiple extractions.

    Entries with the same key are aggregated based on their value types:
    - Primitive types (str, int, float, bool): majority vote
    - Dict types: majority vote
    - List types: majority vote per item

    This is meant to aggregate outputs from repeated queries with the same schema,
    where each extraction may produce slightly different results due to LLM variability.
    The majority vote ensures that only values consistently appearing across extractions
    are kept, reducing noise and improving reliability.

    Args:
        structured_outputs: list of structured outputs from multiple extractions
        skip_type_mismatches: If True, skips keys with inconsistent types across extractions
            instead of raising an error (default: False)
        ignore_subfields: Optional mapping from field names to subfields of their dict entries that
            are not compared when voting, e.g. free text that rarely matches exactly. The returned
            entries still contain these subfields.

    Returns:
        aggregated structured output or None if all entries are None

    Raises:
        NotImplementedError: If a value type is encountered that has not been listed above.
    """
    if all(res is None for res in structured_outputs):
        return None

    values_per_key, type_per_key = collect_values_and_type_per_key(
        structured_outputs, skip_type_mismatches=skip_type_mismatches
    )

    aggregated: dict[str, Any] = dict()
    for key, values in values_per_key.items():
        value_type = type_per_key.get(key, None)
        ignored = (ignore_subfields or {}).get(key, [])
        if value_type is None:
            # if all values are None
            aggregated[key] = None
        else:
            # Aggregate based on type
            # Note: None values participate in voting intentionally. For repeated queries
            # on the same input, frequent None results indicate genuine extraction difficulty,
            # and the aggregated result should reflect this uncertainty.
            if issubclass(value_type, (str, int, float, bool)):
                # single-value: majority vote for primitive types
                aggregated[key] = _majority_vote(values, exclude_none=False)
            elif issubclass(value_type, dict):
                # single-value: majority vote for dicts
                values_hashable = [
                    make_hashable_simple(_without_subfields(v, ignored)) if v is not None else None
                    for v in values
                ]
                majority_hashable = _majority_vote(values_hashable, exclude_none=False)
                # convert back to dict
                mapping = dict(zip(values_hashable, values))
                aggregated[key] = (
                    mapping[majority_hashable] if majority_hashable is not None else None
                )
            elif issubclass(value_type, list):
                # multi-value: majority vote per item for list types
                # explicitly pass the number of structured outputs since some values may
                # be None and thus not in current values
                aggregated[key] = _multi_entry_majority_vote(values, ignored)
            else:
                raise NotImplementedError(f"Unsupported value type for aggregation: {value_type}")

    return aggregated


def _aggregate_unanimous(values: list) -> Any:
    """Return a single value if all non-None values in the list are identical.

    This function is used to aggregate values that should be the same across multiple
    extractions. It ensures consistency by raising an error when conflicting values
    are found.

    Args:
        values: List of values to check for consistency

    Returns:
        The single consistent value, or None if all values are None

    Raises:
        AggregationError: If the list contains multiple different non-None values
    """

    # if only None or empty list, return None
    if all(v is None for v in values):
        return None
    # filter out None values
    values = [v for v in values if v is not None]
    if len(set(values)) == 1:
        return values[0]
    raise AggregationError(f"Conflicting values for union with single entry: {set(values)}")


def _multi_entry_union(values: list[list | None]) -> list:
    """Return the union of all items from multiple lists.

    Combines items from all input lists, removing duplicates. Works with lists containing
    primitive types or dictionaries. None values (both None lists and None items within
    lists) are filtered out.

    Args:
        values: List of lists to union, where individual lists can be None

    Returns:
        Sorted list of unique items from all input lists
    """
    item_set: set = set()
    mapping = dict()
    for vs in values:
        if vs is not None:
            for item in vs:
                if item is not None:
                    item_hashable = make_hashable_simple(item)
                    item_set.add(item_hashable)
                    mapping[item_hashable] = item
    # return sorted list of unique items
    return [mapping[item_hashable] for item_hashable in sorted(item_set)]


def aggregate_unanimous(
    structured_outputs: InputType, skip_type_mismatches: bool = False
) -> OutputType:
    """Aggregate structured outputs with non-overlapping keys.

    Combines results from multiple extractions where each extraction is expected to
    populate different keys (e.g., when a complex schema is split into multiple simpler
    queries). Each key should appear with a non-None value in at most one extraction.

    Args:
        structured_outputs: list of structured outputs from multiple extractions
        skip_type_mismatches: If True, skips keys with inconsistent types across extractions
            instead of raising an error (default: False)

    Returns:
        aggregated structured output or None if all entries are None

    Raises:
        AggregationError: If the same key has non-None values in multiple extractions. (Through `_aggregate_unanimous`)
        NotImplementedError: If the encountered value is not in (str, int, float, bool, dict, list).
    """

    if all(res is None for res in structured_outputs):
        return None

    values_per_key, type_per_key = collect_values_and_type_per_key(
        structured_outputs, skip_type_mismatches=skip_type_mismatches
    )

    aggregated: dict[str, Any] = dict()
    for key, values in values_per_key.items():
        value_type = type_per_key.get(key, None)
        if value_type is None:
            # if all values are None
            aggregated[key] = None
        else:
            # Aggregate based on type: all non-None values must be identical, otherwise raise error
            if issubclass(value_type, (str, int, float, bool)):
                aggregated[key] = _aggregate_unanimous(values)
            elif issubclass(value_type, dict):
                # make dicts hashable for comparison
                values_hashable = [
                    make_hashable_simple(v) if v is not None else None for v in values
                ]
                majority_hashable = _aggregate_unanimous(values_hashable)
                # convert back to dict
                mapping = dict(zip(values_hashable, values))
                aggregated[key] = (
                    mapping[majority_hashable] if majority_hashable is not None else None
                )
            elif issubclass(value_type, list):
                values_hashable = [
                    make_hashable_simple(v) if v is not None else None for v in values
                ]
                majority_hashable = _aggregate_unanimous(values_hashable)
                # convert back to dict
                mapping = dict(zip(values_hashable, values))
                aggregated[key] = (
                    mapping[majority_hashable] if majority_hashable is not None else None
                )
            else:
                raise NotImplementedError(f"Unsupported value type for aggregation: {value_type}")

    return aggregated


def aggregate_single_majority_vote_multi_union(
    structured_outputs: InputType, skip_type_mismatches: bool = False
) -> OutputType:
    """Aggregate structured outputs from multiple extractions.

    Entries with the same key are aggregated based on their value types:
    - Primitive types (str, int, float, bool): majority vote
    - Dict types: majority vote
    - List types: union of all items across extractions

    This is meant to aggregate outputs from queries over different document chunks,
    where single-valued fields (primitives, dicts) should converge to a consistent
    value via majority vote, while multi-valued fields (lists) may contain different
    valid items from each chunk that should all be collected.

    Args:
        structured_outputs: list of structured outputs from multiple extractions
        skip_type_mismatches: If True, skips keys with inconsistent types across extractions
            instead of raising an error (default: False)

    Returns:
        aggregated structured output or None if all entries are None

    Raises:
        NotImplementedError: If the encountered value type is not in (str, int, float, bool, dict, list).
    """

    if all(res is None for res in structured_outputs):
        return None

    values_per_key, type_per_key = collect_values_and_type_per_key(
        structured_outputs, skip_type_mismatches=skip_type_mismatches
    )

    aggregated: dict[str, Any] = dict()
    for key, values in values_per_key.items():
        value_type = type_per_key.get(key, None)
        if value_type is None:
            # if all values are None
            aggregated[key] = None
        else:
            # Aggregate based on type
            if issubclass(value_type, (str, int, float, bool)):
                # single-value: this should be identical across all outputs, raises AggregationError if not
                aggregated[key] = _majority_vote(values, exclude_none=True)
            elif issubclass(value_type, dict):
                # single-value: this should be identical across all outputs, raises AggregationError if not
                # make dicts hashable for comparison
                values_hashable = [
                    make_hashable_simple(v) if v is not None else None for v in values
                ]
                majority_hashable = _majority_vote(values_hashable, exclude_none=True)
                # convert back to dict
                mapping = dict(zip(values_hashable, values))
                aggregated[key] = (
                    mapping[majority_hashable] if majority_hashable is not None else None
                )
            elif issubclass(value_type, list):
                # multi-value: union per item for list types
                aggregated[key] = _multi_entry_union(values)
            else:
                raise NotImplementedError(f"Unsupported value type for aggregation: {value_type}")

    return aggregated
