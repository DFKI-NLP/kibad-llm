"""[`ChunkingExtractor`][.ChunkingExtractor] for running
extraction over bounded chunks of a document.

Classes:
    ChunkingExtractor: Splits a document into chunks and aggregates per-chunk extraction results.
"""

from collections.abc import Sequence
import logging
from typing import Any

from tqdm import tqdm

from .aggregation_utils import Aggregator
from .base import CompositeExtractor, ExtractionResult
from .chunking_utils import core
from .chunking_utils import tokenizers as tokenizer_lib

logger = logging.getLogger(__name__)


def _validate_chunk_settings(settings: dict[str, Any]) -> None:
    """Reject configured offsets before the chunk boundaries override them."""
    for key in ("character_start", "character_end"):
        if key in settings:
            raise TypeError(f"{key} is controlled by the chunker")


def _document_chunk_iterator(
    document: str,
    max_char_buffer: int,
    tokenizer: tokenizer_lib.Tokenizer | None = None,
) -> tuple[core.TextChunk, ...]:
    """Iterates over a document to return it in text chunks

    Args:
        document: An input text as str.
        max_char_buffer: The maximum character buffer size for the ChunkIterator.
        tokenizer: Optional tokenizer instance.

    Returns:
        Tuple of TextChunks.
    """
    return tuple(
        core.ChunkIterator(
            document,
            max_char_buffer=max_char_buffer,
            tokenizer_impl=tokenizer or tokenizer_lib.RegexTokenizer(),
        )
    )


class ChunkingExtractor(CompositeExtractor):
    """Run an independent extraction for each chunk and aggregate the structured outputs.

    Pass `llm=None` with `verbose=True` to get the number of chunks without inference.

    Attributes:
        tokenizer: tokenizer to use for chunking
        max_char_buffer: Max chunk size in characters
        verbose: Adds verbose logging

    Warning:
        If a Token that is greater than max_char_buffer is encountered, it becomes its own chunk.
        This edge case can produce chunks that are larger than max_char_buffer would allow.
    """

    def __init__(
        self,
        aggregator: Aggregator,
        return_as_list: Sequence[str] | None = None,
        tokenizer: tokenizer_lib.Tokenizer | None = None,
        max_char_buffer: int = 20000,
        verbose: bool = False,
        **kwargs,
    ):
        """Configure document chunking and extraction defaults."""
        super().__init__(aggregator, return_as_list, **kwargs)
        self.tokenizer = tokenizer
        self.max_char_buffer = max_char_buffer
        self.verbose = verbose

    def __call__(self, text: str, text_id: str, **kwargs: Any) -> ExtractionResult:
        """Extract each chunk using its character offsets in the original document.

        Raises:
            TypeError: If defaults or call arguments specify `character_start` or `character_end`.
        """
        _validate_chunk_settings(self.settings)
        chunks = _document_chunk_iterator(
            document=text,
            max_char_buffer=self.max_char_buffer,
            tokenizer=self.tokenizer,
        )

        results = []
        if self.verbose:
            logger.info(f"starting processing for text {text_id}")
            logger.info(f"{text[:100]}[...]{text[100:]}" if len(text) > 200 else text)
            logger.info(f"{len(chunks):4} chunks in document {text_id}")

        progress = tqdm(chunks, desc=text_id) if self.verbose else chunks
        for i, chunk in enumerate(progress):
            current_result = self._extract_once(
                text,
                f"{text_id}_chunk_{i}",
                character_start=chunk.char_interval.start_pos or 0,
                character_end=chunk.char_interval.end_pos,
                **kwargs,
            )
            results.append(current_result)
        return self._aggregate(results)
