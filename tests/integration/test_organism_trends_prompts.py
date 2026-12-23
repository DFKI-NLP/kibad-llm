"""Check the wording and input format of the Organism Trends V1 prompts."""

import json

from hydra.utils import instantiate
import pytest

from kibad_llm.schema.description import build_schema_description
from tests.conftest import cfg_global


@pytest.mark.parametrize(
    "suffix",
    [
        "",
        "_with_evidence",
        "_with_evidence_and_persona",
        "_with_chunking",
        "_with_chunking_AuO",
        "_with_chunking_and_evidence",
        "_with_evidence_codex",
        "_with_evidence_and_confidence_codex",
    ],
)
def test_organism_trends_prompts(tmp_path, suffix: str) -> None:
    """Render each preset with the same input to check its habitat and extraction instructions."""
    codex = suffix.endswith("_codex")
    overrides = [f"extractor/prompt_template=organism_trends_v1{suffix}"]
    if codex:
        overrides.append("extractor/llm=codex")
    cfg = cfg_global(out_dir=tmp_path, overrides=overrides)
    backend = instantiate(cfg.extractor.llm, _convert_="all")
    document = "Die Artenzahl nahm zu."
    schema = {
        "type": "object",
        "properties": {"Trend": {"type": "string", "enum": ["Zunahme", "Abnahme"]}},
    }
    template = cfg.extractor.prompt_template
    request = backend.prepare_request(template, document=document, schema=schema)
    system, user = request.current_messages
    prompt = system.content

    habitat = "Agrar- und Offenland" if suffix.endswith("_AuO") else "Wald"
    assert prompt.count(f"Lebensraum '{habitat}'") == 2
    ending = f"um den Lebensraum '{habitat}'?" if suffix else "um den Lebensraum 'Wald' ?"
    task_end = f"Berichts. Geht es {ending}" if codex else f"Berichts: Geht es\n{ending}"
    assert template.study_task.endswith(task_end)
    separator = "\n" if codex else " "
    assert template.study_task + separator + template.trend_instructions in prompt
    assert ("Spezialist" in prompt) == (suffix not in ("", "_with_evidence"))
    assert ("ein Teil davon" in prompt) == ("chunking" in suffix)
    assert ("evidence_anchor" in prompt) == bool(suffix)
    assert ('"confidence"' in prompt) == (
        suffix in ("_with_chunking_and_evidence", "_with_evidence_and_confidence_codex")
    )
    if codex:
        assert prompt.count("Wähle nur aus den im Schema erlaubten Werten.") == 1
        assert "Semikolon" not in prompt
        assert prompt.count("leere Liste") == 1
        assert "leere Liste" not in template.evidence_instructions
        assert "`schema.json`" in prompt
        assert user.content == "Lies das Markdown-Dokument aus der Datei `input.md`.\n"
        assert request.input_artifacts["input.md"] == document
        assert json.loads(request.input_artifacts["schema.json"]) == schema
    else:
        assert "durch Semikolon getrennten" in prompt
        assert "Zunahme; Abnahme" in prompt
        separator = ".\n\n" if suffix else ".\n"
        assert prompt.endswith(separator + build_schema_description(schema) + "\n")
        assert user.content.endswith(f"\n\n{document}\n")
        assert not request.input_artifacts
