"""Check the wording and input format of the Organism Trends V1 prompts."""

import hashlib
import json

from hydra.utils import instantiate
import pytest

from kibad_llm.llms.request import PreparedRequest
from kibad_llm.schema.description import build_schema_description
from tests.conftest import cfg_global

DOCUMENT = "Die Artenzahl nahm zu."
INLINE_USER = f"Dokument in Markdown Format:\n\n{DOCUMENT}\n"  # codespell:ignore dokument
SCHEMA = {
    "type": "object",
    "properties": {"Trend": {"type": "string", "enum": ["Zunahme", "Abnahme"]}},
}
# Pin the complete inline prompts rendered with SCHEMA, including whitespace.
INLINE_SYSTEM_SHA256 = {
    "": "a5199071ebaab2c5b52f1fe0990733cd2ca3c525ce8df9d28e20f3d2f80d8b35",
    "_with_evidence": "fb7ff48cc6332b382684939bcdb3bff5b4513c7c5af5c541f0afcdb87644ae4e",
    "_with_evidence_and_persona": "5a86ac1de2ecd4493a3a86aa57c9d744923c2a65719cea41493d14e398bf4d57",
    "_with_chunking": "f36161a063e061bd766c46c97703451bc1b11b24d9f4fb3bcf3ca195681df35b",
    "_with_chunking_AuO": "98c410c87b8e6cd0daed2f8bfadad8d51f8b6f0d85be273c1f3cb5a17ec7aa37",
    "_with_chunking_and_evidence": "466b9dcd7f002889a669e1afbde3e739fee340f69a23d3a3322a85f15633f26a",
}
INLINE_CHOICE_RULE = (
    "Wenn Antwortmöglichkeiten nach einer Frage gegeben sind, "
    "wähle nur aus den durch Semikolon getrennten\nAntwortmöglichkeiten."
)
CODEX_CHOICE_RULE = (
    "Wenn das Schema für ein Feld feste Antwortmöglichkeiten vorgibt, "  # codespell:ignore feld
    "verwende nur diese."
)
CODEX_SUFFIXES = ["_with_evidence_codex", "_with_evidence_and_confidence_codex"]


def _render(tmp_path, suffix: str) -> PreparedRequest:
    """Render the same input with the backend used by each preset."""
    settings = [f"extractor/prompt_template=organism_trends_v1{suffix}"]
    if suffix.endswith("_codex"):
        settings.append("extractor/llm=codex")
    cfg = cfg_global(out_dir=tmp_path, overrides=settings)
    backend = instantiate(cfg.extractor.llm, _convert_="all")
    return backend.prepare_request(cfg.extractor.prompt_template, document=DOCUMENT, schema=SCHEMA)


@pytest.mark.parametrize("suffix", CODEX_SUFFIXES)
def test_organism_trends_answer_and_evidence_instructions(suffix: str) -> None:
    """Share evidence instructions and adapt only the answer rule about allowed choices."""
    inline = cfg_global(
        overrides=["extractor/prompt_template=organism_trends_v1_with_evidence_and_persona"]
    ).extractor.prompt_template
    codex = cfg_global(
        overrides=[f"extractor/prompt_template=organism_trends_v1{suffix}"]
    ).extractor.prompt_template
    assert codex.answer_rules == inline.answer_rules.replace(INLINE_CHOICE_RULE, CODEX_CHOICE_RULE)
    assert codex.evidence_instructions == inline.evidence_instructions


@pytest.mark.parametrize("suffix", [*INLINE_SYSTEM_SHA256, *CODEX_SUFFIXES])
def test_organism_trends_prompts(tmp_path, suffix: str) -> None:
    """Render each preset with the same input to check its habitat and extraction instructions."""
    request = _render(tmp_path, suffix)
    system, user = request.current_messages
    prompt = system.content

    habitat = "Agrar- und Offenland" if suffix.endswith("_AuO") else "Wald"
    assert prompt.count(f"Lebensraum '{habitat}'") == 2
    assert f"Lebensraum '{habitat}'," not in prompt
    question = f"Geht es um den Lebensraum '{habitat}'?"
    assert f"Studie oder des Berichts. {question}\nWelche Arten" in prompt  # codespell:ignore oder
    assert "Biodiversitätsebene, z. B. Artenvielfalt, genetische Diversität\noder" in prompt
    assert "die optionale\nUntergruppe Rote Liste" in prompt
    assert "Extrahiere nur Informationen, die du im Text sicher identifizieren" in prompt
    assert "leere Liste" not in prompt
    assert ("Spezialist" in prompt) == (suffix not in ("", "_with_evidence"))
    assert ("ein Teil davon" in prompt) == ("chunking" in suffix)
    assert ("evidence_anchor" in prompt) == bool(suffix)
    if suffix:
        assert prompt.count("Trage für jeden extrahierten Wert die Antwort") == 1
    assert ('"confidence"' in prompt) == (
        suffix in ("_with_chunking_and_evidence", "_with_evidence_and_confidence_codex")
    )
    if suffix.endswith("_codex"):
        assert prompt.count(CODEX_CHOICE_RULE) == 1
        assert "Semikolon" not in prompt
        assert "`schema.json` zurück.\nTrage für jeden extrahierten Wert" in prompt
        assert user.content == "Lies das Markdown-Dokument aus der Datei `input.md`.\n"
        assert request.input_artifacts == {
            "input.md": DOCUMENT,
            "schema.json": json.dumps(SCHEMA, ensure_ascii=False),
        }
    else:
        assert prompt.count(INLINE_CHOICE_RULE) == 1
        assert "Zunahme; Abnahme" in prompt
        separator = ".\n\n" if suffix else ".\n"
        assert prompt.endswith(separator + build_schema_description(SCHEMA) + "\n")
        assert hashlib.sha256(prompt.encode("utf-8")).hexdigest() == INLINE_SYSTEM_SHA256[suffix]
        assert user.content == INLINE_USER
        assert not request.input_artifacts


@pytest.mark.parametrize("suffix", CODEX_SUFFIXES)
def test_codex_matches_inline_study_and_trend_instructions(tmp_path, suffix: str) -> None:
    """Keep the entire study task identical up to the format-specific answer rules."""
    inline = _render(tmp_path, "_with_evidence_and_persona").current_messages[0].content
    codex = _render(tmp_path, suffix).current_messages[0].content
    answer_start = "Der Text ist als Markdown formatiert."  # codespell:ignore ist,als
    assert codex[: codex.index(answer_start)] == inline[: inline.index(answer_start)]
