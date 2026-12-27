"""Unit tests for single-field and multi-field F1 metrics."""

import pytest

from kibad_llm.metrics.f1 import F1MicroMultipleFieldsMetric, F1MicroSingleFieldMetric


def test_perfect_matches() -> None:
    """Perfect single-field matches should yield perfect scores."""
    m = F1MicroSingleFieldMetric(field="label")
    m.update({"label": "foo"}, {"label": "foo"})
    m.update({"label": "bar"}, {"label": "bar"})
    out = m.compute(m)
    assert out["precision"] == pytest.approx(1.0)
    assert out["recall"] == pytest.approx(1.0)
    assert out["f1"] == pytest.approx(1.0)


def test_all_mismatches() -> None:
    """Complete single-field mismatches should yield zero scores."""
    m = F1MicroSingleFieldMetric(field="label")
    m.update({"label": "foo"}, {"label": "woo"})
    m.update({"label": "bar"}, {"label": "rar"})
    out = m.compute(m)
    assert out["precision"] == pytest.approx(0.0)
    assert out["recall"] == pytest.approx(0.0)
    assert out["f1"] == pytest.approx(0.0)


def test_mixed_counts() -> None:
    """Mixed tp/fp/fn counts should produce the expected micro scores."""
    m = F1MicroSingleFieldMetric(field="label")
    # tp
    m.update({"label": "foo"}, {"label": "foo"})
    # fp and fn and bool
    m.update({"label": True}, {"label": False})
    # fn only
    m.update({"label": None}, {"label": "dar"})
    # fp only
    m.update({"label": "eoo"}, {"label": None})
    # fp only again
    m.update({"label": "fuu"}, {"label": None})
    out = m.compute(m)
    # tp=1, fp=3, fn=2 -> precision=1/4, recall=1/3, f1=2/7
    assert out["precision"] == pytest.approx(1 / 4)
    assert out["recall"] == pytest.approx(1 / 3)
    assert out["f1"] == pytest.approx(2 / 7)


def test_all_none_zero_division() -> None:
    """Empty comparisons should avoid division-by-zero and return zeros."""
    m = F1MicroSingleFieldMetric(field="label")
    m.update({"label": None}, {"label": None})
    m.update({"label": None}, {"label": None})
    out = m.compute(m)
    assert out["precision"] == pytest.approx(0.0)
    assert out["recall"] == pytest.approx(0.0)
    assert out["f1"] == pytest.approx(0.0)


def test_reset() -> None:
    """Reset should clear accumulated single-field state."""
    m = F1MicroSingleFieldMetric(field="label")
    m.update({"label": "foo"}, {"label": "foo"})
    assert m.compute(m)["f1"] == pytest.approx(1.0)
    m.reset()
    out = m.compute(m)
    assert out["precision"] == pytest.approx(0.0)
    assert out["recall"] == pytest.approx(0.0)
    assert out["f1"] == pytest.approx(0.0)


def test_multi_perfect_matches() -> None:
    """Perfect multi-value matches should yield perfect scores."""
    m = F1MicroSingleFieldMetric(field="label")
    m.update({"label": ["foo", "woo"]}, {"label": ["foo", "woo"]})
    m.update({"label": {"bar", "dar"}}, {"label": {"bar", "dar"}})
    out = m.compute(m)
    assert out["precision"] == pytest.approx(1.0)
    assert out["recall"] == pytest.approx(1.0)
    assert out["f1"] == pytest.approx(1.0)


def test_multi_value_all_mismatches() -> None:
    """Multi-value mismatches should yield zero scores."""
    m = F1MicroSingleFieldMetric(field="label")
    m.update({"label": ["foo", "boo"]}, {"label": ["woo", "doo"]})
    m.update({"label": {"bar", "dar"}}, {"label": {"rar", "sar"}})
    out = m.compute(m)
    assert out["precision"] == pytest.approx(0.0)
    assert out["recall"] == pytest.approx(0.0)
    assert out["f1"] == pytest.approx(0.0)


def test_multi_value_mixed_count() -> None:
    """Mixed counts without field extraction should compute correct scores."""
    m = F1MicroSingleFieldMetric()
    m.update(["foo", True], {"bar", "dar", True})
    out = m.compute(m)
    # tp=1, fp=1, fn=2 -> precision=1/2, recall=1/3, f1=2*(((1/2)*(1/3))/((1/2)+(1/3)))
    assert out["precision"] == pytest.approx(1 / 2)
    assert out["recall"] == pytest.approx(1 / 3)
    assert out["f1"] == pytest.approx(2 * (((1 / 2) * (1 / 3)) / ((1 / 2) + (1 / 3))))


@pytest.mark.parametrize("flatten_dicts", [False, True])
@pytest.mark.parametrize(("empty_prediction", "empty_reference"), [(None, []), ([], None)])
def test_null_and_empty_list_score_as_no_labels(
    empty_prediction: list[str] | None, empty_reference: list[str] | None, flatten_dicts: bool
) -> None:
    """Both null and an empty list contribute no labels on either side of a comparison."""
    m = F1MicroSingleFieldMetric(field="labels", flatten_dicts=flatten_dicts)
    m.update({"labels": ["A"]}, {"labels": empty_reference}, record_id="predicted")
    m.update({"labels": empty_prediction}, {"labels": ["B"]}, record_id="reference")
    m.update({"labels": empty_prediction}, {"labels": empty_reference}, record_id="empty")
    assert m.state == {
        "tp": set(),
        "fp": {("predicted", "A")},
        "fn": {("reference", "B")},
    }


def test_multi_value_mixed_counts() -> None:
    """Mixed multi-value counts with field extraction should update state correctly."""
    m = F1MicroSingleFieldMetric(field="label")
    # tp
    m.update({"label": {"foo"}}, {"label": ["foo"]})
    assert m.state_count == {"tp": 1, "fp": 0, "fn": 0}
    # fp and fn and bool
    m.update({"label": [True]}, {"label": False})
    assert m.state_count == {"tp": 1, "fp": 1, "fn": 1}
    # fn only
    m.update({"label": None}, {"label": "dar"})
    assert m.state_count == {"tp": 1, "fp": 1, "fn": 2}
    # fp only
    m.update({"label": {"eoo"}}, {"label": None})
    assert m.state_count == {"tp": 1, "fp": 2, "fn": 2}
    # fp twice
    m.update({"label": ["fuu", True]}, {"label": None})
    assert m.state_count == {"tp": 1, "fp": 4, "fn": 2}
    # tp and fp and fn
    m.update({"label": ["fuu", True]}, {"label": {"bar", True}})
    assert m.state_count == {"tp": 2, "fp": 5, "fn": 3}

    out = m.compute(m)
    # tp=2, fp=5, fn=3 -> precision=2/7, recall=2/5, f1=2*(((2/7)*(2/5))/((2/7)+(2/5)))
    assert out["precision"] == pytest.approx(2 / 7)
    assert out["recall"] == pytest.approx(2 / 5)
    assert out["f1"] == pytest.approx(2 * (((2 / 7) * (2 / 5)) / ((2 / 7) + (2 / 5))))


def test_multi_value_mixed_counts_no_field() -> None:
    """Mixed multi-value counts without field extraction should update state correctly."""
    m = F1MicroSingleFieldMetric()
    # tp
    m.update({"foo"}, ["foo"])
    assert m.state_count == {"tp": 1, "fp": 0, "fn": 0}
    # fp and fn and bool
    m.update([True], False)
    assert m.state_count == {"tp": 1, "fp": 1, "fn": 1}
    # fn only
    m.update(None, "dar")
    assert m.state_count == {"tp": 1, "fp": 1, "fn": 2}
    # fp only
    m.update({"eoo"}, None)
    assert m.state_count == {"tp": 1, "fp": 2, "fn": 2}
    # fp twice
    m.update(["fuu", True], None)
    assert m.state_count == {"tp": 1, "fp": 4, "fn": 2}
    # tp and fp and fn
    m.update(["fuu", True], {"bar", True})
    assert m.state_count == {"tp": 2, "fp": 5, "fn": 3}

    out = m.compute(m)
    # tp=2, fp=5, fn=3 -> precision=2/7, recall=2/5, f1=2*(((2/7)*(2/5))/((2/7)+(2/5)))
    assert out["precision"] == pytest.approx(2 / 7)
    assert out["recall"] == pytest.approx(2 / 5)
    assert out["f1"] == pytest.approx(2 * (((2 / 7) * (2 / 5)) / ((2 / 7) + (2 / 5))))


def test_multiple_fields_single_field() -> None:
    """The multi-field metric should support a single configured field."""
    m = F1MicroMultipleFieldsMetric(fields=["label"])
    m.update({"label": "foo"}, {"label": "foo"})
    m.update({"label": "bar"}, {"label": "rar"})
    out = m.compute()
    assert out == {
        "ALL": {"f1": 0.5, "precision": 0.5, "recall": 0.5, "support": 2},
        "AVG": {"f1": 0.5, "precision": 0.5, "recall": 0.5, "support": 2.0},
        "label": {"f1": 0.5, "precision": 0.5, "recall": 0.5, "support": 2},
    }


def test_multiple_fields() -> None:
    """The multi-field metric should compute per-field and aggregate results."""
    m = F1MicroMultipleFieldsMetric(fields=["label1", "label2"])
    m.update({"label1": "foo", "label2": "A"}, {"label1": "foo", "label2": "B"})
    m.update({"label1": "bar", "label2": "C"}, {"label1": "rar", "label2": "C"})
    out = m.compute()
    assert out == {
        "ALL": {"f1": 0.5, "precision": 0.5, "recall": 0.5, "support": 4},
        "AVG": {"f1": 0.5, "precision": 0.5, "recall": 0.5, "support": 2.0},
        "label1": {"f1": 0.5, "precision": 0.5, "recall": 0.5, "support": 2},
        "label2": {"f1": 0.5, "precision": 0.5, "recall": 0.5, "support": 2},
    }


def test_multiple_fields_reset() -> None:
    """Reset should clear state across all child metrics."""
    m = F1MicroMultipleFieldsMetric(fields=["label"])
    m.update({"label": "foo"}, {"label": "foo"})
    assert m.compute()["label"]["f1"] == pytest.approx(1.0)
    m.reset()
    out = m.compute()
    assert out["label"]["f1"] == pytest.approx(0.0)


def test_multiple_fields_format_result_markdown() -> None:
    """Markdown formatting should render the computed table deterministically."""
    m = F1MicroMultipleFieldsMetric(fields=["label1", "label2"], format_as_markdown=True)
    m.update({"label1": "foo", "label2": "A"}, {"label1": "foo", "label2": "A"})
    result = m.compute()
    formatted = m._format_result(result)
    assert formatted == (
        "| field   |   precision |   recall |   f1 |   support |\n"
        "|:--------|------------:|---------:|-----:|----------:|\n"
        "| label1  |           1 |        1 |    1 |         1 |\n"
        "| label2  |           1 |        1 |    1 |         1 |\n"
        "| AVG     |           1 |        1 |    1 |         1 |\n"
        "| ALL     |           1 |        1 |    1 |         2 |"
    )


def test_multiple_fields_format_result_json() -> None:
    """JSON formatting should delegate to the base metric formatter."""
    m = F1MicroMultipleFieldsMetric(fields=["label"], format_as_markdown=False)
    m.update({"label": "foo"}, {"label": "foo"})
    result = m.compute()
    formatted = m._format_result(result)
    assert formatted == (
        "{\n"
        '  "label": {\n'
        '    "precision": 1.0,\n'
        '    "recall": 1.0,\n'
        '    "f1": 1.0,\n'
        '    "support": 1\n'
        "  },\n"
        '  "AVG": {\n'
        '    "precision": 1.0,\n'
        '    "recall": 1.0,\n'
        '    "f1": 1.0,\n'
        '    "support": 1.0\n'
        "  },\n"
        '  "ALL": {\n'
        '    "precision": 1.0,\n'
        '    "recall": 1.0,\n'
        '    "f1": 1.0,\n'
        '    "support": 1\n'
        "  }\n"
        "}"
    )


def test_single_field_ignore_missing_entries_skips_one_sided_entries() -> None:
    """Single-field metrics can skip one-sided empty entries when configured."""
    m = F1MicroSingleFieldMetric(field="label", ignore_missing_entries=True)
    m.update({"label": "foo"}, {"label": None})
    m.update({"label": None}, {"label": "bar"})
    m.update({"label": "baz"}, {"label": "baz"})
    assert m.state_count == {"tp": 1, "fp": 0, "fn": 0}

    out = m.compute(m)

    assert out == {"f1": 1.0, "precision": 1.0, "recall": 1.0, "support": 1}


def test_multiple_fields_ignore_missing_entries_keeps_only_matched_groups() -> None:
    """Grouped multi-field results should drop one-sided entries when configured to do so."""
    m = F1MicroMultipleFieldsMetric(
        fields=["organism_trends"],
        subfield_keys={"organism_trends": ["Hauptgruppe_RoteListen", "Lebensraum"]},
        subfield_values={"organism_trends": ["Antwortvariable", "Trend"]},
        ignore_missing_entries=True,
    )
    m.update(
        {
            "organism_trends": [
                {
                    "Hauptgruppe_RoteListen": "Amphibien",
                    "Lebensraum": "Wald",
                    "Antwortvariable": "Abundanz",
                    "Trend": "negative",
                },
                {
                    "Hauptgruppe_RoteListen": "Voegel",
                    "Lebensraum": "Offenland",
                    "Antwortvariable": "Dichte",
                    "Trend": "positive",
                },
            ]
        },
        {
            "organism_trends": [
                {
                    "Hauptgruppe_RoteListen": "Amphibien",
                    "Lebensraum": "Wald",
                    "Antwortvariable": "Abundanz",
                    "Trend": "negative",
                },
                {
                    "Hauptgruppe_RoteListen": "Saeugetiere",
                    "Lebensraum": "Gewaesser",
                    "Antwortvariable": "Vorkommen",
                    "Trend": "stabil",
                },
            ]
        },
    )

    out = m.compute()

    assert out == {
        "ALL": {"f1": 1.0, "precision": 1.0, "recall": 1.0, "support": 1},
        "AVG": {"f1": 1.0, "precision": 1.0, "recall": 1.0, "support": 1.0},
        "organism_trends.Amphibien&Wald": {
            "f1": 1.0,
            "precision": 1.0,
            "recall": 1.0,
            "support": 1,
        },
    }


def test_multiple_fields_ignore_missing_entries_filters_empty_top_level_fields() -> None:
    """Top-level fields with only one-sided entries should be removed from the result."""
    m = F1MicroMultipleFieldsMetric(fields=["a", "b"], ignore_missing_entries=True)
    m.update({"a": "foo"}, {"a": "foo", "b": "bar"})

    out = m.compute()

    assert out == {
        "ALL": {"f1": 1.0, "precision": 1.0, "recall": 1.0, "support": 1},
        "AVG": {"f1": 1.0, "precision": 1.0, "recall": 1.0, "support": 1.0},
        "a": {"f1": 1.0, "precision": 1.0, "recall": 1.0, "support": 1},
    }


def test_multiple_fields_ignore_missing_entries_can_filter_all_field_results() -> None:
    """Ignoring missing entries can produce aggregate-only results when all fields are dropped."""
    m = F1MicroMultipleFieldsMetric(fields=["label"], ignore_missing_entries=True)
    m.update({"label": "foo"}, {"label": None})

    out = m.compute()

    assert out == {
        "ALL": {"f1": 0.0, "precision": 0.0, "recall": 0.0, "support": 0},
        "AVG": {},
    }


@pytest.mark.parametrize(
    "format_as_markdown,sort_fields", [(True, True), (True, False), (False, True), (False, False)]
)
def test_multiple_fields_show(format_as_markdown: bool, sort_fields: bool, caplog) -> None:
    """show_result should log either markdown or JSON in the requested field order."""
    m = F1MicroMultipleFieldsMetric(
        fields=["b_field", "a_field"],
        format_as_markdown=format_as_markdown,
        sort_fields=sort_fields,
    )
    # pass record id to prevent warning
    m.update({"b_field": "foo", "a_field": "A"}, {"b_field": "foo", "a_field": "A"}, record_id=0)
    with caplog.at_level("INFO"):
        m.show_result()

    # split off the header line
    header, logged_output = caplog.text.split("\n", 1)

    assert "Evaluation results:" in header
    if format_as_markdown:
        if sort_fields:
            assert logged_output == (
                "| field   |   precision |   recall |   f1 |   support |\n"
                "|:--------|------------:|---------:|-----:|----------:|\n"
                "| a_field |           1 |        1 |    1 |         1 |\n"
                "| b_field |           1 |        1 |    1 |         1 |\n"
                "| AVG     |           1 |        1 |    1 |         1 |\n"
                "| ALL     |           1 |        1 |    1 |         2 |\n"
            )
        else:
            assert logged_output == (
                "| field   |   precision |   recall |   f1 |   support |\n"
                "|:--------|------------:|---------:|-----:|----------:|\n"
                "| b_field |           1 |        1 |    1 |         1 |\n"
                "| a_field |           1 |        1 |    1 |         1 |\n"
                "| AVG     |           1 |        1 |    1 |         1 |\n"
                "| ALL     |           1 |        1 |    1 |         2 |\n"
            )
    else:
        if sort_fields:
            assert logged_output == (
                "{\n"
                '  "a_field": {\n'
                '    "precision": 1.0,\n'
                '    "recall": 1.0,\n'
                '    "f1": 1.0,\n'
                '    "support": 1\n'
                "  },\n"
                '  "b_field": {\n'
                '    "precision": 1.0,\n'
                '    "recall": 1.0,\n'
                '    "f1": 1.0,\n'
                '    "support": 1\n'
                "  },\n"
                '  "AVG": {\n'
                '    "precision": 1.0,\n'
                '    "recall": 1.0,\n'
                '    "f1": 1.0,\n'
                '    "support": 1.0\n'
                "  },\n"
                '  "ALL": {\n'
                '    "precision": 1.0,\n'
                '    "recall": 1.0,\n'
                '    "f1": 1.0,\n'
                '    "support": 2\n'
                "  }\n"
                "}\n"
            )
        else:
            assert logged_output == (
                "{\n"
                '  "b_field": {\n'
                '    "precision": 1.0,\n'
                '    "recall": 1.0,\n'
                '    "f1": 1.0,\n'
                '    "support": 1\n'
                "  },\n"
                '  "a_field": {\n'
                '    "precision": 1.0,\n'
                '    "recall": 1.0,\n'
                '    "f1": 1.0,\n'
                '    "support": 1\n'
                "  },\n"
                '  "AVG": {\n'
                '    "precision": 1.0,\n'
                '    "recall": 1.0,\n'
                '    "f1": 1.0,\n'
                '    "support": 1.0\n'
                "  },\n"
                '  "ALL": {\n'
                '    "precision": 1.0,\n'
                '    "recall": 1.0,\n'
                '    "f1": 1.0,\n'
                '    "support": 2\n'
                "  }\n"
                "}\n"
            )
