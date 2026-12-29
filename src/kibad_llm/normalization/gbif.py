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
) -> NormalizationResult:
    """Match a scientific name against GBIF.

    Blank names have no value and are skipped without querying GBIF.

    Args:
        name: Species name to resolve.
        min_confidence: Optional minimum GBIF match confidence percentage required to return a name.
        query_param: Query parameter name used to send `name` to GBIF.
        response_fields: Fields to keep after adding optional fields. Defaults to all fields.
        fill_missing_accepted_usage: Copy an accepted usage into a missing `acceptedUsage`.
        add_comparison_key: Add `comparisonKey` for nonblank names. Use `gbif:<accepted key>`
            for exact and variant matches with an accepted key and `name:<input>` otherwise.

    Returns:
        A result with the selected fields in `value`. A match that passes the confidence
        threshold counts as normalized if GBIF supplies a taxon identifier, name or
        classification, even at a higher rank. A fallback key alone contributes no
        coverage. Unmatched and below-threshold names have no value unless a comparison
        key is requested.

    Raises:
        ValueError: If `min_confidence` is outside 0–100, the response is not a JSON
            object, or a match lacks the integer confidence required for filtering.
        requests.RequestException: If the request fails, including an HTTP error.
    """
    _validate_min_confidence(min_confidence)
    if not name.strip():
        return NormalizationResult(value=None, is_normalized=False)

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
) -> list[NormalizationResult]:
    """Match scientific names against GBIF in one request.

    Blank names keep their positions in the output but are omitted from the request.

    Args:
        names: Scientific names to resolve. GBIF accepts up to 1,000 names per request.
        min_confidence: Optional minimum GBIF match confidence percentage required to return a name.
        query_param: Request-object field name used to send each scientific name to GBIF.
        response_fields: Fields to keep after adding optional fields. Defaults to all fields.
        fill_missing_accepted_usage: Copy an accepted usage into a missing `acceptedUsage`.
        add_comparison_key: Add `comparisonKey` using the same rules as `normalize_spezies`.

    Returns:
        One `NormalizationResult` per input in the original order, using the same
        field selection and coverage rules as `normalize_spezies`.

    Raises:
        ValueError: If `min_confidence` is outside 0–100, the batch exceeds 1,000 names,
            GBIF does not return a list of one object per requested name, or a match
            lacks the integer confidence required for filtering.
        requests.RequestException: If the request fails, including an HTTP error.
    """
    if len(names) > 1000:
        raise ValueError(
            f"Too many scientific names to resolve ({len(names)}). GBIF accepts up to 1,000 names per request."
        )

    _validate_min_confidence(min_confidence)
    query_indices = [index for index, name in enumerate(names) if name.strip()]
    normalizations = [NormalizationResult(value=None, is_normalized=False)] * len(names)
    if not query_indices:
        return normalizations

    response = requests.post(
        GBIF_SPECIES_BATCH_MATCH_URL,
        json=[{query_param: names[index]} for index in query_indices],
        timeout=10,
    )
    response.raise_for_status()
    matches = response.json()

    if not isinstance(matches, list) or len(matches) != len(query_indices):
        raise ValueError("GBIF returned an invalid batch match response")

    for index, match in zip(query_indices, matches, strict=True):
        normalizations[index] = _normalize_match_result(
            names[index],
            match,
            min_confidence,
            response_fields,
            fill_missing_accepted_usage=fill_missing_accepted_usage,
            add_comparison_key=add_comparison_key,
        )
    return normalizations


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
    if "status" not in usage or usage["status"] in ("ACCEPTED", "PROVISIONALLY_ACCEPTED"):
        return usage
    return None


def _meets_confidence(match: dict[str, Any], minimum: int | None) -> bool:
    """Check the confidence of a live or saved match when a threshold is set."""
    if minimum is None:
        return True
    confidence = match.get("diagnostics", {}).get("confidence")
    if not isinstance(confidence, int):
        raise ValueError("GBIF returned a match without a numeric confidence value")
    return confidence >= minimum


def _has_taxon_data(result: dict[str, Any]) -> bool:
    """Check whether GBIF supplied a taxon identifier or name at any rank."""
    fields = ("key", "name", "canonicalName", "normalizedName", "formattedName", "genericName")
    for record in ("usage", "acceptedUsage"):
        usage: dict[str, Any] = result.get(record) or {}
        for field in fields:
            value = usage.get(field)
            if isinstance(value, str) and value.strip():
                return True
    names = result.get("classification", {}).values()
    return any(isinstance(name, str) and name.strip() for name in names)


def _select_fields(
    result: dict[str, Any], response_fields: list[str] | None, fill_missing_accepted_usage: bool
) -> dict[str, Any]:
    """Apply output options without changing the coverage decision."""
    if fill_missing_accepted_usage and not result.get("acceptedUsage"):
        accepted = _accepted_usage(result)
        if accepted:
            result["acceptedUsage"] = accepted.copy()
    if response_fields is not None:
        result = _filter_nested_dict(result, response_fields)
    return result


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
        A partial match can contribute taxon data even when the comparison key falls
        back to the original input.

    Raises:
        ValueError: If the response is not a dictionary or a match lacks the integer
            confidence required for filtering. Nested fields follow the GBIF schema
            and are not validated here.
    """
    if not isinstance(response, dict):
        raise ValueError("GBIF returned an invalid match response")

    match_type = response["diagnostics"].get("matchType")
    matched = match_type != "NONE" and _meets_confidence(response, min_confidence)

    result = copy(response) if matched else {}
    if matched:
        result["classification"] = {
            entry["rank"]: entry["name"] for entry in response.get("classification", [])
        }

    is_normalized = _has_taxon_data(result)
    if add_comparison_key:
        accepted = _accepted_usage(result)
        key = accepted.get("key") if accepted else None
        use_identifier = (
            match_type in ("EXACT", "VARIANT") and isinstance(key, str) and bool(key.strip())
        )
        result["comparisonKey"] = f"gbif:{key}" if use_identifier else f"name:{name}"
    value = (
        _select_fields(result, response_fields, fill_missing_accepted_usage) if result else None
    )
    return NormalizationResult(value=value, is_normalized=is_normalized)


def _prepare_reference_value(
    args: argparse.Namespace, name: str, value: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Check a saved GBIF match against the requested options and select its fields."""
    needs_key = args.add_comparison_key and (
        args.response_fields is None or "comparisonKey" in args.response_fields
    )
    if needs_key and name.strip() and (value is None or "comparisonKey" not in value):
        raise ValueError(
            f"Missing comparisonKey for {name!r}. Use references with --add-comparison-key."
        )
    if value is None:
        return None
    key = value.get("comparisonKey")
    if (
        "comparisonKey" in value
        and key != f"name:{name}"
        and not (
            isinstance(key, str) and key.startswith("gbif:") and key.removeprefix("gbif:").strip()
        )
    ):
        raise ValueError(f"Invalid comparisonKey for {name!r}")
    if value != {"comparisonKey": f"name:{name}"} and not _meets_confidence(
        value, args.min_confidence
    ):
        raise ValueError(
            f"Saved match for {name!r} is below --min-confidence {args.min_confidence}. "
            "Regenerate the references with the same threshold."
        )
    if key is not None and not args.add_comparison_key:
        value.pop("comparisonKey")
        if not value:
            if key.startswith("gbif:"):
                raise ValueError(
                    f"Only a comparison key is saved for {name!r}. "
                    "Use --add-comparison-key or regenerate references without --response-fields."
                )
            return None
    return _select_fields(value, args.response_fields, args.fill_missing_accepted_usage)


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
    _validate_min_confidence(arguments.min_confidence)
    return partial(
        normalize_spezies,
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
    prepare_reference_value=_prepare_reference_value,
)
