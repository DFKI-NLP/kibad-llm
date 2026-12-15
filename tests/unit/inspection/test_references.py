"""Verify that inspection references follow the corresponding evaluation presets."""

import gzip
import json
from pathlib import Path

from kibad_llm.inspection.references import load_references


def test_faktencheck_loads_core_fields_by_filename_stem(tmp_path: Path) -> None:
    """Preserve nested records and detect absent references.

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
                    "taxa": [
                        {"german_name": "moss", "collective_term": False},
                        {"scientific_name": "plant", "species_group": "plants", "extra": 1},
                    ],
                    "ecosystem_type": [
                        {
                            "category": "water",
                            "term": "pond",
                            "description": "Small pond",
                            "extra": 1,
                        }
                    ],
                    "unrelated": "not part of the Core reference",
                }
            )
            + "\n"
        )
    references = load_references(path, "faktencheck-core")
    reference = references.for_document("doc.1.pdf")
    assert reference == {
        "habitat": "forest",
        "taxa": [{"german_name": "moss"}, {"scientific_name": "plant", "species_group": "plants"}],
        "ecosystem_type": [{"category": "water", "term": "pond", "description": "Small pond"}],
    }

    assert references.for_document("unlabelled.pdf") is None


def test_organism_trends_groups_records_and_supplies_empty_references(tmp_path: Path) -> None:
    """Preserve grouped records from the positive-only dataset.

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
    assert reference == {
        "organism_trends": [
            {
                "Hauptgruppe_RoteListen": "birds",
                "Lebensraum": habitat,
                "Antwortvariable": "richness",
                "Trend": trend,
            }
            for habitat, trend in [("forest", "decrease"), ("wetland", "increase")]
        ]
    }
    assert references.for_document("no-trends.pdf") == {}
