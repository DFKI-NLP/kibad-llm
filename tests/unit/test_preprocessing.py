"""Tests for `kibad_llm.preprocessing`."""

import json
import logging
from pathlib import Path
import re

import pymupdf
import pytest

from kibad_llm.config import PROJ_ROOT
from kibad_llm.preprocessing import (
    DEFAULT_TABLE_CAPTION_PATTERN,
    read_pdf_as_markdown_via_pymupdf4llm,
    read_pdf_as_markdown_with_vision_via_pymupdf4llm,
)
from tests.conftest import WRITE_FIXTURE_DATA


def _write_pdf_without_unicode_mapping(path: Path, text: str) -> None:
    """Write a one-page PDF whose font has no Unicode mapping for its glyphs.

    The page uses a Type1 font with a `/Differences` encoding that assigns non-standard glyph names
    to all characters of `text` and has no `/ToUnicode` map. MuPDF can therefore only recover the
    text via the character codes (`pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE`), otherwise it emits
    U+FFFD for every glyph. This mimics the fonts of affected real-world PDFs (e.g. older Elsevier
    papers).

    Args:
        path: Where to write the PDF.
        text: The (printable ASCII) text to put on the page.
    """
    codes = sorted({ord(c) for c in text})
    differences = " ".join(f"{code} /glyph{code}x" for code in codes)
    doc = pymupdf.open()
    page = doc.new_page()
    font_xref = doc.get_new_xref()
    doc.update_object(
        font_xref,
        "<</Type/Font/Subtype/Type1/BaseFont/Helvetica"
        f"/Encoding<</Type/Encoding/Differences[{differences}]>>>>",
    )
    doc.xref_set_key(page.xref, "Resources", f"<</Font<</F1 {font_xref} 0 R>>>>")
    content_xref = doc.get_new_xref()
    doc.update_object(content_xref, "<<>>")
    doc.update_stream(content_xref, f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode())
    doc.xref_set_key(page.xref, "Contents", f"{content_xref} 0 R")
    doc.save(path)
    doc.close()


def test_read_pdf_as_markdown_via_pymupdf4llm():
    """Markdown of a regular PDF matches the stored fixture."""
    file_name = "25ABQZIH.pdf"

    result = read_pdf_as_markdown_via_pymupdf4llm(
        file_name=file_name, base_path=PROJ_ROOT / "tests" / "fixtures" / "pdfs"
    )

    assert isinstance(result, str)

    markdown_path = PROJ_ROOT / "tests" / "fixtures" / "markdown" / f"{file_name}.json"

    if WRITE_FIXTURE_DATA:
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        # write fixture data
        with open(markdown_path, "w") as f:
            json.dump({"text": result}, f, indent=4, ensure_ascii=False)

    # get expected markdown from fixture
    with open(markdown_path) as f:
        markdown_data = json.load(f)
    result_expected = markdown_data["text"]

    assert result == result_expected


def test_read_pdf_as_markdown_via_pymupdf4llm_without_unicode_mapping(tmp_path, caplog):
    """Glyphs without a Unicode mapping are recovered via their character codes, not U+FFFD."""
    text = "Land use-induced changes in raised bog peats"
    _write_pdf_without_unicode_mapping(tmp_path / "no_unicode.pdf", text)
    # sanity check: without the CID fallback, MuPDF cannot decode the text
    with pymupdf.open(tmp_path / "no_unicode.pdf") as doc:
        assert set(doc[0].get_text(flags=pymupdf.TEXT_MEDIABOX_CLIP).strip()) == {"\ufffd"}

    with caplog.at_level(logging.WARNING, logger="kibad_llm.preprocessing"):
        result = read_pdf_as_markdown_via_pymupdf4llm(
            file_name="no_unicode.pdf", base_path=tmp_path
        )

    assert result.strip() == text
    assert caplog.records == []
    # the patched pymupdf constant is restored
    assert not pymupdf.TEXT_MEDIABOX_CLIP & pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE


class _FakeVisionModel:
    """Vision model that answers from a function and records the requests.

    Attributes:
        answer: Function from prompt to answer, or raising an exception.
        calls: The prompts and image formats of all requests, in order of arrival.
    """

    def __init__(self, answer):
        """Store the answer function.

        Args:
            answer: Function from prompt to answer.
        """
        self.answer = answer
        self.calls: list[tuple[str, str, bytes]] = []

    def describe(self, image: bytes, prompt: str, *, image_format: str = "png") -> str:
        """Record the request and return the answer for the prompt.

        Args:
            image: Encoded image bytes.
            prompt: Instruction for the model.
            image_format: Image format of `image`.

        Returns:
            The answer for `prompt`.
        """
        self.calls.append((prompt, image_format, image[:4]))
        return self.answer(prompt)


FIXTURE_PDF_DIR = PROJ_ROOT / "tests" / "fixtures" / "pdfs"
# two figures (page 4) and three pages with table captions (pages 5, 6, 7)
FIGURES_AND_TABLES_PDF = "BBDCY7DW.pdf"


def test_read_pdf_as_markdown_with_vision_inserts_transcriptions():
    """Figures are replaced by their descriptions, table transcriptions are appended to their pages."""
    vision_model = _FakeVisionModel(lambda prompt: f"```markdown\n<{prompt}>\n```")

    result = read_pdf_as_markdown_with_vision_via_pymupdf4llm(
        FIGURES_AND_TABLES_PDF,
        FIXTURE_PDF_DIR,
        vision_model=vision_model,
        figure_prompt="FIGURE",
        table_prompt="TABLES",
        figure_template="\n[figure p{page_number}: {transcription}]\n",
        table_template="\n[tables p{page_number}: {transcription}]\n",
    )

    assert sorted(prompt for prompt, _, _ in vision_model.calls) == ["FIGURE"] * 2 + ["TABLES"] * 3
    # all requests carry rendered PNG images
    assert {(image_format, magic) for _, image_format, magic in vision_model.calls} == {
        ("png", b"\x89PNG")
    }
    assert "base64" not in result
    assert re.findall(r"\[(?:figure|tables) p\d+: [^\]]*\]", result) == [
        "[figure p4: <FIGURE>]",
        "[figure p4: <FIGURE>]",
        "[tables p5: <TABLES>]",
        "[tables p6: <TABLES>]",
        "[tables p7: <TABLES>]",
    ]
    # the text of the plain reader is kept completely
    plain = read_pdf_as_markdown_via_pymupdf4llm(FIGURES_AND_TABLES_PDF, FIXTURE_PDF_DIR)
    stripped = re.sub(r"\n\[(?:figure|tables) p\d+: [^\]]*\]\n", "", result)
    assert stripped.replace("\n", "") == plain.replace("\n", "")


@pytest.mark.parametrize("answer", ["KEINE", " keine. ", "```\nKEINE\n```", "error"])
def test_read_pdf_as_markdown_with_vision_skips_empty_and_failed(answer, caplog):
    """No-content answers and failed requests insert nothing, so the plain markdown remains."""

    def answer_fn(prompt: str) -> str:
        if answer == "error":
            raise RuntimeError("server down")
        return answer

    vision_model = _FakeVisionModel(answer_fn)

    with caplog.at_level(logging.WARNING, logger="kibad_llm.preprocessing"):
        result = read_pdf_as_markdown_with_vision_via_pymupdf4llm(
            FIGURES_AND_TABLES_PDF,
            FIXTURE_PDF_DIR,
            vision_model=vision_model,
            figure_prompt="FIGURE",
            table_prompt="TABLES",
        )

    assert len(vision_model.calls) == 5
    assert result == read_pdf_as_markdown_via_pymupdf4llm(FIGURES_AND_TABLES_PDF, FIXTURE_PDF_DIR)
    num_warnings = len([r for r in caplog.records if "vision model failed" in r.message])
    assert num_warnings == (5 if answer == "error" else 0)


def test_read_pdf_as_markdown_with_vision_raise_on_error():
    """With `raise_on_error`, a failed request fails the document."""

    def answer_fn(prompt: str) -> str:
        raise RuntimeError("server down")

    with pytest.raises(RuntimeError, match="server down"):
        read_pdf_as_markdown_with_vision_via_pymupdf4llm(
            FIGURES_AND_TABLES_PDF,
            FIXTURE_PDF_DIR,
            vision_model=_FakeVisionModel(answer_fn),
            table_prompt="TABLES",
            raise_on_error=True,
        )


def test_read_pdf_as_markdown_with_vision_table_page_selection():
    """Without prompts nothing is sent; without caption pattern every page is sent."""
    vision_model = _FakeVisionModel(lambda prompt: "KEINE")
    result = read_pdf_as_markdown_with_vision_via_pymupdf4llm(
        FIGURES_AND_TABLES_PDF, FIXTURE_PDF_DIR, vision_model=vision_model
    )
    assert vision_model.calls == []
    assert result == read_pdf_as_markdown_via_pymupdf4llm(FIGURES_AND_TABLES_PDF, FIXTURE_PDF_DIR)

    read_pdf_as_markdown_with_vision_via_pymupdf4llm(
        FIGURES_AND_TABLES_PDF,
        FIXTURE_PDF_DIR,
        vision_model=vision_model,
        table_prompt="TABLES",
        table_caption_pattern=None,
    )
    with pymupdf.open(FIXTURE_PDF_DIR / FIGURES_AND_TABLES_PDF) as doc:
        assert len(vision_model.calls) == len(doc)


@pytest.mark.parametrize(
    "line, expected",
    [
        ("Table 1. Species richness", True),
        ("  TABLE IV Results", True),
        ("Tab. 2: Standorte", True),
        ("Tabelle S3 Artenliste", True),
        ("The table 1 shows", False),
        ("Tables are listed below", False),
    ],
)
def test_default_table_caption_pattern(line, expected):
    """The default pattern matches captions at the start of a line only."""
    regex = re.compile(DEFAULT_TABLE_CAPTION_PATTERN, re.IGNORECASE | re.MULTILINE)
    assert bool(regex.search(f"some text\n{line}\nmore text")) is expected
