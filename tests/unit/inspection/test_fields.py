"""Check which fields the inspection exporter can grade for each prediction schema."""

import pytest

from kibad_llm.inspection.fields import Fields, prediction_fields


@pytest.mark.parametrize(
    "name",
    ["faktencheck-core", "BaseEcosystemStudyFeatures", "Taxa", "HabitatEnum", "BaseModel"],
)
def test_rejects_names_outside_prediction_models(name: str) -> None:
    """Only prediction models and the historical Core schema describe document predictions."""
    with pytest.raises(ValueError, match=name):
        prediction_fields(name)


def test_ecosystem_service_union_fields() -> None:
    """Keep the fields of the record variants and respect the run's habitat setting."""
    common: Fields = {
        "ÖSL": {},
        "Themenkomplex": {},
        "Biodiv_Facette": {},
        "Einfluss": {},
        "Arten": {},
    }
    assert prediction_fields("EcosystemStudyEcosystemServiceTrendsWithoutHabitat") == {
        "ecosystem_service_trends": common
    }
    assert prediction_fields("EcosystemStudyEcosystemServiceTrends") == {
        "ecosystem_service_trends": {**common, "Lebensraum_Gruppiert": {}}
    }
