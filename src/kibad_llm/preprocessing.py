"""Preprocessing functions for converting input documents to markdown.

Attributes:
    PREPROCESSING_VERSION: Revision of the PDF readers, part of the PDF conversion cache key.
    DEFAULT_TABLE_CAPTION_PATTERN: Regex for table captions, selects the pages whose tables are
        transcribed by the vision-assisted reader.

Classes:
    ImageDescriber: Interface of the vision model used by the vision-assisted reader.

Functions:
    read_pdf_as_markdown_via_pymupdf4llm: Read a PDF file and convert it to markdown using pymupdf4llm.
    read_pdf_as_markdown_with_vision_via_pymupdf4llm: Like
        [`read_pdf_as_markdown_via_pymupdf4llm`][.read_pdf_as_markdown_via_pymupdf4llm], but add
        transcriptions of figures and tables made by a multimodal model.
"""

from __future__ import annotations

from base64 import b64decode
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
import logging
from pathlib import Path
import re
from typing import Protocol

import pymupdf
import pymupdf4llm

logger = logging.getLogger(__name__)

# This needs to be incremented whenever the output of a PDF reader in this module changes (e.g. due to a
# bug fix in the text extraction). It is part of the cache key of the PDF conversion step in
# `kibad_llm.predict`, because the `datasets` fingerprint only references the reader function by name and
# would otherwise reuse Markdown produced by an older reader implementation.
# History:
#   1: initial version
#   2: fall back to character codes for glyphs without a Unicode mapping instead of emitting U+FFFD
PREPROCESSING_VERSION = 2

REPLACEMENT_CHARACTER = "�"

# Matches captions like "Table 1", "TABLE IV", "Tab. 2", "Tabelle S3" at the start of a line.
DEFAULT_TABLE_CAPTION_PATTERN = r"^\s*(?:table|tab\.|tabelle)\s*(?:[a-z]?\d+|[ivx]+)\b"

# An image embedded by `pymupdf4llm.to_markdown(..., embed_images=True)`: "\n![](data:...;base64,<data>\n)\n".
# The base64 data ends with a newline (from `binascii.b2a_base64`). The leading newline is missing
# when the image is the first element of the document.
_EMBEDDED_IMAGE_PATTERN = re.compile(
    r"\n?!\[\]\(data:image/(?P<format>[a-z]+);base64,(?P<data>[A-Za-z0-9+/=\s]*?)\)\n"
)
# A single code fence around the whole answer, e.g. "```markdown\n| a | b |\n```".
_CODE_FENCE_PATTERN = re.compile(r"\A```[\w-]*\n(?P<content>.*?)\n?```\Z", re.DOTALL)


@contextmanager
def _use_cid_for_unknown_unicode() -> Iterator[None]:
    """Temporarily make pymupdf4llm fall back to character codes for glyphs without a Unicode mapping.

    Some PDFs (e.g. older Elsevier papers) embed fonts that have neither a `/ToUnicode` map nor
    standard glyph names. Without `pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE`, MuPDF emits U+FFFD
    (`�`, often displayed as `?`) for every such glyph, so the whole document turns into
    replacement characters. Plain `pymupdf.Page.get_text()` sets this flag by default, but
    `pymupdf4llm.to_markdown` builds its text flags from a hardcoded set without it and offers no
    parameter to add it.

    `pymupdf4llm.to_markdown` reads `pymupdf.TEXT_MEDIABOX_CLIP` at call time when composing its
    text flags, so this context manager ORs the CID flag into that constant and restores it
    afterwards.

    Warning:
        This mutates a module-level constant of `pymupdf` and is therefore not thread-safe. This is
        fine for `datasets.Dataset.map`, which parallelizes via processes, not threads.
    """
    original = pymupdf.TEXT_MEDIABOX_CLIP
    pymupdf.TEXT_MEDIABOX_CLIP = original | pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE
    try:
        yield
    finally:
        pymupdf.TEXT_MEDIABOX_CLIP = original


def read_pdf_as_markdown_via_pymupdf4llm(file_name: str, base_path: Path) -> str:
    """Read a PDF file and convert it to markdown using pymupdf4llm.

    Glyphs without a Unicode mapping are emitted as their character code instead of U+FFFD (see
    `_use_cid_for_unknown_unicode`). If replacement characters remain anyway, a warning is logged,
    since the text is then (partially) unreadable for the LLM.

    Args:
        file_name: The name of the PDF file to read.
        base_path: The base path where the PDF file is located.

    Returns:
        The Markdown text.
    """
    with _use_cid_for_unknown_unicode():
        markdown = pymupdf4llm.to_markdown(str(base_path / file_name))

    _warn_about_replacement_characters(file_name=file_name, markdown=markdown)
    return markdown


def _warn_about_replacement_characters(file_name: str, markdown: str) -> None:
    """Log a warning if the markdown contains Unicode replacement characters (U+FFFD).

    Args:
        file_name: Name of the PDF file, for the log message.
        markdown: The extracted markdown.
    """
    num_replacement_chars = markdown.count(REPLACEMENT_CHARACTER)
    if num_replacement_chars > 0:
        logger.warning(
            f"{file_name}: extracted markdown contains {num_replacement_chars} Unicode replacement "
            f"characters (U+FFFD) out of {len(markdown)} characters."
        )


class ImageDescriber(Protocol):
    """Interface of the vision model used by
    [`read_pdf_as_markdown_with_vision_via_pymupdf4llm`][..read_pdf_as_markdown_with_vision_via_pymupdf4llm],
    implemented by [`OpenAICompatibleVisionModel`][kibad_llm.llms.vision.OpenAICompatibleVisionModel].
    """

    def describe(self, image: bytes, prompt: str, *, image_format: str = "png") -> str:
        """Return the model's answer to `prompt` about `image`.

        Args:
            image: Encoded image bytes.
            prompt: Instruction for the model.
            image_format: Image format of `image`, e.g. `png`.

        Returns:
            The answer text.
        """
        ...


@dataclass
class _VisionJob:
    """One request to the vision model.

    Attributes:
        image: Encoded image bytes.
        image_format: Image format of `image`.
        prompt: Instruction for the model.
        description: Short description of the image for log messages, e.g. "figure 2 on page 3".
    """

    image: bytes
    image_format: str
    prompt: str
    description: str


def _clean_vision_answer(answer: str, no_content_answer: str) -> str | None:
    """Remove a code fence around the answer and detect answers that report no content.

    Args:
        answer: Answer of the vision model.
        no_content_answer: Answer that the prompt prescribes if there is nothing to transcribe.
            Compared case-insensitively and ignoring surrounding whitespace and periods.

    Returns:
        The cleaned answer, or `None` if it is empty or equals `no_content_answer`.
    """
    answer = answer.strip()
    match = _CODE_FENCE_PATTERN.match(answer)
    if match is not None:
        answer = match.group("content").strip()
    if not answer or answer.strip(".").strip().casefold() == no_content_answer.casefold():
        return None
    return answer


def _run_vision_jobs(
    jobs: list[_VisionJob],
    vision_model: ImageDescriber,
    *,
    file_name: str,
    no_content_answer: str,
    max_concurrent_requests: int,
    raise_on_error: bool,
) -> list[str | None]:
    """Send all jobs to the vision model, concurrently.

    Args:
        jobs: The requests to send.
        vision_model: The model to query.
        file_name: Name of the PDF file, for log messages.
        no_content_answer: See `_clean_vision_answer`.
        max_concurrent_requests: Maximum number of requests in flight at the same time.
        raise_on_error: Whether a failed request raises, instead of being logged and skipped.

    Returns:
        The cleaned answer per job, in the order of `jobs`. `None` if the model reported no content
        or, with `raise_on_error=False`, if the request failed.

    Warns:
        UserWarning: If a request failed and `raise_on_error` is `False`.
    """

    def run(job: _VisionJob) -> str | None:
        try:
            answer = vision_model.describe(job.image, job.prompt, image_format=job.image_format)
        except Exception as e:
            if raise_on_error:
                raise
            logger.warning(
                f"{file_name}: vision model failed for {job.description}, skipping it: "
                f"{type(e).__name__}: {e}"
            )
            return None
        return _clean_vision_answer(answer, no_content_answer=no_content_answer)

    if not jobs:
        return []
    with ThreadPoolExecutor(max_workers=max(1, min(max_concurrent_requests, len(jobs)))) as pool:
        return list(pool.map(run, jobs))


def read_pdf_as_markdown_with_vision_via_pymupdf4llm(
    file_name: str,
    base_path: Path,
    *,
    vision_model: ImageDescriber,
    figure_prompt: str | None = None,
    table_prompt: str | None = None,
    figure_template: str = "\n\n{transcription}\n\n",
    table_template: str = "\n\n{transcription}\n\n",
    no_content_answer: str = "KEINE",
    table_caption_pattern: str | None = DEFAULT_TABLE_CAPTION_PATTERN,
    image_dpi: int = 150,
    table_page_dpi: int = 200,
    max_concurrent_requests: int = 4,
    raise_on_error: bool = False,
) -> str:
    """Convert a PDF file to markdown and add transcriptions of figures and tables by a vision model.

    The text is produced exactly as by
    [`read_pdf_as_markdown_via_pymupdf4llm`][..read_pdf_as_markdown_via_pymupdf4llm]. In addition:

    - **Figures** (if `figure_prompt` is set): every image or vector graphic that pymupdf4llm
        detects (the same regions it would save with `write_images=True`) is rendered and sent to
        the vision model with `figure_prompt`. The answer is inserted at the position of the
        figure via `figure_template`. pymupdf4llm drops these regions from the plain markdown,
        except for text inside them.
    - **Tables** (if `table_prompt` is set): pymupdf4llm's rule-based table detection misses most
        tables in scientific papers (e.g. tables with only horizontal rules). Instead, every page
        whose text matches `table_caption_pattern` (every page if it is `None`) is rendered as a
        whole and sent with `table_prompt`. The answer is appended to the markdown of that page via
        `table_template`. The original (often garbled) table text is kept, so evidence anchors in
        it can still be found.

    If the model answers `no_content_answer` (e.g. for a logo, or a page without a table),
    nothing is inserted. Failed requests are logged and skipped, unless `raise_on_error` is set.
    Note that markdown produced this way is cached by `kibad_llm.predict` like any other reader
    output, including skipped transcriptions.

    Args:
        file_name: The name of the PDF file to read.
        base_path: The base path where the PDF file is located.
        vision_model: The multimodal model that transcribes the images.
        figure_prompt: Prompt for figures. `None` disables figure descriptions.
        table_prompt: Prompt for pages with tables. `None` disables table transcriptions.
        figure_template: Format string with `{transcription}` and `{page_number}` (1-based),
            inserted in place of a figure.
        table_template: Format string with `{transcription}` and `{page_number}` (1-based),
            appended to the markdown of a page with tables.
        no_content_answer: The answer that the prompts prescribe if there is nothing to transcribe.
        table_caption_pattern: Regex (case-insensitive, multiline) that selects the pages with
            tables by their plain text. `None` sends every page.
        image_dpi: Resolution at which figures are rendered.
        table_page_dpi: Resolution at which pages with tables are rendered.
        max_concurrent_requests: Maximum number of requests per document in flight at the same time.
        raise_on_error: Whether a failed request raises, instead of being logged and skipped.

    Returns:
        The markdown text with the transcriptions.

    Warns:
        UserWarning: If a request to the vision model failed and `raise_on_error` is `False`.
        UserWarning: If the extracted markdown contains Unicode replacement characters (U+FFFD).
    """
    path = str(base_path / file_name)
    with _use_cid_for_unknown_unicode():
        pages: list[dict] = pymupdf4llm.to_markdown(
            path,
            page_chunks=True,
            embed_images=figure_prompt is not None,
            dpi=image_dpi,
        )
    page_texts = [page["text"] for page in pages]

    jobs: list[_VisionJob] = []
    # per page: the job indices of its figures (in order of appearance) and of its tables (or None)
    figure_jobs: list[list[int]] = [[] for _ in page_texts]
    table_jobs: list[int | None] = [None] * len(page_texts)

    if figure_prompt is not None:
        for page_idx, text in enumerate(page_texts):
            for figure_idx, match in enumerate(_EMBEDDED_IMAGE_PATTERN.finditer(text)):
                figure_jobs[page_idx].append(len(jobs))
                jobs.append(
                    _VisionJob(
                        image=b64decode(match.group("data")),
                        image_format=match.group("format"),
                        prompt=figure_prompt,
                        description=f"figure {figure_idx + 1} on page {page_idx + 1}",
                    )
                )

    if table_prompt is not None:
        caption_regex = (
            re.compile(table_caption_pattern, re.IGNORECASE | re.MULTILINE)
            if table_caption_pattern is not None
            else None
        )
        with pymupdf.open(path) as doc:
            for page_idx, page in enumerate(doc):
                if caption_regex is not None and not caption_regex.search(page.get_text()):
                    continue
                table_jobs[page_idx] = len(jobs)
                jobs.append(
                    _VisionJob(
                        image=page.get_pixmap(dpi=table_page_dpi).tobytes("png"),
                        image_format="png",
                        prompt=table_prompt,
                        description=f"tables on page {page_idx + 1}",
                    )
                )

    answers = _run_vision_jobs(
        jobs,
        vision_model,
        file_name=file_name,
        no_content_answer=no_content_answer,
        max_concurrent_requests=max_concurrent_requests,
        raise_on_error=raise_on_error,
    )

    def figure_replacement(page_idx: int) -> Callable[[re.Match], str]:
        job_indices = iter(figure_jobs[page_idx])

        def replace(_match: re.Match) -> str:
            answer = answers[next(job_indices)]
            if answer is None:
                return ""
            return figure_template.format(transcription=answer, page_number=page_idx + 1)

        return replace

    markdown_parts = []
    for page_idx, text in enumerate(page_texts):
        if figure_jobs[page_idx]:
            text = _EMBEDDED_IMAGE_PATTERN.sub(figure_replacement(page_idx), text)
        table_job = table_jobs[page_idx]
        if table_job is not None and answers[table_job] is not None:
            text += table_template.format(
                transcription=answers[table_job], page_number=page_idx + 1
            )
        markdown_parts.append(text)
    markdown = "".join(markdown_parts)

    num_figures = sum(answers[i] is not None for indices in figure_jobs for i in indices)
    num_table_pages = sum(i is not None and answers[i] is not None for i in table_jobs)
    logger.info(
        f"{file_name}: added {num_figures} figure description(s) and table transcription(s) of "
        f"{num_table_pages} page(s), using {len(jobs)} vision request(s)."
    )
    _warn_about_replacement_characters(file_name=file_name, markdown=markdown)
    return markdown
