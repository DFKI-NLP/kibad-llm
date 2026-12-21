"""Tests for `kibad_llm.text_store`."""

from hashlib import sha256

import pytest

from kibad_llm.text_store import compute_text_hash, write_texts

# texts with characters that would break with newline translation or a non-UTF-8 encoding
TEXT_A = "  Café\r\n\nα-diversity\n"
TEXT_B = "Second paper\n"


def test_compute_text_hash_matches_sha256_of_utf8():
    """The hash is the hex SHA-256 of the UTF-8 bytes, as documented for `text_hash`."""
    assert compute_text_hash(TEXT_A) == sha256(TEXT_A.encode("utf-8")).hexdigest()


def test_write_texts_preserves_input_order_and_exact_bytes(tmp_path):
    """Repeated inputs share one file, but each input has a hash in the returned list."""
    store = tmp_path / "store"
    texts = [TEXT_A, TEXT_B, TEXT_A]

    hashes = write_texts(store, texts)

    assert hashes == [compute_text_hash(text) for text in texts]
    assert {path.name: path.read_bytes() for path in store.iterdir()} == {
        f"{hashes[0]}.md": TEXT_A.encode("utf-8"),
        f"{hashes[1]}.md": TEXT_B.encode("utf-8"),
    }


def test_write_texts_skips_existing_files(tmp_path):
    """Texts already in the store are not rewritten."""
    (text_hash,) = write_texts(tmp_path, [TEXT_A])
    path = tmp_path / f"{text_hash}.md"
    mtime = path.stat().st_mtime_ns

    write_texts(tmp_path, [TEXT_A])

    assert path.stat().st_mtime_ns == mtime
    assert [p.name for p in tmp_path.iterdir()] == [path.name]


def test_write_texts_rejects_truncated_file(tmp_path):
    """Reusing a truncated file reports its path and leaves the file untouched."""
    (text_hash,) = write_texts(tmp_path, [TEXT_A])
    path = tmp_path / f"{text_hash}.md"
    truncated = path.read_bytes()[:-1]
    path.write_bytes(truncated)

    with pytest.raises(ValueError) as exc_info:
        write_texts(tmp_path, [TEXT_A])

    assert str(path) in str(exc_info.value)
    assert path.read_bytes() == truncated


def test_write_texts_uses_default_permissions(tmp_path):
    """Stored files are as accessible as any other new file, so that a shared store works for all users."""
    regular_file = tmp_path / "regular"
    regular_file.touch()

    (text_hash,) = write_texts(tmp_path / "store", [TEXT_A])

    stored = tmp_path / "store" / f"{text_hash}.md"
    assert stored.stat().st_mode == regular_file.stat().st_mode
