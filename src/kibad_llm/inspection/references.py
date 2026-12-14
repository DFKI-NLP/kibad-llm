"""Load the document fields used for prediction review."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kibad_llm.dataset.csv import read_grouped_csv_records
from kibad_llm.dataset.json import read_and_preprocess
from kibad_llm.schema.types import EcosystemStudyFeaturesCoreFields
from kibad_llm.utils.path import strip_filename_extension

REFERENCE_FORMATS = ("faktencheck", "organism-trends")
_TREND_COLUMNS = [
    "Hauptgruppe_RoteListen",
    "Untergruppe_RoteListen",
    "Lebensraum",
    "Antwortvariable",
    "Trend",
]


@dataclass(frozen=True)
class References:
    """Look up reference fields using the evaluation dataset's filename convention.

    Attributes:
        documents: Nested reference fields indexed by evaluation record ID.
        missing: Fallback for datasets that annotate only positives.
    """

    documents: Mapping[str, dict[str, Any]]
    missing: dict[str, Any] | None = None

    def for_document(self, filename: str) -> dict[str, Any] | None:
        """Return reference fields, an empty reference for known negatives, or None if unknown.

        Args:
            filename: Saved prediction filename, including its extension.

        Returns:
            The reference for the filename stem or the dataset's fallback.
        """
        return self.documents.get(strip_filename_extension(filename), self.missing)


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
            {
                str(record_id): {
                    key: value
                    for key, value in fields.items()
                    if key in EcosystemStudyFeaturesCoreFields.model_fields
                }
                for record_id, fields in core_rows.items()
            }
        )
    if reference_format == "organism-trends":
        rows = read_grouped_csv_records(
            str(path), output_key="organism_trends", columns=_TREND_COLUMNS
        )
        return References(rows, missing={})
    raise ValueError(f"Unknown reference format: {reference_format}")
