import json
import os
from pathlib import Path

from hydra import compose, initialize
from hydra.core.global_hydra import GlobalHydra
from omegaconf import DictConfig, open_dict
import pytest

from kibad_llm.config import PROJ_ROOT


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


WRITE_FIXTURE_DATA = _env_flag(
    "WRITE_FIXTURE_DATA"
)  # set to True to create or update fixture data


def cfg_global(
    overrides=None, out_dir: str | Path | None = None, config_name="predict.yaml"
) -> DictConfig:
    with initialize(version_base="1.3", config_path="../configs"):
        cfg = compose(config_name=config_name, return_hydra_config=True, overrides=overrides)

        # set defaults for all tests
        with open_dict(cfg):
            cfg.paths.root_dir = str(PROJ_ROOT)
            # cfg.extras.print_config = False
            # cfg.extras.enforce_tags = False
            # cfg.logger = None

        if out_dir is not None:
            with open_dict(cfg):
                cfg.paths.output_dir = str(out_dir)
                cfg.paths.log_dir = str(out_dir)
                cfg.paths.save_dir = str(out_dir)

    return cfg


# this is called by each test which uses `cfg_predict` arg
# each test generates its own temporary logging path
@pytest.fixture(scope="function")
def cfg_predict(tmp_path) -> DictConfig:  # type: ignore
    cfg = cfg_global(out_dir=tmp_path)

    yield cfg

    GlobalHydra.instance().clear()


# ChatML template (as used by Qwen3) for the tiny test tokenizer
TINY_CHAT_TEMPLATE = (
    "{% for message in messages %}"
    "{{ '<|im_start|>' + message['role'] + '\n' + message['content'] + '<|im_end|>' + '\n' }}"
    "{% endfor %}"
    "{% if add_generation_prompt %}{{ '<|im_start|>assistant\n' }}{% endif %}"
)


@pytest.fixture(scope="session")
def tiny_tokenizer_path(tmp_path_factory) -> Path:
    """A tiny byte-level BPE tokenizer with a ChatML chat template, trained offline on fixture texts.

    Returns:
        Directory of the saved tokenizer (loadable via `AutoTokenizer.from_pretrained`).
    """
    from tokenizers import Tokenizer, decoders, models, pre_tokenizers, trainers
    from transformers import PreTrainedTokenizerFast

    corpus = [
        json.loads(
            (PROJ_ROOT / "tests" / "fixtures" / "markdown" / "25ABQZIH.pdf.json").read_text()
        )["text"],
        (
            PROJ_ROOT / "configs" / "extractor" / "prompt_template" / "faktencheck_core_v1.yaml"
        ).read_text(),
    ]
    tokenizer = Tokenizer(models.BPE())
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tokenizer.decoder = decoders.ByteLevel()
    special_tokens = ["<|endoftext|>", "<|im_start|>", "<|im_end|>"]
    trainer = trainers.BpeTrainer(
        vocab_size=2000,
        special_tokens=special_tokens,
        initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
    )
    tokenizer.train_from_iterator(corpus, trainer=trainer)
    hf_tokenizer = PreTrainedTokenizerFast(  # nosec B106  # special tokens, not passwords
        tokenizer_object=tokenizer,
        eos_token="<|im_end|>",
        pad_token="<|endoftext|>",
        additional_special_tokens=["<|im_start|>"],
    )
    hf_tokenizer.chat_template = TINY_CHAT_TEMPLATE
    path = tmp_path_factory.mktemp("tiny_tokenizer")
    hf_tokenizer.save_pretrained(path)
    return path


@pytest.fixture(scope="session")
def tiny_qwen3_moe_path(tmp_path_factory, tiny_tokenizer_path) -> Path:
    """A tiny, randomly initialized Qwen3-MoE model (same architecture as Qwen3-30B-A3B) with the tiny tokenizer.

    Returns:
        Directory of the saved model and tokenizer (loadable via `from_pretrained`).
    """
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        Qwen3MoeConfig,
        set_seed,
    )

    # local directory, no download from the Hugging Face Hub
    tokenizer = AutoTokenizer.from_pretrained(tiny_tokenizer_path)  # nosec B615
    config = Qwen3MoeConfig(
        vocab_size=len(tokenizer),
        hidden_size=32,
        intermediate_size=64,
        moe_intermediate_size=16,
        num_hidden_layers=2,
        num_attention_heads=2,
        num_key_value_heads=1,
        head_dim=16,
        num_experts=4,
        num_experts_per_tok=2,
        max_position_embeddings=8192,
        pad_token_id=tokenizer.pad_token_id,
        eos_token_id=tokenizer.eos_token_id,
    )
    set_seed(42)
    model = AutoModelForCausalLM.from_config(config)
    path = tmp_path_factory.mktemp("tiny_qwen3_moe")
    model.save_pretrained(path)
    tokenizer.save_pretrained(path)
    return path
