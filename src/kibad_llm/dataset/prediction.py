from collections.abc import Iterable, Iterator
import json
import logging
import os
from pathlib import Path

import yaml

from kibad_llm.dataset.json import iter_jsonl, read_and_preprocess

logger = logging.getLogger(__name__)

# file name patterns of prediction files, see `output_file_name` in configs/predict.yaml (files in the results
# repository may have been compressed afterwards)
PREDICTION_FILE_GLOBS = ("*.jsonl", "*.jsonl.gz", "*.jsonl.zip")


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


def iter_prediction_files(paths: Iterable[str | Path]) -> Iterator[Path]:
    """Expand directories into the prediction files they contain.

    Args:
        paths: Prediction files or directories containing them. Directories are searched recursively
            for files matching `PREDICTION_FILE_GLOBS`.

    Yields:
        The prediction files, with the files of each directory in sorted order.
    """
    for path in map(Path, paths):
        if path.is_dir():
            files = {p for pattern in PREDICTION_FILE_GLOBS for p in path.rglob(pattern)}
            yield from sorted(files)
        else:
            yield path


def collect_text_hashes(prediction_paths: Iterable[str | Path]) -> list[str]:
    """Collect the text hashes referenced by prediction files.

    Args:
        prediction_paths: Prediction files or directories containing them, see
            [`iter_prediction_files`][..iter_prediction_files].

    Returns:
        The distinct values of the `text_hash` field, sorted. Rows without a `text_hash`
        (predictions made before it was introduced) are skipped with a warning per file.
    """
    text_hashes: set[str] = set()
    for path in iter_prediction_files(prediction_paths):
        num_missing = 0
        for row in iter_jsonl(path):
            text_hash = row.get("text_hash")
            if text_hash is None:
                num_missing += 1
            else:
                text_hashes.add(text_hash)
        if num_missing:
            logger.warning(f"{path}: {num_missing} rows without text_hash are skipped")
    return sorted(text_hashes)
