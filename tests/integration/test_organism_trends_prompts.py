"""Check the wording and input format of the Organism Trends V1 prompts."""

import json

from hydra.utils import instantiate
import pytest

from kibad_llm.llms.request import PreparedRequest
from kibad_llm.schema.description import build_schema_description
from tests.conftest import cfg_global

DOCUMENT = "Die Artenzahl nahm zu."
SCHEMA = {
    "type": "object",
    "properties": {"Trend": {"type": "string", "enum": ["Zunahme", "Abnahme"]}},
}
CODEX_CHOICE_RULE = (
    "Wenn das Schema für ein Feld feste Antwortmöglichkeiten vorgibt, "  # codespell:ignore feld
    "verwende nur diese."
)
EMPTY_LIST_RULE = (
    "Gib `organism_trends` als leere Liste zurück, "  # codespell:ignore als
    "wenn keine vollständige Trendaussage vorliegt."
)
CODEX_SUFFIXES = ["_with_evidence_codex", "_with_evidence_and_confidence_codex"]


def _render(tmp_path, suffix: str, *overrides: str) -> PreparedRequest:
    """Render the same input with the backend used by each preset."""
    settings = [f"extractor/prompt_template=organism_trends_v1{suffix}", *overrides]
    if suffix.endswith("_codex"):
        settings.append("extractor/llm=codex")
    cfg = cfg_global(out_dir=tmp_path, overrides=settings)
    backend = instantiate(cfg.extractor.llm, _convert_="all")
    return backend.prepare_request(cfg.extractor.prompt_template, document=DOCUMENT, schema=SCHEMA)


@pytest.mark.parametrize(
    "suffix",
    [
        "",
        "_with_evidence",
        "_with_evidence_and_persona",
        "_with_chunking",
        "_with_chunking_AuO",
        "_with_chunking_and_evidence",
        *CODEX_SUFFIXES,
    ],
)
def test_organism_trends_prompts(tmp_path, suffix: str) -> None:
    """Render each preset with the same input to check its habitat and extraction instructions."""
    request = _render(tmp_path, suffix)
    system, user = request.current_messages
    prompt = system.content

    habitat = "Agrar- und Offenland" if suffix.endswith("_AuO") else "Wald"
    assert prompt.count(f"Lebensraum '{habitat}'") == 2
    question = f"Geht es um den Lebensraum '{habitat}'?"
    assert f"Studie oder des Berichts. {question}\nWelche Arten" in prompt  # codespell:ignore oder
    assert ("Spezialist" in prompt) == (suffix not in ("", "_with_evidence"))
    assert ("ein Teil davon" in prompt) == ("chunking" in suffix)
    assert ("evidence_anchor" in prompt) == bool(suffix)
    assert ('"confidence"' in prompt) == (
        suffix in ("_with_chunking_and_evidence", "_with_evidence_and_confidence_codex")
    )
    if suffix.endswith("_codex"):
        assert prompt.count(CODEX_CHOICE_RULE) == 1
        assert "Semikolon" not in prompt
        assert prompt.count("leere Liste") == 1
        assert f"`schema.json` zurück.\n{EMPTY_LIST_RULE}" in prompt
        assert user.content == "Lies das Markdown-Dokument aus der Datei `input.md`.\n"
        assert request.input_artifacts["input.md"] == DOCUMENT
        assert json.loads(request.input_artifacts["schema.json"]) == SCHEMA
    else:
        assert "durch Semikolon getrennten" in prompt
        assert "Zunahme; Abnahme" in prompt
        separator = ".\n\n" if suffix else ".\n"
        assert prompt.endswith(separator + build_schema_description(SCHEMA) + "\n")
        assert user.content.endswith(f"\n\n{DOCUMENT}\n")
        assert not request.input_artifacts


@pytest.mark.parametrize("suffix", CODEX_SUFFIXES)
def test_codex_matches_inline_study_and_trend_instructions(tmp_path, suffix: str) -> None:
    """Only the answer and output instructions should differ from the inline persona prompt."""
    inline = _render(tmp_path, "_with_evidence_and_persona").current_messages[0].content
    codex = _render(tmp_path, suffix).current_messages[0].content
    answer_start = "Markdown formatiert."
    assert codex[: codex.index(answer_start)] == inline[: inline.index(answer_start)]


@pytest.mark.parametrize("suffix", CODEX_SUFFIXES)
def test_codex_empty_list_rule_survives_evidence_override(tmp_path, suffix: str) -> None:
    """Changing how to quote evidence should preserve the rule for missing trends."""
    request = _render(tmp_path, suffix, "extractor/prompt_template/evidence_instructions=inline")
    prompt = request.current_messages[0].content
    assert '"content"-Unterfeld' in prompt
    assert prompt.count(EMPTY_LIST_RULE) == 1
