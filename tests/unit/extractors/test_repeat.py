"""Unit tests for the repeating extractors in `kibad_llm.extractors.repeat`."""

import json
from typing import Any

from llama_index.core.base.llms.types import ChatMessage, ChatResponse
import pytest

from kibad_llm.extractors import RepeatingExtractor, RepeatingExtractorWithChunking
from kibad_llm.extractors.aggregation_utils import (
    aggregate_majority_vote,
    aggregate_single_majority_vote_multi_union,
)
from kibad_llm.llms.base import LLM

TEXT = "Roses are red. Violets are blue."


class RecordingLLM(LLM):
    """Answer each call with the next prepared list of values and record the requests."""

    def __init__(self, *answers: list[int]) -> None:
        """Store the prepared answers.

        Args:
            *answers: Values to return under the key `x`, one list per call.
        """
        self.answers = iter(answers)
        self.documents: list[str | None] = []
        self.request_kwargs: list[dict[str, Any]] = []

    def call_llm_chat_with_guided_decoding(
        self, messages, *, json_schema=None, **request_kwargs
    ) -> ChatResponse:
        """Record the request and return the next answer."""
        self.documents.append(messages[-1].content)
        self.request_kwargs.append(request_kwargs)
        return ChatResponse(message=ChatMessage(content=json.dumps({"x": next(self.answers)})))


def _kwargs(llm: LLM) -> dict[str, Any]:
    """Return the extractor arguments shared by the tests."""
    return {
        "aggregator": aggregate_majority_vote,
        "llm": llm,
        "prompt_template": {"user_message": "{document}"},
        "use_guided_decoding": False,
        "return_as_list": ["errors", "character_start"],
    }


def test_repeating_extractor_requests_a_different_seed_per_repetition() -> None:
    """Add the seeds to the shared request parameters without modifying them."""
    llm = RecordingLLM([1, 2], [1], [3])
    request_parameters = {"top_k": 5}
    extractor = RepeatingExtractor(
        n=3, seed=42, request_parameters=request_parameters, **_kwargs(llm)
    )

    result = extractor(TEXT, "test")

    assert result["structured"] == {"x": [1]}
    assert llm.request_kwargs == [{"top_k": 5, "seed": seed} for seed in (42, 43, 44)]
    assert request_parameters == {"top_k": 5}


@pytest.mark.parametrize("extractor_cls", [RepeatingExtractor, RepeatingExtractorWithChunking])
def test_no_seed_is_requested_by_default(extractor_cls: Any) -> None:
    """Some backends (Codex) reject additional request parameters."""
    llm = RecordingLLM([1], [1])
    kwargs = _kwargs(llm)
    if extractor_cls is RepeatingExtractorWithChunking:
        kwargs["chunking_aggregator"] = aggregate_single_majority_vote_multi_union

    extractor_cls(n=2, **kwargs)(TEXT, "test")

    assert llm.request_kwargs == [{}, {}]


def test_repeating_extractor_with_chunking_votes_on_the_union_of_the_chunks() -> None:
    """Combine the chunks of a repetition first, so that votes may come from different chunks."""
    # three repetitions with two chunks each
    llm = RecordingLLM([1], [2], [2], [], [3], [1])
    extractor = RepeatingExtractorWithChunking(
        chunking_aggregator=aggregate_single_majority_vote_multi_union,
        n=3,
        seed=7,
        max_char_buffer=18,
        **_kwargs(llm),
    )

    result = extractor(TEXT, "test")

    assert sorted(result["structured"]["x"]) == [1, 2]
    assert llm.documents == ["Roses are red.", "Violets are blue."] * 3
    assert [kwargs["seed"] for kwargs in llm.request_kwargs] == [7, 7, 8, 8, 9, 9]
    assert result["errors_list"] == [[]] * 6
    assert result["character_start_list"] == [0, 15] * 3


def test_repeating_extractor_with_chunking_limits_the_chunks() -> None:
    """Apply `max_chunks` in each repetition."""
    llm = RecordingLLM([1], [1])
    extractor = RepeatingExtractorWithChunking(
        chunking_aggregator=aggregate_single_majority_vote_multi_union,
        n=2,
        max_char_buffer=18,
        max_chunks=1,
        **_kwargs(llm),
    )

    assert extractor(TEXT, "test")["structured"] == {"x": [1]}
    assert llm.documents == ["Roses are red."] * 2


def test_repeating_extractor_with_chunking_rejects_zero_repetitions() -> None:
    """Fail at construction if nothing would be extracted."""
    with pytest.raises(ValueError, match="n must be at least 1"):
        RepeatingExtractorWithChunking(
            chunking_aggregator=aggregate_single_majority_vote_multi_union,
            n=0,
            **_kwargs(RecordingLLM()),
        )
