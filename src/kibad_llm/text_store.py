"""Content-addressed store for the Markdown texts that predictions were made on.

Every prediction row contains a `text_hash` (the SHA-256 of the exact Markdown passed to the extractor, encoded as
UTF-8). The store keeps each text exactly once as `<text_store_dir>/<text_hash>.md`, so a prediction can always be
paired with the text it was made on, even if the PDF conversion has changed since: a changed conversion yields a new
hash and thus a new file, while the file of the old hash stays untouched.

`kibad_llm.predict` fills the store (see `text_store_dir` in `configs/predict.yaml`). The command line interface
copies the texts referenced by prediction files into another store, e.g. the one in the results repository:

```bash
uv run -m kibad_llm.text_store copy predictions/<name> --target data/results/data/processed/texts
```

Attributes:
    TEXT_FILE_SUFFIX: File suffix of the stored texts.

Functions:
    compute_text_hash: Compute the hash under which a text is stored.
    get_text_path: Get the path of a text in a store.
    write_texts: Write texts to a store, skipping the ones it already contains.
    read_text: Read a text from a store and verify its hash.
    collect_text_hashes: Collect the text hashes referenced by prediction files.
    copy_texts: Copy the texts referenced by prediction files from one store to another.
    main: Command line interface.

Classes:
    TextResolver: Look up texts by hash in stores and in legacy files with texts.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import tempfile

from kibad_llm.dataset.compression import open_text

logger = logging.getLogger(__name__)

TEXT_FILE_SUFFIX = ".md"

# file name patterns of prediction files, see `output_file_name` in configs/predict.yaml
_PREDICTION_FILE_GLOBS = ("*.jsonl", "*.jsonl.gz")


def compute_text_hash(text: str) -> str:
    """Compute the hash under which a text is stored.

    Args:
        text: The text, e.g. the Markdown of a PDF.

    Returns:
        The lowercase hexadecimal SHA-256 digest of the UTF-8 encoded text, as saved in the `text_hash` field of
        the prediction rows.
    """
    return sha256(text.encode("utf-8")).hexdigest()


def get_text_path(store_dir: str | Path, text_hash: str) -> Path:
    """Get the path of a text in a store.

    Args:
        store_dir: Directory of the store.
        text_hash: Hash of the text, see [`compute_text_hash`][..compute_text_hash].

    Returns:
        The path the text is (or would be) stored at.

    Raises:
        ValueError: If `text_hash` is not a lowercase hexadecimal SHA-256 digest, which also prevents path
            traversal via crafted hashes.
    """
    if len(text_hash) != 64 or any(c not in "0123456789abcdef" for c in text_hash):
        raise ValueError(f"not a lowercase hexadecimal SHA-256 digest: {text_hash!r}")
    return Path(store_dir) / f"{text_hash}{TEXT_FILE_SUFFIX}"


def _write_atomically(path: Path, data: bytes) -> None:
    """Write data to a file so that concurrent readers and writers never see a partial file.

    Args:
        path: Target path. Its parent directory has to exist.
        data: Content to write.
    """
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def write_texts(store_dir: str | Path, texts: Iterable[str]) -> list[str]:
    """Write texts to a store, skipping the ones it already contains.

    The texts are written byte-exact (UTF-8, no newline translation), so that the hash of a stored text always
    equals its file name. Writes are atomic, so several runs can fill the same store in parallel.

    Args:
        store_dir: Directory of the store. Created if it does not exist.
        texts: The texts to store.

    Returns:
        The hashes of all given texts, in the same order.
    """
    store_dir = Path(store_dir)
    store_dir.mkdir(parents=True, exist_ok=True)
    text_hashes = []
    num_written = 0
    for text in texts:
        text_hash = compute_text_hash(text)
        text_hashes.append(text_hash)
        path = get_text_path(store_dir, text_hash)
        if not path.exists():
            _write_atomically(path, text.encode("utf-8"))
            num_written += 1
    logger.info(
        f"Text store {store_dir}: wrote {num_written} new of {len(text_hashes)} texts "
        f"({len(text_hashes) - num_written} already stored)"
    )
    return text_hashes


def read_text(store_dir: str | Path, text_hash: str) -> str:
    """Read a text from a store and verify its hash.

    Args:
        store_dir: Directory of the store.
        text_hash: Hash of the text.

    Returns:
        The stored text.

    Raises:
        FileNotFoundError: If the store does not contain the text.
        ValueError: If the content of the stored file does not match its hash.
    """
    text = get_text_path(store_dir, text_hash).read_bytes().decode("utf-8")
    actual_hash = compute_text_hash(text)
    if actual_hash != text_hash:
        raise ValueError(
            f"stored text {text_hash} is corrupted: its content has the hash {actual_hash}"
        )
    return text


def _iter_prediction_files(paths: Iterable[str | Path]) -> Iterable[Path]:
    """Expand directories into the prediction files they contain (recursively).

    Args:
        paths: Prediction files or directories containing them.

    Yields:
        The prediction files, directories expanded in sorted order.
    """
    for path in map(Path, paths):
        if path.is_dir():
            files = {p for pattern in _PREDICTION_FILE_GLOBS for p in path.rglob(pattern)}
            yield from sorted(files)
        else:
            yield path


def _iter_jsonl(path: Path) -> Iterable[dict]:
    """Read the rows of a (possibly compressed) JSON lines file.

    Args:
        path: The file to read.

    Yields:
        The parsed rows, skipping empty lines.
    """
    with open_text(path) as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def collect_text_hashes(prediction_paths: Iterable[str | Path]) -> list[str]:
    """Collect the text hashes referenced by prediction files.

    Args:
        prediction_paths: Prediction files or directories containing them (searched recursively for
            `*.jsonl` and `*.jsonl.gz` files).

    Returns:
        The distinct hashes, sorted. Rows without a `text_hash` (predictions made before it was introduced) are
        skipped with a warning per file.
    """
    text_hashes: set[str] = set()
    for path in _iter_prediction_files(prediction_paths):
        num_missing = 0
        for row in _iter_jsonl(path):
            text_hash = row.get("text_hash")
            if text_hash is None:
                num_missing += 1
            else:
                text_hashes.add(text_hash)
        if num_missing:
            logger.warning(f"{path}: {num_missing} rows without text_hash are skipped")
    return sorted(text_hashes)


def copy_texts(
    prediction_paths: Iterable[str | Path],
    source_dir: str | Path,
    target_dir: str | Path,
) -> list[str]:
    """Copy the texts referenced by prediction files from one store to another.

    Texts the target already contains are skipped. Each copied text is verified against its hash.

    Args:
        prediction_paths: Prediction files or directories containing them.
        source_dir: Directory of the store to copy from.
        target_dir: Directory of the store to copy to.

    Returns:
        The hashes of the texts that were copied (not counting the ones already in the target).

    Raises:
        FileNotFoundError: If a referenced text is neither in the source nor in the target store. Nothing is
            copied in this case.
    """
    text_hashes = collect_text_hashes(prediction_paths)
    to_copy = [h for h in text_hashes if not get_text_path(target_dir, h).exists()]
    missing = [h for h in to_copy if not get_text_path(source_dir, h).exists()]
    if missing:
        raise FileNotFoundError(
            f"{len(missing)} referenced texts are missing in the source store {source_dir}, "
            f"e.g. {missing[0]}. Were the predictions made with text_store_dir=null or on another machine?"
        )
    write_texts(target_dir, (read_text(source_dir, h) for h in to_copy))
    return to_copy


class TextResolver:
    """Look up texts by hash in stores and in legacy files with texts.

    Use this to pair predictions without a `text` field with the text they were made on. The stores are searched
    first, in the given order. The legacy files are JSON lines files whose rows contain a `text` field (e.g.
    predictions made with `store_text_in_predictions=true`, as in `data/processed/faktencheck` of the results
    repository); their texts are indexed by their computed hash, so they are only found if they are identical to
    the text the prediction was made on.

    Attributes:
        store_dirs: Directories of the stores to search.
        legacy_files: JSON lines files with a `text` field per row.
    """

    def __init__(
        self,
        store_dirs: Sequence[str | Path] = (),
        legacy_files: Sequence[str | Path] = (),
    ) -> None:
        """Create a resolver. Legacy files are only read on the first lookup that misses all stores.

        Args:
            store_dirs: Directories of the stores to search.
            legacy_files: JSON lines files (optionally compressed) with a `text` field per row.
        """
        self.store_dirs = [Path(d) for d in store_dirs]
        self.legacy_files = [Path(f) for f in legacy_files]
        self._legacy_index: dict[str, str] | None = None

    def _get_legacy_index(self) -> dict[str, str]:
        """Index the texts of the legacy files by their hash, reading the files once.

        Returns:
            A mapping from text hash to text.
        """
        if self._legacy_index is None:
            self._legacy_index = {}
            for path in self.legacy_files:
                for row in _iter_jsonl(path):
                    text = row.get("text")
                    if text is not None:
                        self._legacy_index[compute_text_hash(text)] = text
        return self._legacy_index

    def get(self, text_hash: str) -> str | None:
        """Get the text with the given hash.

        Args:
            text_hash: Hash of the text, e.g. the `text_hash` of a prediction row.

        Returns:
            The text, or None if it is in none of the stores and legacy files.
        """
        for store_dir in self.store_dirs:
            if get_text_path(store_dir, text_hash).exists():
                return read_text(store_dir, text_hash)
        return self._get_legacy_index().get(text_hash)


def main(argv: Sequence[str] | None = None) -> None:
    """Command line interface, see the module docstring and `--help`.

    Args:
        argv: Command line arguments, defaults to `sys.argv[1:]`.

    Raises:
        SystemExit: With a non-zero code if referenced texts are missing.
    """
    parser = argparse.ArgumentParser(
        prog="python -m kibad_llm.text_store", description=__doc__.split("\n")[0]
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    copy_parser = subparsers.add_parser(
        "copy", help="copy the texts referenced by prediction files into another store"
    )
    copy_parser.add_argument(
        "predictions",
        nargs="+",
        help="prediction files or directories containing them (searched recursively)",
    )
    copy_parser.add_argument("--target", required=True, help="directory of the store to copy to")
    copy_parser.add_argument(
        "--source",
        default="texts",
        help="directory of the store to copy from (default: %(default)s)",
    )
    args = parser.parse_args(argv)

    if args.command == "copy":
        try:
            copied = copy_texts(args.predictions, source_dir=args.source, target_dir=args.target)
        except FileNotFoundError as e:
            raise SystemExit(f"error: {e}")
        logger.info(f"Copied {len(copied)} texts to {args.target}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
