"""Selection of the most relevant sections of a paper as input for the extraction.

Classes:
    TextSection: A labelled span of a document.
    TextSelection: Selected spans of a document, joined to a shorter text.
    SectionSelector: Selects sections by their headings, if these can be detected.

Functions:
    detect_sections: Split the Markdown of a paper into labelled sections.
"""

from __future__ import annotations

from collections.abc import Sequence
import dataclasses
import re
from typing import Any

FRONT = "front"
ABSTRACT = "abstract"
INTRODUCTION = "introduction"
METHODS = "methods"
RESULTS = "results"
RESULTS_AND_DISCUSSION = "results_and_discussion"
DISCUSSION = "discussion"
CONCLUSION = "conclusion"
REFERENCES = "references"
BACK_MATTER = "back_matter"

_AND = r"\s*(?:,|and|und|&)\s*"
_METHODS_NOUN = (
    r"(?:materials?|methods?|methoden|methodik|methodology|study (?:area|sites?|region)"
    r"|untersuchungsgebiete?|experimental (?:design|section|procedures?)|site description|data)"
)
# Checked in this order. "background" may also be part of a structured abstract, see detect_sections.
_HEADINGS: dict[str, str] = {
    RESULTS_AND_DISCUSSION: rf"(?:results?|ergebnisse){_AND}(?:discussions?|diskussion)",
    ABSTRACT: r"(?:abstract|(?:executive )?summary|zusammenfassung|kurzfassung)",
    INTRODUCTION: r"(?:(?:general )?introduction|einleitung|einführung|background|hintergrund)",
    METHODS: rf"{_METHODS_NOUN}(?:{_AND}{_METHODS_NOUN})*",
    RESULTS: r"(?:results?|ergebnisse|findings)",
    DISCUSSION: rf"(?:general )?(?:discussions?|diskussion)(?:{_AND}(?:conclusions?|outlook|schlussfolgerung(?:en)?|ausblick))?",
    CONCLUSION: rf"(?:conclusions?(?:{_AND}\w+(?: \w+)?)?|concluding remarks|schlussfolgerung(?:en)?|fazit)",
    REFERENCES: r"(?:references?(?: cited)?|literature(?: cited)?|literatur(?:verzeichnis)?|bibliography|quellen)",
    BACK_MATTER: (
        r"(?:acknowledge?ments?|danksagung|funding|author contributions?|appendix"
        r"|supporting information|supplementary (?:material|data|information)"
        r"|data (?:availability|accessibility)(?: statement)?|(?:conflicts?|declaration) of .{0,30}interests?)"
    ),
}
SECTION_NAMES = (FRONT, *_HEADINGS)
_HEADING_ONLY = {k: re.compile(v, re.IGNORECASE) for k, v in _HEADINGS.items()}
# A heading that shares its line with the first subheading, e.g. "#### Results 3.1 Plant biomass".
_HEADING_WITH_SUBHEADING = {
    k: re.compile(rf"(?i:{v})[.:]?\s+(?:\d|[A-ZÄÖÜ])") for k, v in _HEADINGS.items()
}
_INLINE_ABSTRACT = re.compile(rf"[\s#*_]*{_HEADINGS[ABSTRACT]}[*_]*\s*[.:—–-]", re.IGNORECASE)

_MAX_HEADING_CHARS = 80
# Headings followed by less text belong to a table of contents or are page headers.
_MIN_SECTION_CHARS = 200
# A structured abstract has its own headings for methods, results, etc.
_MAX_STRUCTURED_ABSTRACT_CHARS = 6000


@dataclasses.dataclass(frozen=True)
class TextSection:
    """A labelled span of a document.

    Attributes:
        name: One of `SECTION_NAMES`.
        start: Index of the first character in the document.
        end: Index after the last character in the document.
    """

    name: str
    start: int
    end: int


def _classify_heading(line: str) -> str | None:
    """Return the section that a line introduces.

    Args:
        line: Single line of a Markdown document.

    Returns:
        The section name, or None if the line is not a known section heading.
    """
    if _INLINE_ABSTRACT.match(line):  # may be followed by the text of the abstract
        return ABSTRACT
    text = re.sub(r"[#*_|]", " ", line).strip()
    if not text or len(text) > _MAX_HEADING_CHARS:
        return None
    if re.fullmatch(r"(?:\w )+\w[.:]?", text):  # letter-spaced, e.g. "A B S T R A C T"
        text = text.replace(" ", "")
    text = re.sub(r"\s+", " ", text)
    unnumbered = re.sub(r"^(?:(?:\d+(?:\s?\.\s?\d+)*|[IVX]+)\s?[.):]?\s+|\d+\.)", "", text)
    title = unnumbered.strip(" .:–—-")
    for name, pattern in _HEADING_ONLY.items():
        if pattern.fullmatch(title):
            return name
    # accept further text only for lines that are marked as headings
    if line.lstrip().startswith(("#", "**")) or unnumbered != text:
        for name, pattern in _HEADING_WITH_SUBHEADING.items():
            if pattern.match(title):
                return name
    return None


def detect_sections(text: str) -> list[TextSection]:
    """Split the Markdown of a paper into labelled sections.

    The sections are detected by common English and German headings. Unknown headings are treated
    as subheadings of the preceding section.

    Args:
        text: Markdown document.

    Returns:
        Adjacent sections that cover the whole document. The text before the first known heading is
        labelled `front`. Without any known heading, this is the only section.
    """
    headings: list[tuple[str, int, bool]] = []
    position = 0
    for line in text.splitlines(keepends=True):
        name = _classify_heading(line)
        if name is not None:
            is_background = re.search(r"background|hintergrund", line, re.IGNORECASE) is not None
            headings.append((name, position, is_background))
        position += len(line)

    # "Background" is a part of a structured abstract if there is also a regular introduction
    if any(name == INTRODUCTION and not background for name, _, background in headings):
        headings = [h for h in headings if not (h[0] == INTRODUCTION and h[2])]

    ends = [start for _, start, _ in headings[1:]] + [len(text)]
    starts = [
        (name, start)
        for (name, start, _), end in zip(headings, ends)
        if end - start >= _MIN_SECTION_CHARS or name in (REFERENCES, BACK_MATTER)
    ]

    # treat the parts of a structured abstract as abstract
    abstract = next((start for name, start in starts if name == ABSTRACT), None)
    introduction = next((start for name, start in starts if name == INTRODUCTION), None)
    if abstract is not None and introduction is not None:
        if 0 < introduction - abstract <= _MAX_STRUCTURED_ABSTRACT_CHARS:
            starts = [
                (ABSTRACT if abstract < start < introduction else name, start)
                for name, start in starts
            ]

    sections: list[TextSection] = []
    for name, start in [(FRONT, 0), *starts]:
        if sections:
            previous = sections.pop()
            if previous.name == name:
                sections.append(previous)
                continue
            if start > previous.start:
                sections.append(dataclasses.replace(previous, end=start))
        sections.append(TextSection(name=name, start=start, end=len(text)))
    return sections


@dataclasses.dataclass(frozen=True)
class TextSelection:
    """Selected spans of a document, joined to a shorter text.

    Attributes:
        document: The complete document.
        sections: Selected spans in document order.
        separator: Text inserted between two spans that are not adjacent in the document.
    """

    document: str
    sections: tuple[TextSection, ...]
    separator: str = "\n\n"

    def _pieces(self) -> list[tuple[str, int]]:
        """Return the joined pieces, each with the document index of its first character."""
        pieces: list[tuple[str, int]] = []
        previous_end: int | None = None
        for section in self.sections:
            if previous_end is not None and section.start != previous_end:
                pieces.append((self.separator, -1))
            pieces.append((self.document[section.start : section.end], section.start))
            previous_end = section.end
        return pieces

    @property
    def text(self) -> str:
        """The joined text of the selected spans."""
        return "".join(piece for piece, _ in self._pieces())

    def to_document_index(self, index: int) -> int:
        """Convert the index of a character in `text` to its index in the document.

        Args:
            index: Index of a character in `text`.

        Returns:
            Index of the same character in `document`. Characters of a separator are assigned to
            the end of the preceding span.
        """
        offset = 0
        document_index = 0
        for piece, start in self._pieces():
            if index < offset + len(piece):
                return document_index if start < 0 else start + index - offset
            offset += len(piece)
            document_index = document_index if start < 0 else start + len(piece)
        return document_index

    def to_document_end(self, end: int) -> int:
        """Convert the exclusive end of a span in `text` to an exclusive end in the document.

        Args:
            end: Index after the last character of a span in `text`.

        Returns:
            Index after the same character in `document`.
        """
        return self.to_document_index(end - 1) + 1 if end > 0 else self.to_document_index(0)

    def convert_result_offsets(self, result: dict[str, Any]) -> None:
        """Convert the character offsets of an extraction result to offsets in the document.

        Args:
            result: Extraction result for (a chunk of) `text`. Modified in place.
        """
        result["character_start"] = self.to_document_index(result["character_start"])
        result["character_end"] = self.to_document_end(result["character_end"])

        def convert(node: Any) -> None:
            """Convert the evidence offsets in nested metadata."""
            if isinstance(node, list):
                for item in node:
                    convert(item)
            elif isinstance(node, dict):
                if isinstance(node.get("first_evidence_start"), int):
                    node["first_evidence_start"] = self.to_document_index(
                        node["first_evidence_start"]
                    )
                if isinstance(node.get("first_evidence_end"), int):
                    node["first_evidence_end"] = self.to_document_end(node["first_evidence_end"])
                for value in node.values():
                    convert(value)

        convert(result.get("structured_with_metadata"))


class SectionSelector:
    """Selects sections of a paper by their headings.

    Not every paper has headings that can be detected. The selector then returns None, so that the
    caller can fall back to the unchanged document.

    Attributes:
        sections: Names of the sections to select.
        required: Names of sections of which at least one has to be found.
        min_required_chars: Minimum total length of the required sections.
        max_chars: Maximum length of the selected text, or None for no limit.
        trim: Names of the sections that are shortened at their end if the text is too long.
    """

    def __init__(
        self,
        sections: Sequence[str],
        required: Sequence[str] = (),
        min_required_chars: int = 1000,
        max_chars: int | None = None,
        trim: Sequence[str] = (),
    ) -> None:
        """Check and store the selection settings.

        Args:
            sections: Names of the sections to select.
            required: Names of sections of which at least one has to be found.
            min_required_chars: Minimum total length of the required sections, also after trimming.
            max_chars: Maximum length of the selected text, or None for no limit.
            trim: Names of the sections that are shortened at their end if the text is too long.

        Raises:
            ValueError: If a section name is unknown, or if a required or trimmed section is not
                selected.
        """
        unknown = {*sections, *required, *trim} - set(SECTION_NAMES)
        if unknown:
            raise ValueError(f"Unknown sections {sorted(unknown)}, use {list(SECTION_NAMES)}")
        if not {*required, *trim} <= set(sections):
            raise ValueError("required and trim must only contain selected sections")
        self.sections = tuple(sections)
        self.required = tuple(required)
        self.min_required_chars = min_required_chars
        self.max_chars = max_chars
        self.trim = tuple(trim)

    def __call__(self, text: str) -> TextSelection | None:
        """Select the configured sections of a document.

        Args:
            text: Markdown document.

        Returns:
            The selection, or None if the required sections were not found or do not fit.
        """
        selected = [s for s in detect_sections(text) if s.name in self.sections]
        excess = 0
        if self.max_chars is not None:
            excess = len(TextSelection(text, tuple(selected)).text) - self.max_chars
        # shorten the last of the trimmed sections first
        for i in reversed(range(len(selected))):
            section = selected[i]
            if excess <= 0:
                break
            if section.name in self.trim:
                target = max(section.start, section.end - excess)
                # prefer the end of a paragraph among the last fifth of the remaining text
                earliest = target - (target - section.start) // 5
                paragraph = text.rfind("\n\n", earliest, target)
                end = paragraph if paragraph >= 0 else target
                excess -= section.end - end
                selected[i] = dataclasses.replace(section, end=end)
        selected = [s for s in selected if s.end > s.start]

        required_chars = sum(s.end - s.start for s in selected if s.name in self.required)
        if excess > 0 or not selected or (self.required and required_chars < self.min_required_chars):
            return None
        return TextSelection(document=text, sections=tuple(selected))
