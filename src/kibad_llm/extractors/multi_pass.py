"""[`MultiPassExtractorWithChunking`][.MultiPassExtractorWithChunking] chunking based extraction in multiple passes.

Classes:
    MultiPassExtractorWithChunking: Combines [`UnionExtractor`][kibad_llm.extractors.union.UnionExtractor] and
        [`ChunkingExtractor`][kibad_llm.extractors.chunking.ChunkingExtractor] by running one pass per
        override and, within each pass, the ChunkingExtractor loop over the chunks of the text.
"""

from typing import Any

from .aggregation_utils import Aggregator
from .base import CompositeExtractor, ExtractionResult, normalize_pass_overrides
from .chunking import _document_chunk_iterator, _validate_chunk_settings
from .chunking_utils import tokenizers as tokenizer_lib


class MultiPassExtractorWithChunking(CompositeExtractor):
    """Extractor that executes one extraction pass for each entry in a list (or dict) of parameter overrides.
    The input text is chunked once and each pass runs one extraction on every chunk.
    The results of the chunks are aggregated per pass, and then the results of all passes are aggregated
    into a single result.

    Attributes:
        overrides: Settings for each pass, keyed by pass name or list index.
        aggregator: Aggregator function to combine the results of the passes (outer loop).
        chunking_aggregator: Aggregator function to combine the results of the chunks within a single
            pass (inner loop).
        return_as_list: Fields to collect for every chunk of every pass.
        tokenizer: Tokenizer to use for chunking.
        max_char_buffer: Max chunk size in characters.

    Warning:
        If a Token that is greater than max_char_buffer is encountered, it becomes its own chunk.
        This edge case can produce chunks that are larger than max_char_buffer would allow.

    See [`UnionExtractor`][kibad_llm.extractors.union.UnionExtractor] as well as
    [`ChunkingExtractor`][kibad_llm.extractors.chunking.ChunkingExtractor] for accepted parameters
    and details about the aggregation logic.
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
        """Configure the passes and the two levels of aggregation.

        Args:
            overrides: A list of dictionaries containing parameter overrides for each extraction pass.
                A dictionary supplies the pass names used in chunk IDs.
            aggregator: Aggregator function to use across passes (outer loop).
            chunking_aggregator: Aggregator function to use across chunks (inner loop).
            return_as_list: List of field names to return as lists of all extracted values
            tokenizer: Tokenizer to use for chunking.
            max_char_buffer: Max chunk size in characters.

        Keyword Args:
            **kwargs (Any): Default keyword arguments forwarded to the base extraction function.

        Raises:
            ValueError: If no overrides are supplied, there can't be an extraction.
        """
        super().__init__(aggregator, return_as_list, **kwargs)
        self.overrides = normalize_pass_overrides(overrides)
        self.chunking_aggregator = chunking_aggregator
        self.tokenizer = tokenizer
        self.max_char_buffer = max_char_buffer

    def __call__(self, text: str, text_id: str, **kwargs: Any) -> ExtractionResult:
        """Aggregate chunks within each pass, then combine the pass outputs.

        Args:
            text: Input document to process.
            text_id: Document identifier for logging.

        Keyword Args:
            **kwargs (Any): Additional keyword arguments for
                [`extract_from_text_lenient`][kibad_llm.extractors.base.extract_from_text_lenient].

        Returns:
            The aggregated `structured` output and the requested `{field}_list` entries.
            Each list contains all chunks of the first pass, then all chunks of the second,
            and so on.

        Raises:
            TypeError: If defaults, call arguments or pass overrides specify `character_start`
                or `character_end`.
        """
        _validate_chunk_settings(self.settings)
        chunks = _document_chunk_iterator(
            document=text,
            max_char_buffer=self.max_char_buffer,
            tokenizer=self.tokenizer,
        )

        # Keep individual results for *_list fields and aggregate structured outputs per pass.
        all_results = []
        all_passes_results = []
        for override_name, override_params in self.overrides.items():
            current_pass_results = []
            current_pass_kwargs = {**kwargs, **override_params}
            for i, chunk in enumerate(chunks):
                current_chunk_result = self._extract_once(
                    text,
                    f"{text_id}_{override_name}_chunk_{i}",
                    character_start=chunk.char_interval.start_pos or 0,
                    character_end=chunk.char_interval.end_pos,
                    **current_pass_kwargs,
                )
                current_pass_results.append(current_chunk_result)

            all_results.extend(current_pass_results)

            current_pass_structured_outputs = [v["structured"] for v in current_pass_results]
            all_passes_results.append(self.chunking_aggregator(current_pass_structured_outputs))

        return self._aggregate(all_results, structured_outputs=all_passes_results)
