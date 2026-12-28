"""Tests for `kibad_llm.predict`."""

from collections.abc import Callable
from concurrent.futures import CancelledError, ProcessPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from functools import partial
from hashlib import sha256
import json
from multiprocessing import Barrier, Event, Value
import os
from pathlib import Path
from typing import Any
from unittest.mock import Mock

from datasets import Dataset
from datasets import config as datasets_config
from llama_index.core.base.llms.types import ChatMessage, ChatResponse
import pytest

from kibad_llm import predict as predict_module
from kibad_llm import preprocessing
from kibad_llm.dataset.compression import open_text
from kibad_llm.extractors import UnionExtractor
from kibad_llm.extractors.aggregation_utils import aggregate_majority_vote
from kibad_llm.extractors.base import SingleExtractionResult
from kibad_llm.llms.base import LLM
from kibad_llm.predict import convert_pdfs_to_markdown
from kibad_llm.preprocessing import read_pdf_as_markdown_via_pymupdf4llm
from tests.unit.test_preprocessing import _write_pdf_without_unicode_mapping


@dataclass
class _StubExtractor:
    """Provide run metadata for test callbacks, including those used in worker processes."""

    extract: Callable[[str, str], dict[str, Any]]
    backend_run_metadata: dict[str, str] = field(default_factory=dict)

    def __call__(self, text: str, text_id: str) -> dict[str, Any]:
        """Return the document prediction supplied by the test."""
        return self.extract(text, text_id)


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
    structured = {"text": "extractor output", "text_hash": "extractor hash"}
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
                _StubExtractor(lambda text, _file_name: {"structured": structured}),
            ]
        ),
    )

    result = predict_module.predict(cfg_predict)
    prediction = json.loads(Path(result["output_file_absolute"]).read_text(encoding="utf-8"))

    assert prediction["text_hash"] == sha256(markdown.encode("utf-8")).hexdigest()
    assert prediction["structured"] == structured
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
                _StubExtractor(lambda text, _file_name: {"characters": len(text)}),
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


@pytest.fixture
def prediction_cache(tmp_path, cfg_predict, monkeypatch):
    """Set up a disk-backed prediction run with its own datasets cache."""
    monkeypatch.setattr(datasets_config, "HF_DATASETS_CACHE", tmp_path / "datasets")
    (tmp_path / "paper.pdf").touch()
    cfg_predict.pdf_directory = str(tmp_path)
    cfg_predict.output_dir = str(tmp_path)
    return datasets_config.HF_DATASETS_CACHE


def test_predict_requires_backend_run_metadata(cfg_predict, prediction_cache, monkeypatch):
    """Reject an extractor without run metadata before processing its first document."""
    extract = Mock(spec_set=[], return_value={})
    monkeypatch.setattr(
        predict_module, "instantiate", Mock(side_effect=[lambda name, base_path: "text", extract])
    )

    with pytest.raises(AttributeError, match="backend_run_metadata"):
        predict_module.predict(cfg_predict)
    extract.assert_not_called()


def test_predict_isolates_overlapping_extractions(
    tmp_path, cfg_predict, prediction_cache, monkeypatch
):
    """Two overlapping runs share the Markdown cache and write independent predictions."""
    (tmp_path / "second.pdf").touch()
    results = []

    def reader(file_name, base_path):
        """Fail on a second conversion."""
        (base_path / f"{file_name}.converted").touch(exist_ok=False)
        return "shared Markdown"

    def extract_a(text, file_name):
        """Finish run B between run A's first and second writes."""
        if file_name == "second.pdf":
            (partial,) = tmp_path.glob("*/predictions.jsonl.partial")
            first = partial.read_bytes()
            assert json.loads(first)["prediction"] == "A"
            cached = set(prediction_cache.rglob("*.arrow"))
            assert cached
            results.append(predict_module.predict(cfg_predict))
            assert set(prediction_cache.rglob("*.arrow")) == cached
            assert partial.read_bytes() == first
        return {"prediction": "A"}

    monkeypatch.setattr(
        predict_module,
        "instantiate",
        Mock(
            side_effect=[
                reader,
                _StubExtractor(extract_a),
                reader,
                _StubExtractor(lambda text, file_name: {"prediction": "B"}),
            ]
        ),
    )
    results.append(predict_module.predict(cfg_predict))

    for result, expected in zip(results, ["B", "A"], strict=True):
        lines = Path(result["output_file_absolute"]).read_text().splitlines()
        assert [json.loads(line)["prediction"] for line in lines] == [expected, expected]


def _extract_once(text, file_name, *, calls):
    """Record each call exclusively and return results with different nested value types."""
    with (calls / file_name).open("x") as marker:
        marker.write(str(os.getpid()))
    populated = file_name.startswith("z")
    return SingleExtractionResult(
        character_start=0,
        character_end=len(text),
        structured={
            "species": [{"name": "Buche" if populated else None}],
            "sites": ["Köln"] if populated else [],
        },
        errors=["Missing evidence"] if populated else [],
        backend_metadata={"usage": {"tokens": 7}} if populated else None,
    )


def test_predict_mixed_results(tmp_path, cfg_predict, prediction_cache, monkeypatch):
    """Serial and parallel runs preserve the same mixed records in input order."""
    cfg_predict.output_file_name = "predictions.jsonl.gz"
    # The first half contains only nulls and empty lists in the fields populated in the second.
    names = ["a.pdf", "b.pdf", "paper.pdf", "z1.pdf", "z2.pdf", "z3.pdf"]
    for name in reversed(names):
        (tmp_path / name).touch()

    def run(num_proc):
        """Return the ordered rows after checking that every file was extracted once."""
        cfg_predict.extractor_num_proc = num_proc
        calls = tmp_path / f"calls-{num_proc}"
        calls.mkdir()
        monkeypatch.setattr(
            predict_module,
            "instantiate",
            Mock(
                side_effect=[
                    lambda name, base_path: f"# {name}",
                    _StubExtractor(partial(_extract_once, calls=calls)),
                ]
            ),
        )
        result = predict_module.predict(cfg_predict)
        output = Path(result["output_file_absolute"])
        assert list(output.parent.iterdir()) == [output]
        with open_text(output) as stream:
            rows = [json.loads(line) for line in stream]
        assert [row["file_name"] for row in rows] == names
        pids = {int((calls / name).read_text()) for name in names}
        if num_proc == 1:
            assert pids == {os.getpid()}
        else:
            assert os.getpid() not in pids
        return rows

    rows = run(1)
    assert run(2) == rows
    for row in rows[:3]:
        assert row["structured"] == {"species": [{"name": None}], "sites": []}
        assert row["errors"] == []
        assert row["backend_metadata"] is None
    for row in rows[3:]:
        assert row["structured"] == {"species": [{"name": "Buche"}], "sites": ["Köln"]}
        assert row["errors"] == ["Missing evidence"]
        assert row["backend_metadata"] == {"usage": {"tokens": 7}}


def _interrupt_extraction(text, file_name, *, calls, barrier):
    """Interrupt both workers after they have entered the extractor."""
    (calls / file_name).touch()
    if file_name in {"a.pdf", "b.pdf"}:
        barrier.wait()
        raise KeyboardInterrupt
    return {}


def test_predict_skips_queued_documents_on_interrupt(
    tmp_path, cfg_predict, prediction_cache, monkeypatch
):
    """Two interrupted workers must leave the other two documents untouched."""
    cfg_predict.extractor_num_proc = 2
    for name in ("a.pdf", "b.pdf", "c.pdf"):  # prediction_cache also creates paper.pdf
        (tmp_path / name).touch()
    calls = tmp_path / "calls"
    calls.mkdir()
    extract = _StubExtractor(
        partial(_interrupt_extraction, calls=calls, barrier=Barrier(2, timeout=30))
    )
    monkeypatch.setattr(
        predict_module, "instantiate", Mock(side_effect=[lambda name, base_path: "text", extract])
    )

    with pytest.raises(KeyboardInterrupt):
        predict_module.predict(cfg_predict)

    assert {path.name for path in calls.iterdir()} == {"a.pdf", "b.pdf"}
    assert not list(tmp_path.glob("*/predictions.jsonl"))


class _BlockingLLM(LLM):
    """Hold the first request from each worker until the parent signals cancellation."""

    def __init__(self):
        """Share the call count and synchronization primitives with both workers."""
        self.calls = Value("i", 0)
        self.started = Barrier(3, timeout=30)
        self.stop = Event()

    def call_llm_chat_with_guided_decoding(self, messages, **kwargs):
        """Count every request, including any started after cancellation."""
        with self.calls.get_lock():
            self.calls.value += 1
        if not self.stop.is_set():
            self.started.wait()
            self.stop.wait(timeout=30)
        return ChatResponse(message=ChatMessage(content="{}"))


def test_predict_stops_passes_within_active_documents():
    """A parent interrupt during the first two requests must prevent all four follow-ups."""
    llm = _BlockingLLM()
    extractor = UnionExtractor(
        aggregator=aggregate_majority_vote,
        overrides=[{}, {}, {}],
        llm=llm,
        prompt_template={"user_message": "{document}"},
        use_guided_decoding=False,
    )
    with ProcessPoolExecutor(
        max_workers=2,
        initializer=predict_module._initialize_worker,
        initargs=(extractor, llm.stop),
    ) as pool:
        futures = [
            pool.submit(predict_module._extract_in_worker, "text", name)
            for name in ("a.pdf", "b.pdf")
        ]
        llm.started.wait()
        llm.stop.set()

    assert llm.calls.value == 2
    for future in futures:
        with pytest.raises(CancelledError):
            future.result()


def test_predict_keeps_completed_rows_on_failure(
    tmp_path, cfg_predict, prediction_cache, monkeypatch
):
    """The partial file is readable during inference and survives an unexpected failure."""
    (tmp_path / "second.pdf").touch()
    cfg_predict.output_file_name = "predictions.jsonl.gz"

    def extract(text, file_name):
        """Check the first result is already flushed before the next request."""
        if file_name == "second.pdf":
            (partial,) = tmp_path.glob("*/predictions.jsonl.gz.partial")
            assert json.loads(partial.read_text())["value"] == 42
            raise RuntimeError("extraction failed")
        return {"value": 42}

    monkeypatch.setattr(
        predict_module,
        "instantiate",
        Mock(side_effect=[lambda name, base_path: "text", _StubExtractor(extract)]),
    )

    with pytest.raises(RuntimeError, match="extraction failed"):
        predict_module.predict(cfg_predict)

    (partial,) = tmp_path.glob("*/predictions.jsonl.gz.partial")
    assert json.loads(partial.read_text())["file_name"] == "paper.pdf"
    assert not list(tmp_path.glob("*/predictions.jsonl.gz"))


@pytest.mark.parametrize(
    "prediction, error",
    [
        ({"file_name": "paper.pdf"}, "Expected prediction for second.pdf, got paper.pdf"),
        ({"text": None}, "paper.pdf.*'text'"),
        ({"text_hash": "different"}, "paper.pdf.*'text_hash'"),
    ],
)
def test_predict_rejects_invalid_record(
    tmp_path, cfg_predict, prediction_cache, monkeypatch, prediction, error
):
    """Never publish predictions with a mismatched PDF name or a reserved input field."""
    (tmp_path / "second.pdf").touch()
    monkeypatch.setattr(
        predict_module,
        "instantiate",
        Mock(
            side_effect=[
                lambda name, base_path: "text",
                _StubExtractor(lambda text, name: prediction),
            ]
        ),
    )
    with pytest.raises(ValueError, match=error):
        predict_module.predict(cfg_predict)
    assert not list(tmp_path.glob("*/predictions.jsonl"))
