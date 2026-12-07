"""Verify the comparison rules and paths exported for prediction review."""

from kibad_llm.inspection.comparison import build_comparison


def _leaves(node):
    if node["kind"] == "leaf":
        return [(node["value"], node["status"])]
    if node["kind"] == "object":
        children = [value for _, value in node["fields"]]
    elif node["kind"] == "alternatives":
        children = [node["prediction"], node["reference"]]
    else:
        children = node["items"]
    return [leaf for child in children for leaf in _leaves(child)]


def test_pairs_reordered_values_once_and_preserves_prediction_indices():
    view = build_comparison(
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
    items = dict(view["fields"])["habitat"]["items"]
    assert [item.get("prediction_path") for item in items] == [
        ["habitat", 0],
        ["habitat", 1],
        ["habitat", 2],
        ["habitat", 3],
        None,
    ]


def test_distinguishes_unavailable_reference_empty_reference_and_absent_prediction():
    prediction = {"habitat": ["forest"], "species_group": None}
    assert _leaves(build_comparison(prediction, None)) == [
        ("forest", "ungraded"),
        (None, "ungraded"),
    ]
    assert _leaves(build_comparison(prediction, {})) == [
        ("forest", "missing-reference"),
        (None, "ungraded"),
    ]
    assert _leaves(build_comparison(None, prediction)) == [
        ("forest", "missing-prediction"),
        (None, "ungraded"),
    ]
    assert build_comparison(None, None) is None


def test_pairs_equal_records_despite_object_key_order_and_null_fields():
    view = build_comparison(
        {"records": [{"group": "plants", "rank": "family", "name": None}]},
        {"records": [{"rank": "family", "group": "plants"}]},
    )
    assert _leaves(view) == [("plants", "correct"), ("family", "correct"), (None, "ungraded")]


def test_prefers_scientific_name_and_uses_unique_german_name_as_fallback():
    view = build_comparison(
        {"taxa": [{"scientific_name": "A", "german_name": "fern"}, {"german_name": "pine"}]},
        {
            "taxa": [
                {"scientific_name": "A", "german_name": "oak"},
                {"german_name": "fern"},
                {"german_name": "pine", "group": "plants"},
            ]
        },
    )
    items = dict(view["fields"])["taxa"]["items"]
    assert [_leaves(item) for item in items] == [
        [("A", "correct"), ("fern", "missing-reference"), ("oak", "missing-prediction")],
        [("pine", "correct"), ("plants", "missing-prediction")],
        [("fern", "missing-prediction")],
    ]


def test_does_not_guess_at_an_ambiguous_compound_pairing():
    view = build_comparison(
        {"taxa": [{"german_name": "fern", "scientific_name": name} for name in ("A", "B")]},
        {"taxa": [{"german_name": "fern", "scientific_name": "C"}]},
    )
    items = dict(view["fields"])["taxa"]["items"]
    assert [_leaves(item)[0] for item in items] == [
        ("fern", "missing-reference"),
        ("fern", "missing-reference"),
        ("fern", "missing-prediction"),
    ]


def test_aligns_exact_and_differing_wald_trends():
    fern = {
        "Hauptgruppe_RoteListen": "fern",
        "Lebensraum": "woodland",
        "Antwortvariable": "abundance",
    }
    shared = {**fern, "Trend": "increase"}
    view = build_comparison(
        {"organism_trends": [{**fern, "Trend": "decline"}, shared]},
        {"organism_trends": [shared, {**fern, "Trend": "stable"}]},
    )
    items = dict(view["fields"])["organism_trends"]["items"]
    conflict = dict(items[0]["fields"])["Trend"]
    assert conflict == {
        "kind": "alternatives",
        "prediction": {
            "kind": "leaf",
            "value": "decline",
            "status": "missing-reference",
            "prediction_path": ["organism_trends", 0, "Trend"],
        },
        "reference": {"kind": "leaf", "value": "stable", "status": "missing-prediction"},
    }
    assert _leaves(items[1])[-1] == ("increase", "correct")


def test_aligns_ecosystem_terms_and_keeps_conflicting_json_types_separate():
    view = build_comparison(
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
