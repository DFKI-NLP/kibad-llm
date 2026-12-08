"""Tests for `MultiPassExtractorWithChunking` with `with_history=True`."""

import json
from typing import Any

from llama_index.core.base.llms.types import ChatMessage, ChatResponse, MessageRole
import pytest

from kibad_llm.extractors.aggregation_utils import (
    aggregate_single_majority_vote_multi_union,
    aggregate_unanimous,
)
from kibad_llm.extractors.multi_pass import MultiPassExtractorWithChunking
from kibad_llm.llms.base import LLM

SCHEMA_A = {"type": "object", "properties": {"a": {"type": "string"}}}
SCHEMA_B = {"type": "object", "properties": {"b": {"type": "string"}}}


class RecordingLLM(LLM):
    """Record the messages of each call and answer with one value per schema key."""

    def __init__(self) -> None:
        self.calls: list[list[ChatMessage]] = []

    def call_llm_chat_with_guided_decoding(
        self, messages, *, json_schema=None, **kwargs
    ) -> ChatResponse:
        self.calls.append(list(messages))
        answer = {key: f"value_{key}" for key in json_schema["properties"]}
        return ChatResponse(message=ChatMessage(content=json.dumps(answer)))


def _make_extractor(prompt_template: dict[str, Any]) -> MultiPassExtractorWithChunking:
    return MultiPassExtractorWithChunking(
        overrides={"pass_a": {"schema": SCHEMA_A}, "pass_b": {"schema": SCHEMA_B}},
        aggregator=aggregate_unanimous,
        chunking_aggregator=aggregate_single_majority_vote_multi_union,
        with_history=True,
        prompt_template=prompt_template,
        return_reasoning=False,
        return_as_list=["errors"],
    )


def test_with_history_keeps_system_only_fragments_over_two_passes() -> None:
    """Regression test: fragments referenced only by the system message must stay usable
    when the system message is carried in the history (see PR #691 review)."""
    prompt_template = {
        "system_message": "{instructions}\n\nDocument:\n{document}",
        "user_message": "{output_format}\n{schema_description}",
        "instructions": "Be precise.",
        "output_format": "Return JSON.",
    }
    original_template = dict(prompt_template)
    extractor = _make_extractor(prompt_template)
    llm = RecordingLLM()
    text = "Oaks grow here."

    for _ in range(2):  # a second document must not see a mutated template
        llm.calls.clear()
        result = extractor(text=text, text_id="doc", llm=llm)

        assert result["errors_list"] == [[], []]
        assert result["structured"] == {"a": "value_a", "b": "value_b"}
        assert len(llm.calls) == 2

        first, second = llm.calls
        assert [m.role for m in first] == [MessageRole.SYSTEM, MessageRole.USER]
        # pass two: system, pass-one user + assistant, then the new user turn
        assert [m.role for m in second] == [
            MessageRole.SYSTEM,
            MessageRole.USER,
            MessageRole.ASSISTANT,
            MessageRole.USER,
        ]
        # ChatMessage.content is typed `str | None`; all messages here must have text
        first_texts = [m.content for m in first]
        second_texts = [m.content for m in second]
        assert all(isinstance(t, str) for t in first_texts + second_texts)
        first_system, first_user = (str(t) for t in first_texts)
        second_system, second_history_user, second_history_assistant, second_user = (
            str(t) for t in second_texts
        )

        assert first_system == f"Be precise.\n\nDocument:\n{text}"
        assert first_user.startswith("Return JSON.")
        assert second_system == first_system
        assert second_history_user == first_user
        assert json.loads(second_history_assistant) == {"a": "value_a"}
        assert "- b:" in second_user and "- a:" not in second_user

    assert prompt_template == original_template


def test_with_history_still_rejects_unreferenced_settings() -> None:
    """Settings used by neither message are still reported as unrecognized."""
    extractor = _make_extractor(
        {
            "system_message": "{document}",
            "user_message": "{schema_description}",
            "typo_fragment": "unused",
        }
    )
    with pytest.raises(ValueError, match="typo_fragment"):
        extractor(text="Oaks grow here.", text_id="doc", llm=RecordingLLM())


def test_with_history_rejects_schema_in_system_message() -> None:
    extractor = _make_extractor(
        {"system_message": "{schema_description}\n{document}", "user_message": "Go."}
    )
    with pytest.raises(ValueError, match="schema placeholders"):
        extractor(text="Oaks grow here.", text_id="doc", llm=RecordingLLM())
