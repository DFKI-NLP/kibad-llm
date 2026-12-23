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
# Rendered with SCHEMA at 7a8ef74, with the space before '?' removed from the base preset.
INLINE_SYSTEM_SHA256 = {
    "": "503d32a410101ce08f7e140bfe60a46248745b491fa772b76795ce637e805148",
    "_with_evidence": "cfd76f582ff9144e31ea95000cfff3747b0307c7f11722c54eb3bef28c4f27e4",
    "_with_evidence_and_persona": "f75bdf94d95e8fb89f8e39fb0cfcb221a61d053027732c900a1feceb304dbda9",
    "_with_chunking": "23b03887bd3c67401b559d94780a298fb0aeec5a3c23f5d0851ecf7d1539aec0",
    "_with_chunking_AuO": "9f725b629670ebd9ef2cf0299f1b1650c1bed81583e514645d129c85f62031c6",
    "_with_chunking_and_evidence": "ea15b918213805d16abba7ea220025c517ff088af1be6d2fb6281df7e9d6dae1",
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
    assert f"Lebensraum '{habitat}'," in prompt
    assert f"Studie / des Berichts: Geht es\num den Lebensraum '{habitat}'? Welche Arten" in prompt
    assert ("Spezialist" in prompt) == (suffix not in ("", "_with_evidence"))
    assert ("ein Teil davon" in prompt) == ("chunking" in suffix)
    assert ("evidence_anchor" in prompt) == bool(suffix)
    assert ('"confidence"' in prompt) == (
        suffix in ("_with_chunking_and_evidence", "_with_evidence_and_confidence_codex")
    )
    if suffix.endswith("_codex"):
        assert prompt.count(CODEX_CHOICE_RULE) == 1
        assert "Semikolon" not in prompt
        assert "leere Liste" not in prompt
        assert "`schema.json` zurück.\nAllerdings besteht" in prompt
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
    """Keep the persona and study criteria, accounting for the separate schema file."""
    inline = _render(tmp_path, "_with_evidence_and_persona").current_messages[0].content
    codex = _render(tmp_path, suffix).current_messages[0].content
    answer_start = "Der Text ist als Markdown formatiert."  # codespell:ignore ist,als
    expected = inline[: inline.index(answer_start)].replace("nachfolgenden Schema", "Schema")
    assert codex[: codex.index(answer_start)] == expected
