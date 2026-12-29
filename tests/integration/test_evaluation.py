"""Integration tests for the evaluation entry point and metric configurations."""

from collections.abc import Iterator
import json
import os
from pathlib import Path
import sys
from typing import get_args, get_origin

from hydra.core.global_hydra import GlobalHydra
from hydra.core.hydra_config import HydraConfig
from hydra.utils import instantiate
from omegaconf import DictConfig, open_dict
import pytest

from kibad_llm.config import PROJ_ROOT
from kibad_llm.evaluate import evaluate
from kibad_llm.normalization.cli import main as normalize
from kibad_llm.schema.types import CompoundFeature, EcosystemStudyFeaturesAll
from tests.conftest import cfg_global

# strip extension to have nicer logging output, e.g. tests/integration/test_evaluation.py::test_evaluate[f1]
# and exclude folders (without extension) and helper configs starting with "_"
AVAILABLE_METRICS = [
    os.path.splitext(config_yaml)[0]
    for config_yaml in os.listdir(PROJ_ROOT / "configs" / "metric")
    if os.path.splitext(config_yaml)[1] != "" and not config_yaml.startswith("_")
]


# This was produced with the default pipeline configuration on the PDFs in tests/fixtures/pdfs
PREDICTIONS_FILE = PROJ_ROOT / "tests" / "fixtures" / "evaluation" / "predictions.jsonl"


def _write_usage_predictions(directory: Path) -> Path:
    """Write saved usage for a failed prediction and a multi-request prediction."""
    predictions_file = directory / "predictions.jsonl"
    rows = [
        {
            "file_name": "simple.pdf",
            "backend_metadata": {"usage": {"input_tokens": 9, "cached_input_tokens": 0}},
            "errors": ["Invalid prediction"],
        },
        {
            "file_name": "chunking.pdf",
            "backend_metadata_list": [
                {"usage": {"input_tokens": 12, "input_tokens_details": {"cached_tokens": 3}}},
                None,
            ],
        },
    ]
    predictions_file.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return predictions_file


@pytest.fixture(scope="function", params=AVAILABLE_METRICS)
def metric_name(request: pytest.FixtureRequest) -> str:
    """Return one metric config name for the parametrized evaluation tests."""
    return request.param


@pytest.fixture(scope="function")
def cfg_evaluate(tmp_path, metric_name) -> Iterator[DictConfig]:
    """Build an evaluation config tailored to the parametrized metric under test."""
    overrides = [f"metric={metric_name}"]
    predictions_file = PREDICTIONS_FILE
    # we need to allow missing predictions since the predictions file does not contain all references
    overrides.append("+dataset.allow_missing_predictions=true")
    if metric_name == "prediction_errors":
        # for this metric, we need to set a specific dataset that does not strip errors
        overrides.append("dataset=predictions_only")
    elif metric_name == "prediction_usage":
        overrides = ["experiment/evaluate=prediction_usage"]
        predictions_file = _write_usage_predictions(tmp_path)
    cfg = cfg_global(out_dir=tmp_path, config_name="evaluate.yaml", overrides=overrides)

    with open_dict(cfg):
        cfg.dataset.predictions.file = str(predictions_file)
        # this produces non-zero results
        if metric_name in ["confusion_matrix", "f1_micro_single_field", "tpfpfn_single_field"]:
            cfg.metric.field = "habitat"
        elif metric_name in [
            "confusion_matrix_multiple_fields",
            "f1_micro",
            "tpfpfn_multiple_fields",
        ]:
            cfg.metric.fields = ["habitat", "landuse"]
        elif metric_name in {"prediction_errors", "prediction_usage"}:
            pass  # no extra config needed
        else:
            raise ValueError(
                f"Unexpected metric name: {metric_name}. Please update the test case."
            )

    yield cfg

    GlobalHydra.instance().clear()


@pytest.fixture
def faktencheck_f1_presets() -> tuple[DictConfig, DictConfig]:
    """Load the whole-entry and flattened Faktencheck metric configurations."""
    preset = "experiment/evaluate=faktencheck_without_free_text_f1_micro"
    compound = cfg_global(config_name="evaluate.yaml", overrides=[preset]).metric
    flat = cfg_global(config_name="evaluate.yaml", overrides=[f"{preset}_flat"]).metric
    return compound, flat


def test_faktencheck_f1_field_selection(faktencheck_f1_presets) -> None:
    """Check that both presets exclude free text and measures identified only by it."""
    compound, flat = faktencheck_f1_presets
    fields = EcosystemStudyFeaturesAll.model_fields
    expected_fields = fields.keys() - {"management_measure", "impulse_measure"}
    assert set(compound.fields) == expected_fields
    expected_ignored = {"taxa": ["collective_term"]}  # Only present in the reference export.
    expected_flat = set()
    for name in expected_fields:
        annotation = fields[name].annotation
        if get_origin(annotation) is list:
            (item_type,) = get_args(annotation)
            if issubclass(item_type, CompoundFeature):
                keys = item_type.model_fields.keys()
                free_text = keys & {"description", "details"}
                if free_text:
                    expected_ignored[name] = sorted(free_text)
                expected_flat.update(f"{name}.{key}" for key in keys - free_text)
                continue
        expected_flat.add(name)
    assert compound.ignore_subfields == expected_ignored
    assert set(flat.fields) == expected_flat


def test_faktencheck_f1_matching(faktencheck_f1_presets) -> None:
    """Check partial matches and omitted details."""
    compound, flat = faktencheck_f1_presets
    reference = {
        "ecosystem_type": [{"category": "inland", "term": "forest"}],
        "ecosystem_service": [{"category": "cultural", "details": "recreation"}],
    }
    prediction = {
        "ecosystem_type": [{"category": "inland", "term": "grassland"}],
        "ecosystem_service": [{"category": "cultural"}],
    }
    whole_metric = instantiate(compound, _convert_="all")
    flat_metric = instantiate(flat, _convert_="all")
    for metric in (whole_metric, flat_metric):
        metric.update(prediction=prediction, reference=reference, record_id="paper")

    whole_scores = whole_metric.compute()
    assert whole_scores["ecosystem_type"]["f1"] == 0
    assert whole_scores["ecosystem_service"]["f1"] == 1
    flat_scores = flat_metric.compute()
    assert flat_scores["ecosystem_type.category"]["f1"] == 1
    assert flat_scores["ecosystem_type.term"]["support"] == 1
    assert flat_scores["ecosystem_type.term"]["f1"] == 0
    assert flat_scores["ecosystem_service.category"]["f1"] == 1
    assert "ecosystem_service.details" not in flat_scores


def test_faktencheck_f1_excludes_measures(faktencheck_f1_presets) -> None:
    """A missing management measure and an extra impulse measure leave F1 unchanged."""
    reference = {
        "conservation_area": [{"name": "Harz", "description": "forest", "success": "ja"}],
        "management_measure": [{"description": "mowing", "success": "ja"}],
    }
    prediction = {
        "conservation_area": [{"name": "Harz", "success": "ja"}],
        "impulse_measure": [{"description": "planting", "success": "nein"}],
    }
    for config in faktencheck_f1_presets:
        metric = instantiate(config, _convert_="all")
        metric.update(prediction=prediction, reference=reference, record_id="paper")
        assert metric.compute()["ALL"]["f1"] == 1


@pytest.fixture
def faktencheck_gbif_preset() -> DictConfig:
    """Load the Faktencheck GBIF evaluation preset.

    Returns:
        The composed Hydra configuration with the bundled references and micro-F1 metric.
    """
    return cfg_global(
        config_name="evaluate.yaml",
        overrides=["experiment/evaluate=faktencheck_gbif_f1_micro_flat"],
    )


def test_faktencheck_gbif_references(faktencheck_gbif_preset) -> None:
    """Check that every nonblank scientific name in the references has a comparison key.

    Args:
        faktencheck_gbif_preset: Configuration selecting the bundled reference dataset.
    """
    references = instantiate(faktencheck_gbif_preset.dataset.references, _convert_="all")
    named_taxa = [
        taxon
        for paper in references.values()
        for taxon in paper["taxa"] or []
        if (taxon["scientific_name"] or "").strip()
    ]
    assert named_taxa
    for taxon in named_taxa:
        assert taxon["normalized"]["scientific_name"]["gbif"]["value"]["comparisonKey"]


def test_faktencheck_gbif_reference_cache(faktencheck_gbif_preset, tmp_path, monkeypatch) -> None:
    """Reuse exact matches, higher-rank matches and unresolved names offline.

    Args:
        faktencheck_gbif_preset: Configuration identifying the references used for scoring.
        tmp_path: Directory for the sample predictions and normalized output.
        monkeypatch: Disable HTTP and pass the reference path to the normalization CLI.
    """
    source = tmp_path / "predictions.jsonl"
    names = ["Escherichia coli", "Plecoptera", "Diplosoma sp."]
    taxa = [{"scientific_name": name} for name in names]
    source.write_text(json.dumps({"structured": {"taxa": taxa}}) + "\n", encoding="utf-8")
    references = faktencheck_gbif_preset.dataset.references
    monkeypatch.delattr("requests.sessions.Session.request")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "normalization",
            "gbif",
            "--input-paths",
            str(source),
            "--read-key",
            "scientific_name",
            "--parent-keys",
            "structured",
            "taxa",
            "--reference-path",
            references.file,
            "--reference-parent-keys",
            "taxa",
            "--fill-missing-accepted-usage",
            "--add-comparison-key",
        ],
    )

    normalize()

    output = tmp_path / "predictions_scientific_name_normalized.jsonl"
    predicted = json.loads(output.read_text(encoding="utf-8"))["structured"]["taxa"]
    expected = {
        taxon["scientific_name"]: taxon["normalized"]["scientific_name"]["gbif"]
        for paper in instantiate(references, _convert_="all").values()
        for taxon in paper["taxa"] or []
        if taxon["scientific_name"] in names
    }
    results = [taxon["normalized"]["scientific_name"]["gbif"] for taxon in predicted]
    assert results == [expected[name] for name in names]
    exact, higher, unresolved = results
    assert exact["is_normalized"] is True
    assert higher["value"]["comparisonKey"] == "name:Plecoptera"
    assert higher["value"]["diagnostics"]["matchType"] == "HIGHERRANK"
    assert higher["is_normalized"] is True
    assert unresolved["value"] == {"comparisonKey": "name:Diplosoma sp."}
    assert unresolved["is_normalized"] is False


def test_faktencheck_gbif_f1_flat(faktencheck_gbif_preset) -> None:
    """Check which name, identifier and rank scores credit a synonym.

    Args:
        faktencheck_gbif_preset: Configuration defining the metric and its seven fields.
    """
    metric = instantiate(faktencheck_gbif_preset.metric, _convert_="all")
    shared = {
        "comparisonKey": "gbif:7820753",
        "acceptedUsage": {"key": "7820753"},
        "classification": {
            "SPECIES": "Magallana gigas",
            "GENUS": "Magallana",
            "FAMILY": "Ostreidae",
        },
    }

    def taxon(name: str, usage_key: str) -> dict:
        """Build a taxon record for the synonym or the accepted name.

        Args:
            name: Scientific name as written in the prediction or reference.
            usage_key: GBIF identifier for that name.

        Returns:
            A taxon with its own usage and the shared accepted key and classification.
        """
        result = {
            "value": {**shared, "usage": {"key": usage_key}},
            "is_normalized": True,
        }
        return {"scientific_name": name, "normalized": {"scientific_name": {"gbif": result}}}

    synonym = taxon("Crassostrea gigas", "2286069")
    accepted = taxon("Magallana gigas", "7820753")
    metric.update(
        prediction={"taxa": [synonym]}, reference={"taxa": [accepted]}, record_id="paper"
    )
    scores = metric.compute()
    assert scores["taxa.normalized.scientific_name.gbif.value.usage.key"]["support"] == 1
    assert {field: scores[field]["f1"] for field in faktencheck_gbif_preset.metric.fields} == {
        "taxa.scientific_name": 0,
        "taxa.normalized.scientific_name.gbif.value.comparisonKey": 1,
        "taxa.normalized.scientific_name.gbif.value.usage.key": 0,
        "taxa.normalized.scientific_name.gbif.value.acceptedUsage.key": 1,
        "taxa.normalized.scientific_name.gbif.value.classification.SPECIES": 1,
        "taxa.normalized.scientific_name.gbif.value.classification.GENUS": 1,
        "taxa.normalized.scientific_name.gbif.value.classification.FAMILY": 1,
    }


def test_evaluate(tmp_path, cfg_evaluate: DictConfig, metric_name: str) -> None:
    """For now, this is primarily to test that the evaluation runs end-to-end without errors."""

    HydraConfig().set_config(cfg_evaluate)
    job_result = evaluate(cfg_evaluate)
    assert set(job_result) == {"version", "type", "data"}
    metric_type = job_result["type"]
    assert job_result["version"] == 2
    metric_scores = job_result["data"]

    if metric_name == "f1_micro_single_field":
        assert metric_type == "F1MicroSingleFieldMetric"
        assert metric_scores == pytest.approx(
            {
                "f1": 2 * ((3 / 8) / (1 + (3 / 8))),
                "precision": 3 / 8,
                "recall": 1,
                "support": 3,
            }
        )
    elif metric_name == "confusion_matrix":
        assert metric_type == "ConfusionMatrix"
        assert metric_scores == {
            "Agrar- und Offenland": {"Agrar- und Offenland": 1.0},
            "Küsten und Küstengewässer": {"Küsten und Küstengewässer": 2.0},
            "UNASSIGNABLE": {
                "Agrar- und Offenland": 1.0,
                "Binnengewässer und Auen": 2.0,
                "Boden": 1.0,
                "Wald": 1.0,
            },
        }
    elif metric_name == "confusion_matrix_multiple_fields":
        assert metric_type == "ConfusionMatrixCollection"
        assert metric_scores == {
            "habitat": {
                "Agrar- und Offenland": {"Agrar- und Offenland": 1.0},
                "Küsten und Küstengewässer": {"Küsten und Küstengewässer": 2.0},
                "UNASSIGNABLE": {
                    "Agrar- und Offenland": 1.0,
                    "Binnengewässer und Auen": 2.0,
                    "Boden": 1.0,
                    "Wald": 1.0,
                },
            },
            "landuse": {
                "Naturnahe und natürliche Flächen, die nicht genutzt werden": {
                    "Landwirtschaft": 0.3333333333333333,
                    "UNDETECTED": 0.3333333333333333,
                    "Verkehr, Kommunikationsnetzwerke, Lagerung, Schutzwälle": 0.3333333333333333,
                },
                "UNASSIGNABLE": {
                    "Bau": 1.0,
                    "Energieproduktion": 1.0,
                    "Erholung, Freizeit, Sport": 1.0,
                    "Fischerei und Aquakultur": 1.0,
                    "Industrie und Fertigung": 1.0,
                    "Landwirtschaft": 1.6666666666666665,
                    "Verkehr, Kommunikationsnetzwerke, Lagerung, Schutzwälle": 0.6666666666666666,
                    "Wohngebiete": 1.0,
                },
            },
        }
    elif metric_name == "f1_micro":
        assert metric_type == "F1MicroMultipleFieldsMetric"
        assert metric_scores == {
            "habitat": {
                "f1": pytest.approx(0.545454545),
                "precision": 0.375,
                "recall": 1.0,
                "support": 3,
            },
            "landuse": {"f1": 0.0, "precision": 0.0, "recall": 0.0, "support": 1},
            "AVG": {
                "f1": pytest.approx(0.272727272),
                "precision": 0.1875,
                "recall": 0.5,
                "support": 2,
            },
            "ALL": {
                "f1": pytest.approx(0.28571428),
                "precision": pytest.approx(0.17647058823),
                "recall": 0.75,
                "support": 4,
            },
        }
    elif metric_name == "prediction_errors":
        assert metric_type == "ErrorCollector"
        # we don't have any errors in the predictions file
        assert metric_scores == {"no_error": 4}
    elif metric_name == "prediction_usage":
        assert metric_type == "UsageCollector"
        assert metric_scores == {
            "totals": {
                "/input_tokens": 21,
                "/cached_input_tokens": 0,
                "/input_tokens_details/cached_tokens": 3,
            },
            "coverage": {
                "requests": 3,
                "requests_with_usage": 2,
                "requests_per_field": {
                    "/input_tokens": 2,
                    "/cached_input_tokens": 1,
                    "/input_tokens_details/cached_tokens": 1,
                },
            },
        }
    elif metric_name == "tpfpfn_single_field":
        assert metric_type == "TpFpFnCollector"
        assert metric_scores == {
            "25ABQZIH": {"fn": [], "fp": ["Agrar- und Offenland", "Boden"], "tp": []},
            "25RIYD2C": {"fn": [], "fp": ["Wald"], "tp": ["Agrar- und Offenland"]},
            "7T8NZA5Q": {
                "fn": [],
                "fp": ["Binnengewässer und Auen"],
                "tp": ["Küsten und Küstengewässer"],
            },
            "BBDCY7DW": {
                "fn": [],
                "fp": ["Binnengewässer und Auen"],
                "tp": ["Küsten und Küstengewässer"],
            },
        }
    elif metric_name == "tpfpfn_multiple_fields":
        assert metric_type == "TpFpFnCollectorCollection"
        assert metric_scores == {
            "habitat": {
                "25ABQZIH": {
                    "fn": [],
                    "fp": ["Agrar- und Offenland", "Boden"],
                    "tp": [],
                },
                "25RIYD2C": {
                    "fn": [],
                    "fp": ["Wald"],
                    "tp": ["Agrar- und Offenland"],
                },
                "7T8NZA5Q": {
                    "fn": [],
                    "fp": ["Binnengewässer und Auen"],
                    "tp": ["Küsten und Küstengewässer"],
                },
                "BBDCY7DW": {
                    "fn": [],
                    "fp": ["Binnengewässer und Auen"],
                    "tp": ["Küsten und Küstengewässer"],
                },
            },
            "landuse": {
                "25ABQZIH": {
                    "fn": [],
                    "fp": ["Bau", "Energieproduktion", "Landwirtschaft"],
                    "tp": [],
                },
                "25RIYD2C": {
                    "fn": ["Naturnahe und natürliche Flächen, die nicht genutzt werden"],
                    "fp": [
                        "Landwirtschaft",
                        "Verkehr, Kommunikationsnetzwerke, Lagerung, Schutzwälle",
                    ],
                    "tp": [],
                },
                "7T8NZA5Q": {
                    "fn": [],
                    "fp": ["Erholung, Freizeit, Sport", "Fischerei und Aquakultur"],
                    "tp": [],
                },
                "BBDCY7DW": {
                    "fn": [],
                    "fp": ["Industrie und Fertigung", "Wohngebiete"],
                    "tp": [],
                },
            },
        }
    else:
        raise ValueError(f"Unexpected metric name: {metric_name}. Please update the test case.")
