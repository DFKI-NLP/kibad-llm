"""Simple wrapper around VllmLLM in process models.

Functions:
    cleanup: Clean up everything related to a model running in this process.

Classes:
    VllmInProcess: Simple wrapper around VllmLLM in process models.
"""

import contextlib
import gc
import logging
from typing import Any

from llama_index.core.base.llms.types import ChatResponse, MessageRole
from llama_index.core.llms import ChatMessage as LlamaIndexChatMessage
import torch
from vllm import LLM as VllmLLM
from vllm import SamplingParams
from vllm.distributed import destroy_distributed_environment, destroy_model_parallel
from vllm.entrypoints.openai.chat_completion.protocol import ChatCompletionRequest
from vllm.outputs import RequestOutput
from vllm.parser import Parser, ParserManager
from vllm.renderers.chat_utils import (
    ChatCompletionMessageParam,
    CustomChatCompletionMessageParam,
)
from vllm.sampling_params import StructuredOutputsParams

from kibad_llm.llms.base import (
    LLM,
    EmptyReasoningError,
    ReasoningExtractionError,
    SimpleChatMessage,
)

logger = logging.getLogger(__name__)


def cleanup():
    """Clean up everything related to a model running in this process."""
    destroy_model_parallel()
    destroy_distributed_environment()
    with contextlib.suppress(AssertionError):
        torch.distributed.destroy_process_group()
    gc.collect()
    torch.cuda.empty_cache()


# vLLM LLM.chat has these kwargs (non-sampling). Everything else we treat as SamplingParams kwargs.
# Source: https://docs.vllm.ai/en/stable/api/vllm/entrypoints/llm/#vllm.entrypoints.llm.LLM.chat
_VLLM_CHAT_KWARGS = {
    "use_tqdm",
    "lora_request",
    "chat_template",
    "chat_template_content_format",
    "add_generation_prompt",
    "continue_final_message",
    "tools",
    "chat_template_kwargs",
    "tokenization_kwargs",
    "mm_processor_kwargs",
    "priority",
}


def _chat_message_to_vllm_param(m: SimpleChatMessage) -> ChatCompletionMessageParam:
    """Convert a `SimpleChatMessage` to the vLLM compatible `ChatCompletionMessageParam`.

    Args:
        m: [`SimpleChatMessage`][kibad_llm.llms.base.SimpleChatMessage] to convert to
            vLLM compatible.

    Returns:
        `ChatCompletionMessageParam` equivalent to the
            [`SimpleChatMessage`][kibad_llm.llms.base.SimpleChatMessage].
    """
    # This type is a narrower version of ChatCompletionMessageParam, ensuring compatibility and security.
    msg: CustomChatCompletionMessageParam = {"role": m.role.value, "content": m.content}
    return msg


class VllmInProcess(LLM):
    """In-process vLLM backend using `vllm.LLM.chat()` so the model's chat template
    is applied automatically.

    Supports guided decoding via `StructuredOutputsParams(json=...)`.

    In offline mode, vLLM does not automatically split reasoning vs final content
    for you; we do it here like vLLM's OpenAI-compatible server does, with a
    `vllm.parser.Parser` composed from the configured reasoning parser (the Harmony
    parser for gpt-oss models).

    Attributes:
        llm: `VllmLLM` instance to query for responses.
        parser_cls: `vllm.parser.Parser` class to split reasoning from content with.
        _model_name: Name of the model to instantiate.
        _vllm_kwargs: Kwargs to instantiate vLLM with.
        _default_request_kwargs: Default kwargs to forward to all requests.

    Methods:
        destroy: Clean up vLLM resources.
        call_llm_chat_with_guided_decoding: Call the in process VllmLLM chat LLM with optional json schema for
            guided decoding.
        get_reasoning_from_chat_response: Extract reasoning from a chat response.
    """

    def __init__(
        self,
        *,
        model: str,
        vllm_kwargs: dict[str, Any] | None = None,
        lazy: bool = False,
        # for compatibility with other LlamaIndex LLMs (but directly supported kwargs take precedence)
        additional_kwargs: dict[str, Any] | None = None,
        **default_request_kwargs: Any,
    ) -> None:
        """Initialize the VllmInProcess wrapper class.

        All args need to be passed by keyword!

        Args:
            model: Model to run in process.
            vllm_kwargs: Arguments to hand to vLLM.
            lazy: If lazy, initialize model upon first call to it. Otherwise do it here.
            additional_kwargs: These args are handed to the `_default_request_kwargs`.

        Keyword Args:
            **default_request_kwargs (Any): These args take precedence over `additional_kwargs` and are handed to
                the `_default_request_kwargs`.
        """
        self._model_name = model
        self._vllm_kwargs = vllm_kwargs or {}
        if not lazy:
            # trigger vLLM initialization now (instead of waiting for first call)
            # so that any errors are raised during LLM setup instead of at call time
            _ = self.llm
            _ = self.parser_cls

        self._default_request_kwargs: dict[str, Any] = additional_kwargs or {}
        self._default_request_kwargs.update(default_request_kwargs)

    @property
    def llm(self) -> VllmLLM:
        """This property wraps an in process vLLM model.

        Returns:
            The in process VllmLLM.
        """
        if not hasattr(self, "_llm"):
            self._llm = VllmLLM(model=self._model_name, **self._vllm_kwargs)

        return self._llm

    @property
    def parser_cls(self) -> type[Parser] | None:
        """The parser class that splits reasoning from content, as vLLM's chat server builds it.

        It is composed from the reasoning parser in the vLLM config
        (`structured_outputs_config.reasoning_parser`, which vLLM sets by default for some
        models, e.g. `openai_gptoss` for gpt-oss). gpt-oss models always get the Harmony parser.

        Returns:
            The parser class, or None if no reasoning parser is configured.
        """
        if not hasattr(self, "_parser_cls"):
            model_config = self.llm.model_config
            reasoning_parser_name = (
                self.llm.llm_engine.vllm_config.structured_outputs_config.reasoning_parser
            )
            self._parser_cls: type[Parser] | None = ParserManager.get_parser(
                reasoning_parser_name=reasoning_parser_name or None,
                model_name=self._model_name,
                is_harmony=model_config.hf_config.model_type == "gpt_oss",
                tokenizer=self.llm.get_tokenizer(),
            )
            if self._parser_cls is not None:
                logger.info(
                    f"Using parser {self._parser_cls.__name__} (reasoning parser: "
                    f"{reasoning_parser_name}) for model {self._model_name} to separate "
                    f"reasoning from final content."
                )
            else:
                logger.info(
                    f"No reasoning parser configured for model {self._model_name}. "
                    f"Assuming no reasoning content in outputs."
                )

        return self._parser_cls

    def destroy(self) -> None:
        """Clean up vLLM resources."""
        if hasattr(self, "_llm"):
            del self._llm
        if hasattr(self, "_parser_cls"):
            del self._parser_cls
        cleanup()

    def __del__(self):
        """Ensure that deletion of this class cleans up all the vLLM processes."""
        self.destroy()

    def call_llm_chat_with_guided_decoding(
        self,
        messages: list[SimpleChatMessage],
        *,
        json_schema: dict[str, Any] | None = None,
        **request_kwargs: Any,
    ) -> ChatResponse:
        """Call the in process VllmLLM chat LLM with optional json schema for guided decoding.

        The reasoning is stored in `ChatResponse.message.additional_kwargs["reasoning"]` if extracted.

        Args:
            messages: Message history of
                [`SimpleChatMessage`][kibad_llm.llms.base.SimpleChatMessage]s to pass to the
                LLM query.
            json_schema: Schema the LLM output must comply with.
                With `None`, the wrapper supplies no schema. Sampling parameters such as
                `structured_outputs` and `allowed_token_ids` can still constrain output.
                Pass by keyword.

        Keyword Args:
            **request_kwargs (Any): Per-request kwargs, overriding the defaults set at init.
                Keys in `_VLLM_CHAT_KWARGS` (e.g. `chat_template_kwargs`, `lora_request`) are
                passed to `vllm.LLM.chat()`, all others to `SamplingParams`. A
                `structured_outputs` entry is overwritten if `json_schema` is given.

        Returns:
            [`ChatResponse`][llama_index.core.base.llms.types.ChatResponse] holding the model's
                reply message and raw vLLM response.
        """
        convo = [_chat_message_to_vllm_param(m) for m in messages]

        sampling_kwargs = {**self._default_request_kwargs, **request_kwargs}

        # pull out vLLM chat() kwargs; everything else goes into SamplingParams
        chat_kwargs: dict[str, Any] = {"use_tqdm": False}
        for k in list(sampling_kwargs.keys()):
            if k in _VLLM_CHAT_KWARGS:
                chat_kwargs[k] = sampling_kwargs.pop(k)

        if json_schema is not None:
            sampling_kwargs["structured_outputs"] = StructuredOutputsParams(json=json_schema)

        sampling_params = SamplingParams(**sampling_kwargs)
        req_outputs = self.llm.chat(convo, sampling_params=sampling_params, **chat_kwargs)
        # take the first output (we only sent one conversation) and first generation
        req_output = req_outputs[0]
        out = req_output.outputs[0]

        if self.parser_cls is not None:
            # Parsers are stateful and depend on the chat template kwargs (e.g. Qwen3's
            # `enable_thinking`), so build one per request, as vLLM's chat server does.
            parser = self.parser_cls(
                self.llm.get_tokenizer(),
                None,
                chat_template_kwargs=chat_kwargs.get("chat_template_kwargs") or {},
                model_config=self.llm.model_config,
            )
            if req_output.prompt_token_ids is not None:
                # lets the parser see whether the prompt already opened a reasoning block
                parser.set_prompt_token_ids(req_output.prompt_token_ids)
            # create dummy request object for reasoning extraction
            request_obj = ChatCompletionRequest(messages=convo, model=self._model_name, seed=0)
            reasoning, content, _tool_calls = parser.parse(
                out.text, request_obj, model_output_token_ids=out.token_ids
            )
        else:
            reasoning = None
            content = out.text

        msg = LlamaIndexChatMessage(role=MessageRole.ASSISTANT, content=content)
        if reasoning is not None:
            msg.additional_kwargs["reasoning"] = reasoning

        return ChatResponse(message=msg, raw=req_outputs)

    def get_backend_metadata_from_chat_response(
        self, response: ChatResponse
    ) -> dict[str, Any] | None:
        """Count usage from the token IDs returned by one in-process vLLM request.

        Args:
            response: A chat response with the raw vLLM request outputs.

        Returns:
            Metadata with prompt, completion, and total token counts. Completion
            usage includes all generated candidates, including reasoning tokens.
            Cached prompt tokens are included when vLLM reports them. If prompt
            token IDs are unavailable, prompt and total counts are omitted.
            Returns None if there is no raw response.
        """
        if response.raw is None:
            return None
        output: RequestOutput = response.raw[0]
        completion_tokens = sum(len(candidate.token_ids) for candidate in output.outputs)
        usage: dict[str, Any] = {"completion_tokens": completion_tokens}
        if output.prompt_token_ids is not None:
            prompt_tokens = len(output.prompt_token_ids)
            usage.update(
                prompt_tokens=prompt_tokens, total_tokens=prompt_tokens + completion_tokens
            )
        if output.num_cached_tokens is not None:
            usage["prompt_tokens_details"] = {"cached_tokens": output.num_cached_tokens}
        return {"usage": usage}

    def get_reasoning_from_chat_response(self, response: ChatResponse) -> str | None:
        """Extract reasoning from a chat response.

        Args:
            response: [`ChatResponse`][llama_index.core.base.llms.types.ChatResponse] to
                extract the reasoning from.

        Returns:
            Reasoning output from the given
                [`ChatResponse`][llama_index.core.base.llms.types.ChatResponse]
                or None if no reasoning parser is configured.

        Raises:
            ReasoningExtractionError: If the reasoning cannot be extracted.
            EmptyReasoningError: If the extracted reasoning is empty.
        """
        # don't attempt extraction if no reasoning parser configured (and thus don't raise errors)
        if self.parser_cls is None:
            return None

        reasoning = response.message.additional_kwargs.get("reasoning")
        if not isinstance(reasoning, str):
            raise ReasoningExtractionError("Could not extract reasoning from chat response.")
        if not reasoning.strip():
            raise EmptyReasoningError("Extracted reasoning is empty.")
        return reasoning
