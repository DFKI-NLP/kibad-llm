"""Load per-document reference data and compare selected extraction evidence to it."""

from collections.abc import Callable, Hashable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kibad_llm.dataset.csv import read_grouped_csv_records
from kibad_llm.dataset.json import read_and_preprocess
from kibad_llm.metrics.base import _convert_dict_to_tuple
from kibad_llm.utils.dictionary import flatten_to_value_lists
from kibad_llm.utils.path import strip_filename_extension

REFERENCE_FORMATS = ("faktencheck", "organism-trends")
_FAKTENCHECK_FIELDS = frozenset(
    {
        "biodiversity_level",
        "ecosystem_type.category",
        "ecosystem_type.term",
        "habitat",
        "taxa.german_name",
        "taxa.scientific_name",
        "taxa.species_group",
    }
)
_FAKTENCHECK_ROOTS = frozenset(field.partition(".")[0] for field in _FAKTENCHECK_FIELDS)
_TREND_FIELD = "organism_trends"
_TREND_SUBGROUP = "Untergruppe_RoteListen"
_TREND_COLUMNS = [
    "Hauptgruppe_RoteListen",
    _TREND_SUBGROUP,
    "Lebensraum",
    "Antwortvariable",
    "Trend",
]
_EvidencePath = tuple[str | int, ...]


@dataclass(frozen=True)
class DocumentReference:
    """Contain displayable fields and an evidence comparison for one document.

    Attributes:
        fields: Reference records in their original nested structure.
        matches: Compare a metadata-free extraction at an evidence path. Returns `None`
            when the reference format does not cover that field.
    """

    fields: dict[str, Any]
    matches: Callable[[Any, _EvidencePath], bool | None]


@dataclass(frozen=True)
class References:
    """Look up one document using the reference dataset's filename convention.

    Attributes:
        documents: References indexed by evaluation record ID.
        missing: Fallback reference for absent IDs in datasets that annotate only positives.
    """

    documents: dict[Hashable, DocumentReference]
    missing: DocumentReference | None = None

    def for_document(self, filename: str) -> DocumentReference | None:
        """Look up a reference by the filename stem used in evaluation.

        Args:
            filename: Saved prediction filename, including its extension.

        Returns:
            The document reference, the dataset's fallback for missing IDs, or `None`.
        """
        return self.documents.get(strip_filename_extension(filename), self.missing)


def _faktencheck_reference(fields: dict[str, Any]) -> DocumentReference:
    """Index the flattened fields used by the Faktencheck Core evaluation.

    Args:
        fields: One document's nested Faktencheck reference fields.

    Returns:
        The supported fields and a matcher for individual extracted values.
    """
    fields = {name: value for name, value in fields.items() if name in _FAKTENCHECK_ROOTS}
    values = flatten_to_value_lists(fields, remove_empty_values=True)

    def matches(extraction: Any, path: _EvidencePath) -> bool | None:
        """Check which reference values occur at the selected field.

        Args:
            extraction: Request extraction with metadata removed.
            path: Object keys and indices locating the evidence value.

        Returns:
            Whether the extracted value is present, or `None` for fields outside the evaluation.
        """
        name = ".".join(part for part in path if isinstance(part, str))
        if name not in _FAKTENCHECK_FIELDS:
            return None

        value = extraction
        for part in path:
            value = value[part]
        return value in values.get(name, [])

    return DocumentReference(fields, matches)


def _trend_reference(fields: dict[str, Any]) -> DocumentReference:
    """Index Organism Trends records using the evaluation's relation comparison.

    Args:
        fields: One document's trend records, keyed by extraction field.

    Returns:
        The original records and a matcher that ignores the subgroup field.
    """
    ignored = [_TREND_SUBGROUP]
    compounds = {
        _convert_dict_to_tuple(record, ignored) for record in fields.get(_TREND_FIELD, [])
    }

    def matches(extraction: Any, path: _EvidencePath) -> bool | None:
        """Check the enclosing trend relation against the reference.

        Args:
            extraction: Request extraction with metadata removed.
            path: Object keys and indices locating a value in the extraction.

        Returns:
            Whether the enclosing relation is present, or `None` for evidence outside a trend record.
        """
        if len(path) < 2 or path[0] != _TREND_FIELD or not isinstance(path[1], int):
            return None

        record = extraction[_TREND_FIELD][path[1]]
        return _convert_dict_to_tuple(record, ignored) in compounds

    return DocumentReference(fields, matches)


def load_references(path: Path, reference_format: str) -> References:
    """Load a Faktencheck Core JSONL or a Wald Organism Trends CSV reference.

    Args:
        path: Local reference file used by the corresponding evaluation dataset.
        reference_format: One of `faktencheck` or `organism-trends`.

    Returns:
        Reference records indexed by the same document IDs as in evaluation.

    Raises:
        ValueError: If the reference format is unsupported.
    """
    if reference_format == "faktencheck":
        core_rows = read_and_preprocess(path, id_key="zotitem_ptr_id")
        return References(
            {record_id: _faktencheck_reference(fields) for record_id, fields in core_rows.items()}
        )
    if reference_format == "organism-trends":
        rows = read_grouped_csv_records(str(path), output_key=_TREND_FIELD, columns=_TREND_COLUMNS)
        return References(
            {record_id: _trend_reference(fields) for record_id, fields in rows.items()},
            missing=_trend_reference({}),
        )
    raise ValueError(f"Unknown reference format: {reference_format}")
