"""Content-addressed store for the Markdown texts that predictions were made on.

Every prediction row contains a `text_hash` (the SHA-256 of the exact Markdown passed to the extractor, encoded as
UTF-8). The store keeps each text exactly once as `<text_store_dir>/<text_hash>.md`, so a prediction can always be
paired with the text it was made on, even if the PDF conversion has changed since: a changed conversion yields a new
hash and thus a new file, while the file of the old hash stays untouched.

`kibad_llm.predict` fills the store (see `text_store_dir` in `configs/predict.yaml`).

Attributes:
    TEXT_FILE_SUFFIX: File suffix of the stored texts.

Functions:
    compute_text_hash: Compute the hash under which a text is stored.
    get_text_path: Get the path of a text in a store.
    write_texts: Write texts to a store, skipping the ones it already contains.
    read_text: Read a text from a store and verify its hash.
"""

from __future__ import annotations

from collections.abc import Iterable
from hashlib import sha256
import logging
from pathlib import Path
from uuid import uuid4

logger = logging.getLogger(__name__)

TEXT_FILE_SUFFIX = ".md"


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

    The file gets the default permissions (according to the umask), so that a store on shared storage is readable
    for other users. This is why `tempfile` is not used: it restricts files to their owner.

    Args:
        path: Target path. Its parent directory has to exist.
        data: Content to write.
    """
    tmp_path = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with tmp_path.open("xb") as f:
            f.write(data)
        tmp_path.replace(path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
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
