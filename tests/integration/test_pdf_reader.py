"""Integration tests for the PDF reader configs in `configs/pdf_reader/`."""

from hydra.core.global_hydra import GlobalHydra
from hydra.utils import instantiate
import pytest

from kibad_llm.config import PROJ_ROOT
from kibad_llm.llms.vision import OpenAICompatibleVisionModel
from tests.conftest import cfg_global


@pytest.fixture
def pdf_reader_vision(tmp_path):
    """The instantiated `pdf_reader=pymupdf4llm_vision` config.

    Yields:
        The partial reader function.
    """
    cfg = cfg_global(
        overrides=["pdf_directory=unused", "pdf_reader=pymupdf4llm_vision"], out_dir=tmp_path
    )
    yield instantiate(cfg.pdf_reader, _convert_="all")
    GlobalHydra.instance().clear()


def test_pymupdf4llm_vision(pdf_reader_vision, monkeypatch):
    """The config uses the Qwen4 vision model and inserts transcriptions via its templates."""
    vision_model = pdf_reader_vision.keywords["vision_model"]
    assert isinstance(vision_model, OpenAICompatibleVisionModel)
    assert vision_model.model == "Qwen/Qwen4-35B-A3B-FP8"

    prompts = []

    def describe(image: bytes, prompt: str, *, image_format: str = "png") -> str:
        prompts.append(prompt)
        if prompt == pdf_reader_vision.keywords["table_prompt"]:
            return "| Art | Anzahl |\n| --- | --- |\n| Carabus | 3 |"
        return "KEINE"

    monkeypatch.setattr(vision_model, "describe", describe)

    result = pdf_reader_vision(
        file_name="BBDCY7DW.pdf", base_path=PROJ_ROOT / "tests" / "fixtures" / "pdfs"
    )

    # two figures and three pages with table captions
    assert len(prompts) == 5
    assert result.count("automatisch aus dem Seitenbild transkribiert") == 3
    assert "**[Tabellen auf Seite 5, automatisch aus dem Seitenbild transkribiert]**" in result
    assert result.count("| Carabus | 3 |") == 3
    assert "automatisch aus dem Bild beschrieben" not in result
