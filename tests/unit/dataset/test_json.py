"""Tests for `kibad_llm.dataset.json`."""

import gzip

from kibad_llm.dataset.json import iter_jsonl, read_and_preprocess


def test_iter_jsonl_reads_compressed_rows_and_skips_blank_lines(tmp_path):
    """Rows are parsed one at a time from a gzip-compressed file, and blank lines are ignored."""
    path = tmp_path / "rows.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write('{"id": 1, "text": "Café"}\n\n  \n{"id": 2}\n')

    assert list(iter_jsonl(path)) == [{"id": 1, "text": "Café"}, {"id": 2}]


def test_read_and_preprocess_jsonl_by_id(tmp_path):
    """JSON lines are keyed by `id_key`, which is removed from the rows."""
    path = tmp_path / "rows.jsonl"
    path.write_text('{"id": "a", "value": 1}\n\n{"id": "b", "value": 2}\n', encoding="utf-8")

    assert read_and_preprocess(path, id_key="id") == {"a": {"value": 1}, "b": {"value": 2}}
