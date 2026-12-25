"""Unit tests for `kibad_llm.extractors.section_selection` and its use in the chunking extractors."""

import json
from typing import Any

from llama_index.core.base.llms.types import ChatMessage, ChatResponse
import pytest

from kibad_llm.extractors import (
    ChunkingExtractor,
    RepeatingExtractorWithChunking,
    SectionSelector,
)
from kibad_llm.extractors.aggregation_utils import aggregate_single_majority_vote_multi_union
from kibad_llm.extractors.section_selection import detect_sections
from kibad_llm.llms.base import LLM


def _paper(*parts: tuple[str, str], repeat: int = 10) -> str:
    """Join headings and section texts of about `30 * repeat` characters."""
    return "\n\n".join(f"{heading}\n\n{(body + ' ') * repeat}" for heading, body in parts)


PAPER = _paper(
    ("# Beech and climate", "Author names and addresses."),
    ("**Abstract**", "Mixed stands grew faster now."),
    ("**1. Introduction**", "Forests are very important."),
    ("**2. Materials and Methods**", "We measured many trees here."),
    ("2.1. Study plots", "Plots are located in Hesse."),
    ("**3. Results**", "Growth increased by a third."),
    ("**4. Discussion**", "This agrees with others too."),
    ("**5. Conclusions**", "Mixing species pays off well."),
    ("**References**", "Miller 2001, Forests, 1-20."),
)
SECTIONS = ["front", "abstract", "results", "results_and_discussion", "conclusion"]
RESULTS = ["results", "results_and_discussion"]


def _names(text: str) -> list[str]:
    """Return the names of the detected sections."""
    return [section.name for section in detect_sections(text)]


def _selector(**kwargs: Any) -> SectionSelector:
    """Create a selector for the results that accepts the short test sections."""
    options: dict[str, Any] = {"required": RESULTS, "trim": RESULTS, "min_required_chars": 100}
    return SectionSelector(SECTIONS, **{**options, **kwargs})


def test_detect_sections_covers_the_document() -> None:
    """Label adjacent spans and keep unknown headings in the preceding section."""
    sections = detect_sections(PAPER)

    assert [section.name for section in sections] == [
        "front",
        "abstract",
        "introduction",
        "methods",
        "results",
        "discussion",
        "conclusion",
        "references",
    ]
    assert sections[0].start == 0
    assert sections[-1].end == len(PAPER)
    assert all(a.end == b.start for a, b in zip(sections, sections[1:]))
    methods = PAPER[sections[3].start : sections[3].end]
    assert "Plots are located in Hesse." in methods


@pytest.mark.parametrize(
    ("heading", "expected"),
    [
        ("3 Results", "results"),
        ("## **3.** **RESULTS**", "results"),
        ("**3** | **RESULTS**", "results"),
        ("#### Results Plant biomass", "results"),
        ("III. Ergebnisse", "results"),
        ("4. Ergebnisse und Diskussion", "results_and_discussion"),
        ("Results and Discussion", "results_and_discussion"),
        ("A B S T R A C T", "abstract"),
        ("**Zusammenfassung:** Buchen wachsen in Mischung besser.", "abstract"),
        ("Material und Methoden", "methods"),
        ("Study area and methods", "methods"),
        ("Discussion and conclusions", "discussion"),
        ("Schlussfolgerungen", "conclusion"),
        ("Literatur", "references"),
        # no headings
        ("Results Plant biomass was high", "front"),
        ("results of the survey", "front"),
        ("**Results of the survey**", "front"),
        ("Summary statistics", "front"),
    ],
)
def test_detect_sections_heading_variants(heading: str, expected: str) -> None:
    """Recognize common formats without matching sentences that start with the same word."""
    assert _names(f"{heading}\n" + "Some more text. " * 20) == [expected]


def test_detect_sections_ignores_tables_of_contents() -> None:
    """Skip headings that are directly followed by the next heading."""
    contents = "Introduction 1\nIntroduction\nMethods\nResults\nDiscussion\n" + "Preface. " * 30
    assert _names(f"{contents}\n{_paper(('Methods', 'We measured many trees here.'))}")[-1] == "methods"
    assert "results" not in _names(contents)


def test_detect_sections_keeps_structured_abstracts_together() -> None:
    """Do not mistake the parts of a structured abstract for the sections of the paper."""
    text = _paper(
        ("Abstract", "This is about mixed stands."),
        ("Background", "Forests are very important."),
        ("Methods", "We measured many trees here."),
        ("Results", "Growth increased by a third."),
        ("1. Introduction", "Forests are very important."),
        ("2. Methods", "We measured many trees here."),
        ("3. Results", "Growth increased by a third."),
    )
    assert _names(text) == ["abstract", "introduction", "methods", "results"]


def test_selector_joins_the_selected_sections() -> None:
    """Keep document order and skip the other sections."""
    selection = _selector()(PAPER)

    assert selection is not None
    assert [s.name for s in selection.sections] == ["front", "abstract", "results", "conclusion"]
    for expected in ("Author names", "Mixed stands grew", "Growth increased", "Mixing species"):
        assert expected in selection.text
    for unexpected in ("Forests are very", "We measured", "Plots are", "This agrees", "Miller"):
        assert unexpected not in selection.text


def test_selection_offsets_refer_to_the_document() -> None:
    """Convert indices so that they point to the same characters."""
    selection = _selector()(PAPER)
    assert selection is not None
    text = selection.text
    for quote in ("Author names", "Growth increased", "Mixing species"):
        start = text.index(quote)
        end = start + len(quote)
        converted = slice(selection.to_document_index(start), selection.to_document_end(end))
        assert PAPER[converted] == quote


def test_selector_trims_only_the_configured_sections() -> None:
    """Shorten the results, so that the conclusion still fits."""
    complete = _selector()(PAPER)
    assert complete is not None
    max_chars = len(complete.text) - 100

    selection = _selector(max_chars=max_chars)(PAPER)

    assert selection is not None
    assert max_chars - 50 <= len(selection.text) <= max_chars
    lengths = [
        {s.name: s.end - s.start for s in current.sections} for current in (complete, selection)
    ]
    assert lengths[1].pop("results") < lengths[0].pop("results")
    assert lengths[0] == lengths[1]


@pytest.mark.parametrize(
    ("text", "kwargs"),
    [
        pytest.param("Just some text. " * 100, {}, id="no headings"),
        pytest.param(PAPER.replace("**3. Results**", ""), {}, id="no results"),
        pytest.param(PAPER, {"min_required_chars": 5000}, id="results too short"),
        pytest.param(PAPER, {"max_chars": 900}, id="results too short after trimming"),
        pytest.param(PAPER, {"max_chars": 100}, id="other sections too long"),
    ],
)
def test_selector_returns_none_if_the_results_are_missing(text: str, kwargs: Any) -> None:
    """Let the caller fall back to the document."""
    assert _selector(**kwargs)(text) is None


def test_selector_rejects_invalid_sections() -> None:
    """Report typos in the config."""
    with pytest.raises(ValueError, match="Unknown sections"):
        SectionSelector(["result"])
    with pytest.raises(ValueError, match="must only contain selected sections"):
        SectionSelector(["abstract"], required=["results"])


class QuotingLLM(LLM):
    """Quote a fixed text as evidence and record the documents."""

    def __init__(self, quote: str) -> None:
        """Store the quote."""
        self.quote = quote
        self.documents: list[str] = []

    def call_llm_chat_with_guided_decoding(self, messages, **kwargs) -> ChatResponse:
        """Return a value with evidence."""
        self.documents.append(messages[-1].content)
        content = {"x": [{"content": 1, "evidence_anchor": self.quote}]}
        return ChatResponse(message=ChatMessage(content=json.dumps(content)))


@pytest.mark.parametrize("extractor_cls", [ChunkingExtractor, RepeatingExtractorWithChunking])
@pytest.mark.parametrize("has_results", [True, False])
def test_extractors_process_the_selection(extractor_cls: Any, has_results: bool) -> None:
    """Send only the selection to the LLM, or the start of the document as a fallback."""
    text = PAPER if has_results else PAPER.replace("**3. Results**", "")
    quote = "Growth increased by a third." if has_results else "Mixed stands grew faster now."
    llm = QuotingLLM(quote)
    kwargs: dict[str, Any] = {"aggregator": aggregate_single_majority_vote_multi_union}
    if extractor_cls is RepeatingExtractorWithChunking:
        kwargs |= {"chunking_aggregator": kwargs["aggregator"], "n": 2}
    extractor = extractor_cls(
        section_selector=_selector(max_chars=2000),
        max_char_buffer=2000,
        max_chunks=1,
        return_as_list=["structured_with_metadata", "character_start", "character_end", "errors"],
        llm=llm,
        prompt_template={"user_message": "{document}"},
        use_guided_decoding=False,
        response_has_metadata=True,
        **kwargs,
    )

    result = extractor(text, "test")

    assert result["structured"] == {"x": [1]}
    assert all(errors == [] for errors in result["errors_list"])
    names = [section["name"] for section in result["selected_sections"]]
    assert names == (["front", "abstract", "results", "conclusion"] if has_results else [])
    assert all(("We measured many trees" in d) != has_results for d in llm.documents)
    # offsets refer to the complete document
    for metadata in result["structured_with_metadata_list"]:
        evidence = metadata["x"][0]
        assert text[evidence["first_evidence_start"] : evidence["first_evidence_end"]] == quote
    assert set(result["character_start_list"]) == {0}
    if has_results:
        end = result["character_end_list"][0]
        assert text[:end].rstrip().endswith("Mixing species pays off well.")


def test_output_is_unchanged_without_a_selector() -> None:
    """Add `selected_sections` only if the option is used."""
    extractor = ChunkingExtractor(
        aggregator=aggregate_single_majority_vote_multi_union,
        prompt_template={"user_message": "{document}"},
        use_guided_decoding=False,
    )
    assert set(extractor(PAPER, "test")) == {"structured"}
