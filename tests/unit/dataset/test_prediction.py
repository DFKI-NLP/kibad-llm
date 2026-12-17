import gzip
import json
import zipfile

from kibad_llm.dataset.prediction import (
    DictWithMetadata,
    collect_text_hashes,
    iter_prediction_files,
    load_with_metadata,
)
from kibad_llm.utils.path import strip_filename_extension
from tests import FIXTURE_DATA_ROOT


def test_load_with_metadata():
    log = FIXTURE_DATA_ROOT / "dataset" / "load_with_metadata" / "logs" / "2025-12-16_17-14-35"
    # based on configs/dataset/predictions/extraction_result.yaml
    result = load_with_metadata(
        log=str(log),
        id_key="file_name",
        process_id=strip_filename_extension,
        preprocess=lambda x: x.get("structured", None),
    )
    assert isinstance(result, dict)
    assert len(result) == 4
    assert isinstance(result, DictWithMetadata)
    assert result.metadata == {
        "job_return_value": {
            "output_file": "tests/fixtures/dataset/load_with_metadata/predictions/2025-12-16_17-14-35/2025-12-16_17-14-35_389616/predictions.jsonl",
            "time_extraction": 41.152598176000026,
            "time_pdf_conversion": 0.0015077599999813174,
        },
        "overrides": [
            "pdf_directory=tests/fixtures/pdfs",
            "+request_parameters.extra_body.seed=42",
        ],
    }

    # test falling back to file loading
    file = (
        FIXTURE_DATA_ROOT
        / "dataset"
        / "load_with_metadata"
        / "predictions"
        / "2025-12-16_17-14-35"
        / "2025-12-16_17-14-35_389616"
        / "predictions.jsonl"
    )
    # based on configs/dataset/predictions/extraction_result.yaml
    result_fallback = load_with_metadata(
        file=str(file),
        id_key="file_name",
        process_id=strip_filename_extension,
        preprocess=lambda x: x.get("structured", None),
    )
    assert isinstance(result_fallback, dict)
    assert len(result_fallback) == 4
    assert not isinstance(result_fallback, DictWithMetadata)
    assert dict(result) == result_fallback


def _write_predictions(path, rows):
    """Write prediction rows as JSON lines, compressed if the path ends with `.gz` or `.zip`.

    Args:
        path: Target file.
        rows: Rows to write.
    """
    content = "".join(json.dumps(row) + "\n" for row in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".gz":
        with gzip.open(path, "wt", encoding="utf-8") as f:
            f.write(content)
    elif path.suffix == ".zip":
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("predictions.jsonl", content)
    else:
        path.write_text(content, encoding="utf-8")


def test_iter_prediction_files_expands_directories(tmp_path):
    """Directories are searched recursively for (compressed) JSON lines files, files are passed through."""
    _write_predictions(tmp_path / "run" / "b" / "predictions.jsonl.gz", [])
    _write_predictions(tmp_path / "run" / "a" / "predictions.jsonl", [])
    _write_predictions(tmp_path / "run" / "c" / "predictions.jsonl.zip", [])
    (tmp_path / "run" / "a" / "job_return_value.json").write_text("{}", encoding="utf-8")
    single = tmp_path / "single.jsonl"

    assert list(iter_prediction_files([tmp_path / "run", single])) == [
        tmp_path / "run" / "a" / "predictions.jsonl",
        tmp_path / "run" / "b" / "predictions.jsonl.gz",
        tmp_path / "run" / "c" / "predictions.jsonl.zip",
        single,
    ]


def test_collect_text_hashes_skips_rows_without_hash(tmp_path, caplog):
    """Hashes are collected once each, and rows without a hash are skipped with a warning."""
    hash_a, hash_b, hash_c = "a" * 64, "b" * 64, "c" * 64
    _write_predictions(
        tmp_path / "run1" / "predictions.jsonl",
        [{"file_name": "x.pdf", "text_hash": hash_b}, {"file_name": "x.pdf", "text_hash": hash_a}],
    )
    _write_predictions(
        tmp_path / "run2" / "predictions.jsonl.gz",
        [{"file_name": "y.pdf", "text_hash": hash_b}, {"file_name": "z.pdf"}],
    )
    _write_predictions(
        tmp_path / "run3" / "predictions.jsonl.zip", [{"file_name": "y.pdf", "text_hash": hash_c}]
    )

    assert collect_text_hashes([tmp_path]) == [hash_a, hash_b, hash_c]
    assert "1 rows without text_hash" in caplog.text
