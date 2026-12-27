"""Check metadata unwrapping and evidence matching shared by extraction and inspection."""

import copy

import pytest

from kibad_llm.schema.metadata import find_anchor_match_spans, strip_metadata


def test_strip_metadata_unwraps_nested_wrappers_in_objects_and_lists() -> None:
    """Unwrap nested values while preserving plain objects, nulls, and the input."""
    data = {
        "observation": {
            "count": {"content": 2, "evidence_anchor": "two oaks"},
            "species": [{"content": "oak", "evidence_anchor": "oaks"}, None],
            "note": {"content": "mixed forest"},
        },
    }
    before = copy.deepcopy(data)

    assert strip_metadata(data, content_key="content") == {
        "observation": {"count": 2, "species": ["oak", None], "note": {"content": "mixed forest"}},
    }
    assert data == before


def test_strip_metadata_custom_content_key() -> None:
    """Use the selected key to recognize and unwrap a metadata wrapper."""
    data = {"name": {"value": "Alice", "evidence_anchor": "…"}}
    assert strip_metadata(data, content_key="value") == {"name": "Alice"}


TEXT = (
    "Results\n\nIn mixed stands, _Fagus sylvatica_ showed higher above-ground productivity.\n"
    "Several unrelated sentences follow here. Decomposition was \u201cfaster\u201d in pure stands."
)


@pytest.mark.parametrize(
    "anchor, expected",
    [
        # verbatim, wrapping quotes, and different whitespace
        ("higher above-ground productivity", "higher above-ground productivity"),
        ('"higher above-ground\n productivity"', "higher above-ground productivity"),
    ],
)
def test_find_anchor_match_spans_matches_verbatim_variants(anchor, expected) -> None:
    """Locate verbatim quotes across differences in whitespace."""
    spans = find_anchor_match_spans(TEXT, anchor)
    assert [TEXT[start:end] for start, end in spans] == [expected]


def test_find_anchor_match_spans_prefers_exact_over_lenient_matches() -> None:
    """Keep anchor matching case sensitive."""
    text = "Mixed stands. mixed stands."
    assert find_anchor_match_spans(text, "mixed stands") == [(14, 26)]


@pytest.mark.parametrize("anchor", ["", "  ", "\u2026", "lower productivity", "**"])
def test_find_anchor_match_spans_without_match(anchor) -> None:
    """Ignore empty or absent anchors."""
    assert find_anchor_match_spans(TEXT, anchor) == []
