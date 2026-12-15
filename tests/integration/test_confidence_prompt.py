"""Check the shared rubric in the configured confidence prompts."""

import re

from hydra.utils import instantiate
import pytest

from tests.conftest import cfg_global


@pytest.mark.parametrize(
    "override",
    [
        "extractor/prompt_template=default_with_confidence",
        "experiment/predict=faktencheck_core_fields_schema_with_chunking_and_confidence",
        "experiment/predict=faktencheck_core_fields_schema_with_evidence_and_confidence_codex",
        "experiment/predict=organism_trends_with_evidence_and_confidence_codex",
        "experiment/predict=ecosystemservice_trends_with_evidence_list_and_confidence",
    ],
)
def test_confidence_prompt_renders_all_score_definitions(tmp_path, override: str) -> None:
    """Keep the five score definitions in each rendered confidence prompt."""
    cfg = cfg_global(out_dir=tmp_path, overrides=[override])
    backend = instantiate(cfg.extractor.llm, _convert_="all")
    request = backend.prepare_request(
        cfg.extractor.prompt_template,
        document="Wälder",
        schema={"type": "object", "properties": {"habitat": {"type": "string"}}},
    )
    system_message = request.current_messages[0].content
    assert re.findall(r"^- (\d+) = \S", system_message, re.MULTILINE) == ["1", "2", "3", "4", "5"]
