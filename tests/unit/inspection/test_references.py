"""Verify that inspection references follow the corresponding evaluation presets."""

import gzip
import json
from pathlib import Path

from kibad_llm.inspection.references import load_references


def test_faktencheck_matches_value_in_its_flattened_field(tmp_path: Path) -> None:
    """Compare nested leaves in their original field and detect absent references.

    Args:
        tmp_path: Temporary directory for the Faktencheck JSONL reference.
    """
    path = tmp_path / "core.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as file:
        file.write(
            json.dumps(
                {
                    "zotitem_ptr_id": "doc.1",
                    "habitat": "forest",
                    "taxa": [{"german_name": "moss"}, {"scientific_name": "plant"}],
                    "unrelated": "not part of the Core reference",
                }
            )
            + "\n"
        )
    references = load_references(path, "faktencheck")
    reference = references.for_document("doc.1.pdf")
    assert reference is not None
    assert reference.fields == {
        "habitat": "forest",
        "taxa": [{"german_name": "moss"}, {"scientific_name": "plant"}],
    }

    extraction = {
        "habitat": ["forest"],
        "taxa": [{"german_name": "plant"}, {"german_name": "moss"}],
    }
    assert reference.matches(extraction, ("habitat", 0)) is True
    assert reference.matches(extraction, ("taxa", 0, "german_name")) is False
    assert reference.matches(extraction, ("taxa", 1, "german_name")) is True
    assert reference.matches({"other": "plant"}, ("other",)) is None
    assert references.for_document("unlabelled.pdf") is None


def test_organism_trends_matches_the_full_relation(tmp_path: Path) -> None:
    """Check that matching uses the whole relation and follows the positive-only dataset.

    Args:
        tmp_path: Temporary directory for the Wald CSV reference.
    """
    path = tmp_path / "wald.csv"
    path.write_text(
        "Key,Hauptgruppe_RoteListen,Untergruppe_RoteListen,Lebensraum,Antwortvariable,Trend\n"
        "doc,birds,,forest,richness,decrease\n"
        "doc,birds,,wetland,richness,increase\n",
        encoding="utf-8",
    )
    references = load_references(path, "organism-trends")
    reference = references.for_document("doc.pdf")
    assert reference is not None
    assert len(reference.fields["organism_trends"]) == 2
    record = {
        "Hauptgruppe_RoteListen": "birds",
        "Untergruppe_RoteListen": "songbirds",
        "Lebensraum": "forest",
        "Antwortvariable": "richness",
        "Trend": "decrease",
    }
    extraction = {"organism_trends": [record, {**record, "Trend": "increase"}]}
    assert reference.matches(extraction, ("organism_trends", 0, "Trend")) is True
    assert reference.matches(extraction, ("organism_trends", 1, "Trend")) is False

    known_empty = references.for_document("no-trends.pdf")
    assert known_empty is not None
    assert known_empty.fields == {}
    assert known_empty.matches(extraction, ("organism_trends", 0, "Trend")) is False
