"""Check that each Faktencheck core prompt adds only three questions to its general counterpart."""

import json

from hydra.utils import instantiate
import pytest

from kibad_llm.llms.request import PreparedRequest
from kibad_llm.schema.description import build_schema_description
from tests.conftest import cfg_global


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
    schema = {"type": "object", "properties": {"habitat": {"type": "string"}}}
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
    assert core_system.content[start:end].count("?") == 3
    assert core_system.content[:start] + core_system.content[end:] == system.content
    assert core_user == user
    assert core.input_artifacts == full.input_artifacts

    assert ("Spezialist" in system.content) == (suffix not in ("", "_with_evidence"))
    assert ("ein Teil davon" in system.content) == ("chunking" in suffix)
    assert ("evidence_anchor" in system.content) == bool(suffix)
    assert ('"confidence"' in system.content) == ("confidence" in suffix)
    if codex:
        assert "input.md" in user.content and "schema.json" in system.content
        assert full.input_artifacts["input.md"] == document
        assert json.loads(full.input_artifacts["schema.json"]) == schema
    else:
        assert document in user.content
        assert build_schema_description(schema) in system.content
