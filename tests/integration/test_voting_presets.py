"""Tests for the presets that vote over repeated extractions from the start of each document."""

import json
from typing import Any

from hydra.utils import instantiate
from llama_index.core.base.llms.types import ChatMessage, ChatResponse
import pytest

from kibad_llm.llms.base import LLM
from tests.conftest import cfg_global

TREND = {
    "Hauptgruppe_RoteListen": "Wirbeltiere",
    "Lebensraum": "Wald",
    "Antwortvariable": "Artenzahl",
    "Trend": "negative",
}
SERVICE = {
    "Themenkomplex": "Kohlenstoffkreislauf",
    "ÖSL": "Zersetzung",
    "Biodiv_Facette": "Artenvielfalt",
    "Einfluss": "pos",
}
CASES = [
    pytest.param(
        "organism_trends_with_chunking",
        "organism_trends_with_chunking_and_voting",
        "organism_trends",
        [{**TREND, "Untergruppe_RoteListen": group} for group in ("Voegel", None, "Saeuger")],
        {**TREND, "Trend": "positive"},
        id="organism_trends",
    ),
    pytest.param(
        "ecosystemservice_trends",
        "ecosystemservice_trends_with_voting",
        "ecosystem_service_trends",
        [{**SERVICE, "Arten": [name]} for name in ("Buche", "Rotbuche", "Fagus sylvatica")],
        {**SERVICE, "Einfluss": "neg"},
        id="ecosystem_service_trends",
    ),
]


def _wrap(value: Any) -> Any:
    """Wrap terminal values as requested by the evidence schema."""
    if isinstance(value, dict):
        return {k: _wrap(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_wrap(v) for v in value]
    return None if value is None else {"content": value, "evidence_anchor": "Forest"}


@pytest.mark.parametrize(("base", "preset", "field", "versions", "outlier"), CASES)
def test_preset_votes_on_the_start_of_the_document(
    tmp_path, base, preset, field, versions, outlier
) -> None:
    """Keep the entry all repetitions agree on, although its unscored subfield differs."""
    answers = [[versions[0], outlier], [versions[1]], [versions[2]]]
    requests: list[tuple[str, int]] = []

    class TestLLM(LLM):
        """Return the prepared entries and record the document and seed of each request."""

        def call_llm_chat_with_guided_decoding(
            self, messages, *, json_schema=None, seed=None, **kwargs
        ) -> ChatResponse:
            """Return the entries of the current repetition."""
            content = {field: _wrap(answers[len(requests)])}
            requests.append((messages[-1].content, seed))
            return ChatResponse(message=ChatMessage(content=json.dumps(content)))

    cfg = cfg_global(out_dir=tmp_path, overrides=[f"experiment/predict={preset}", "seed=42"])
    assert cfg.extractor.max_char_buffer == 20000
    extractor = instantiate(cfg.extractor, _convert_="all", llm=TestLLM(), return_reasoning=False)

    result = extractor(text_id="test", text="Forest birds declined. " * 2000)

    assert result["errors_list"] == [[]] * 3
    assert result["structured"] == {field: [versions[0]]}
    assert [seed for _, seed in requests] == [42, 43, 44]
    assert result["character_start_list"] == [0] * 3
    assert all(10000 < end <= 20000 for end in result["character_end_list"])


@pytest.mark.parametrize(("base", "preset", "field", "versions", "outlier"), CASES)
def test_preset_keeps_prompt_and_schema(tmp_path, base, preset, field, versions, outlier) -> None:
    """The presets only change how the model is called."""
    base_cfg, cfg = (
        cfg_global(out_dir=tmp_path, overrides=[f"experiment/predict={name}"])
        for name in (base, preset)
    )

    assert cfg.extractor.prompt_template == base_cfg.extractor.prompt_template
    assert cfg.extractor.schema == base_cfg.extractor.schema
