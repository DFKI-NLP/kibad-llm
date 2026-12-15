"""Package entrypoint for LoRA fine-tuning of an LLM on the extraction task.

Builds supervised fine-tuning (SFT) examples from PDFs and reference annotations and trains a LoRA adapter
with TRL and PEFT. Each example consists of

- a prompt: the chat messages that the extractor sends at inference time, i.e. the configured
  `prompt_template` rendered with the (trimmed) document and the `schema`, and
- a completion: the reference annotation of the document, conformed to the schema and serialized as JSON.

The loss is only computed on the completion. The resulting adapter can be used for prediction with
`extractor/llm=qwen3_30b_instruct_lora_in_process` (see docs/USAGE.md), together with the same
`text_trimmer`, schema, and prompt template.

Requires the `train` dependency group: `uv run --group train -m kibad_llm.train ...`.

Attributes:
    TRAIN_VERSION: Version of the training result format.

Functions:
    list_pdf_file_names: List (a sample of) the PDF file names in a directory.
    reference_to_target: Convert a reference annotation into the JSON the model should generate.
    build_prompt: Render the chat messages for a document, as the extractor does at inference time.
    prepare_sft_dataset: Create a prompt-completion dataset from PDFs and reference annotations.
    compute_sequence_lengths: Compute the number of tokens of each prompt-completion pair.
    train: Prepare the data and train a LoRA adapter.
    main: Helper function to inject the hydra config into [`train`][.train].
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping
import json
import logging
import os
from pathlib import Path
import random
import time
from typing import TYPE_CHECKING, Any

from datasets import Dataset
from datasets.fingerprint import Hasher
import hydra
from hydra.utils import instantiate
import jsonschema
from omegaconf import DictConfig, OmegaConf

from kibad_llm.config import PROJ_ROOT, RESULT_FORMAT_VERSION_KEY
from kibad_llm.document_trimming import trim_texts
from kibad_llm.llms.base import prepare_request
from kibad_llm.predict import (
    convert_pdfs_to_markdown,
    create_file_name_dataset,
    get_git_info,
    get_run_log_dir,
)
from kibad_llm.schema.utils import conform_to_schema
from kibad_llm.utils.path import strip_filename_extension

if TYPE_CHECKING:
    from transformers import PreTrainedTokenizerBase

# This needs to be incremented when the format of the training results changes in a non-backwards-compatible way.
TRAIN_VERSION = 1

logger = logging.getLogger(__name__)


def list_pdf_file_names(
    pdf_directory: str | Path,
    *,
    exclude_pdf_directory: str | Path | None = None,
    num_samples: int | None = None,
    seed: int = 0,
) -> list[str]:
    """List (a random sample of) the PDF file names in a directory.

    Args:
        pdf_directory: Directory with the PDF files.
        exclude_pdf_directory: Optional directory whose PDF file names are excluded, e.g. to keep
            `dev-set-100` out of a validation sample taken from the dev split.
        num_samples: If set, a random sample of this many file names is returned.
        seed: Random seed for the sampling.

    Returns:
        The sorted file names.

    Raises:
        ValueError: If the directory contains no PDF files or fewer than `num_samples` (after exclusion).
    """
    file_names = sorted(p.name for p in Path(pdf_directory).glob("*.pdf"))
    if exclude_pdf_directory is not None:
        excluded = {p.name for p in Path(exclude_pdf_directory).glob("*.pdf")}
        file_names = [f for f in file_names if f not in excluded]
    if not file_names:
        raise ValueError(f"No PDF files found in {pdf_directory} (after exclusion).")
    if num_samples is not None:
        if num_samples > len(file_names):
            raise ValueError(
                f"Cannot sample {num_samples} PDF files from {pdf_directory}, only {len(file_names)} available."
            )
        # reproducible data sampling, not for security purposes
        file_names = sorted(random.Random(seed).sample(file_names, num_samples))  # nosec B311
    return file_names


def reference_to_target(reference: Mapping[str, Any], schema: Mapping[str, Any]) -> dict[str, Any]:
    """Convert a reference annotation into the JSON the model should generate for it.

    Only the fields defined in the schema are kept. The result is conformed to the schema (see
    [`conform_to_schema`][kibad_llm.schema.utils.conform_to_schema], e.g. missing lists become empty
    lists) and validated against it.

    Args:
        reference: The reference annotation of a document.
        schema: The JSON schema of the extraction target.

    Returns:
        The target object.

    Raises:
        jsonschema.ValidationError: If the conformed reference does not validate against the schema.
    """
    properties = schema.get("properties", {})
    target = conform_to_schema({key: reference.get(key) for key in properties}, schema)
    jsonschema.validate(target, schema)
    return target


def _is_empty_target(target: Mapping[str, Any]) -> bool:
    """Check whether a target has no annotations at all.

    Args:
        target: The target object.

    Returns:
        True if all fields are empty (None or empty containers).
    """
    return all(value is None or value == [] or value == {} for value in target.values())


def build_prompt(
    document: str, *, prompt_template: Mapping[str, Any], schema: dict[str, Any] | None
) -> list[dict[str, str]]:
    """Render the chat messages for a document, as the extractor does at inference time.

    This uses [`prepare_request`][kibad_llm.llms.base.prepare_request], i.e. the same rendering as
    [`extract_from_text`][kibad_llm.extractors.base.extract_from_text] without evidence or confidence
    metadata.

    Args:
        document: The (trimmed) document text.
        prompt_template: The prompt template (system/user messages and settings).
        schema: The JSON schema used in the prompt.

    Returns:
        The messages as dicts with `role` and `content` (the format expected by TRL).
    """
    request = prepare_request(prompt_template, document=document, schema=schema)
    return [
        {"role": message.role.value, "content": message.content} for message in request.messages
    ]


def prepare_sft_dataset(
    file_names: list[str],
    *,
    pdf_directory: str | Path,
    references: Mapping[Hashable, Mapping[str, Any]],
    schema: dict[str, Any],
    prompt_template: Mapping[str, Any],
    pdf_reader: Callable[..., str],
    text_trimmer: Callable[[str], str] | None = None,
    skip_empty_targets: bool = True,
    num_proc: int | None = None,
) -> Dataset:
    """Create a prompt-completion dataset from PDFs and reference annotations.

    Args:
        file_names: PDF file names. The file name without extension is the key into `references`.
        pdf_directory: Directory with the PDF files.
        references: Reference annotations, keyed by document id.
        schema: The JSON schema of the extraction target (also used in the prompt).
        prompt_template: The prompt template.
        pdf_reader: Callable that takes `file_name` and `base_path` and returns the markdown text.
        text_trimmer: Optional callable to trim the markdown, see
            [`kibad_llm.document_trimming`][kibad_llm.document_trimming].
        skip_empty_targets: Whether to skip documents whose reference has no annotations at all
            (these are more likely not annotated than truly empty).
        num_proc: Number of processes for PDF conversion and trimming.

    Returns:
        Dataset with the columns `file_name`, `prompt` (system and user message), and `completion`
            (assistant message with the target JSON), plus text length statistics if trimmed.

    Raises:
        KeyError: If there is no reference for some of the files.
    """
    missing = [f for f in file_names if strip_filename_extension(f) not in references]
    if missing:
        raise KeyError(f"No reference annotations for {len(missing)} PDF files: {missing}")

    targets: dict[str, str] = {}
    num_empty = 0
    for file_name in file_names:
        target = reference_to_target(references[strip_filename_extension(file_name)], schema)
        if skip_empty_targets and _is_empty_target(target):
            num_empty += 1
            continue
        targets[file_name] = json.dumps(target, ensure_ascii=False)
    if num_empty > 0:
        logger.warning(f"Skipping {num_empty} documents with empty reference annotations.")

    dataset = create_file_name_dataset(list(targets))
    dataset = convert_pdfs_to_markdown(
        dataset=dataset, pdf_reader=pdf_reader, base_path=Path(pdf_directory), num_proc=num_proc
    )
    if text_trimmer is not None:
        dataset = trim_texts(dataset, text_trimmer=text_trimmer, num_proc=num_proc)

    def _to_example(text: str, file_name: str) -> dict[str, Any]:
        return {
            "prompt": build_prompt(text, prompt_template=prompt_template, schema=schema),
            "completion": [{"role": "assistant", "content": targets[file_name]}],
        }

    # Building the examples is cheap, so we do not load it from cache (which would also not notice changes in
    # the prompt rendering code). The explicit fingerprint avoids that `datasets` hashes the closure, which is
    # slow and fails anyway.
    new_fingerprint = Hasher.hash(
        {
            "previous_fingerprint": dataset._fingerprint,
            "targets": targets,
            "prompt_template": prompt_template,
            "schema": schema,
        }
    )
    return dataset.map(
        _to_example,
        input_columns=["text", "file_name"],
        remove_columns=["text"],
        load_from_cache_file=False,
        new_fingerprint=new_fingerprint,
    )


def compute_sequence_lengths(dataset: Dataset, tokenizer: PreTrainedTokenizerBase) -> list[int]:
    """Compute the number of tokens of each prompt-completion pair, with the chat template applied.

    Args:
        dataset: Dataset with `prompt` and `completion` columns (lists of messages).
        tokenizer: The tokenizer of the model to train.

    Returns:
        The number of tokens per example.
    """
    return [
        len(tokenizer.apply_chat_template(prompt + completion, tokenize=True))
        for prompt, completion in zip(dataset["prompt"], dataset["completion"], strict=True)
    ]


def _check_sequence_lengths(
    dataset: Dataset, tokenizer: PreTrainedTokenizerBase, max_tokens: int | None, split: str
) -> dict[str, int]:
    """Log sequence length statistics and fail if any example is too long.

    TRL would truncate too long examples from the right, i.e. cut off (part of) the target JSON, so we
    fail instead. Shorten the documents via the `text_trimmer` if this happens.

    Args:
        dataset: The prompt-completion dataset.
        tokenizer: The tokenizer of the model to train.
        max_tokens: The maximum allowed number of tokens per example, or None to skip the check.
        split: Name of the split, for logging.

    Returns:
        Maximum and mean number of tokens.

    Raises:
        ValueError: If an example has more than `max_tokens` tokens.
    """
    lengths = compute_sequence_lengths(dataset, tokenizer)
    stats = {"max": max(lengths), "mean": round(sum(lengths) / len(lengths))}
    logger.info(f"Sequence lengths ({split}): {stats}")
    if max_tokens is not None:
        too_long = {
            f: n for f, n in zip(dataset["file_name"], lengths, strict=True) if n > max_tokens
        }
        if too_long:
            raise ValueError(
                f"{len(too_long)} {split} examples have more than max_sequence_tokens={max_tokens} tokens: "
                f"{too_long}. Reduce text_trimmer.max_tokens or increase max_sequence_tokens."
            )
    return stats


def train(cfg: DictConfig) -> dict[str, Any]:
    """Prepare the data and train a LoRA adapter.

    Args:
        cfg: OmegaConf configuration. See configs/train.yaml for details.

    Returns:
        Metadata about the training run, including the adapter directory and the final metrics.

    Raises:
        ValueError: If training and validation files overlap.

    Warns:
        UserWarning: If the git repo has uncommitted changes.
        UserWarning: If the fast_dev_run option is set.
    """
    time_start = time.time()

    run_log_dir = get_run_log_dir()
    if run_log_dir is not None:
        logger.info(f"Run log directory: {run_log_dir}")
    git_info = get_git_info()
    logger.info(f"Git commit: {git_info['commit_hash']}, branch: {git_info['branch']}")
    if git_info["is_dirty"]:
        logger.warning("Git repository has uncommitted changes!")

    train_file_names = list_pdf_file_names(cfg.train_pdf_directory)
    val_file_names: list[str] = []
    if cfg.get("val_pdf_directory") is not None:
        val_file_names = list_pdf_file_names(
            cfg.val_pdf_directory,
            exclude_pdf_directory=cfg.get("val_exclude_pdf_directory"),
            num_samples=cfg.get("val_num_samples"),
            seed=cfg.seed,
        )
    overlap = set(train_file_names) & set(val_file_names)
    if overlap:
        raise ValueError(f"Training and validation files overlap: {sorted(overlap)}")

    training_args_dict = OmegaConf.to_container(cfg.training_args, resolve=True)
    assert isinstance(training_args_dict, dict)
    if cfg.get("fast_dev_run", False):
        logger.warning(
            "fast_dev_run is set: only using two training and one validation document for a single step."
        )
        train_file_names = train_file_names[:2]
        val_file_names = val_file_names[:1]
        training_args_dict["max_steps"] = 1

    schema = instantiate(cfg.schema, _convert_="all")
    prompt_template = OmegaConf.to_container(cfg.prompt_template, resolve=True)
    assert isinstance(prompt_template, dict)
    references = instantiate(cfg.references, _convert_="all")
    pdf_reader = instantiate(cfg.pdf_reader, _convert_="all")
    text_trimmer = None
    if cfg.get("text_trimmer") is not None:
        logger.info(
            f"Text trimmer config: {OmegaConf.to_container(cfg.text_trimmer, resolve=True)}"
        )
        text_trimmer = instantiate(cfg.text_trimmer, _convert_="all")
    tokenizer = instantiate(cfg.tokenizer, _convert_="all")

    dataset_kwargs: dict[str, Any] = dict(
        references=references,
        schema=schema,
        prompt_template=prompt_template,
        pdf_reader=pdf_reader,
        text_trimmer=text_trimmer,
        skip_empty_targets=cfg.skip_empty_targets,
        num_proc=cfg.get("pdf_reader_num_proc"),
    )
    logger.info(f"Preparing {len(train_file_names)} training documents ...")
    train_dataset = prepare_sft_dataset(
        train_file_names, pdf_directory=cfg.train_pdf_directory, **dataset_kwargs
    )
    sequence_lengths = {
        "train": _check_sequence_lengths(
            train_dataset, tokenizer, cfg.get("max_sequence_tokens"), split="train"
        )
    }
    val_dataset: Dataset | None = None
    if val_file_names:
        logger.info(f"Preparing {len(val_file_names)} validation documents ...")
        val_dataset = prepare_sft_dataset(
            val_file_names, pdf_directory=cfg.val_pdf_directory, **dataset_kwargs
        )
        sequence_lengths["val"] = _check_sequence_lengths(
            val_dataset, tokenizer, cfg.get("max_sequence_tokens"), split="val"
        )

    if cfg.get("save_prepared_data", False):
        for split, split_dataset in (("train", train_dataset), ("val", val_dataset)):
            if split_dataset is not None:
                path = os.path.join(cfg.adapter_dir, f"{split}_data.jsonl")
                logger.info(f"Writing prepared {split} data to {path} ...")
                split_dataset.to_json(path, force_ascii=False)

    # Defer loading the training libraries until they are needed.
    from trl import SFTConfig, SFTTrainer

    logger.info(f"Loading model: {OmegaConf.to_container(cfg.model, resolve=True)}")
    model = instantiate(cfg.model, _convert_="all")
    peft_config = instantiate(cfg.lora, _convert_="all")
    sft_config = SFTConfig(output_dir=cfg.checkpoint_dir, seed=cfg.seed, **training_args_dict)
    trainer = SFTTrainer(
        model=model,
        args=sft_config,
        train_dataset=train_dataset,
        eval_dataset=val_dataset,
        processing_class=tokenizer,
        peft_config=peft_config,
    )

    logger.info("Training ...")
    t_start_training = time.perf_counter()
    train_output = trainer.train()
    t_delta_training = time.perf_counter() - t_start_training

    logger.info(f"Saving adapter to {cfg.adapter_dir} ...")
    trainer.save_model(cfg.adapter_dir)

    metrics: dict[str, Any] = {f"train/{k}": v for k, v in train_output.metrics.items()}
    if val_dataset is not None:
        # with load_best_model_at_end, this evaluates the best checkpoint
        metrics.update({f"val/{k}": v for k, v in trainer.evaluate().items()})

    result: dict[str, Any] = {
        RESULT_FORMAT_VERSION_KEY: TRAIN_VERSION,
        "adapter_dir": os.path.relpath(cfg.adapter_dir, start=os.getcwd()),
        "adapter_dir_absolute": os.path.abspath(cfg.adapter_dir),
        "num_train_examples": len(train_dataset),
        "num_val_examples": len(val_dataset) if val_dataset is not None else 0,
        "best_checkpoint": trainer.state.best_model_checkpoint,
        **{
            f"sequence_length_{split}_{key}": value
            for split, stats in sequence_lengths.items()
            for key, value in stats.items()
        },
        **metrics,
        "time_training": t_delta_training,
        "time_start": int(time_start),
        "time_end": int(time.time()),
        **git_info,
    }
    job_id = os.getenv("SLURM_JOB_ID")
    if job_id is not None:
        result["slurm_job_id"] = job_id
    return result


@hydra.main(version_base="1.3", config_path=str(PROJ_ROOT / "configs"), config_name="train.yaml")
def main(cfg: DictConfig) -> dict[str, Any]:
    """Helper function to inject the hydra config into [`train`][..train].

    Args:
        cfg: Training config provided through hydra.

    Returns:
        The unchanged output of [`train`][..train]
    """
    return train(cfg)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # set env var PROJECT_ROOT
    os.environ["PROJECT_ROOT"] = str(PROJ_ROOT)
    main()
