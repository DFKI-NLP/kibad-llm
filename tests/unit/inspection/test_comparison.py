"""Verify the comparison rules and paths exported for prediction review."""

import json

import pytest

from kibad_llm.config import PROJ_ROOT
from kibad_llm.inspection.comparison import compare, prediction_paths


def test_dashboard_example_matches_exporter() -> None:
    """Keep the comparisons shown in Load example consistent with the exporter."""
    path = PROJ_ROOT / "docs" / "prediction-dashboard" / "example.json"
    example = json.loads(path.read_text(encoding="utf-8"))
    for document in example["documents"]:
        reference, actual = compare(document["prediction"], document["reference"])
        assert reference == document["reference"]
        assert actual == document["comparison"], document["file_name"]


def _leaves(node):
    """Collect leaf values and statuses for assertions.

    Args:
        node: Root of the comparison subtree to inspect.

    Returns:
        Value and status pairs in display order.
    """
    if node["kind"] == "leaf":
        return [(node["value"], node["status"])]
    if node["kind"] == "object":
        children = node["fields"].values()
    elif node["kind"] == "alternatives":
        children = [node["prediction"], node["reference"]]
    else:
        children = node["items"]
    return [leaf for child in children for leaf in _leaves(child)]


def test_link_reordered_and_deduplicated_request_values() -> None:
    """Link all occurrences that survive aggregation, including reordered records."""
    fern = {"name": "fern", "habitat": "pond"}
    oak = {"name": "oak", "habitat": "forest"}
    prediction = {"taxa": [oak, fern], "habitat": ["forest", "pond"]}
    request = {
        "taxa": [{"habitat": "pond", "name": "fern", "rank": None}, oak],
        "habitat": ["pond", "pond", "meadow"],
    }
    links = prediction_paths(request, prediction)
    assert links[("taxa", 0, "name")] == ("taxa", 1, "name")
    assert links[("taxa", 1, "habitat")] == ("taxa", 0, "habitat")
    assert links[("habitat", 0)] == links[("habitat", 1)] == ("habitat", 1)
    assert ("habitat", 2) not in links
    assert prediction_paths({"habitat": ["pond"]}, prediction) == {("habitat", 0): ("habitat", 1)}


def test_ambiguous_or_conflicting_records_have_no_prediction_link() -> None:
    """Avoid guessing a target from a shared leaf value or an ambiguous duplicate."""
    request = {"location": {"town": "Bremen", "country": "Germany"}, "habitat": ["pond"]}
    prediction = {
        "location": {"town": "Berlin", "country": "Germany"},
        "habitat": ["pond", "pond"],
    }
    assert prediction_paths(request, prediction) == {}
    assert prediction_paths(request, None) == {}
    assert prediction_paths({"count": True}, {"count": 1}) == {}


def test_pairs_reordered_values_once_and_preserves_prediction_indices():
    """Pair repeated values one-to-one and keep their original prediction paths."""
    _, view = compare(
        {"habitat": ["forest", "pond", "forest", "meadow"]},
        {"habitat": ["pond", "river", "forest"]},
    )
    assert _leaves(view) == [
        ("forest", "correct"),
        ("pond", "correct"),
        ("forest", "missing-reference"),
        ("meadow", "missing-reference"),
        ("river", "missing-prediction"),
    ]
    items = view["fields"]["habitat"]["items"]
    assert [item.get("prediction_path") for item in items] == [
        ["habitat", 0],
        ["habitat", 1],
        ["habitat", 2],
        ["habitat", 3],
        None,
    ]
    assert [item.get("reference_path") for item in items] == [
        ["habitat", 2],
        ["habitat", 0],
        None,
        None,
        ["habitat", 1],
    ]


def test_distinguishes_unavailable_reference_empty_reference_and_absent_prediction():
    """Show the statuses for unavailable, empty, and populated references."""
    prediction = {"habitat": ["forest"], "species_group": None}
    _, unavailable = compare(prediction, None)
    assert _leaves(unavailable) == [
        ("forest", "ungraded"),
        (None, "ungraded"),
    ]
    _, empty = compare(prediction, {})
    assert _leaves(empty) == [
        ("forest", "missing-reference"),
        (None, "ungraded"),
    ]
    _, reference_only = compare(None, prediction)
    assert _leaves(reference_only) == [
        ("forest", "missing-prediction"),
        (None, "ungraded"),
    ]
    assert compare(None, None) == (None, None)


def test_pairs_original_records_by_shared_fields_only() -> None:
    """Extra fields on either side cannot prevent a species group match."""
    selected, view = compare(
        {"taxa": [{"species_group": "plants", "german_name": "Eiche"}]},
        {"taxa": [{"species_group": "plants", "collective_term": False}]},
        fields={"taxa": {"species_group": {}}},
    )
    assert selected == {"taxa": [{"species_group": "plants"}]}
    assert _leaves(view) == [("plants", "correct"), ("Eiche", "ungraded")]


def test_pairs_equal_records_despite_object_key_order_and_null_fields():
    """Treat reordered fields and omitted nulls as equivalent during alignment."""
    _, view = compare(
        {"records": [{"group": "plants", "rank": "family", "name": None}]},
        {"records": [{"rank": "family", "group": "plants"}]},
    )
    assert _leaves(view) == [("plants", "correct"), ("family", "correct"), (None, "ungraded")]


def test_prefers_scientific_name_and_uses_unique_german_name_as_fallback():
    """Pair taxa by scientific name first, then use an unambiguous German name."""
    _, view = compare(
        {"taxa": [{"scientific_name": "A", "german_name": "fern"}, {"german_name": "pine"}]},
        {
            "taxa": [
                {"scientific_name": "A", "german_name": "oak"},
                {"german_name": "fern"},
                {"german_name": "pine", "group": "plants"},
            ]
        },
    )
    items = view["fields"]["taxa"]["items"]
    assert [_leaves(item) for item in items] == [
        [("A", "correct"), ("fern", "missing-reference"), ("oak", "missing-prediction")],
        [("pine", "correct"), ("plants", "missing-prediction")],
        [("fern", "missing-prediction")],
    ]


@pytest.mark.parametrize("identities", [(), (("scientific_name",),)])
def test_record_identity_override_applies_only_to_the_named_list(identities) -> None:
    """Keep exact and unrelated default matches when removing the German name fallback."""
    oak = {"scientific_name": "Quercus"}
    prediction = {
        "taxa": [oak, {"german_name": "Farn", "scientific_name": "A"}],
        "ecosystem_type": [{"term": "pond", "category": "water"}],
    }
    reference = {
        "taxa": [{"german_name": "Farn", "scientific_name": "B"}, oak],
        "ecosystem_type": [{"term": "pond", "category": "freshwater"}],
    }
    _, view = compare(prediction, reference, record_identities={"taxa": identities})
    assert view is not None
    exact, predicted, expected = view["fields"]["taxa"]["items"]
    assert _leaves(exact) == [("Quercus", "correct")]
    assert _leaves(predicted)[0] == ("Farn", "missing-reference")
    assert _leaves(expected)[0] == ("Farn", "missing-prediction")
    assert _leaves(view["fields"]["ecosystem_type"])[0] == ("pond", "correct")

    # A later export still uses the original German name fallback.
    _, default = compare(prediction, reference)
    assert default is not None
    assert len(default["fields"]["taxa"]["items"]) == 2


def test_composite_identity_makes_the_fallback_unique() -> None:
    """Pair by category and term before matching the remaining ambiguous term."""
    prediction = {
        "ecosystem_service": [
            {"category": "A", "term": "water", "details": "first"},
            {"category": "B", "term": "water", "details": "second"},
        ]
    }
    reference = {
        "ecosystem_service": [
            {"category": "C", "term": "water"},
            {"category": "A", "term": "water", "details": "other"},
        ]
    }
    _, view = compare(
        prediction,
        reference,
        record_identities={"ecosystem_service": (("category", "term"), ("term",))},
    )
    assert view is not None
    first, second = view["fields"]["ecosystem_service"]["items"]
    assert first["fields"]["category"]["status"] == "correct"
    assert first["fields"]["term"]["reference_path"] == ["ecosystem_service", 1, "term"]
    assert second["fields"]["term"]["reference_path"] == ["ecosystem_service", 0, "term"]
    assert second["fields"]["category"]["kind"] == "alternatives"


def test_pairs_ecosystem_service_trends_by_effect_then_by_service_and_facet() -> None:
    """Separate repeated relationships before comparing disagreeing effects and species."""
    relation = {"ÖSL": "Zersetzung", "Biodiv_Facette": "Artenvielfalt"}
    _, view = compare(
        {
            "ecosystem_service_trends": [
                {**relation, "Einfluss": "pos", "Arten": ["Buche"]},
                {**relation, "Einfluss": "neg", "Arten": []},
            ]
        },
        {
            "ecosystem_service_trends": [
                {**relation, "Einfluss": "neu", "Arten": []},
                {**relation, "Einfluss": "pos", "Arten": ["Fichte", "Buche"]},
            ]
        },
    )
    assert view is not None
    first, second = view["fields"]["ecosystem_service_trends"]["items"]
    species = first["fields"]["Arten"]
    assert _leaves(species) == [("Buche", "correct"), ("Fichte", "missing-prediction")]
    assert species["items"][0]["reference_path"] == ["ecosystem_service_trends", 1, "Arten", 1]
    assert second["fields"]["ÖSL"]["status"] == "correct"
    assert second["fields"]["Einfluss"]["kind"] == "alternatives"


def test_empty_lists_do_not_identify_records() -> None:
    """An empty species list cannot identify a relationship with a different effect."""
    _, view = compare(
        {"ecosystem_service_trends": [{"Arten": [], "Einfluss": "pos"}]},
        {"ecosystem_service_trends": [{"Arten": [], "Einfluss": "neg"}]},
        record_identities={"ecosystem_service_trends": (("Arten",),)},
    )
    assert view is not None
    assert len(view["fields"]["ecosystem_service_trends"]["items"]) == 2


def test_does_not_guess_at_an_ambiguous_compound_pairing():
    """Keep ambiguous records on their original sides of the comparison."""
    _, view = compare(
        {"taxa": [{"german_name": "fern", "scientific_name": name} for name in ("A", "B")]},
        {"taxa": [{"german_name": "fern", "scientific_name": "C"}]},
    )
    items = view["fields"]["taxa"]["items"]
    assert [_leaves(item)[0] for item in items] == [
        ("fern", "missing-reference"),
        ("fern", "missing-reference"),
        ("fern", "missing-prediction"),
    ]


def test_aligns_exact_and_differing_wald_trends():
    """Pair exact trends before aligning conflicting trends for the same relation."""
    fern = {
        "Hauptgruppe_RoteListen": "fern",
        "Lebensraum": "woodland",
        "Antwortvariable": "abundance",
    }
    shared = {**fern, "Trend": "increase"}
    _, view = compare(
        {"organism_trends": [{**fern, "Trend": "decline"}, shared]},
        {"organism_trends": [shared, {**fern, "Trend": "stable"}]},
    )
    items = view["fields"]["organism_trends"]["items"]
    conflict = items[0]["fields"]["Trend"]
    assert conflict == {
        "kind": "alternatives",
        "prediction": {
            "kind": "leaf",
            "value": "decline",
            "status": "missing-reference",
            "prediction_path": ["organism_trends", 0, "Trend"],
        },
        "reference": {
            "kind": "leaf",
            "value": "stable",
            "status": "missing-prediction",
            "reference_path": ["organism_trends", 1, "Trend"],
        },
    }
    assert _leaves(items[1])[-1] == ("increase", "correct")


def test_aligns_ecosystem_terms_and_keeps_conflicting_json_types_separate():
    """Pair ecosystem terms and show conflicts between different JSON types."""
    _, view = compare(
        {"ecosystem_type": [{"term": "pond", "category": ["water"]}], "flag": True},
        {"ecosystem_type": [{"term": "pond", "category": "water"}], "flag": 1},
    )
    assert _leaves(view) == [
        ("pond", "correct"),
        ("water", "missing-reference"),
        ("water", "missing-prediction"),
        (True, "missing-reference"),
        (1, "missing-prediction"),
    ]


def test_preserves_paths_for_displayed_nulls_and_empty_collections():
    """Keep actual empty values addressable on the side where they are present."""
    _, comparison = compare(
        {"empty": [], "no_value": None, "prediction_only": {}},
        {"empty": [], "no_value": None, "reference_only": {}},
    )
    view = comparison["fields"]
    assert view["empty"] == {
        "kind": "array",
        "items": [],
        "prediction_path": ["empty"],
        "reference_path": ["empty"],
    }
    assert (
        view["no_value"]["prediction_path"] == view["no_value"]["reference_path"] == ["no_value"]
    )
    assert view["prediction_only"]["prediction_path"] == ["prediction_only"]
    assert "reference_path" not in view["prediction_only"]
    assert view["reference_only"]["reference_path"] == ["reference_only"]
    assert "prediction_path" not in view["reference_only"]
