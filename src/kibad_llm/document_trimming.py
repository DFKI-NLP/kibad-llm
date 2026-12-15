"""Trim long documents before they are passed to an LLM.

Some documents (e.g. books or long reports) exceed the context length that LoRA fine-tuning and
inference can afford. This module removes reference lists (bibliographies) and truncates the remaining
text to a token budget of a given tokenizer. Prediction ([`kibad_llm.predict`][kibad_llm.predict]) and
training data preparation ([`kibad_llm.train`][kibad_llm.train]) use the same configured
[`DocumentTrimmer`][.DocumentTrimmer], so that a fine-tuned model sees the same kind of text at training
and at inference time.

Attributes:
    TEXT_TRIMMING_VERSION: Revision of the trimming logic, part of the cache key of the trimming step.
    REFERENCE_SECTION_TITLES: Normalized headings that start a reference list.

Classes:
    DocumentTrimmer: Remove reference lists and truncate documents to a maximum number of tokens.

Functions:
    remove_reference_sections: Remove all reference lists from a Markdown document.
    truncate_to_max_tokens: Truncate a text to its longest prefix with at most a given number of tokens.
    trim_texts: Apply a document trimmer to the `text` column of a dataset (cached).
"""

from __future__ import annotations

from collections.abc import Callable
import logging
import re
from typing import TYPE_CHECKING, Any

from datasets import Dataset
from datasets.fingerprint import Hasher

if TYPE_CHECKING:
    from transformers import PreTrainedTokenizerBase

logger = logging.getLogger(__name__)

# This needs to be incremented whenever the output of the trimming logic in this module changes. It is part
# of the cache key of `trim_texts`, because the `datasets` fingerprint is computed from the trimmer's
# configuration only, not from the implementation.
# History:
#   1: initial version
TEXT_TRIMMING_VERSION = 1

REFERENCE_SECTION_TITLES = frozenset(
    {
        "references",
        "reference list",
        "references and notes",
        "references cited",
        "literature",
        "literature cited",
        "cited literature",
        "bibliography",
        "works cited",
        "literatur",
        "literaturverzeichnis",
        "literaturliste",
        "zitierte literatur",
        "verwendete literatur",
        "literatur und quellen",
        "literatur- und quellenverzeichnis",
        "quellen",
        "quellenverzeichnis",
    }
)

# headings that (in addition to Markdown headings and bold-only lines) end a reference list
_SECTION_END_PATTERN = re.compile(
    r"^(appendix|appendices|anhang|anlage|supplement\w*|supporting information|tables?|figures?|"
    r"tabellen?|abbildungen?|acknowledge?ments?|danksagung)\b"
)
_LEADING_MARKUP = re.compile(r"^[\s#*_]+")
_TRAILING_MARKUP = re.compile(r"[\s*_:.]+$")
# section numbers like "7", "7.", "7.1" or roman numerals like "VII."
_SECTION_NUMBER = re.compile(r"^(?:\d+(?:\.\d+)*|[IVXLC]+)\.?\s+")
_BOLD_ONLY_LINE = re.compile(r"^\s*\*\*[^*].*\*\*\s*$")


def _normalize_heading(line: str) -> str:
    """Normalize a line for the comparison with section titles.

    Removes Markdown heading and emphasis markup, a leading section number, trailing punctuation,
    and lowercases the result.

    Args:
        line: The line to normalize.

    Returns:
        The normalized line.
    """
    normalized = _TRAILING_MARKUP.sub("", _LEADING_MARKUP.sub("", line))
    normalized = _SECTION_NUMBER.sub("", normalized)
    return normalized.strip().lower()


def _is_section_start(line: str) -> bool:
    """Check whether a line starts a new section that ends a reference list.

    Args:
        line: The line to check.

    Returns:
        True for Markdown headings, bold-only lines, and lines with typical titles of sections that
        follow reference lists (appendix, tables, acknowledgements, ...).
    """
    if line.lstrip().startswith("#") or _BOLD_ONLY_LINE.match(line):
        return True
    return _SECTION_END_PATTERN.match(_normalize_heading(line)) is not None


def remove_reference_sections(text: str) -> str:
    """Remove all reference lists from a Markdown document.

    A reference list starts at a line that consists only of a typical reference section title (see
    `REFERENCE_SECTION_TITLES`, ignoring Markdown markup, section numbers, and case), e.g.
    `## References`, `**Literatur**`, or `7. Literature cited`. It ends right before the next line
    that starts a new section (a Markdown heading, a bold-only line, or a line like `Appendix A`), or
    at the end of the document. All such lists are removed, which also covers books with a reference
    list per chapter.

    Args:
        text: The Markdown document.

    Returns:
        The document without reference lists.
    """
    lines = text.splitlines(keepends=True)
    kept: list[str] = []
    in_reference_section = False
    for line in lines:
        if _normalize_heading(line) in REFERENCE_SECTION_TITLES:
            in_reference_section = True
            continue
        if in_reference_section and _is_section_start(line):
            in_reference_section = False
        if not in_reference_section:
            kept.append(line)
    return "".join(kept)


def truncate_to_max_tokens(
    text: str,
    tokenizer: PreTrainedTokenizerBase,
    max_tokens: int,
    max_chars_per_token: int = 16,
) -> str:
    """Truncate a text to its longest prefix with at most `max_tokens` tokens.

    The text is cut at the end offset of the last token that fits, so the result is always a prefix of
    the original text. Note that tokenizing the prefix again may yield a slightly different number of
    tokens, since tokens at the cut can merge differently.

    To avoid tokenizing huge documents completely, only the first `max_tokens * max_chars_per_token`
    characters are tokenized first. If they contain fewer than `max_tokens` tokens, the whole text is
    tokenized instead, so the result does not depend on `max_chars_per_token`.

    Args:
        text: The text to truncate.
        tokenizer: A fast tokenizer (it needs to support `return_offsets_mapping`).
        max_tokens: The maximum number of tokens (without special tokens).
        max_chars_per_token: Expected upper bound of characters per token, only used for performance.

    Returns:
        The truncated text, or the original text if it has at most `max_tokens` tokens.

    Raises:
        ValueError: If `max_tokens` is not positive or the tokenizer is not a fast tokenizer.
    """
    if max_tokens < 1:
        raise ValueError(f"max_tokens must be positive, but is {max_tokens}")
    if not tokenizer.is_fast:
        raise ValueError("truncate_to_max_tokens requires a fast tokenizer (for offset mappings).")

    candidate = text[: max_tokens * max_chars_per_token]
    while True:
        offsets = tokenizer(candidate, add_special_tokens=False, return_offsets_mapping=True)[
            "offset_mapping"
        ]
        if len(offsets) > max_tokens:
            return candidate[: offsets[max_tokens - 1][1]]
        if len(candidate) == len(text):
            return text
        candidate = text


class DocumentTrimmer:
    """Remove reference lists and truncate documents to a maximum number of tokens.

    Instances are callables that take the document text and return the trimmed text, so they can be
    used with `datasets.Dataset.map` (see [`trim_texts`][..trim_texts]). The tokenizer is loaded lazily
    on the first call.

    Attributes:
        tokenizer_name: Name or path of the Hugging Face tokenizer used to count tokens.
        max_tokens: Maximum number of document tokens.
        remove_references: Whether to remove reference lists before truncation.
        tokenizer_kwargs: Additional keyword arguments for `AutoTokenizer.from_pretrained`.
    """

    def __init__(
        self,
        *,
        tokenizer: str | None = None,
        max_tokens: int | None = None,
        remove_references: bool = True,
        tokenizer_kwargs: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the document trimmer.

        Args:
            tokenizer: Name or path of the Hugging Face tokenizer used to count tokens. Required if
                `max_tokens` is set.
            max_tokens: Maximum number of document tokens. If None, the text is not truncated.
            remove_references: Whether to remove reference lists (see
                [`remove_reference_sections`][kibad_llm.document_trimming.remove_reference_sections]).
            tokenizer_kwargs: Additional keyword arguments for `AutoTokenizer.from_pretrained`.

        Raises:
            ValueError: If only one of `tokenizer` and `max_tokens` is set.
        """
        if (tokenizer is None) != (max_tokens is None):
            raise ValueError("tokenizer and max_tokens need to be set together.")
        self.tokenizer_name = tokenizer
        self.max_tokens = max_tokens
        self.remove_references = remove_references
        self.tokenizer_kwargs = tokenizer_kwargs or {}

    @property
    def tokenizer(self) -> PreTrainedTokenizerBase:
        """The tokenizer used to count tokens, loaded on first access.

        Returns:
            The tokenizer.

        Raises:
            ValueError: If no tokenizer is configured.
        """
        if self.tokenizer_name is None:
            raise ValueError("No tokenizer configured.")
        if not hasattr(self, "_tokenizer"):
            from transformers import AutoTokenizer

            # the tokenizer is configured, a revision can be pinned via tokenizer_kwargs
            self._tokenizer = AutoTokenizer.from_pretrained(  # nosec B615
                self.tokenizer_name, **self.tokenizer_kwargs
            )
        return self._tokenizer

    def fingerprint_data(self) -> dict[str, Any]:
        """Return the data that determines the trimming result, e.g. to compute a cache key.

        Returns:
            The configuration of the trimmer and `TEXT_TRIMMING_VERSION`.
        """
        return {
            "tokenizer": self.tokenizer_name,
            "max_tokens": self.max_tokens,
            "remove_references": self.remove_references,
            "tokenizer_kwargs": self.tokenizer_kwargs,
            "version": TEXT_TRIMMING_VERSION,
        }

    def __call__(self, text: str) -> str:
        """Trim a document.

        Args:
            text: The document text.

        Returns:
            The text without reference lists (if enabled), truncated to `max_tokens` (if set).
        """
        if self.remove_references:
            text = remove_reference_sections(text)
        if self.max_tokens is not None:
            text = truncate_to_max_tokens(
                text, tokenizer=self.tokenizer, max_tokens=self.max_tokens
            )
        return text


def trim_texts(
    dataset: Dataset,
    text_trimmer: DocumentTrimmer | Callable[[str], str],
    num_proc: int | None = None,
) -> Dataset:
    """Apply a document trimmer to the `text` column of a dataset, caching the results via `datasets`.

    The original lengths are kept in the columns `text_num_chars_untrimmed` and the trimmed ones in
    `text_num_chars` for inspection. For a [`DocumentTrimmer`][..DocumentTrimmer], the cache key is
    computed from its [`fingerprint_data`][..DocumentTrimmer.fingerprint_data], otherwise `datasets`
    hashes the callable itself.

    Args:
        dataset: Dataset with a `text` column.
        text_trimmer: Callable that takes and returns the text.
        num_proc: Number of processes to use.

    Returns:
        The dataset with the trimmed `text` column.
    """

    def _trim(text: str) -> dict[str, Any]:
        trimmed = text_trimmer(text)
        return {
            "text": trimmed,
            "text_num_chars_untrimmed": len(text),
            "text_num_chars": len(trimmed),
        }

    new_fingerprint = None
    if isinstance(text_trimmer, DocumentTrimmer):
        new_fingerprint = Hasher.hash(
            {
                "previous_fingerprint": dataset._fingerprint,
                "text_trimmer": text_trimmer.fingerprint_data(),
            }
        )
    result = dataset.map(
        function=_trim,
        input_columns=["text"],
        num_proc=num_proc,
        new_fingerprint=new_fingerprint,
    )
    num_truncated_chars = sum(result["text_num_chars_untrimmed"]) - sum(result["text_num_chars"])
    logger.info(
        f"Trimmed {len(result)} documents, removing {num_truncated_chars:,} characters in total."
    )
    return result
