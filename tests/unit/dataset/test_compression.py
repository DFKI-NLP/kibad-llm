"""Tests for publishing predictions in the formats consumed by evaluation."""

import shutil

import pytest

from kibad_llm.dataset.compression import open_text, publish_jsonl


@pytest.mark.parametrize(
    "suffix",
    ["", ".gz", ".bz2", ".xz", ".lzma", ".zip", ".tar", ".tar.gz", ".tar.bz2", ".tar.xz"],
)
def test_publish_jsonl(tmp_path, suffix):
    """Publishing preserves UTF-8 lines and uses the final filename for archive members."""
    output = tmp_path / f"predictions.jsonl{suffix}"
    partial = tmp_path / f"{output.name}.partial"
    rows = '{"value":"Buche"}\n{"value":"Eichhörnchen"}\n'
    partial.write_text(rows, encoding="utf-8")

    publish_jsonl(partial, output)

    assert list(tmp_path.iterdir()) == [output]
    with open_text(output, archive_member="predictions.jsonl") as stream:
        assert stream.read() == rows


def test_compression_failure_preserves_jsonl(tmp_path, monkeypatch):
    """An incomplete compressed file never replaces the recoverable plain records."""
    output = tmp_path / "predictions.jsonl.gz"
    partial = tmp_path / "predictions.jsonl.gz.partial"
    rows = b'{"value":1}\n{"value":2}\n'
    partial.write_bytes(rows)

    def interrupt(source, target):
        """Simulate a write failure after compressing one line."""
        target.write(source.readline())
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copyfileobj", interrupt)
    with pytest.raises(OSError, match="disk full"):
        publish_jsonl(partial, output)

    assert list(tmp_path.iterdir()) == [partial]
    assert partial.read_bytes() == rows
