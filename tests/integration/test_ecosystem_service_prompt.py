"""Test ecosystem service prompts and prediction presets."""

import json

from hydra.core.global_hydra import GlobalHydra
from hydra.utils import instantiate
import jsonschema
import pytest

from kibad_llm.llms.base import prepare_request
from kibad_llm.llms.codex import Codex
from kibad_llm.schema.description import build_schema_description
from tests.conftest import cfg_global


@pytest.fixture(autouse=True)
def clear_hydra():
    """Reset global Hydra state after each composition."""
    yield
    GlobalHydra.instance().clear()


def _render_inline(tmp_path, *overrides: str):
    """Render the inline system message with the configured habitat and schema."""
    cfg = cfg_global(overrides=list(overrides), out_dir=tmp_path)
    schema = instantiate(cfg.extractor.schema, _convert_="all")
    request = prepare_request(cfg.extractor.prompt_template, document="Studie", schema=schema)
    return request.current_messages[0].content, schema


def _entry_properties(schema: dict) -> set[str]:
    """Collect the field names of all ecosystem-service variants."""
    return {
        name
        for variant in schema["properties"]["ecosystem_service_trends"]["items"]["anyOf"]
        for name in schema["$defs"][variant["$ref"].rsplit("/", 1)[-1]]["properties"]
    }


def test_forest_is_the_default_habitat(tmp_path) -> None:
    """The forest experiment keeps its habitat wording and has no habitat field."""
    prompt, schema = _render_inline(tmp_path, "experiment/predict=ecosystemservice_trends")
    assert "Ökosystemleistungen im Lebensraum 'Wald', meist" in prompt
    assert prompt.endswith(build_schema_description(schema) + "\n")
    assert 'Regeln für "evidence_anchor"' in prompt
    assert "für jeden Lebensraum" not in prompt
    assert "${" not in prompt
    assert "Lebensraum_Gruppiert" not in _entry_properties(schema)


def test_single_other_habitat_can_be_set(tmp_path) -> None:
    """A single other habitat only needs the prompt wording."""
    prompt, schema = _render_inline(
        tmp_path,
        "experiment/predict=ecosystemservice_trends",
        '+ecosystem_service_prompt.habitat_scope="im Lebensraum Urbane Räume"',
    )
    assert "Ökosystemleistungen im Lebensraum Urbane Räume, meist" in prompt
    assert "'Wald'" not in prompt.split("## Was zählt")[0]
    assert "Lebensraum_Gruppiert" not in _entry_properties(schema)


def test_all_habitats_experiment(tmp_path) -> None:
    """The all-habitats experiment adds the habitat field and its instruction."""
    prompt, schema = _render_inline(
        tmp_path, "experiment/predict=ecosystemservice_trends_all_habitats"
    )
    assert "Ökosystemleistungen in einem bzw. mehreren Lebensräumen, meist" in prompt
    assert "Hauptbeziehungen. Ausnahme: Betrifft eine Beziehung mehrere Lebensräume" in prompt
    assert "fasse nur innerhalb desselben Lebensraums zusammen" in prompt
    assert "'Wald'" not in prompt.split("## Was zählt")[0]
    assert "Lebensraum_Gruppiert" in _entry_properties(schema)


def test_codex_extracts_evidence_from_the_whole_document(tmp_path, monkeypatch) -> None:
    """Send a paper longer than the default chunk size to Codex in one call."""
    cfg = cfg_global(
        overrides=["experiment/predict=ecosystemservice_trends_with_evidence_codex"],
        out_dir=tmp_path,
    )
    assert cfg.extractor.validate_with_schema
    quote = "Mit der Baumartenvielfalt stieg die Biomasseproduktion."
    document = "Einleitung. " * 2000 + quote
    trend = {
        "Themenkomplex": "Kohlenstoffkreislauf",
        "ÖSL": "Biomasseproduktion",
        "Biodiv_Facette": "Artenvielfalt",
        "Einfluss": "pos",
    }

    def run(self, input_artifacts, prompt, artifact, events):
        """Return a single trend that conforms to the staged evidence schema."""
        assert input_artifacts["input.md"] == document
        assert "input.md" in prompt and prompt.count("schema.json") == 1
        assert quote not in prompt
        assert "im Lebensraum 'Wald'" in prompt
        assert 'Regeln für "evidence_anchor"' in prompt
        assert "Semikolon" not in prompt
        schema = json.loads(input_artifacts["schema.json"])
        assert input_artifacts["schema.json"] not in prompt
        assert build_schema_description(schema) not in prompt
        assert _entry_properties(schema) == {*trend, "Arten"}
        wrapped = {
            key: {"content": value, "evidence_anchor": quote} for key, value in trend.items()
        }
        answer = {"ecosystem_service_trends": [{**wrapped, "Arten": []}]}
        jsonschema.validate(answer, schema)
        events.write_text('{"type":"turn.completed","usage":{}}\n', encoding="utf-8")
        return json.dumps(answer)

    monkeypatch.setattr(Codex, "_run", run)
    result = instantiate(cfg.extractor, _convert_="all")(document, "fixture")

    assert result.errors == []
    assert result.structured == {"ecosystem_service_trends": [{**trend, "Arten": []}]}
    evidence = result.structured_with_metadata["ecosystem_service_trends"][0]["ÖSL"]
    assert evidence["first_evidence_start"] == document.index(quote)
    assert len(list(tmp_path.glob("codex/*/prompt.txt"))) == 1
