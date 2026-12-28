"""GBIF name normalization helpers.

Functions:
    normalize_spezies: Match a scientific name against GBIF.
    normalize_spezies_batch: Resolve multiple scientific names in one GBIF request.
    create_normalizer: Create a normalizer that reports coverage to the CLI.

Attributes:
    METHOD: GBIF options, help text and normalizer factory for the CLI.
"""

import argparse
from copy import copy
from functools import partial
import logging
from typing import Any, TypeAlias, TypeGuard

import requests

from .types import NormalizationMethod, NormalizationResult, Normalizer

GBIF_SPECIES_MATCH_URL = "https://api.gbif.org/v2/species/match"
GBIF_SPECIES_BATCH_MATCH_URL = "https://api.gbif.org/v2/species/match"
DEFAULT_QUERY_PARAM = "scientificName"

logger = logging.getLogger(__name__)


def normalize_spezies(
    name: str,
    min_confidence: int | None = None,
    query_param: str = DEFAULT_QUERY_PARAM,
    response_fields: list[str] | None = None,
    *,
    fill_missing_accepted_usage: bool = False,
    add_comparison_key: bool = False,
) -> dict[str, Any] | None:
    """Match a scientific name against GBIF.

    Args:
        name: Species name to resolve.
        min_confidence: Optional minimum GBIF match confidence percentage required to return a name.
        query_param: Query parameter name used to send `name` to GBIF.
        response_fields: Fields to keep after adding optional fields. Defaults to all fields.
        fill_missing_accepted_usage: Copy an accepted usage into a missing `acceptedUsage`.
        add_comparison_key: Add `comparisonKey` for nonblank names. Use `gbif:<accepted key>`
            for exact and variant matches with an accepted key and `name:<input>` otherwise.

    Returns:
        The requested fields. Unmatched and below-threshold names return `None` unless a
        comparison key is requested, in which case only the input-based key is available.

    Raises:
        ValueError: If `min_confidence` is not between 0 and 100, inclusive.
        ValueError: If GBIF returns an invalid match response.
        requests.RequestException: If the GBIF Species Match API request fails.
        requests.HTTPError: If the GBIF Species Match API returns a non-200 status code.
    """
    return _normalize_spezies_with_status(
        name,
        min_confidence=min_confidence,
        query_param=query_param,
        response_fields=response_fields,
        fill_missing_accepted_usage=fill_missing_accepted_usage,
        add_comparison_key=add_comparison_key,
    ).value


def _normalize_spezies_with_status(
    name: str,
    *,
    min_confidence: int | None,
    query_param: str,
    response_fields: list[str] | None,
    fill_missing_accepted_usage: bool,
    add_comparison_key: bool,
) -> NormalizationResult:
    """Request a single GBIF match and keep its status for coverage counts."""
    _validate_min_confidence(min_confidence)

    response = requests.get(
        GBIF_SPECIES_MATCH_URL,
        params={query_param: name},
        timeout=10,
    )
    response.raise_for_status()
    result = response.json()

    return _normalize_match_result(
        name,
        result,
        min_confidence,
        response_fields,
        fill_missing_accepted_usage=fill_missing_accepted_usage,
        add_comparison_key=add_comparison_key,
    )


def normalize_spezies_batch(
    names: list[str],
    min_confidence: int | None = None,
    query_param: str = DEFAULT_QUERY_PARAM,
    response_fields: list[str] | None = None,
    *,
    fill_missing_accepted_usage: bool = False,
    add_comparison_key: bool = False,
) -> list[dict[str, Any] | None]:
    """Match scientific names against GBIF in one request.

    Args:
        names: Scientific names to resolve. GBIF accepts up to 1,000 names per request.
        min_confidence: Optional minimum GBIF match confidence percentage required to return a name.
        query_param: Request-object field name used to send each scientific name to GBIF.
        response_fields: Fields to keep after adding optional fields. Defaults to all fields.
        fill_missing_accepted_usage: Copy an accepted usage into a missing `acceptedUsage`.
        add_comparison_key: Add `comparisonKey` using the same rules as `normalize_spezies`.

    Returns:
        One result per input name in order. Unmatched and below-threshold names return
        `None` unless an input-based comparison key is requested.

    Raises:
        ValueError: If `min_confidence` is not between 0 and 100, inclusive.
        ValueError: If GBIF returns an invalid batch match response.
        requests.RequestException: If the GBIF Species Match API request fails.
        requests.HTTPError: If the GBIF Species Match API returns a non-200 status code.
    """
    if len(names) > 1000:
        raise ValueError(
            f"Too many Scientific names to resolve ({len(names)}). GBIF accepts up to 1,000 names per request."
        )

    _validate_min_confidence(min_confidence)

    response = requests.post(
        GBIF_SPECIES_BATCH_MATCH_URL,
        json=[{query_param: name} for name in names],
        timeout=10,
    )
    response.raise_for_status()
    results = response.json()

    if not isinstance(results, list) or len(results) != len(names):
        raise ValueError("GBIF returned an invalid batch match response")

    return [
        _normalize_match_result(
            name,
            result,
            min_confidence,
            response_fields,
            fill_missing_accepted_usage=fill_missing_accepted_usage,
            add_comparison_key=add_comparison_key,
        ).value
        for name, result in zip(names, results, strict=True)
    ]


def _validate_min_confidence(min_confidence: int | None) -> None:
    """Validate an optional GBIF confidence percentage.

    Args:
        min_confidence: Minimum acceptable GBIF match confidence percentage, or `None` to
            disable confidence filtering.

    Raises:
        ValueError: If `min_confidence` is outside the inclusive range from 0 to 100.
    """
    if min_confidence is not None and not 0 <= min_confidence <= 100:
        raise ValueError("min_confidence must be between 0 and 100")


Terminal: TypeAlias = str | int | float | list[Any] | tuple[Any, ...] | None
NestedDict: TypeAlias = dict[str, "NestedDict | Terminal"]
NestedValue: TypeAlias = NestedDict | Terminal


def _is_nested_dict(value: NestedValue) -> TypeGuard[NestedDict]:
    """Return whether a nested value is another nested dictionary."""
    return isinstance(value, dict)


def _filter_nested_dict(
    nested_dict: NestedDict,
    keep_fields: list[str],
    sep: str = ".",
) -> NestedDict:
    """Keep selected fields from a nested dictionary.

    Fields can use the specified separator to access nested fields, such as ``"author.name"``.
    Missing paths and paths that traverse through terminal values are ignored.

    Args:
        nested_dict: Nested dictionary to filter.
        keep_fields: List of fields to keep. Each field can be a nested path using the specified separator.
        sep: Separator used to split nested field paths. Defaults to ".".

    Returns:
        A new nested dictionary containing only the requested fields.
    """
    filtered_dict: NestedDict = {}

    for field in keep_fields:
        if not field:
            continue

        keys = field.split(sep)
        current_source = nested_dict

        for key in keys[:-1]:
            source_value = current_source.get(key)

            # The requested path either does not exist or passes through
            # a terminal value.
            if not _is_nested_dict(source_value):
                break
            current_source = source_value
        else:
            last_key = keys[-1]
            if last_key not in current_source:
                continue

            current_target = filtered_dict
            for key in keys[:-1]:
                target_value = current_target.get(key)
                if _is_nested_dict(target_value):
                    current_target = target_value
                else:
                    next_target: NestedDict = {}
                    current_target[key] = next_target
                    current_target = next_target
            current_target[last_key] = current_source[last_key]

    return filtered_dict


def _accepted_usage(response: dict[str, Any]) -> dict[str, Any] | None:
    """Prefer GBIF's accepted record and never promote a synonym to its own accepted name."""
    accepted = response.get("acceptedUsage")
    if accepted:
        return accepted
    usage = response.get("usage")
    if not usage or response.get("synonym"):
        return None
    if usage.get("status") in (None, "ACCEPTED", "PROVISIONALLY_ACCEPTED"):
        return usage
    return None


def _normalize_match_result(
    name: str,
    response: object,
    min_confidence: int | None,
    response_fields: list[str] | None,
    *,
    fill_missing_accepted_usage: bool,
    add_comparison_key: bool,
) -> NormalizationResult:
    """Prepare a GBIF match and optional comparison fields before selecting output fields.

    Args:
        name: Original input used for the fallback comparison key.
        response: Response object returned for a single GBIF name-match request.
        min_confidence: Minimum acceptable GBIF match confidence percentage, or `None` to
            disable confidence filtering.
        response_fields: Nested paths to keep or `None` for all fields.
        fill_missing_accepted_usage: Include the accepted record for non-synonyms.
        add_comparison_key: Include an accepted taxon identifier or the original input.

    Returns:
        The requested fields and the normalization status determined before field selection.
        Input-based fallbacks and missing values do not count as successful normalizations.

    Raises:
        ValueError: If the response is invalid or lacks a confidence required for filtering.
    """
    if not isinstance(response, dict):
        raise ValueError("GBIF returned an invalid match response")

    if add_comparison_key and not name.strip():
        return NormalizationResult(value=None, is_normalized=False)

    match_type = response["diagnostics"].get("matchType")
    matched = match_type != "NONE"
    if matched and min_confidence is not None:
        confidence = response["diagnostics"].get("confidence")
        if not isinstance(confidence, int):
            raise ValueError("GBIF returned a match without a numeric confidence value")
        matched = confidence >= min_confidence

    if not matched and not add_comparison_key:
        return NormalizationResult(value=None, is_normalized=False)

    result = copy(response) if matched else {}
    if matched:
        result["classification"] = {
            entry["rank"]: entry["name"] for entry in response.get("classification", [])
        }

    accepted = (
        _accepted_usage(result) if fill_missing_accepted_usage or add_comparison_key else None
    )
    if fill_missing_accepted_usage and accepted and not result.get("acceptedUsage"):
        result["acceptedUsage"] = accepted.copy()

    is_normalized = matched
    if add_comparison_key:
        key = accepted.get("key") if accepted else None
        is_normalized = (
            match_type in ("EXACT", "VARIANT") and isinstance(key, str) and bool(key.strip())
        )
        result["comparisonKey"] = f"gbif:{key}" if is_normalized else f"name:{name}"

    if response_fields is not None:
        result = _filter_nested_dict(result, response_fields)
    return NormalizationResult(value=result, is_normalized=is_normalized)


CLI_HELP_TEXT = "Normalize species names with the GBIF Species Match API."
CLI_DESCRIPTION_TEXT = (
    "Match scientific names against GBIF's taxonomy. The returned classification is converted "
    "from GBIF's list of records to a mapping keyed by taxonomic rank, such as 'GENUS': 'Sphagnum'."
)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add GBIF Species Match API options to a command-line parser."""
    parser.add_argument(
        "--min-confidence",
        type=int,
        default=None,
        help="Minimum GBIF match confidence percentage required to return a name.",
    )
    parser.add_argument(
        "--query-param",
        default=DEFAULT_QUERY_PARAM,
        help="Query parameter name used to send the species name to GBIF.",
    )
    parser.add_argument(
        "--fill-missing-accepted-usage",
        action="store_true",
        help="Copy an accepted usage into acceptedUsage when GBIF omits it.",
    )
    parser.add_argument(
        "--add-comparison-key",
        action="store_true",
        help="Add comparisonKey using gbif:<accepted key> for exact or variant matches "
        "with an accepted key and name:<input> otherwise.",
    )
    parser.add_argument(
        "--response-fields",
        default=None,
        nargs="+",
        help="Fields to keep after adding optional fields. If not provided, "
        "all fields will be returned. Entries can contain '.' to access nested fields, "
        "e.g. 'classification.GENUS'.",
    )


def create_normalizer(arguments: argparse.Namespace) -> Normalizer:
    """Create a GBIF normalizer that returns the selected fields and normalization status."""
    logger.info(
        f"Creating GBIF normalizer with query_param={arguments.query_param}, "
        f"response_fields={arguments.response_fields}, min_confidence={arguments.min_confidence}, "
        f"fill_missing_accepted_usage={arguments.fill_missing_accepted_usage}, "
        f"add_comparison_key={arguments.add_comparison_key}"
    )
    return partial(
        _normalize_spezies_with_status,
        min_confidence=arguments.min_confidence,
        query_param=arguments.query_param,
        response_fields=arguments.response_fields,
        fill_missing_accepted_usage=arguments.fill_missing_accepted_usage,
        add_comparison_key=arguments.add_comparison_key,
    )


METHOD = NormalizationMethod(
    add_arguments=add_arguments,
    create_normalizer=create_normalizer,
    help=CLI_HELP_TEXT,
    description=CLI_DESCRIPTION_TEXT,
)
