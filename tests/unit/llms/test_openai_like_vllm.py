"""Unit tests for [`OpenAILikeVllm`][kibad_llm.llms.openai_like_vllm.OpenAILikeVllm]."""

from typing import Any
from unittest.mock import MagicMock

from llama_index.core.base.llms.types import ChatMessage, ChatResponse, MessageRole
from llama_index.llms.openai_like import OpenAILike
import pytest

from kibad_llm.llms.base import SimpleChatMessage
from kibad_llm.llms.openai_like_vllm import OpenAILikeVllm


def _make_llm(**additional_kwargs) -> OpenAILikeVllm:
    """Create an `OpenAILikeVllm` whose underlying `chat` call is mocked.

    Args:
        **additional_kwargs: Passed as `additional_kwargs` to the wrapper.

    Returns:
        The wrapper with `model` replaced by a `MagicMock` (keeping its `additional_kwargs`).
    """
    llm = OpenAILikeVllm(
        model="dummy",
        api_base="http://127.0.0.1:1/v1",
        api_key="dummy",
        additional_kwargs=additional_kwargs,
    )
    # pydantic forbids patching methods of the model instance, so replace the whole model
    real_model = llm.model
    llm.model = MagicMock()
    llm.model.additional_kwargs = real_model.additional_kwargs
    return llm


def test_init_rejects_positional_arguments() -> None:
    """Require named model options even when the underlying client accepts positional ones."""
    with pytest.raises(TypeError, match="positional argument"):
        OpenAILikeVllm("dummy", api_key="dummy")  # type: ignore[call-arg]


def test_init_preserves_additional_kwargs() -> None:
    """Extracting `extra_body` leaves the caller's options intact."""
    additional_kwargs = {"seed": 1, "extra_body": {"top_k": 20}}

    OpenAILikeVllm(model="dummy", api_key="dummy", additional_kwargs=additional_kwargs)

    assert additional_kwargs == {"seed": 1, "extra_body": {"top_k": 20}}


def test_extra_body_from_additional_kwargs_is_merged_with_structured_outputs() -> None:
    """`extra_body` from `additional_kwargs` must not replace the guided decoding schema."""
    llm = _make_llm(
        seed=1, extra_body={"top_k": 20, "chat_template_kwargs": {"reasoning_effort": "high"}}
    )
    # extra_body is removed from the llama-index additional_kwargs, other entries are kept
    assert llm.model.additional_kwargs == {"seed": 1}
    assert llm.default_extra_body == {
        "top_k": 20,
        "chat_template_kwargs": {"reasoning_effort": "high"},
    }

    schema = {"type": "object"}
    llm.call_llm_chat_with_guided_decoding(
        [SimpleChatMessage(role=MessageRole.USER, content="hi")],
        json_schema=schema,
        extra_body={"top_k": 5},
    )

    _, kwargs = llm.model.chat.call_args
    assert kwargs["extra_body"] == {
        "top_k": 5,  # request value takes precedence
        "chat_template_kwargs": {"reasoning_effort": "high"},
        "structured_outputs": {"json": schema},
    }
    # defaults are not mutated across calls
    assert llm.default_extra_body == {
        "top_k": 20,
        "chat_template_kwargs": {"reasoning_effort": "high"},
    }


def test_without_extra_body_in_additional_kwargs() -> None:
    """Without a default `extra_body`, only guided requests need one for the schema."""
    llm = _make_llm()
    assert llm.default_extra_body == {}
    messages = [SimpleChatMessage(role=MessageRole.USER, content="hi")]

    llm.call_llm_chat_with_guided_decoding(messages)
    _, kwargs = llm.model.chat.call_args
    assert "extra_body" not in kwargs

    schema = {"type": "object"}
    llm.call_llm_chat_with_guided_decoding(messages, json_schema=schema)
    _, kwargs = llm.model.chat.call_args
    assert kwargs["extra_body"] == {"structured_outputs": {"json": schema}}


def test_request_options_take_precedence_over_additional_kwargs(monkeypatch) -> None:
    """A requested seed must reach the server although the client is configured with another one."""
    payloads: list[dict] = []
    clients: list[OpenAILike] = []

    def fake_chat(self: OpenAILike, messages, **kwargs) -> ChatResponse:
        """Record the options that the client would send."""
        payloads.append(self._get_model_kwargs(**kwargs))
        clients.append(self)
        return ChatResponse(message=ChatMessage(content="{}"))

    monkeypatch.setattr(OpenAILike, "chat", fake_chat)
    llm = OpenAILikeVllm(
        model="dummy", api_key="dummy", additional_kwargs={"seed": 1, "top_p": 0.9}
    )
    messages = [SimpleChatMessage(role=MessageRole.USER, content="hi")]

    requests: list[dict[str, Any]] = [{}, {"seed": 2}, {"seed": 3}, {}]
    for request_kwargs in requests:
        llm.call_llm_chat_with_guided_decoding(messages, **request_kwargs)

    assert [payload["seed"] for payload in payloads] == [1, 2, 3, 1]
    assert [payload["top_p"] for payload in payloads] == [0.9] * 4
    # the configured client is unchanged and the adjusted one is reused
    assert clients[0] is clients[3] is llm.model
    assert clients[1] is clients[2]
    assert llm.model.additional_kwargs == {"seed": 1, "top_p": 0.9}
