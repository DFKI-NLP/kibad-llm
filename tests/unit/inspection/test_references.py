"""Verify that inspection references follow the corresponding evaluation presets."""

import gzip
import json
from pathlib import Path

from kibad_llm.inspection.export import prepare_inspection
from kibad_llm.inspection.fields import prediction_fields
from kibad_llm.inspection.references import load_references


def test_faktencheck_supports_different_schemas_for_the_same_file(tmp_path: Path) -> None:
    """Keep the requested fields and nested records when matching by filename stem.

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
                    "climate": ["maritim"],
                    "soil": [{"depth": "topsoil", "extra": 1}],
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
    references = load_references(path, "faktencheck")
    assert references.for_document("unlabelled.pdf") is None

    def inspect(schema: str) -> dict:
        """Review one saved prediction under a selected schema."""
        row = {
            "text": "source",
            "structured": {"climate": ["maritim"]},
            "structured_with_metadata": {},
        }
        return prepare_inspection(
            {"doc.1.pdf": row}, references=references, prediction_schema=schema
        )["documents"][0]

    core = inspect("EcosystemStudyFeaturesCoreFields")
    assert core["reference"] == {
        "habitat": "forest",
        "taxa": [{"german_name": "moss"}, {"scientific_name": "plant", "species_group": "plants"}],
        "ecosystem_type": [{"category": "water", "term": "pond", "description": "Small pond"}],
    }

    assert core["comparison"]["fields"]["climate"]["items"][0]["status"] == "ungraded"
    legacy = inspect("faktencheck-core-legacy")
    assert legacy["reference"]["ecosystem_type"] == [{"category": "water", "term": "pond"}]

    environment = inspect("EcosystemStudyFeaturesEnvironment")
    assert environment["reference"] == {
        "habitat": "forest",
        "climate": ["maritim"],
        "soil": [{"depth": "topsoil"}],
        "ecosystem_type": core["reference"]["ecosystem_type"],
    }
    assert environment["comparison"]["fields"]["climate"]["items"][0]["status"] == "correct"
    assert "taxa" not in environment["comparison"]["fields"]
    assert (
        inspect("EcosystemStudyFeaturesAll")["reference"]
        == core["reference"] | environment["reference"]
    )
    assert inspect("EcosystemStudyFeaturesClimate")["reference"] == {"climate": ["maritim"]}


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
    # Even a column blank throughout the CSV is annotated, including for known negatives.
    prediction = {"organism_trends": [{"Untergruppe_RoteListen": "owls"}]}
    row = {"text": "source", "structured": prediction, "structured_with_metadata": {}}
    document = prepare_inspection(
        {"no-trends.pdf": row},
        references=references,
        prediction_schema="EcosystemStudyOrganismTrendsV1",
    )["documents"][0]
    trend = document["comparison"]["fields"]["organism_trends"]["items"][0]
    assert trend["fields"]["Untergruppe_RoteListen"]["status"] == "missing-reference"


def test_ecosystem_service_trends_keep_species_with_their_relationship(tmp_path: Path) -> None:
    """Load the five Wald fields and preserve row order within each paper.

    Args:
        tmp_path: Temporary directory for the processed Wald CSV.
    """
    path = tmp_path / "wald.csv"
    path.write_text(
        "Key,Themenkomplex,ÖSL,Biodiv_Facette,Einfluss,Arten,Lebensraum_Gruppiert\n"
        'doc.1,Kohlenstoffkreislauf,Zersetzung,Artidentität,ja,"Buche, Tanne,Fichte,",Wald\n'
        "other,Kohlenstoffkreislauf,Zersetzung,Artenvielfalt,neu,Buche,Wald\n"
        "doc.1,Kohlenstoffkreislauf,Zersetzung,Artenvielfalt,pos,,Wald\n",
        encoding="utf-8",
    )
    references = load_references(path, "ecosystem-service-trends")
    shared = {"Themenkomplex": "Kohlenstoffkreislauf", "ÖSL": "Zersetzung"}
    assert references.for_document("doc.1.pdf") == {
        "ecosystem_service_trends": [
            {
                **shared,
                "Biodiv_Facette": "Artidentität",
                "Einfluss": "ja",
                "Arten": ["Buche", "Tanne", "Fichte"],
            },
            {**shared, "Biodiv_Facette": "Artenvielfalt", "Einfluss": "pos", "Arten": []},
        ]
    }
    assert references.for_document("no-trends.pdf") == {}
    assert references.fields == prediction_fields(
        "EcosystemStudyEcosystemServiceTrendsWithoutHabitat"
    )
