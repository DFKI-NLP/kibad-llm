"""Tests for aggregating backend-native usage fields and coverage."""

import pytest

from kibad_llm.metrics import UsageCollector
from kibad_llm.metrics.usage import _path_to_json_pointer


@pytest.mark.parametrize(
    ("path", "pointer"),
    [
        ((), ""),
        (("",), "/"),
        (("a",), "/a"),
        (("a", "b"), "/a/b"),
        (("a/b",), "/a~1b"),
        (("a~1b",), "/a~01b"),
        (("items", 0), "/items/0"),
    ],
)
def test_path_to_json_pointer(path: tuple[str | int, ...], pointer: str) -> None:
    """Check root, nested, and escaped paths against the JSON Pointer syntax."""
    assert _path_to_json_pointer(path) == pointer


def test_usage_counts_only_reported_numbers() -> None:
    """Keep zeros and sum numeric leaves while accounting for unavailable requests."""
    collector = UsageCollector()
    collector.update({"backend_metadata": None}, reference=None)
    collector.update({"backend_metadata_list": []}, reference=None)
    collector.update(
        {
            "backend_metadata_list": [
                None,
                {},
                {"usage": None},
                {"usage": {}},
                {"usage": {"flag": True, "missing": None, "label": "4"}},
                {"usage": {"input_tokens": 4, "details": {"cached": 0}, "weight": 0.5}},
                {"usage": {"input_tokens": 5, "details": None, "weight": 1}},
            ],
        },
        reference=None,
    )

    assert collector.compute() == {
        "totals": {"/input_tokens": 9, "/details/cached": 0, "/weight": 1.5},
        "coverage": {
            "requests": 8,
            "requests_with_usage": 2,
            "requests_per_field": {"/input_tokens": 2, "/details/cached": 1, "/weight": 2},
        },
    }
    assert collector.compute() == {
        "totals": {},
        "coverage": {"requests": 0, "requests_with_usage": 0, "requests_per_field": {}},
    }


def test_usage_requires_a_metadata_key() -> None:
    """Identify the prediction row that lacks the backend metadata fields."""
    with pytest.raises(ValueError, match="No backend metadata keys .*record id=old-prediction"):
        UsageCollector().update({"structured": {}}, reference=None, record_id="old-prediction")
