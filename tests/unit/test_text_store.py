"""Tests for `kibad_llm.text_store`."""

import gzip
from hashlib import sha256
import json
from pathlib import Path

import pytest

from kibad_llm.text_store import (
    TextResolver,
    collect_text_hashes,
    compute_text_hash,
    copy_texts,
    get_text_path,
    main,
    read_text,
    write_texts,
)

# texts with characters that would break with newline translation or a non-UTF-8 encoding
TEXT_A = "  Café\r\n\nα-diversity\n"
TEXT_B = "Second paper\n"


def _write_predictions(path: Path, rows: list[dict]) -> Path:
    """Write prediction rows as JSON lines, gzip-compressed if the path ends with `.gz`.

    Args:
        path: Target file.
        rows: Rows to write.

    Returns:
        The path of the written file.
    """
    content = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".gz":
        with gzip.open(path, "wt", encoding="utf-8") as f:
            f.write(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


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


def test_read_text_detects_corruption(tmp_path):
    """A stored file whose content does not match its name is reported."""
    (text_hash,) = write_texts(tmp_path, [TEXT_A])
    get_text_path(tmp_path, text_hash).write_text("modified", encoding="utf-8")

    with pytest.raises(ValueError, match="corrupted"):
        read_text(tmp_path, text_hash)


def test_collect_text_hashes_searches_directories(tmp_path, caplog):
    """Prediction files are found recursively, compressed or not, and rows without a hash are skipped."""
    hash_a, hash_b = compute_text_hash(TEXT_A), compute_text_hash(TEXT_B)
    _write_predictions(
        tmp_path / "run1" / "predictions.jsonl", [{"text_hash": hash_a}, {"text_hash": hash_a}]
    )
    _write_predictions(
        tmp_path / "run2" / "predictions.jsonl.gz", [{"text_hash": hash_b}, {"file_name": "x"}]
    )
    (tmp_path / "run2" / "job_return_value.json").write_text("{}", encoding="utf-8")

    assert collect_text_hashes([tmp_path]) == sorted([hash_a, hash_b])
    assert "1 rows without text_hash" in caplog.text


def test_copy_texts_copies_only_referenced_texts(tmp_path):
    """Only texts referenced by the predictions and not yet in the target are copied."""
    source, target = tmp_path / "source", tmp_path / "target"
    hash_a, hash_b = write_texts(source, [TEXT_A, TEXT_B])
    predictions = _write_predictions(tmp_path / "predictions.jsonl", [{"text_hash": hash_a}])

    assert copy_texts([predictions], source_dir=source, target_dir=target) == [hash_a]
    assert read_text(target, hash_a) == TEXT_A
    assert not get_text_path(target, hash_b).exists()
    # a second copy finds everything in the target already
    assert copy_texts([predictions], source_dir=source, target_dir=target) == []


def test_copy_texts_fails_without_copying_if_texts_are_missing(tmp_path):
    """Missing texts are reported before anything is written to the target."""
    source, target = tmp_path / "source", tmp_path / "target"
    (hash_a,) = write_texts(source, [TEXT_A])
    predictions = _write_predictions(
        tmp_path / "predictions.jsonl",
        [{"text_hash": hash_a}, {"text_hash": compute_text_hash(TEXT_B)}],
    )

    with pytest.raises(FileNotFoundError, match="1 referenced texts are missing"):
        copy_texts([predictions], source_dir=source, target_dir=target)
    assert not target.exists()


def test_main_copy(tmp_path):
    """The command line interface copies referenced texts."""
    source, target = tmp_path / "source", tmp_path / "target"
    (hash_a,) = write_texts(source, [TEXT_A])
    predictions = _write_predictions(tmp_path / "predictions.jsonl", [{"text_hash": hash_a}])

    main(["copy", str(predictions), "--source", str(source), "--target", str(target)])

    assert read_text(target, hash_a) == TEXT_A


def test_main_copy_exits_with_error_on_missing_texts(tmp_path):
    """The command line interface exits with an error message instead of a traceback."""
    predictions = _write_predictions(
        tmp_path / "predictions.jsonl", [{"text_hash": compute_text_hash(TEXT_A)}]
    )

    with pytest.raises(SystemExit, match="missing"):
        main(
            [
                "copy",
                str(predictions),
                "--source",
                str(tmp_path / "empty"),
                "--target",
                str(tmp_path / "t"),
            ]
        )


def test_text_resolver_prefers_stores_and_falls_back_to_legacy_files(tmp_path):
    """Stores are searched in order, then texts of legacy files by their computed hash."""
    store = tmp_path / "store"
    (hash_a,) = write_texts(store, [TEXT_A])
    legacy = _write_predictions(
        tmp_path / "legacy.jsonl.gz",
        [{"file_name": "b.pdf", "text": TEXT_B}, {"file_name": "no_text.pdf"}],
    )
    resolver = TextResolver(store_dirs=[tmp_path / "missing_store", store], legacy_files=[legacy])

    assert resolver.get(hash_a) == TEXT_A
    assert resolver.get(compute_text_hash(TEXT_B)) == TEXT_B
    assert resolver.get(compute_text_hash("unknown")) is None


def test_text_resolver_does_not_read_legacy_files_on_store_hits(tmp_path):
    """Legacy files are only read when a lookup misses all stores."""
    (hash_a,) = write_texts(tmp_path, [TEXT_A])
    resolver = TextResolver(
        store_dirs=[tmp_path], legacy_files=[tmp_path / "does_not_exist.jsonl"]
    )

    assert resolver.get(hash_a) == TEXT_A
    with pytest.raises(FileNotFoundError):
        resolver.get(compute_text_hash(TEXT_B))
