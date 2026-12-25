"""Check the study questions and schema instructions in the Faktencheck V1 prompts."""

import json

from hydra.utils import instantiate
import pytest

from kibad_llm.llms.request import PreparedRequest
from kibad_llm.schema.description import build_schema_description
from tests.conftest import cfg_global

INLINE_CHOICE_RULE = (
    "Wenn Antwortmöglichkeiten nach einer Frage gegeben sind, "
    "wähle nur aus den durch Semikolon getrennten Antwortmöglichkeiten."
)
CODEX_CHOICE_RULE = (
    "Wenn das Schema für ein Feld feste Antwortmöglichkeiten vorgibt, "  # codespell:ignore feld
    "verwende nur diese."
)


def test_faktencheck_answer_rules() -> None:
    """Keep the inline and Codex rules identical apart from how choices are presented."""
    inline = cfg_global(overrides=["extractor/prompt_template=faktencheck_v1_with_evidence"])
    codex = cfg_global(overrides=["extractor/prompt_template=faktencheck_v1_with_evidence_codex"])
    expected = inline.extractor.prompt_template.answer_rules.replace(
        INLINE_CHOICE_RULE, CODEX_CHOICE_RULE
    )
    assert codex.extractor.prompt_template.answer_rules == expected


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
    assert system.content.count("Bitte lies den bereitgestellten Text vollständig.") == 1
    start = core_system.content.index("Analysiere dafür")
    end = core_system.content.index("Sammle diese", start)
    assert core_system.content[start:end].count("?") == 3
    assert core_system.content[:start] + core_system.content[end:] == system.content
    assert core_user == user
    assert core.input_artifacts == full.input_artifacts

    assert ("Spezialist" in system.content) == (suffix not in ("", "_with_evidence"))
    assert ("ein Teil davon" in system.content) == ("chunking" in suffix)
    assert ("evidence_anchor" in system.content) == bool(suffix)
    assert ('"confidence"' in system.content) == ("confidence" in suffix)
    wording = " ".join(system.content.split())
    if codex:
        assert system.content.count(CODEX_CHOICE_RULE) == 1
        assert "Semikolon" not in system.content
        assert "entsprechend dem Schema." in wording
        assert "gültiges JSON gemäß dem vorgegebenen Schema zurück." in wording
        assert "Lies das Schema aus der JSON-Datei `schema.json`." in wording
        assert "input.md" in user.content
        assert full.input_artifacts["input.md"] == document
        assert json.loads(full.input_artifacts["schema.json"]) == schema
    else:
        assert system.content.count(INLINE_CHOICE_RULE) == 1
        assert "entsprechend dem nachfolgenden Schema." in wording
        assert "gültiges JSON nach dem folgendem Schema zurück." in wording
        assert "Wald; Wiese" in system.content
        assert document in user.content
        assert build_schema_description(schema) in system.content
