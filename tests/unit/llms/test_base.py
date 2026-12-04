"""Test preservation of API token usage across the shared LLM interface."""

import copy
import json
from types import SimpleNamespace

from llama_index.core.base.llms.types import ChatMessage, ChatResponse, MessageRole
from openai.types import CompletionUsage
from openai.types.responses import ResponseUsage
import pytest

from kibad_llm.llms.base import SimpleChatMessage, prepare_request
from kibad_llm.llms.openai import OpenAI
from kibad_llm.llms.openai_like_vllm import OpenAILikeVllm


@pytest.fixture(params=["openai", "vllm"])
def backend_and_usage(request):
    """Create API backends and their SDK usage models without making requests."""
    if request.param == "openai":
        return OpenAI(model="gpt-5", api_key="unused"), ResponseUsage(
            input_tokens=120,
            input_tokens_details={"cached_tokens": 80},
            output_tokens=30,
            output_tokens_details={"reasoning_tokens": 10},
            total_tokens=150,
        )
    return OpenAILikeVllm(model="test-model", api_key="unused"), CompletionUsage(
        prompt_tokens=120,
        prompt_tokens_details={"cached_tokens": 0},
        completion_tokens=30,
        completion_tokens_details={"reasoning_tokens": 10},
        total_tokens=150,
    )


@pytest.mark.parametrize("as_dict", [False, True])
def test_backend_metadata_preserves_usage_details(backend_and_usage, as_dict: bool) -> None:
    """Keep native fields and nested details, and return an independent JSON value."""
    backend, usage = backend_and_usage
    expected = usage.model_dump(mode="json")
    raw = {"usage": copy.deepcopy(expected)} if as_dict else SimpleNamespace(usage=usage)
    response = ChatResponse(message=ChatMessage(content="{}"), raw=raw)

    metadata = backend.get_backend_metadata_from_chat_response(response)

    assert metadata == {"usage": expected}
    assert json.loads(json.dumps(metadata)) == metadata
    assert metadata is not None
    details_key = (
        "input_tokens_details" if "input_tokens_details" in expected else "prompt_tokens_details"
    )
    metadata["usage"][details_key]["cached_tokens"] = 999
    original = raw["usage"] if isinstance(raw, dict) else usage.model_dump(mode="json")
    assert original == expected


@pytest.mark.parametrize("raw", [None, {}, {"usage": None}, SimpleNamespace()])
def test_backend_metadata_is_unavailable_without_usage(backend_and_usage, raw) -> None:
    """Do not invent zero usage for a backend that does not report it."""
    backend, _ = backend_and_usage
    response = ChatResponse(message=ChatMessage(content="{}"), raw=raw)
    assert backend.get_backend_metadata_from_chat_response(response) is None


def test_backend_metadata_rejects_malformed_usage(backend_and_usage) -> None:
    """Expose unexpected backend usage rather than silently discarding it."""
    backend, _ = backend_and_usage
    response = ChatResponse(message=ChatMessage(content="{}"), raw={"usage": "invalid"})
    with pytest.raises(TypeError, match="Unsupported token usage type"):
        backend.get_backend_metadata_from_chat_response(response)


SUFFIX = "\n\nKeine Tool-Calls."


def _suffix_llm(suffix: str | None) -> OpenAILikeVllm:
    """Create an `OpenAILikeVllm` with the given `system_message_suffix` (no server needed)."""
    return OpenAILikeVllm(
        model="dummy",
        api_base="http://127.0.0.1:1/v1",
        api_key="dummy",
        system_message_suffix=suffix,
    )


def test_system_message_suffix_is_appended_to_system_message() -> None:
    llm = _suffix_llm(SUFFIX)
    request = llm.prepare_request(
        {"system_message": "System.", "user_message": "{document}"}, document="Doc", schema=None
    )
    assert [(m.role, m.content) for m in request.current_messages] == [
        (MessageRole.SYSTEM, "System." + SUFFIX),
        (MessageRole.USER, "Doc"),
    ]
    assert request.messages == request.current_messages


def test_system_message_suffix_adds_system_message_if_missing() -> None:
    llm = _suffix_llm(SUFFIX)
    request = llm.prepare_request({"user_message": "{document}"}, document="Doc", schema=None)
    assert [(m.role, m.content) for m in request.messages] == [
        (MessageRole.SYSTEM, SUFFIX),
        (MessageRole.USER, "Doc"),
    ]


def test_system_message_suffix_is_not_added_again_with_history() -> None:
    llm = _suffix_llm(SUFFIX)
    first = llm.prepare_request(
        {"system_message": "System.", "user_message": "{document}"}, document="Doc", schema=None
    )
    history = [*first.messages, SimpleChatMessage(role=MessageRole.ASSISTANT, content="{}")]
    second = llm.prepare_request(
        {"user_message": "Noch einmal."}, document="Doc", schema=None, history=history
    )
    assert second.messages[: len(history)] == history
    assert [(m.role, m.content) for m in second.current_messages] == [
        (MessageRole.USER, "Noch einmal.")
    ]
    assert sum(SUFFIX in m.content for m in second.messages) == 1


def test_without_system_message_suffix_messages_are_unchanged() -> None:
    template = {"system_message": "System.", "user_message": "{document}"}
    request = _suffix_llm(None).prepare_request(template, document="Doc", schema=None)
    assert request == prepare_request(template, document="Doc", schema=None)
