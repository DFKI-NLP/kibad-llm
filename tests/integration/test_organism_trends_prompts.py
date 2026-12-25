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
    "": "b169da1db89f26b66051eb8b34c1019a1bd6dc790beb5e530abb7f467b03e6cb",
    "_with_evidence": "d43ab5e940edabc111ad084e187681371258dac87c65572ee8304a4024b0e8de",
    "_with_evidence_and_persona": "29fe091bbfa1a75dc8402af405cc5d084affd5ef2de0a3d1531ec545dc118889",
    "_with_chunking": "00c1e7ba0fbeee6fc5eeb4d1d39aa1b200e720c092f0a015ad35744fccf9d8f2",
    "_with_chunking_AuO": "447f0d04f764fd87289d01612ea40852eb766d9004038ac1e6d23af7d723ee3d",
    "_with_chunking_and_evidence": "f1887a811b165f237bca8c2c5a248fefe186d869e2e3215e957b3b37c029e2a7",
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
    assert prompt.count("Bitte lies den bereitgestellten Text vollständig.") == 1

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
