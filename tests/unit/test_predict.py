"""Tests for `kibad_llm.predict`."""

from contextlib import nullcontext
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import Mock

from datasets import Dataset
import pytest

from kibad_llm import predict as predict_module
from kibad_llm import preprocessing
from kibad_llm.predict import convert_pdfs_to_markdown
from kibad_llm.preprocessing import read_pdf_as_markdown_via_pymupdf4llm
from tests.unit.test_preprocessing import _write_pdf_without_unicode_mapping


def test_convert_pdfs_to_markdown_ignores_cache_of_previous_reader(tmp_path, monkeypatch):
    """Markdown cached by an older PDF reader revision is not reused after the reader changed."""
    text = "Land use-induced changes in raised bog peats"
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    _write_pdf_without_unicode_mapping(pdf_dir / "no_unicode.pdf", text)
    # a dataset backed by cache files, like the one created in `predict`
    Dataset.from_dict({"file_name": ["no_unicode.pdf"]}).save_to_disk(tmp_path / "dataset")
    dataset = Dataset.load_from_disk(tmp_path / "dataset")
    # same as instantiating configs/pdf_reader/pymupdf4llm.yaml
    pdf_reader = partial(read_pdf_as_markdown_via_pymupdf4llm)

    # populate the cache with the previous reader revision (no CID fallback, U+FFFD output)
    monkeypatch.setattr(preprocessing, "_use_cid_for_unknown_unicode", nullcontext)
    monkeypatch.setattr(
        predict_module, "PREPROCESSING_VERSION", predict_module.PREPROCESSING_VERSION - 1
    )
    result_old = convert_pdfs_to_markdown(dataset, pdf_reader=pdf_reader, base_path=pdf_dir)
    assert preprocessing.REPLACEMENT_CHARACTER in result_old[0]["text"]
    assert len(dataset.cache_files) > 0

    # rerun with the current reader on the same (cached) dataset
    monkeypatch.undo()
    result_new = convert_pdfs_to_markdown(dataset, pdf_reader=pdf_reader, base_path=pdf_dir)
    assert result_new[0]["text"].strip() == text
    assert result_new.cache_files != result_old.cache_files


@pytest.mark.parametrize("store_text", [False, True])
def test_predict_writes_text_hash(tmp_path, cfg_predict, monkeypatch, store_text):
    """The prediction row hashes the exact input Markdown in either text storage mode."""
    markdown = "  Café\r\n\n"
    (tmp_path / "paper.pdf").touch()
    cfg_predict.pdf_directory = str(tmp_path)
    cfg_predict.output_dir = str(tmp_path)
    cfg_predict.store_text_in_predictions = store_text
    monkeypatch.setattr(
        predict_module,
        "instantiate",
        Mock(
            side_effect=[
                lambda _file_name, base_path: markdown,
                lambda text, _file_name: {"characters": len(text)},
            ]
        ),
    )

    result = predict_module.predict(cfg_predict)
    prediction = json.loads(Path(result["output_file_absolute"]).read_text(encoding="utf-8"))

    assert prediction["text_hash"] == sha256(markdown.encode("utf-8")).hexdigest()
    if store_text:
        assert prediction["text"] == markdown
    else:
        assert "text" not in prediction


@pytest.mark.parametrize("text_store", [True, False])
def test_predict_writes_text_store(tmp_path, cfg_predict, monkeypatch, text_store):
    """The input Markdown is saved in the text store under its `text_hash`, unless the store is disabled."""
    markdown = "  Café\r\n\n"
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    (pdf_dir / "paper.pdf").touch()
    cfg_predict.pdf_directory = str(pdf_dir)
    cfg_predict.output_dir = str(tmp_path / "predictions")
    cfg_predict.text_store_dir = str(tmp_path / "texts") if text_store else None
    monkeypatch.setattr(
        predict_module,
        "instantiate",
        Mock(
            side_effect=[
                lambda _file_name, base_path: markdown,
                lambda text, _file_name: {"characters": len(text)},
            ]
        ),
    )

    result = predict_module.predict(cfg_predict)
    prediction = json.loads(Path(result["output_file_absolute"]).read_text(encoding="utf-8"))

    assert prediction["text_hash"] == sha256(markdown.encode("utf-8")).hexdigest()
    stored = tmp_path / "texts" / f"{prediction['text_hash']}.md"
    if text_store:
        assert stored.read_bytes() == markdown.encode("utf-8")
    else:
        assert not (tmp_path / "texts").exists()


def test_predict_text_store_defaults_to_save_dir(cfg_predict):
    """The default text store lives in the (gitignored) save directory, next to `predictions/`."""
    assert cfg_predict.text_store_dir == f"{cfg_predict.paths.save_dir}/texts"
