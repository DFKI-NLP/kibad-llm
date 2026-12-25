"""[`ChunkingExtractor`][.ChunkingExtractor] for running
extraction over bounded chunks of a document.

Classes:
    ChunkingExtractor: Splits a document into chunks and aggregates per-chunk extraction results.
"""

import dataclasses
from itertools import islice
import logging
from typing import Any

from tqdm import tqdm

from .aggregation_utils import Aggregator
from .base import extract_from_text_lenient
from .chunking_utils import core
from .chunking_utils import tokenizers as tokenizer_lib
from .section_selection import SectionSelector, TextSelection

logger = logging.getLogger(__name__)


def _document_chunk_iterator(
    document: str,
    max_char_buffer: int,
    tokenizer: tokenizer_lib.Tokenizer | None = None,
    max_chunks: int | None = None,
) -> tuple[core.TextChunk, ...]:
    """Iterates over a document to return it in text chunks

    Args:
        document: An input text as str.
        max_char_buffer: The maximum character buffer size for the ChunkIterator.
        tokenizer: Optional tokenizer instance.
        max_chunks: Return only this many chunks from the start of the document. None returns all.

    Returns:
        Tuple of TextChunks.

    Raises:
        ValueError: If `max_chunks` is smaller than 1.
    """
    if max_chunks is not None and max_chunks < 1:
        raise ValueError(f"max_chunks must be at least 1 or None, but is {max_chunks}")
    chunks = core.ChunkIterator(
        document,
        max_char_buffer=max_char_buffer,
        tokenizer_impl=tokenizer or tokenizer_lib.RegexTokenizer(),
    )
    return tuple(islice(chunks, max_chunks))


def _select_sections(
    text: str, section_selector: SectionSelector | None
) -> tuple[str, TextSelection | None]:
    """Apply an optional section selector to a document.

    Args:
        text: Complete document.
        section_selector: Selector to apply, if any.

    Returns:
        Tuple of the text to process and the selection. The selection is None if the text is the
        unchanged document.
    """
    selection = section_selector(text) if section_selector is not None else None
    return (text if selection is None else selection.text), selection


def _describe_selection(selection: TextSelection | None) -> list[dict[str, Any]]:
    """Describe the selected sections for the prediction output.

    Args:
        selection: Selection to describe.

    Returns:
        Name, start and end of each section, or an empty list if the document was used unchanged.
    """
    return [] if selection is None else [dataclasses.asdict(s) for s in selection.sections]


class ChunkingExtractor:
    """Extractor that chunks extraction and aggregates results per key.
    This extractor calls the base extraction function multiple times
    (for each chunk in the document) on the same input text,
    passing no previous context to each subsequent call.

    Pass llm=None with verbose=True to get the number of chunks per document without inference.

    Attributes:
        aggregator: Method to aggregate the llm output for the individual chunks before returning
        return_as_list: List of field names to return as lists of all extracted values
        tokenizer: tokenizer to use for chunking
        max_char_buffer: Max chunk size in characters
        max_chunks: Process only this many chunks from the start of the document (None: all chunks)
        section_selector: Selects the sections of the document to process before chunking. Documents
            for which it returns None are processed unchanged (default: None, i.e. no selection).
        verbose: Adds verbose logging
        default_kwargs: Additional keyword arguments passed to the base extraction function.

    Warning:
        If a Token that is greater than max_char_buffer is encountered, it becomes its own chunk.
        This edge case can produce chunks that are larger than max_char_buffer would allow.
    """

    def __init__(
        self,
        aggregator: Aggregator,
        return_as_list: list[str] | None = None,
        tokenizer: tokenizer_lib.Tokenizer | None = None,
        max_char_buffer: int = 20000,
        verbose: bool = False,
        max_chunks: int | None = None,
        section_selector: SectionSelector | None = None,
        **kwargs,
    ):
        self.aggregator = aggregator
        self.return_as_list = return_as_list or []
        self.default_kwargs = kwargs
        self.tokenizer = tokenizer
        self.max_char_buffer = max_char_buffer
        self.verbose = verbose
        self.max_chunks = max_chunks
        self.section_selector = section_selector

    def __call__(self, *args, **kwargs) -> dict[str, Any]:
        """Processes a text in chunks.

        Args:
            *args (Any): Positional form of `text` and `text_id`, in that order.

        Keyword Args:
            text (str): Input document to process.
            text_id (str): Id of input document.
            * (Any): Refer to [`extract_from_text_lenient`][kibad_llm.extractors.base.extract_from_text_lenient]

        Returns:
            Dict with the key `structured` that holds the aggregated structured outputs.
            Additionally, there can be lists for fields at the keys `"{field}_list"`. With a
            section selector, `selected_sections` lists the sections used (empty if the document
            was processed unchanged). All character offsets refer to the complete document.
        """
        text = kwargs.pop("text", None)
        if text is None:
            text = args[0]

        text_id = kwargs.pop("text_id", None)
        if text_id is None:
            text_id = args[-1]

        combined_kwargs = {**self.default_kwargs, **kwargs}
        text, selection = _select_sections(text, self.section_selector)

        chunks = _document_chunk_iterator(
            document=text,
            max_char_buffer=self.max_char_buffer,
            tokenizer=self.tokenizer,
            max_chunks=self.max_chunks,
        )

        results = []
        if self.verbose:
            logger.info(f"starting processing for text {text_id}")
            logger.info(f"{text[:100]}[...]{text[100:]}" if len(text) > 200 else text)
            logging.info(f"{str(len(chunks)).rjust(4, ' ')} chunks in document {args[-1]}")
            # wrapping in tqdm doesn't change the functionality but upsets mypy.
            # hence we need the '# type: ignore' comment
            chunks = tqdm(chunks, desc=text_id)  # type: ignore
        for i, chunk in enumerate(chunks):
            current_result = extract_from_text_lenient(
                text=text,
                text_id=f"{text_id}_chunk_{i}",
                **combined_kwargs,
                # This may raise an error if character_start or character_end is already provided via kwargs,
                # but we want to be strict about not allowing that since it would interfere with the chunking logic.
                character_start=chunk.char_interval.start_pos or 0,
                character_end=chunk.char_interval.end_pos,
            )
            if selection is not None:
                selection.convert_result_offsets(current_result)
            results.append(current_result)

        structured_outputs = [v.get("structured", None) for v in results]
        aggregated_structured = self.aggregator(structured_outputs)

        result: dict[str, Any] = {
            "structured": aggregated_structured,
        }
        for field in self.return_as_list:
            result[f"{field}_list"] = [v.get(field, None) for v in results]
        if self.section_selector is not None:
            result["selected_sections"] = _describe_selection(selection)
        return result
