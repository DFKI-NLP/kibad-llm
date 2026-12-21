"""Tests for `kibad_llm.text_store`."""

from hashlib import sha256

import pytest

from kibad_llm.text_store import (
    compute_text_hash,
    get_text_path,
    read_text,
    write_texts,
)

# texts with characters that would break with newline translation or a non-UTF-8 encoding
TEXT_A = "  Café\r\n\nα-diversity\n"
TEXT_B = "Second paper\n"


def test_compute_text_hash_matches_sha256_of_utf8():
    """The hash is the hex SHA-256 of the UTF-8 bytes, as documented for `text_hash`."""
    assert compute_text_hash(TEXT_A) == sha256(TEXT_A.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("text_hash", ["../escape", "A" * 64, "a" * 63, ""])
def test_get_text_path_rejects_invalid_hashes(tmp_path, text_hash):
    """Only lowercase hex SHA-256 digests are accepted, which also rules out path traversal."""
    with pytest.raises(ValueError, match="SHA-256"):
        get_text_path(tmp_path, text_hash)


def test_write_texts_roundtrip_is_byte_exact(tmp_path):
    """Stored files hold the exact UTF-8 bytes and can be read back with a verified hash."""
    store = tmp_path / "store"

    hashes = write_texts(store, [TEXT_A, TEXT_B, TEXT_A])

    assert hashes == [
        compute_text_hash(TEXT_A),
        compute_text_hash(TEXT_B),
        compute_text_hash(TEXT_A),
    ]
    assert sorted(p.name for p in store.iterdir()) == sorted({f"{h}.md" for h in hashes})
    assert get_text_path(store, hashes[0]).read_bytes() == TEXT_A.encode("utf-8")
    assert read_text(store, hashes[0]) == TEXT_A


def test_write_texts_skips_existing_files(tmp_path):
    """Texts already in the store are not rewritten."""
    (text_hash,) = write_texts(tmp_path, [TEXT_A])
    path = get_text_path(tmp_path, text_hash)
    mtime = path.stat().st_mtime_ns

    write_texts(tmp_path, [TEXT_A])

    assert path.stat().st_mtime_ns == mtime
    assert [p.name for p in tmp_path.iterdir()] == [path.name]


def test_write_texts_uses_default_permissions(tmp_path):
    """Stored files are as accessible as any other new file, so that a shared store works for all users."""
    regular_file = tmp_path / "regular"
    regular_file.touch()

    (text_hash,) = write_texts(tmp_path / "store", [TEXT_A])

    stored = get_text_path(tmp_path / "store", text_hash)
    assert stored.stat().st_mode == regular_file.stat().st_mode


def test_read_text_detects_corruption(tmp_path):
    """A stored file whose content does not match its name is reported."""
    (text_hash,) = write_texts(tmp_path, [TEXT_A])
    get_text_path(tmp_path, text_hash).write_text("modified", encoding="utf-8")

    with pytest.raises(ValueError, match="corrupted"):
        read_text(tmp_path, text_hash)
