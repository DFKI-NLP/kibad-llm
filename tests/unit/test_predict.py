"""Tests for `kibad_llm.predict`."""

from contextlib import nullcontext
from functools import partial
from hashlib import sha256
from importlib.metadata import version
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
        preprocessing, "PREPROCESSING_VERSION", preprocessing.PREPROCESSING_VERSION - 1
    )
    result_old = convert_pdfs_to_markdown(dataset, pdf_reader=pdf_reader, base_path=pdf_dir)
    assert preprocessing.REPLACEMENT_CHARACTER in result_old[0]["text"]
    assert len(dataset.cache_files) > 0

    # rerun with the current reader on the same (cached) dataset
    monkeypatch.undo()
    result_new = convert_pdfs_to_markdown(dataset, pdf_reader=pdf_reader, base_path=pdf_dir)
    assert result_new[0]["text"].strip() == text
    assert result_new.cache_files != result_old.cache_files


def _expected_preprocessing_info():
    """Return the preprocessing info expected for the installed packages."""
    return {
        "preprocessing_version": preprocessing.PREPROCESSING_VERSION,
        "pymupdf_version": version("pymupdf"),
        "pymupdf4llm_version": version("pymupdf4llm"),
    }


def test_get_preprocessing_info():
    """The preprocessing info contains the reader revision and the installed library versions."""
    assert preprocessing.get_preprocessing_info() == _expected_preprocessing_info()


def test_convert_pdfs_to_markdown_ignores_cache_of_previous_library_version(tmp_path, monkeypatch):
    """Markdown cached with another `pymupdf4llm` version is not reused after a library upgrade."""
    Dataset.from_dict({"file_name": ["paper.pdf"]}).save_to_disk(tmp_path / "dataset")
    dataset = Dataset.load_from_disk(tmp_path / "dataset")
    pdf_reader = partial(lambda file_name, base_path: "markdown")

    # populate the cache with an older pymupdf4llm version
    old_info = {**_expected_preprocessing_info(), "pymupdf4llm_version": "0.0.0"}
    monkeypatch.setattr(predict_module, "get_preprocessing_info", lambda: old_info)
    result_old = convert_pdfs_to_markdown(dataset, pdf_reader=pdf_reader, base_path=tmp_path)

    # rerun with the installed version on the same (cached) dataset
    monkeypatch.undo()
    result_new = convert_pdfs_to_markdown(dataset, pdf_reader=pdf_reader, base_path=tmp_path)

    assert result_new.cache_files != result_old.cache_files


@pytest.mark.parametrize("store_text", [False, True])
def test_predict_writes_text_hash(tmp_path, cfg_predict, monkeypatch, store_text):
    """The prediction row hashes the exact input Markdown in either text storage mode.

    It also records what produced the Markdown (reader revision and library versions), in each row and
    in the returned run metadata.
    """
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
    expected_info = _expected_preprocessing_info()
    assert {key: prediction[key] for key in expected_info} == expected_info
    assert {key: result[key] for key in expected_info} == expected_info
    if store_text:
        assert prediction["text"] == markdown
    else:
        assert "text" not in prediction
