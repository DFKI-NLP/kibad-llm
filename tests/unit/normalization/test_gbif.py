"""Test GBIF requests, match selection and normalization coverage."""

from unittest.mock import Mock

import pytest
import requests

from kibad_llm.normalization.gbif import (
    GBIF_SPECIES_BATCH_MATCH_URL,
    GBIF_SPECIES_MATCH_URL,
    NestedDict,
    _filter_nested_dict,
    _normalize_match_result,
    normalize_spezies,
    normalize_spezies_batch,
)
from kibad_llm.normalization.types import NormalizationResult


def test_normalize_spezies_requests_and_filters_default_canonical_name(monkeypatch) -> None:
    """Check the default query parameter and the canonical name in the full match.

    Args:
        monkeypatch: Record the GET request and return an exact match.
    """
    response = Mock()
    response.json.return_value = {
        "usage": {"matchType": "EXACT", "canonicalName": "Abies alba"},
        "diagnostics": {"matchType": "EXACT"},
    }
    request_get = Mock(return_value=response)
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", request_get)

    result = normalize_spezies("Abies alba Mill.")
    assert result.is_normalized
    assert result.value == {
        "classification": {},
        "diagnostics": {"matchType": "EXACT"},
        "usage": {"canonicalName": "Abies alba", "matchType": "EXACT"},
    }
    request_get.assert_called_once_with(
        GBIF_SPECIES_MATCH_URL,
        params={"scientificName": "Abies alba Mill."},
        timeout=10,
    )
    response.raise_for_status.assert_called_once_with()


def test_normalize_spezies_supports_custom_query_parameter_and_response_fields(
    monkeypatch,
) -> None:
    """Send the name under a custom query parameter and retain one nested field.

    Args:
        monkeypatch: Capture the query and supply a match with a normalized name.
    """
    response = Mock()
    response.json.return_value = {
        "usage": {"matchType": "EXACT", "normalizedName": "Abies alba"},
        "diagnostics": {"matchType": "EXACT"},
    }
    request_get = Mock(return_value=response)
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", request_get)

    result = normalize_spezies(
        "Abies alba Mill.",
        query_param="name",
        response_fields=["usage.normalizedName"],
    )
    assert result.value == {"usage": {"normalizedName": "Abies alba"}}
    assert result.is_normalized
    request_get.assert_called_once_with(
        GBIF_SPECIES_MATCH_URL,
        params={"name": "Abies alba Mill."},
        timeout=10,
    )


def test_normalize_spezies_rejects_matches_below_minimum_confidence(monkeypatch) -> None:
    """Discard a match below the confidence threshold and exclude it from coverage.

    Args:
        monkeypatch: Supply an exact match with confidence below the requested minimum.
    """
    response = Mock()
    response.json.return_value = {
        "usage": {"canonicalName": "Abies alba"},
        "diagnostics": {"matchType": "EXACT", "confidence": 90},
    }
    request_get = Mock(return_value=response)
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", request_get)

    result = normalize_spezies("Abies alba Mill.", min_confidence=95)
    assert result == NormalizationResult(value=None, is_normalized=False)


def test_normalize_spezies_returns_all_fields_and_normalizes_classification(monkeypatch) -> None:
    """Index the classification by rank while retaining the other match fields.

    Args:
        monkeypatch: Supply a GBIF classification with kingdom and class entries.
    """
    response = Mock()
    response.json.return_value = {
        "classification": [
            {"key": "6", "name": "Plantae", "rank": "KINGDOM"},
            {"key": "7707728", "name": "Pinopsida", "rank": "CLASS"},
        ],
        "diagnostics": {"matchType": "EXACT"},
        "usage": {"canonicalName": "Abies alba"},
    }
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", Mock(return_value=response))

    assert normalize_spezies("Abies alba Mill.", response_fields=None).value == {
        "classification": {"KINGDOM": "Plantae", "CLASS": "Pinopsida"},
        "diagnostics": {"matchType": "EXACT"},
        "usage": {"canonicalName": "Abies alba"},
    }


def test_normalize_spezies_empty_or_no_response_field_list(
    monkeypatch,
) -> None:
    """Compare retaining all fields with explicitly selecting none.

    Args:
        monkeypatch: Return the same exact match for both field selections.
    """
    response = Mock()
    response.json.return_value = {
        "diagnostics": {"matchType": "EXACT"},
        "usage": {"canonicalName": "Abies alba"},
    }
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", Mock(return_value=response))

    # if no response_fields are specified, the entire response is returned
    result = normalize_spezies("Abies alba Mill.", response_fields=None)
    assert result.value == response.json.return_value | {"classification": {}}

    # if an empty list of response_fields is specified, an empty dict is returned
    result = normalize_spezies("Abies alba Mill.", response_fields=[])
    assert result == NormalizationResult(value={}, is_normalized=True)


def test_normalize_spezies_reports_no_match(monkeypatch) -> None:
    """Exclude an unmatched name from coverage even at maximum confidence.

    Args:
        monkeypatch: Supply a response with match type `NONE` and confidence 100.
    """
    response = Mock()
    response.json.return_value = {"diagnostics": {"matchType": "NONE", "confidence": 100}}
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", Mock(return_value=response))

    result = normalize_spezies("not-a-real-species-xyzzy")
    assert result == NormalizationResult(value=None, is_normalized=False)


@pytest.mark.parametrize(
    ("match_type", "add_comparison_key", "expected"),
    [
        ("HIGHERRANK", False, NormalizationResult(value={}, is_normalized=True)),
        ("HIGHERRANK", True, NormalizationResult(value={}, is_normalized=True)),
        ("NONE", False, NormalizationResult(value=None, is_normalized=False)),
        ("NONE", True, NormalizationResult(value={}, is_normalized=False)),
    ],
)
def test_match_status_is_independent_of_selected_fields(
    match_type, add_comparison_key, expected
) -> None:
    """Distinguish a higher-rank match from a fallback after filtering out all fields.

    Args:
        match_type: GBIF diagnostic for a higher-rank match or an unresolved name.
        add_comparison_key: Whether to add a comparison key before filtering.
        expected: Filtered value and coverage decision for this combination.
    """
    response = {"diagnostics": {"matchType": match_type}}
    if match_type == "HIGHERRANK":
        response["usage"] = {"key": "216", "status": "ACCEPTED"}

    result = _normalize_match_result(
        "Plecoptera",
        response,
        min_confidence=None,
        response_fields=[],
        fill_missing_accepted_usage=False,
        add_comparison_key=add_comparison_key,
    )
    assert result == expected


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"usage": {"name": "Abies alba Mill."}}, True),
        ({"acceptedUsage": {"canonicalName": "Abies alba"}}, True),
        ({"acceptedUsage": {"key": "123"}}, True),
        ({"classification": [{"rank": "GENUS", "name": "Abies"}]}, True),
        ({}, False),
        ({"usage": {"status": "ACCEPTED", "rank": "SPECIES"}}, False),
        ({"usage": {"key": " ", "name": ""}, "acceptedUsage": {"canonicalName": None}}, False),
        ({"classification": [{"rank": "GENUS", "name": " "}]}, False),
    ],
)
@pytest.mark.parametrize("add_comparison_key", [False, True])
@pytest.mark.parametrize("fill_missing_accepted_usage", [False, True])
def test_coverage_requires_taxon_data_before_output_options(
    data, expected, add_comparison_key, fill_missing_accepted_usage
) -> None:
    """Determine coverage from taxon data before applying output options.

    Args:
        data: Match fields to combine with the exact-match diagnostics.
        expected: Whether these fields identify a taxon at any rank.
        add_comparison_key: Whether to generate a comparison key.
        fill_missing_accepted_usage: Whether to copy an eligible usage into `acceptedUsage`.
    """
    result = _normalize_match_result(
        "Abies alba",
        {"diagnostics": {"matchType": "EXACT", "confidence": 99}, **data},
        min_confidence=99,
        response_fields=[],
        fill_missing_accepted_usage=fill_missing_accepted_usage,
        add_comparison_key=add_comparison_key,
    )
    assert result == NormalizationResult(value={}, is_normalized=expected)


@pytest.mark.parametrize("status", ["ACCEPTED", "PROVISIONALLY_ACCEPTED", None])
def test_fill_missing_accepted_usage_copies_the_matched_usage(monkeypatch, status) -> None:
    """Copy the matched usage without modifying the original GBIF response.

    Args:
        monkeypatch: Supply a match with no separate accepted record.
        status: Status of the matched usage, or `None` to omit the field.
    """
    usage = {"key": "2668958", "canonicalName": "Sphagnum"}
    if status is not None:
        usage["status"] = status
    response = Mock()
    response.json.return_value = {"usage": usage, "diagnostics": {"matchType": "EXACT"}}
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", Mock(return_value=response))

    result = normalize_spezies("Sphagnum", fill_missing_accepted_usage=True)

    assert result.is_normalized
    assert result.value is not None
    assert result.value["acceptedUsage"] == result.value["usage"] == usage
    assert result.value["acceptedUsage"] is not result.value["usage"]
    assert "comparisonKey" not in result.value
    assert "acceptedUsage" not in response.json.return_value


@pytest.mark.parametrize(
    "match",
    [
        {"usage": {"key": "2286069", "status": "MISAPPLIED"}},
        {"usage": {"key": "2286069", "status": "SYNONYM"}},
        {"usage": {"key": "2286069", "status": "AMBIGUOUS_SYNONYM"}},
        {"usage": {"key": "2286069", "status": None}},
        {"usage": {"key": "2286069"}, "synonym": True},
    ],
)
def test_missing_accepted_usage_for_unaccepted_name_keeps_input(monkeypatch, match) -> None:
    """Count a matched usage while retaining the input as its comparison key.

    Args:
        monkeypatch: Return the specified match without an accepted record.
        match: Usage and flags that prevent treating the matched name as accepted.
    """
    response = Mock()
    response.json.return_value = {**match, "diagnostics": {"matchType": "EXACT"}}
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", Mock(return_value=response))

    result = normalize_spezies(
        "Crassostrea gigas",
        fill_missing_accepted_usage=True,
        add_comparison_key=True,
        response_fields=["acceptedUsage.key", "comparisonKey"],
    )
    assert result.is_normalized
    assert result.value == {"comparisonKey": "name:Crassostrea gigas"}


def test_batch_uses_accepted_key_for_synonym_and_variant(monkeypatch) -> None:
    """Resolve a synonym and a variant to the same accepted key before field selection.

    Args:
        monkeypatch: Return both matches in a single batch response.
    """
    accepted = {"key": "7820753", "canonicalName": "Magallana gigas", "status": "ACCEPTED"}
    response = Mock()
    response.json.return_value = [
        {
            "usage": {"key": "2286069", "status": "SYNONYM"},
            "acceptedUsage": accepted,
            "diagnostics": {"matchType": "EXACT"},
        },
        {"usage": accepted, "diagnostics": {"matchType": "VARIANT"}},
    ]
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.post", Mock(return_value=response))

    expected = NormalizationResult(
        value={
            "acceptedUsage": {"canonicalName": "Magallana gigas"},
            "comparisonKey": "gbif:7820753",
        },
        is_normalized=True,
    )
    assert normalize_spezies_batch(
        ["Crassostrea gigas", "Magallana gigas"],
        fill_missing_accepted_usage=True,
        add_comparison_key=True,
        response_fields=["acceptedUsage.canonicalName", "comparisonKey"],
    ) == [expected, expected]


def test_batch_comparison_keys_preserve_fallback_names_in_input_order(monkeypatch) -> None:
    """Keep fallback names in input order alongside an exact match at the threshold.

    Args:
        monkeypatch: Supply a batch with several match types and confidence levels.
    """
    response = Mock()
    response.json.return_value = [
        {"diagnostics": {"matchType": "NONE"}},
        {"diagnostics": {"matchType": "HIGHERRANK", "confidence": 99}, "usage": {"key": "1"}},
        {"diagnostics": {"matchType": "EXACT", "confidence": 89}, "usage": {"key": "2"}},
        {"diagnostics": {"matchType": "EXACT", "confidence": 90}, "usage": {"key": "3"}},
        {"diagnostics": {"matchType": "AMBIGUOUS", "confidence": 100}, "usage": {"key": "4"}},
        {
            "diagnostics": {"matchType": "EXACT", "confidence": 100},
            "usage": {"key": "2286069", "status": "SYNONYM"},
            "acceptedUsage": {"canonicalName": "Magallana gigas"},
        },
    ]
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.post", Mock(return_value=response))

    results = normalize_spezies_batch(
        [" No match ", "Evadne spp.", "Low confidence", "Exact", "Ambiguous", "No key"],
        min_confidence=90,
        add_comparison_key=True,
        response_fields=["comparisonKey", "acceptedUsage.key"],
    )
    normalized = [result.is_normalized for result in results]
    assert normalized == [False, True, False, True, True, True]
    assert [result.value for result in results] == [
        {"comparisonKey": "name: No match "},
        {"comparisonKey": "name:Evadne spp."},
        {"comparisonKey": "name:Low confidence"},
        {"comparisonKey": "gbif:3"},
        {"comparisonKey": "name:Ambiguous"},
        {"comparisonKey": "name:No key"},
    ]


@pytest.mark.parametrize("add_comparison_key", [False, True])
def test_blank_input_skips_request(monkeypatch, add_comparison_key) -> None:
    """Skip the GBIF lookup and return no value for a whitespace-only name.

    Args:
        monkeypatch: Record any unexpected single-name request.
        add_comparison_key: Whether the caller requested a comparison key.
    """
    get = Mock()
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", get)

    result = normalize_spezies("  ", add_comparison_key=add_comparison_key)
    assert result == NormalizationResult(value=None, is_normalized=False)
    get.assert_not_called()


@pytest.mark.parametrize("add_comparison_key", [False, True])
def test_all_blank_batch_skips_request(monkeypatch, add_comparison_key) -> None:
    """Return one missing result per blank input without querying GBIF.

    Args:
        monkeypatch: Record any unexpected batch request.
        add_comparison_key: Whether the caller requested comparison keys.
    """
    post = Mock()
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.post", post)

    results = normalize_spezies_batch(["", "  "], add_comparison_key=add_comparison_key)
    assert results == [NormalizationResult(value=None, is_normalized=False)] * 2
    post.assert_not_called()


def test_batch_skips_blanks_and_preserves_positions_and_duplicates(monkeypatch) -> None:
    """Pair each match or fallback with its original input after skipping blanks.

    Args:
        monkeypatch: Record the submitted names and supply results for the nonblank entries.
    """
    exact = {
        "diagnostics": {"matchType": "EXACT"},
        "usage": {"key": "216", "status": "ACCEPTED"},
    }
    response = Mock()
    response.json.return_value = [exact, {"diagnostics": {"matchType": "NONE"}}, exact]
    post = Mock(return_value=response)
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.post", post)

    results = normalize_spezies_batch(
        ["", "Insecta", "  ", "Unknown", "Insecta", ""],
        add_comparison_key=True,
        response_fields=["comparisonKey"],
    )

    post.assert_called_once_with(
        GBIF_SPECIES_BATCH_MATCH_URL,
        json=[{"scientificName": name} for name in ["Insecta", "Unknown", "Insecta"]],
        timeout=10,
    )
    blank = NormalizationResult(value=None, is_normalized=False)
    matched = NormalizationResult(value={"comparisonKey": "gbif:216"}, is_normalized=True)
    fallback = NormalizationResult(value={"comparisonKey": "name:Unknown"}, is_normalized=False)
    assert results == [blank, matched, blank, fallback, matched, blank]


def test_normalize_spezies_propagates_gbif_request_errors(monkeypatch) -> None:
    request_get = Mock(side_effect=requests.ConnectionError)
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", request_get)

    with pytest.raises(requests.ConnectionError):
        normalize_spezies("Abies alba Mill.")


@pytest.mark.parametrize("min_confidence", [-1, 101])
def test_normalize_spezies_rejects_out_of_range_minimum_confidence(
    min_confidence: int,
) -> None:
    with pytest.raises(ValueError, match="min_confidence must be between 0 and 100"):
        normalize_spezies("Abies alba Mill.", min_confidence=min_confidence)


def test_normalize_spezies_batch_posts_names_and_normalizes_results_in_input_order(
    monkeypatch,
) -> None:
    """Check the batch payload and the position of each result after confidence filtering.

    Args:
        monkeypatch: Capture the POST request and supply results above and below the threshold.
    """
    response = Mock()
    response.json.return_value = [
        {
            "usage": {"canonicalName": "Abies alba"},
            "diagnostics": {"matchType": "EXACT", "confidence": 100},
        },
        {"usage": {}, "diagnostics": {"matchType": "NONE", "confidence": 100}},
        {
            "usage": {"canonicalName": "Abies"},
            "diagnostics": {"matchType": "HIGHERRANK", "confidence": 94},
        },
    ]
    request_post = Mock(return_value=response)
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.post", request_post)

    results = normalize_spezies_batch(
        ["Abies alba Mill.", "not-a-real-species-xyzzy", "Abies albaa"],
        min_confidence=95,
    )
    assert [result.is_normalized for result in results] == [True, False, False]
    assert [result.value for result in results] == [
        {
            "classification": {},
            "diagnostics": {"confidence": 100, "matchType": "EXACT"},
            "usage": {"canonicalName": "Abies alba"},
        },
        None,
        None,
    ]
    request_post.assert_called_once_with(
        GBIF_SPECIES_BATCH_MATCH_URL,
        json=[
            {"scientificName": "Abies alba Mill."},
            {"scientificName": "not-a-real-species-xyzzy"},
            {"scientificName": "Abies albaa"},
        ],
        timeout=10,
    )
    response.raise_for_status.assert_called_once_with()


def test_normalize_spezies_batch_rejects_more_than_one_thousand_names(monkeypatch) -> None:
    request_post = Mock()
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.post", request_post)

    with pytest.raises(ValueError, match="GBIF accepts up to 1,000 names"):
        normalize_spezies_batch(["Abies alba"] * 1001)

    request_post.assert_not_called()


@pytest.mark.parametrize("batch_response", [{}, [{}, {}]])
def test_normalize_spezies_batch_rejects_invalid_response_shape(
    monkeypatch, batch_response
) -> None:
    response = Mock()
    response.json.return_value = batch_response
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.post", Mock(return_value=response))

    with pytest.raises(ValueError, match="GBIF returned an invalid batch match response"):
        normalize_spezies_batch(["Abies alba"])


def test_filter_nested_dict_preserves_selected_common_prefixes_and_ignores_invalid_paths() -> None:
    response: NestedDict = {
        "diagnostics": {"confidence": 94, "matchType": "HIGHERRANK"},
        "usage": {"canonicalName": "Abies", "rank": "GENUS"},
    }

    assert _filter_nested_dict(
        response,
        ["usage.canonicalName", "usage.rank", "diagnostics.missing", "usage.rank.value", ""],
    ) == {"usage": {"canonicalName": "Abies", "rank": "GENUS"}}


@pytest.mark.slow
def test_normalize_spezies_live_gbif_endpoint() -> None:
    """Check the classification and match diagnostics returned by GBIF for `Abies albaa`."""
    result = normalize_spezies(
        "Abies albaa",
        response_fields=[
            "classification",
            "diagnostics.matchType",
            "diagnostics.confidence",
        ],
    )
    assert result.is_normalized
    assert result.value == {
        "classification": {
            "CLASS": "Pinopsida",
            "FAMILY": "Pinaceae",
            "GENUS": "Abies",
            "KINGDOM": "Plantae",
            "ORDER": "Pinales",
            "PHYLUM": "Tracheophyta",
        },
        "diagnostics": {
            "confidence": 94,
            "matchType": "HIGHERRANK",
        },
    }
