"""Tests for `kibad_llm.text_store`."""

import gzip
from hashlib import sha256
import json
from pathlib import Path

import pytest

from kibad_llm.dataset.prediction import PREDICTION_FILE_GLOBS
from kibad_llm.text_store import (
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

# The results repository checks committed texts with its own script, which does not import kibad-llm
# (kibad-llm-results: scripts/check_texts.py). Its tests use the same example, so if this changes, update that
# script and its tests (FORMAT_EXAMPLE_TEXT and FORMAT_EXAMPLE_HASH in tests/test_check_texts.py) too.
FORMAT_EXAMPLE_HASH = "1d3ccaac3ead3a754d10fec8b3cb3583c276fc942e8e6d2ff8e0945ac2a69643"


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


def test_format_matches_results_check(tmp_path):
    """The format matches what the check in kibad-llm-results expects, see `FORMAT_EXAMPLE_HASH`.

    The check finds the prediction files by these patterns, reads `text_hash` from each row (see
    `test_predict_writes_text_hash`) and requires `texts/<text_hash>.md` with the SHA-256 of its bytes as name.
    """
    (text_hash,) = write_texts(tmp_path / "texts", [TEXT_A])

    assert text_hash == FORMAT_EXAMPLE_HASH
    path = get_text_path(tmp_path / "texts", text_hash)
    assert path.relative_to(tmp_path).as_posix() == f"texts/{FORMAT_EXAMPLE_HASH}.md"
    assert sha256(path.read_bytes()).hexdigest() == FORMAT_EXAMPLE_HASH
    assert PREDICTION_FILE_GLOBS == ("*.jsonl", "*.jsonl.gz", "*.jsonl.zip")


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


def test_copy_texts_copies_only_given_texts(tmp_path):
    """Only the given texts that are not yet in the target are copied, each hash once."""
    source, target = tmp_path / "source", tmp_path / "target"
    hash_a, hash_b = write_texts(source, [TEXT_A, TEXT_B])

    assert copy_texts([hash_a, hash_a], source_dir=source, target_dir=target) == [hash_a]
    assert read_text(target, hash_a) == TEXT_A
    assert not get_text_path(target, hash_b).exists()
    # a second copy finds everything in the target already
    assert copy_texts([hash_a], source_dir=source, target_dir=target) == []


def test_copy_texts_does_not_need_the_source_for_texts_in_the_target(tmp_path):
    """After a copy, the source can be removed: texts already in the target are not required there."""
    source, target = tmp_path / "source", tmp_path / "target"
    (hash_a,) = write_texts(source, [TEXT_A])
    copy_texts([hash_a], source_dir=source, target_dir=target)
    get_text_path(source, hash_a).unlink()

    assert copy_texts([hash_a], source_dir=source, target_dir=target) == []
    assert read_text(target, hash_a) == TEXT_A


def test_copy_texts_fails_without_copying_if_texts_are_missing(tmp_path):
    """Texts missing in both stores are reported before anything is written to the target."""
    source, target = tmp_path / "source", tmp_path / "target"
    (hash_a,) = write_texts(source, [TEXT_A])

    with pytest.raises(FileNotFoundError, match="1 texts are missing in both"):
        copy_texts([hash_a, compute_text_hash(TEXT_B)], source_dir=source, target_dir=target)
    assert not target.exists()


def test_main_copy(tmp_path):
    """The command line interface copies the texts referenced by the given prediction directory."""
    source, target = tmp_path / "source", tmp_path / "target"
    hash_a, hash_b = write_texts(source, [TEXT_A, TEXT_B])
    _write_predictions(
        tmp_path / "predictions" / "run1" / "predictions.jsonl.gz", [{"text_hash": hash_a}]
    )

    main(["copy", str(tmp_path / "predictions"), "--source", str(source), "--target", str(target)])

    assert read_text(target, hash_a) == TEXT_A
    assert not get_text_path(target, hash_b).exists()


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
