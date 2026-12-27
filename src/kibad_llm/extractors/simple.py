"""Single-call extraction with the configured backend and defaults."""

from typing import Any

from .base import Extractor, SingleExtractionResult


class SimpleExtractor(Extractor):
    """Run one extraction per call, recording document errors and propagating cancellation."""

    def __call__(
        self, text: str, text_id: str, *offsets: Any, **overrides: Any
    ) -> SingleExtractionResult:
        """Extract from a document or a range of characters within it.

        Args:
            text: Document text.
            text_id: Document identifier for logging.
            *offsets: Optional start and end character offsets.

        Keyword Args:
            **overrides (Any): Settings for [`extract_from_text_lenient`][kibad_llm.extractors.base.extract_from_text_lenient].

        Returns:
            The extracted values, per-call metadata and any document errors.
        """
        return self._extract_once(text, text_id, *offsets, **overrides)
