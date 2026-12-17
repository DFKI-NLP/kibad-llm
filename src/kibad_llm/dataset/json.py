from collections.abc import Callable, Hashable, Iterator
import json
import logging
from pathlib import Path

from kibad_llm.dataset.compression import open_text

logger = logging.getLogger(__name__)


def iter_jsonl(
    file: str | Path,
    encoding: str = "utf-8",
    archive_member: str | None = None,
    **kwargs,
) -> Iterator[dict]:
    """Read the rows of a JSON lines file (optionally compressed) one at a time.

    Args:
        file: Path to the JSON lines file. Compression is inferred as in
            [`read_and_preprocess`][..read_and_preprocess].
        encoding: File encoding to use when reading the file.
        archive_member: If the file is an archive, the member to extract (required for tar/zip
            with multiple files).

    Yields:
        The parsed rows, skipping blank lines.

    Keyword Args:
        **kwargs (Any): Additional keyword arguments to pass to `json.loads`.
    """
    with open_text(file, encoding=encoding, archive_member=archive_member) as f:
        for line in f:
            if line.strip():
                yield json.loads(line, **kwargs)


def read_and_preprocess(
    file: str | Path,
    id_key: str | None = None,
    encoding: str = "utf-8",
    process_id: Callable | None = None,
    preprocess: Callable | None = None,
    archive_member: str | None = None,
    **kwargs,
) -> dict[Hashable, dict]:
    """Read a dataset from a JSON (lines) file (optionally compressed) and preprocess it.

    If `id_key` is provided, the JSON file is assumed to be in JSON lines format,
    and the value corresponding to `id_key` is used as the unique identifier for
    each entry. If `id_key` is None, the entire JSON file is loaded as a single object.

    Compression inference follows pandas' documented behavior ('.gz', '.bz2', '.zip', '.xz',
    '.zst', and tar variants like '.tar.gz').

    Args:
        file: Path to the JSON or JSON lines file.
        id_key: Key in the JSON objects to use as the unique identifier.
        encoding: File encoding to use when reading the file.
        process_id: Optional function to process IDs.
        preprocess: Optional preprocessing function to apply to the dataset.
        archive_member: If the file is an archive, the member to extract (required for tar/zip
            with multiple files).

    Returns:
        The loaded and preprocessed Dataset.

    Keyword Args:
        **kwargs (Any): Additional keyword arguments to pass to `json.load` or `json.loads`.
    """

    process_id = process_id or (lambda x: x)

    logger.info(f"Loading dataset from JSON file: {file} ...")

    if id_key is None:
        with open_text(file, encoding=encoding, archive_member=archive_member) as f:
            dataset = json.load(f, **kwargs)
    else:
        dataset = {}
        for line_dict in iter_jsonl(
            file, encoding=encoding, archive_member=archive_member, **kwargs
        ):
            key = process_id(line_dict[id_key])
            del line_dict[id_key]
            dataset[key] = line_dict

    if preprocess is not None:
        logger.info(f"Apply preprocessing function to dataset: {preprocess} ...")
        dataset = {k: preprocess(v) for k, v in dataset.items()}

    return dataset
