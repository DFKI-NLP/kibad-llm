"""Tests for converting Faktencheck database query results into references."""

from contextlib import closing
from pathlib import Path
import sqlite3
from unittest.mock import Mock, patch

import pytest
import yaml

from kibad_llm.config import INTERIM_DATA_DIR
from kibad_llm.data_integration import db_converter
from kibad_llm.metrics import F1MicroSingleFieldMetric
from kibad_llm.schema.reference import FaktencheckReference

QUERIES_PATH = INTERIM_DATA_DIR / "faktencheck-db" / "queries.yaml"


def test_export_matches_reference_schema(tmp_path: Path) -> None:
    """Convert one paper and check the JSONL record against the database reference model."""
    queries = yaml.safe_load(QUERIES_PATH.read_text(encoding="utf-8"))
    results = {
        queries["CORE_QUERY"]: {
            "zotitem_ptr_id": "A",
            "status": "abgeschlossen",
            "bibtex_author": "Author",
            "bibtex_title": "Study",
            "bibtex_year": "2020",
            "bibtex_type": "article",
            "spatial_extent": None,
            "temporal_extent": None,
            "temporal_extent_unit": None,
            "spatial_resolution": None,
            "temporal_resolution": None,
            "spatial_measurements": None,
            "temporal_measurements": None,
            "start_year": 2018,
            "end_year": 2020,
        },
        queries["PROJECT_QUERY"]: {"project_name": "KiBAd"},
        queries["HABITAT_QUERY"]: {"habitat": "Wald"},
        queries["DIRECT_DRIVER_QUERY"]: {"details": None, "category": "Klimawandel"},
    }

    def query_core(cursor: Mock, query: str, query_vars: tuple | None = None) -> list[tuple]:
        """Simulate a cursor with one row per listed query and no rows for the others."""
        assert query_vars == (None if query == queries["CORE_QUERY"] else ("A",))
        row = results.get(query, {})
        cursor.description = [(name,) for name in row]
        return [tuple(row.values())] if row else []

    output = tmp_path / "references.jsonl"
    with (
        patch.object(db_converter.psycopg2, "connect"),
        patch.object(db_converter, "query_core", query_core),
    ):
        db_converter.main(output, QUERIES_PATH, "", "", "", "", "")

    paper = FaktencheckReference.model_validate_json(output.read_text(encoding="utf-8"))
    assert paper.zotitem_ptr_id == "A"
    assert paper.project == "KiBAd"
    assert paper.habitat == ["Wald"]
    assert paper.direct_driver is not None
    assert paper.direct_driver[0].category == "Klimawandel"
    assert paper.taxa is None


def test_format_result_single_value() -> None:
    """Keep a single result value without wrapping it in another dictionary."""
    result = ({"result": 42},)
    column_names = ["answer"]
    formatted = db_converter.format_result(result, column_names)
    assert formatted == {"result": 42}


@pytest.mark.parametrize(
    ("stored_state", "predicted_state", "expected_f1"),
    [
        ("", {"federal_state": None}, 1.0),
        ("", {}, 1.0),
        ("", {"federal_state": "Bayern"}, 0.0),
        ("Bayern", {"federal_state": "Bayern"}, 1.0),
        ("Bayern", {"federal_state": "Hessen"}, 0.0),
    ],
)
def test_location_federal_state(
    stored_state: str, predicted_state: dict[str, str | None], expected_f1: float
) -> None:
    """Match whole locations only when the predicted and exported states agree."""
    query = yaml.safe_load(QUERIES_PATH.read_text(encoding="utf-8"))["LOCATION_QUERY"]
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE core_zotaddon_locations (zotaddon_id, location_id)")
        db.execute("INSERT INTO core_zotaddon_locations VALUES (1, 2)")
        db.execute("CREATE TABLE vocabulary_location (id, name, federal_state, country)")
        db.execute(
            "INSERT INTO vocabulary_location VALUES (2, 'München', ?, 'Deutschland')",
            (stored_state,),
        )
        cursor = db.execute(query.replace("%s", "?"), (1,))
        location = db_converter.format_result(
            cursor.fetchone(), [col[0] for col in cursor.description]
        )

    place = {"name": "München", "country": "Deutschland"}
    assert location == {**place, "federal_state": stored_state or None}
    metric = F1MicroSingleFieldMetric(field="location")
    metric.update(
        prediction={"location": [{**place, **predicted_state}]},
        reference={"location": [location]},
        record_id=1,
    )
    assert metric.compute()["f1"] == expected_f1
