"""Check the study questions and schema instructions in the Faktencheck V1 prompts."""

import json

from hydra.utils import instantiate
import pytest

from kibad_llm.llms.request import PreparedRequest
from kibad_llm.schema.description import build_schema_description
from tests.conftest import cfg_global

INLINE_CHOICE_RULE = (
    "Wenn Antwortmöglichkeiten nach einer Frage gegeben sind, "
    "wähle nur aus den durch Semikolon getrennten\nAntwortmöglichkeiten."
)
CODEX_CHOICE_RULE = (
    "Wenn das Schema für ein Feld feste Antwortmöglichkeiten vorgibt, "  # codespell:ignore feld
    "verwende nur diese."
)


@pytest.mark.parametrize("family", ["faktencheck_v1", "faktencheck_core_v1"])
def test_faktencheck_shared_instructions(family: str) -> None:
    """Keep the study task and output rules aligned across inline and file-based schemas."""
    inline = cfg_global(
        overrides=[f"extractor/prompt_template={family}_with_evidence_and_persona"]
    ).extractor.prompt_template
    codex = cfg_global(
        overrides=[f"extractor/prompt_template={family}_with_evidence_codex"]
    ).extractor.prompt_template
    assert codex.study_task == inline.study_task
    assert codex.json_instructions == inline.json_instructions
    assert codex.evidence_instructions == inline.evidence_instructions
    assert codex.answer_rules == inline.answer_rules.replace(INLINE_CHOICE_RULE, CODEX_CHOICE_RULE)


@pytest.mark.parametrize(
    "suffix",
    [
        "",
        "_with_evidence",
        "_with_evidence_and_persona",
        "_with_chunking",
        "_with_chunking_and_confidence",
        "_with_evidence_codex",
        "_with_evidence_and_confidence_codex",
    ],
)
def test_faktencheck_prompts(tmp_path, suffix: str) -> None:
    """Only the core prompts should ask the extra questions about the study."""
    document = "Studie über Wälder"
    schema = {
        "type": "object",
        "properties": {"habitat": {"type": "string", "enum": ["Wald", "Wiese"]}},
    }
    codex = suffix.endswith("_codex")

    def render(name: str) -> PreparedRequest:
        """Use identical input for both prompts to isolate the wording difference."""
        overrides = [f"extractor/prompt_template={name}{suffix}"]
        if codex:
            overrides.append("extractor/llm=codex")
        cfg = cfg_global(out_dir=tmp_path, overrides=overrides)
        backend = instantiate(cfg.extractor.llm, _convert_="all")
        return backend.prepare_request(
            cfg.extractor.prompt_template, document=document, schema=schema
        )

    full = render("faktencheck_v1")
    core = render("faktencheck_core_v1")
    system, user = full.current_messages
    core_system, core_user = core.current_messages
    start = core_system.content.index("Analysiere dafür")
    end = core_system.content.index("Sammle diese", start)
    questions = core_system.content[start:end]
    assert questions.count("?") == 3
    assert "Studie oder des Berichts. Um welche" in questions  # codespell:ignore oder
    assert "Ökosystemtypen geht es?\nWelche Arten" in questions
    assert "Biodiversitätsebene, z. B. Artenvielfalt, genetische Diversität\noder" in questions
    assert core_system.content[:start] + core_system.content[end:] == system.content
    assert core_user == user
    assert core.input_artifacts == full.input_artifacts

    wording = system.content.replace("\n", " ")
    assert ("Spezialist" in wording) == (suffix not in ("", "_with_evidence"))
    if "chunking" in suffix:
        assert "ein Teil davon. Die Studie oder der Bericht" in wording  # codespell:ignore oder
    else:
        assert "ein Teil davon" not in wording
        assert "Biodiversität und bezieht sich" in wording
    assert "entsprechend dem Schema." in wording
    assert "Überblicks-, Positions- oder Reviewpapier" in wording  # codespell:ignore oder
    assert "Extrahiere nur Informationen, die du im Text sicher identifizieren" in wording
    assert "gültiges JSON gemäß dem vorgegebenen Schema zurück." in wording
    assert "keine zusätzlichen Felder und keine Erklärungen." in wording
    assert wording.count("evidence_anchor") == (1 if suffix else 0)
    if suffix:
        assert "Trage für jeden extrahierten Wert die Antwort" in wording
    assert ('"confidence"' in wording) == ("confidence" in suffix)
    if codex:
        assert system.content.count(CODEX_CHOICE_RULE) == 1
        assert "Semikolon" not in system.content
        assert "input.md" in user.content
        assert "Lies das Schema aus der JSON-Datei `schema.json`." in system.content
        assert full.input_artifacts["input.md"] == document
        assert json.loads(full.input_artifacts["schema.json"]) == schema
    else:
        assert system.content.count(INLINE_CHOICE_RULE) == 1
        assert "Wald; Wiese" in system.content
        assert document in user.content
        assert build_schema_description(schema) in system.content
