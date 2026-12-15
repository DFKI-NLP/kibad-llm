"""Tests for `kibad_llm.document_trimming`."""

from datasets import Dataset
import pytest
from transformers import AutoTokenizer

from kibad_llm.document_trimming import (
    DocumentTrimmer,
    remove_reference_sections,
    trim_texts,
    truncate_to_max_tokens,
)


@pytest.fixture(scope="module")
def tokenizer(tiny_tokenizer_path):
    return AutoTokenizer.from_pretrained(tiny_tokenizer_path)  # nosec B615  # local directory


@pytest.mark.parametrize(
    "heading",
    [
        "## References",
        "References",
        "**References**",
        "7. Literature cited",
        "# VII. LITERATUR",
        "Literaturverzeichnis:",
    ],
)
def test_remove_reference_sections_heading_styles(heading):
    text = f"# Title\n\nSome content.\n\n{heading}\n\nMüller, A. (2020). Title. Journal.\nSmith, B. (2019).\n"

    assert remove_reference_sections(text) == "# Title\n\nSome content.\n\n"


def test_remove_reference_sections_stops_at_next_section():
    text = (
        "Content.\n"
        "## References\n"
        "Müller, A. (2020).\n"
        "## Appendix A\n"
        "Species list.\n"
        "References\n"
        "Smith, B. (2019).\n"
        "Table S1. Sites\n"
        "Site data.\n"
        "**Literatur**\n"
        "Meyer, C. (2018).\n"
        "**Kapitel 2**\n"
        "More content.\n"
    )

    assert remove_reference_sections(text) == (
        "Content.\n"
        "## Appendix A\n"
        "Species list.\n"
        "Table S1. Sites\n"
        "Site data.\n"
        "**Kapitel 2**\n"
        "More content.\n"
    )


def test_remove_reference_sections_keeps_mentions_of_references():
    text = "## Methods\nSee the references for details.\nReferences 1-3 describe the sites.\n"

    assert remove_reference_sections(text) == text


def test_truncate_to_max_tokens(tokenizer):
    text = "Die Artenvielfalt im Moor wurde untersucht. " * 50

    truncated = truncate_to_max_tokens(text, tokenizer=tokenizer, max_tokens=20)

    assert text.startswith(truncated)
    assert 0 < len(truncated) < len(text)
    num_tokens = len(tokenizer(truncated, add_special_tokens=False)["input_ids"])
    assert 18 <= num_tokens <= 20


def test_truncate_to_max_tokens_short_text(tokenizer):
    text = "Kurzer Text."

    assert truncate_to_max_tokens(text, tokenizer=tokenizer, max_tokens=100) == text


def test_truncate_to_max_tokens_does_not_depend_on_max_chars_per_token(tokenizer):
    # with max_chars_per_token=1, the first candidate has fewer than max_tokens tokens,
    # so the whole text needs to be tokenized
    text = "Die Artenvielfalt im Moor wurde untersucht. " * 50

    assert truncate_to_max_tokens(
        text, tokenizer=tokenizer, max_tokens=30, max_chars_per_token=1
    ) == truncate_to_max_tokens(text, tokenizer=tokenizer, max_tokens=30)


def test_truncate_to_max_tokens_invalid_max_tokens(tokenizer):
    with pytest.raises(ValueError, match="max_tokens must be positive"):
        truncate_to_max_tokens("text", tokenizer=tokenizer, max_tokens=0)


def test_document_trimmer(tiny_tokenizer_path):
    trimmer = DocumentTrimmer(tokenizer=str(tiny_tokenizer_path), max_tokens=10)
    text = (
        "Die Artenvielfalt im Moor wurde untersucht. " * 10 + "\n## References\nMüller (2020).\n"
    )

    trimmed = trimmer(text)

    assert text.startswith(trimmed)
    assert len(trimmer.tokenizer(trimmed, add_special_tokens=False)["input_ids"]) <= 10


def test_document_trimmer_without_truncation():
    trimmer = DocumentTrimmer(remove_references=True)
    text = "Content.\n## References\nMüller (2020).\n"

    assert trimmer(text) == "Content.\n"
    with pytest.raises(ValueError, match="No tokenizer configured"):
        _ = trimmer.tokenizer


def test_document_trimmer_requires_tokenizer_and_max_tokens():
    with pytest.raises(ValueError, match="need to be set together"):
        DocumentTrimmer(max_tokens=10)
    with pytest.raises(ValueError, match="need to be set together"):
        DocumentTrimmer(tokenizer="some/tokenizer")


def test_trim_texts():
    dataset = Dataset.from_dict(
        {"file_name": ["a.pdf", "b.pdf"], "text": ["A\n## References\nX\n", "B\n"]}
    )

    result = trim_texts(dataset, text_trimmer=DocumentTrimmer())

    assert result["text"] == ["A\n", "B\n"]
    assert result["text_num_chars_untrimmed"] == [18, 2]
    assert result["text_num_chars"] == [2, 2]
    assert result["file_name"] == ["a.pdf", "b.pdf"]


def test_trim_texts_fingerprint_depends_on_trimmer_config():
    dataset = Dataset.from_dict({"text": ["A\n## References\nX\n"]})

    with_references = trim_texts(dataset, text_trimmer=DocumentTrimmer(remove_references=False))
    without_references = trim_texts(dataset, text_trimmer=DocumentTrimmer(remove_references=True))

    assert with_references._fingerprint != without_references._fingerprint
    assert with_references["text"] == ["A\n## References\nX\n"]
    assert without_references["text"] == ["A\n"]
