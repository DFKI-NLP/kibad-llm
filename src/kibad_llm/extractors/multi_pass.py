"""[`MultiPassExtractorWithChunking`][.MultiPassExtractorWithChunking] chunking based extraction in multiple passes.

Classes:
    MultiPassExtractorWithChunking: Combines [`UnionExtractor`][kibad_llm.extractors.union.UnionExtractor] and
        [`ChunkingExtractor`][kibad_llm.extractors.chunking.ChunkingExtractor] by running one pass per
        override and, within each pass, the ChunkingExtractor loop over the chunks of the text.
"""

from typing import Any

from .aggregation_utils import Aggregator
from .chunking import _document_chunk_iterator, _extract_chunks
from .chunking_utils import tokenizers as tokenizer_lib
from .union import UnionExtractor


class MultiPassExtractorWithChunking(UnionExtractor):
    """Run each union pass over the same document chunks.

    Attributes:
        chunking_aggregator: Function combining the chunks within a pass.
        tokenizer: Tokenizer to use for chunking.
        max_char_buffer: Maximum chunk size in characters. A longer token forms its own chunk.
    """

    def __init__(
        self,
        overrides: list[dict] | dict[str, dict],
        aggregator: Aggregator,
        chunking_aggregator: Aggregator,
        return_as_list: list[str] | None = None,
        tokenizer: tokenizer_lib.Tokenizer | None = None,
        max_char_buffer: int = 20000,
        **kwargs,
    ):
        """Configure the union passes, chunking and per-pass aggregation."""
        super().__init__(overrides, aggregator, return_as_list, **kwargs)
        self.chunking_aggregator = chunking_aggregator
        self.tokenizer = tokenizer
        self.max_char_buffer = max_char_buffer

    def __call__(self, text: str, text_id: str, **kwargs: Any) -> dict[str, Any]:
        """Aggregate chunks within each pass, then combine the pass outputs.

        Each requested `{field}_list` contains one entry per extraction in pass-major order.
        """
        chunks = _document_chunk_iterator(
            document=text,
            max_char_buffer=self.max_char_buffer,
            tokenizer=self.tokenizer,
        )

        all_results = []
        pass_outputs = []
        for name, override in self.overrides.items():
            results = _extract_chunks(
                self.extractor, text, f"{text_id}_{name}", chunks, kwargs | override
            )
            all_results.extend(results)
            pass_outputs.append(
                self.chunking_aggregator([result["structured"] for result in results])
            )

        return self._aggregate(all_results, structured_outputs=pass_outputs)
