"""[`ConditionalUnionExtractor`][.ConditionalUnionExtractor] for multi-pass extraction
with chat history passed between passes.

Classes:
    ConditionalUnionExtractor: Extends [`UnionExtractor`][kibad_llm.extractors.union.UnionExtractor]
        by feeding each pass's response into the chat history for subsequent passes.
"""

from typing import Any

from llama_index.core.base.llms.types import MessageRole

from kibad_llm.llms.request import SYSTEM_MESSAGE_KEY, SimpleChatMessage

from .base import ExtractionResult
from .union import UnionExtractor


class ConditionalUnionExtractor(UnionExtractor):
    """Run the union passes in order, carrying chat history between passes of one document."""

    def __call__(self, text: str, text_id: str, *offsets: Any, **kwargs: Any) -> ExtractionResult:
        """Keep the full messages for history and send the system message only once."""
        results = []
        history: list[SimpleChatMessage] = []
        for override in self.overrides.values():
            current_kwargs = {
                **kwargs,
                **override,
                "return_messages_formatted": True,
                "truncate_user_message_formatted": None,
            }
            if history:
                template = current_kwargs.get(
                    "prompt_template", self.settings.get("prompt_template")
                )
                current_kwargs["prompt_template"] = {**template, SYSTEM_MESSAGE_KEY: None}
                current_kwargs["history"] = history

            current_result = self._extract_once(text, text_id, *offsets, **current_kwargs)

            results.append(current_result)
            for role, content in (current_result.messages_formatted or {}).items():
                history.append(SimpleChatMessage(role=MessageRole(role), content=content))
            if current_result.response_content is not None:
                history.append(
                    SimpleChatMessage(
                        role=MessageRole.ASSISTANT, content=current_result.response_content
                    )
                )

        return self._aggregate(results)
