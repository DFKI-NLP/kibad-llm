"""Unit tests for [`OpenAICompatibleVisionModel`][kibad_llm.llms.vision.OpenAICompatibleVisionModel]."""

from base64 import b64decode
import pickle
from types import SimpleNamespace
from unittest.mock import MagicMock

from datasets.fingerprint import Hasher
import pytest

from kibad_llm.llms.vision import EmptyVisionResponseError, OpenAICompatibleVisionModel


def _make_model(
    content: str | None,
    finish_reason: str = "stop",
    reasoning: str | None = None,
    completion_tokens: int | None = None,
    **kwargs,
):
    """Create a vision model whose `openai` client is mocked.

    Args:
        content: Content of the mocked answer.
        finish_reason: Finish reason of the mocked answer.
        reasoning: Reasoning trace of the mocked answer, in vLLM's `reasoning` field.
        completion_tokens: Completion tokens reported in the usage of the mocked answer.
        **kwargs: Passed to [`OpenAICompatibleVisionModel`][kibad_llm.llms.vision.OpenAICompatibleVisionModel].

    Returns:
        The model and the mocked `chat.completions.create` method.
    """
    model = OpenAICompatibleVisionModel(model="dummy", api_base="http://127.0.0.1:1/v1", **kwargs)
    create = MagicMock(
        return_value=SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason=finish_reason,
                    message=SimpleNamespace(content=content, reasoning=reasoning),
                )
            ],
            usage=SimpleNamespace(completion_tokens=completion_tokens),
        )
    )
    # the real client (it does not connect before the first request), with the request method mocked
    model.client.chat.completions.create = create  # type: ignore[method-assign]
    return model, create


def test_describe_sends_image_and_prompt() -> None:
    """The image is sent as data URL before the prompt, together with the request parameters."""
    request_kwargs = {"temperature": 0.7, "extra_body": {"top_k": 20}}
    model, create = _make_model(
        "  | a | b |  ", system_message="system", request_kwargs=request_kwargs
    )

    result = model.describe(b"\x89PNG-bytes", "transcribe", image_format="png")

    assert result == "| a | b |"
    _, kwargs = create.call_args
    assert kwargs["model"] == "dummy"
    assert kwargs["temperature"] == 0.7
    assert kwargs["extra_body"] == {"top_k": 20}
    system, user = kwargs["messages"]
    assert system == {"role": "system", "content": "system"}
    image_part, text_part = user["content"]
    prefix = "data:image/png;base64,"
    assert image_part["image_url"]["url"].startswith(prefix)
    assert b64decode(image_part["image_url"]["url"][len(prefix) :]) == b"\x89PNG-bytes"
    assert text_part == {"type": "text", "text": "transcribe"}
    # request parameters are copied, so the client cannot modify the configuration
    assert kwargs["extra_body"] is not request_kwargs["extra_body"]


def test_describe_without_system_message() -> None:
    """Without a system message, only the user message is sent."""
    model, create = _make_model("answer")
    model.describe(b"img", "prompt")
    _, kwargs = create.call_args
    assert [m["role"] for m in kwargs["messages"]] == ["user"]


@pytest.mark.parametrize("content", [None, "  \n"])
def test_describe_raises_on_empty_content(content) -> None:
    """An empty answer raises instead of returning an empty transcription."""
    model, _ = _make_model(content)
    with pytest.raises(EmptyVisionResponseError):
        model.describe(b"img", "prompt")


def test_describe_reports_reasoning_that_used_up_the_budget(caplog) -> None:
    """If reasoning used up the token limit, the error says so (and nothing else is logged)."""
    model, _ = _make_model(
        None, finish_reason="length", reasoning="hmm " * 100, completion_tokens=8192
    )
    with pytest.raises(EmptyVisionResponseError) as error:
        model.describe(b"img", "prompt")
    assert "8192 completion tokens, of which reasoning: 400 characters" in str(error.value)
    assert "max_completion_tokens" in str(error.value)
    assert caplog.records == []


def test_describe_warns_on_truncation(caplog) -> None:
    """An answer cut off at the token limit is returned, but logged as possibly truncated."""
    model, _ = _make_model("| a |", finish_reason="length")
    assert model.describe(b"img", "prompt") == "| a |"
    assert "token limit" in caplog.text


def test_pickling_and_hashing_ignore_the_client() -> None:
    """Pickled state and `datasets` fingerprint consist of the configuration only."""
    model = OpenAICompatibleVisionModel(model="dummy", api_base="http://127.0.0.1:1/v1")
    fingerprint = Hasher.hash(model)
    assert model.client is model.client  # created once, on first access

    assert Hasher.hash(model) == fingerprint
    restored = pickle.loads(
        pickle.dumps(model)
    )  # nosec B301  # Round trip of an object created here.
    assert restored._client is None
    assert restored.model == "dummy"
    assert Hasher.hash(OpenAICompatibleVisionModel(model="other", api_base="x")) != fingerprint
