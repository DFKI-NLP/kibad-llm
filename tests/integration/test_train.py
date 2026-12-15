"""Integration tests for `kibad_llm.train` with the real Hydra configs (configs/train.yaml)."""

import json
import math
from pathlib import Path
import shutil

from hydra.core.global_hydra import GlobalHydra
from hydra.utils import instantiate
from omegaconf import OmegaConf
import pytest

from kibad_llm.config import PROJ_ROOT
from kibad_llm.train import build_prompt, train
from tests.conftest import cfg_global

PDF_DIR = PROJ_ROOT / "tests" / "fixtures" / "pdfs"
MARKDOWN_FILE = PROJ_ROOT / "tests" / "fixtures" / "markdown" / "25ABQZIH.pdf.json"


@pytest.fixture
def clear_hydra():
    yield
    GlobalHydra.instance().clear()


def test_training_prompt_matches_prediction_prompt(tmp_path, clear_hydra, monkeypatch):
    """Training examples use the same trimming and prompt as the LoRA prediction experiment."""
    monkeypatch.setenv("VLLM_DOWNLOAD_DIR", str(tmp_path))
    cfg_train = cfg_global(
        config_name="train.yaml", out_dir=tmp_path, overrides=["train_pdf_directory=unused"]
    )
    GlobalHydra.instance().clear()
    cfg_predict = cfg_global(
        config_name="predict.yaml",
        out_dir=tmp_path,
        overrides=[
            "pdf_directory=unused",
            "experiment/predict=faktencheck_core_fields_schema_trimmed",
            "extractor/llm=qwen3_30b_instruct_lora_in_process",
            "extractor.llm.lora_request.lora_path=unused",
        ],
    )

    assert cfg_train.text_trimmer == cfg_predict.text_trimmer
    assert cfg_train.base_model == cfg_predict.extractor.llm.model
    assert cfg_train.lora.r <= cfg_predict.extractor.llm.vllm_kwargs.max_lora_rank

    # render the prediction prompt without an LLM
    extractor_cfg = OmegaConf.to_container(cfg_predict.extractor, resolve=True)
    assert isinstance(extractor_cfg, dict)
    extractor_cfg.update(
        llm=None, return_messages_formatted=True, truncate_user_message_formatted=None
    )
    extractor = instantiate(extractor_cfg, _convert_="all")
    document = json.loads(MARKDOWN_FILE.read_text())["text"]
    prediction_messages = extractor(document, "25ABQZIH.pdf").messages_formatted

    training_messages = build_prompt(
        document,
        prompt_template=OmegaConf.to_container(cfg_train.prompt_template, resolve=True),
        schema=instantiate(cfg_train.schema, _convert_="all"),
    )

    assert {m["role"]: m["content"] for m in training_messages} == prediction_messages


def test_train(tmp_path, clear_hydra, tiny_qwen3_moe_path):
    """Train a LoRA adapter for a tiny Qwen3-MoE model on CPU."""
    train_dir = tmp_path / "train_pdfs"
    val_dir = tmp_path / "val_pdfs"
    train_dir.mkdir()
    val_dir.mkdir()
    for pdf in ["25ABQZIH.pdf", "7T8NZA5Q.pdf", "BBDCY7DW.pdf"]:
        shutil.copy(PDF_DIR / pdf, train_dir / pdf)
    shutil.copy(PDF_DIR / "25RIYD2C.pdf", val_dir / "25RIYD2C.pdf")

    cfg = cfg_global(
        config_name="train.yaml",
        out_dir=tmp_path,
        overrides=[
            f"train_pdf_directory={train_dir}",
            f"val_pdf_directory={val_dir}",
            "val_num_samples=null",
            f"base_model={tiny_qwen3_moe_path}",
            f"text_trimmer.tokenizer={tiny_qwen3_moe_path}",
            "text_trimmer.max_tokens=128",
            "max_sequence_tokens=16384",
            "save_prepared_data=true",
            "model.quantization_config=null",
            "model.dtype=float32",
            "model.device_map=null",
            "training_args.bf16=false",
            "training_args.use_liger_kernel=false",
            "training_args.gradient_accumulation_steps=1",
            "+training_args.max_steps=2",
            "training_args.eval_steps=1",
            "training_args.save_steps=1",
            "training_args.logging_steps=1",
        ],
    )

    result = train(cfg)

    assert result["num_train_examples"] == 3
    assert result["num_val_examples"] == 1
    assert result["sequence_length_train_max"] <= 16384
    assert math.isfinite(result["val/eval_loss"])
    assert result["best_checkpoint"] is not None

    adapter_dir = Path(result["adapter_dir_absolute"])
    assert adapter_dir == Path(cfg.adapter_dir).absolute()
    assert (adapter_dir / "adapter_model.safetensors").exists()
    adapter_config = json.loads((adapter_dir / "adapter_config.json").read_text())
    assert sorted(adapter_config["target_modules"]) == ["k_proj", "o_proj", "q_proj", "v_proj"]
    assert adapter_config["r"] == 16

    with open(adapter_dir / "train_data.jsonl") as f:
        examples = [json.loads(line) for line in f]
    assert sorted(e["file_name"] for e in examples) == sorted(p.name for p in train_dir.iterdir())
    assert all(e["text_num_chars"] < e["text_num_chars_untrimmed"] for e in examples)
    assert (adapter_dir / "val_data.jsonl").exists()
