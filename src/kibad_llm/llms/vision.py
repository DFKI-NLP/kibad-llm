"""Image-to-text client for multimodal models behind an OpenAI-compatible chat completions endpoint.

Used by the vision-assisted PDF reader
([`read_pdf_as_markdown_with_vision_via_pymupdf4llm`][kibad_llm.preprocessing.read_pdf_as_markdown_with_vision_via_pymupdf4llm])
to transcribe tables and describe figures. It is independent of [`LLM`][kibad_llm.llms.base.LLM],
whose chat interface is text-only and built around guided decoding of the extraction output.

Classes:
    EmptyVisionResponseError: Raised when the model returns no usable content for an image.
    OpenAICompatibleVisionModel: Send one image with a text prompt and return the model's answer.
"""

from __future__ import annotations

from base64 import b64encode
from copy import deepcopy
import logging
from typing import Any

from openai import OpenAI as OpenAIClient

logger = logging.getLogger(__name__)


class EmptyVisionResponseError(Exception):
    """Raised when the model returns no usable content for an image."""

    pass


class OpenAICompatibleVisionModel:
    """Send one image with a text prompt to a multimodal model and return the model's answer.

    The underlying `openai` client is created lazily and is excluded from pickling. Pickled state,
    and thus the `datasets` fingerprint of a PDF reader that holds this object, consists of the
    configuration only. The client is recreated in every worker process of `Dataset.map`.

    Attributes:
        model: Model name as served by the endpoint (e.g. vLLM's `--served-model-name`).
        api_base: Base URL of the OpenAI-compatible API, e.g. `http://127.0.0.1:5001/v1`.
        api_key: API key; any value works for vLLM servers started without `--api-key`.
        system_message: Optional system message sent before the image prompt.
        timeout: Timeout per request in seconds.
        max_retries: Number of retries of the `openai` client on connection errors and 5xx responses.
        request_kwargs: Further parameters for `chat.completions.create` (e.g. `temperature`,
            `max_completion_tokens`, `seed`, `extra_body`).
    """

    def __init__(
        self,
        *,
        model: str,
        api_base: str,
        api_key: str = "dummy",
        system_message: str | None = None,
        timeout: float = 600.0,
        max_retries: int = 3,
        request_kwargs: dict[str, Any] | None = None,
    ) -> None:
        """Store the configuration, without connecting to the endpoint.

        Args:
            model: Model name as served by the endpoint.
            api_base: Base URL of the OpenAI-compatible API.
            api_key: API key.
            system_message: Optional system message sent before the image prompt.
            timeout: Timeout per request in seconds.
            max_retries: Number of retries of the `openai` client.
            request_kwargs: Further parameters for `chat.completions.create`.
        """
        self.model = model
        self.api_base = api_base
        self.api_key = api_key
        self.system_message = system_message
        self.timeout = timeout
        self.max_retries = max_retries
        self.request_kwargs: dict[str, Any] = dict(request_kwargs or {})
        self._client: OpenAIClient | None = None

    def __getstate__(self) -> dict[str, Any]:
        """Return the configuration without the `openai` client, which cannot be pickled.

        Returns:
            The instance attributes with `_client` set to `None`.
        """
        state = self.__dict__.copy()
        state["_client"] = None
        return state

    @property
    def client(self) -> OpenAIClient:
        """The `openai` client, created on first access.

        Returns:
            Client for the configured endpoint.
        """
        if self._client is None:
            self._client = OpenAIClient(
                base_url=self.api_base,
                api_key=self.api_key,
                timeout=self.timeout,
                max_retries=self.max_retries,
            )
        return self._client

    def describe(self, image: bytes, prompt: str, *, image_format: str = "png") -> str:
        """Send an image and a prompt and return the text of the answer.

        Reasoning traces are not part of the result: vLLM returns them separately when started
        with a reasoning parser.

        Args:
            image: Encoded image bytes.
            prompt: Instruction for the model, sent after the image in the same user message.
            image_format: Image format of `image`, used for the data URL's MIME type.

        Returns:
            The answer, stripped of surrounding whitespace.

        Raises:
            EmptyVisionResponseError: If the answer has no content, e.g. because reasoning used up
                the token limit. The message reports how the completion tokens were spent.

        Warns:
            UserWarning: If generation stopped at the token limit after the answer started, so the
                answer may be truncated.
        """
        image_url = f"data:image/{image_format};base64,{b64encode(image).decode('ascii')}"
        messages: list[dict[str, Any]] = []
        if self.system_message:
            messages.append({"role": "system", "content": self.system_message})
        messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image_url}},
                    {"type": "text", "text": prompt},
                ],
            }
        )
        # deepcopy: the client may modify nested request parameters such as extra_body
        response = self.client.chat.completions.create(
            model=self.model, messages=messages, **deepcopy(self.request_kwargs)  # type: ignore[arg-type]
        )
        choice = response.choices[0]
        content = choice.message.content
        truncated = choice.finish_reason == "length"
        if content is None or not content.strip():
            reason = (
                f"the token limit was reached before the answer started ({_describe_budget(response)}). "
                "Raise max_completion_tokens or lower the reasoning effort in request_kwargs."
                if truncated
                else f"finish_reason={choice.finish_reason!r}"
            )
            raise EmptyVisionResponseError(f"Vision model returned no content: {reason}")
        if truncated:
            logger.warning(
                f"Vision model stopped at the token limit, the answer may be truncated "
                f"({_describe_budget(response)}). Raise max_completion_tokens or lower the "
                "reasoning effort in request_kwargs."
            )
        return content.strip()


def _describe_budget(response: Any) -> str:
    """Summarize how the completion tokens of a response were spent, for log messages.

    vLLM returns the reasoning trace in the non-standard message field `reasoning` (older
    versions: `reasoning_content`) when it is started with a reasoning parser.

    Args:
        response: A chat completion of the `openai` client.

    Returns:
        E.g. `"8192 completion tokens, of which reasoning: 31012 characters"`.
    """
    usage = getattr(response, "usage", None)
    completion_tokens = getattr(usage, "completion_tokens", None)
    message = response.choices[0].message
    reasoning = getattr(message, "reasoning", None) or getattr(message, "reasoning_content", None)
    reasoning_chars = len(reasoning) if isinstance(reasoning, str) else 0
    return (
        f"{completion_tokens} completion tokens, of which reasoning: {reasoning_chars} characters"
    )
