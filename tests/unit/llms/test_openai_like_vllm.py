"""Unit tests for [`OpenAILikeVllm`][kibad_llm.llms.openai_like_vllm.OpenAILikeVllm]."""

from unittest.mock import MagicMock

from llama_index.core.base.llms.types import MessageRole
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
