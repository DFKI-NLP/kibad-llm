"""Tests for converting Faktencheck database query results into references."""

from contextlib import closing
import sqlite3

import pytest
import yaml

from kibad_llm.config import INTERIM_DATA_DIR
from kibad_llm.data_integration.db_converter import format_result
from kibad_llm.metrics import F1MicroSingleFieldMetric


def test_format_result_single_value() -> None:
    """Keep a single result value without wrapping it in another dictionary."""
    result = ({"result": 42},)
    column_names = ["answer"]
    formatted = format_result(result, column_names)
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
    queries_path = INTERIM_DATA_DIR / "faktencheck-db" / "queries.yaml"
    query = yaml.safe_load(queries_path.read_text(encoding="utf-8"))["LOCATION_QUERY"]
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE core_zotaddon_locations (zotaddon_id, location_id)")
        db.execute("INSERT INTO core_zotaddon_locations VALUES (1, 2)")
        db.execute("CREATE TABLE vocabulary_location (id, name, federal_state, country)")
        db.execute(
            "INSERT INTO vocabulary_location VALUES (2, 'München', ?, 'Deutschland')",
            (stored_state,),
        )
        cursor = db.execute(query.replace("%s", "?"), (1,))
        location = format_result(cursor.fetchone(), [col[0] for col in cursor.description])

    place = {"name": "München", "country": "Deutschland"}
    assert location == {**place, "federal_state": stored_state or None}
    metric = F1MicroSingleFieldMetric(field="location")
    metric.update(
        prediction={"location": [{**place, **predicted_state}]},
        reference={"location": [location]},
        record_id=1,
    )
    assert metric.compute()["f1"] == expected_f1
