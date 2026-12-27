"""Build prediction records and load saved predictions for evaluation."""

import json
import logging
import os
from typing import Any

import yaml

from kibad_llm.dataset.json import read_and_preprocess

logger = logging.getLogger(__name__)


def build_prediction_record(
    document: dict[str, str], prediction: dict[str, Any], *, text_hash: str, store_text: bool
) -> dict[str, Any]:
    """Build one JSONL record for the prediction writer.

    Args:
        document: Input row containing the PDF's `file_name` and Markdown `text`.
        prediction: Extractor output for this document.
        text_hash: Digest of the Markdown passed to the extractor.
        store_text: Whether to include the Markdown in the record.

    Returns:
        A new dictionary with the prediction fields, filename, hash and optional text.
        The writer checks any extractor-supplied `file_name` against the expected PDF.

    Raises:
        ValueError: The extractor supplied a top-level field reserved for the input Markdown.
    """
    file_name = document["file_name"]
    for key in ("text", "text_hash"):
        if key in prediction:
            raise ValueError(
                f"Extractor result for {file_name} contains '{key}' at the top level. "
                f"This key is reserved for the input Markdown. Use 'structured.{key}' instead."
            )
    record = {"file_name": file_name, **prediction, "text_hash": text_hash}
    if store_text:
        record["text"] = document["text"]
    return record


class DictWithMetadata(dict):

    def __init__(self, *args, metadata: dict, **kwargs):
        super().__init__(*args, **kwargs)
        self._metadata = metadata

    @property
    def metadata(self) -> dict:
        return self._metadata


def load_with_metadata(
    log: str | None = None,
    file: str | None = None,
    skip_by_id: list[str] | None = None,
    **load_kwargs,
) -> dict:
    """Load a dataset from a prediction log directory, extracting metadata such as Hydra overrides
    and attach it to the dataset. If `log` is not provided, load directly from `file` (backward compatibility).

    Args:
        log: Path to the prediction log directory.
        file: Path to the dataset file.
        skip_by_id: Optional list of IDs to drop respective entries from the dataset after loading.

    Returns:
        The loaded dataset, possibly wrapped in `DictWithMetadata` if loaded from a log directory.

    Keyword Args:
        **load_kwargs (Any): Additional keyword arguments to pass to `read_and_preprocess`.
    """

    metadata = None

    if log is not None:
        if file is not None:
            raise ValueError("Specify either 'log' or 'file', not both.")

        # get job return value from json file
        job_return_value_file = os.path.join(log, "job_return_value.json")
        with open(job_return_value_file) as f:
            job_return_value = json.load(f)

        # get overrides from hydra overrides yaml file
        overrides_file = os.path.join(log, ".hydra", "overrides.yaml")
        with open(overrides_file) as f:
            overrides = yaml.safe_load(f)
        metadata = {"overrides": overrides, "job_return_value": job_return_value}

        # use output file from job return value
        file = job_return_value["output_file"]
    else:
        if file is None:
            raise ValueError("Either 'log' or 'file' must be specified.")

    dataset = read_and_preprocess(file=file, **load_kwargs)
    if skip_by_id is not None:
        skipped = set(skip_by_id) & set(dataset.keys())
        dataset = {k: v for k, v in dataset.items() if k not in skip_by_id}
        logger.warning(f"Skipped {len(skipped)} entries from loaded data: {sorted(skipped)}")
    if metadata is not None:
        dataset = DictWithMetadata(dataset, metadata=metadata)
    return dataset
