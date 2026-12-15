"""Tests for `kibad_llm.train` (data preparation, the training itself is tested in tests/integration)."""

import json

import jsonschema
import pytest
from transformers import AutoTokenizer

from kibad_llm.document_trimming import DocumentTrimmer
from kibad_llm.schema.types import EcosystemStudyFeaturesCoreFields
from kibad_llm.train import (
    _check_sequence_lengths,
    _is_empty_target,
    build_prompt,
    compute_sequence_lengths,
    list_pdf_file_names,
    prepare_sft_dataset,
    reference_to_target,
)

CORE_SCHEMA = EcosystemStudyFeaturesCoreFields.model_json_schema(by_alias=False)
PROMPT_TEMPLATE = {
    "system_message": "Extrahiere nach Schema:\n{schema_description}",
    "user_message": "Document:\n{document}",
}
# shaped like an entry of data/interim/faktencheck-db/faktencheck-db-converted_2025-11-05.jsonl
DB_REFERENCE = {
    "bibtex_title": "A study",
    "biodiversity_level": None,
    "ecosystem_type": [
        {
            "category": "II Biotoptypengruppen der Binnengewässer",
            "description": "Baggerseen",
            "term": "Stehende Gewässer",
        }
    ],
    "habitat": ["Binnengewässer und Auen"],
    "taxa": [
        {
            "collective_term": False,
            "german_name": "Gewöhnlicher Schweinswal",
            "scientific_name": "Phocoena phocoena",
            "species_group": "Säugetiere",
        }
    ],
}
EMPTY_DB_REFERENCE = {"bibtex_title": "Empty", "habitat": None, "taxa": None}


def _fake_pdf_reader(file_name, base_path):
    return f"Text von {file_name}.\n\n## References\nMüller (2020).\n"


@pytest.fixture
def pdf_dirs(tmp_path):
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    for name in ["c.pdf", "a.pdf", "b.pdf", "notes.txt"]:
        (pdf_dir / name).touch()
    exclude_dir = tmp_path / "exclude"
    exclude_dir.mkdir()
    (exclude_dir / "b.pdf").touch()
    return pdf_dir, exclude_dir


def test_list_pdf_file_names(pdf_dirs):
    pdf_dir, exclude_dir = pdf_dirs

    assert list_pdf_file_names(pdf_dir) == ["a.pdf", "b.pdf", "c.pdf"]
    assert list_pdf_file_names(pdf_dir, exclude_pdf_directory=exclude_dir) == ["a.pdf", "c.pdf"]


def test_list_pdf_file_names_sample(pdf_dirs):
    pdf_dir, _ = pdf_dirs

    sample = list_pdf_file_names(pdf_dir, num_samples=2, seed=1)

    assert len(sample) == 2
    assert sample == sorted(sample)
    assert set(sample) <= {"a.pdf", "b.pdf", "c.pdf"}
    assert list_pdf_file_names(pdf_dir, num_samples=2, seed=1) == sample


def test_list_pdf_file_names_errors(pdf_dirs, tmp_path):
    pdf_dir, _ = pdf_dirs

    with pytest.raises(ValueError, match="Cannot sample 4 PDF files"):
        list_pdf_file_names(pdf_dir, num_samples=4)
    with pytest.raises(ValueError, match="No PDF files found"):
        list_pdf_file_names(tmp_path / "exclude", exclude_pdf_directory=tmp_path / "exclude")


def test_reference_to_target():
    target = reference_to_target(DB_REFERENCE, CORE_SCHEMA)

    assert target == {
        "habitat": ["Binnengewässer und Auen"],
        "taxa": [
            {
                "german_name": "Gewöhnlicher Schweinswal",
                "scientific_name": "Phocoena phocoena",
                "species_group": "Säugetiere",
            }
        ],
        "biodiversity_level": [],
        "ecosystem_type": [
            {"category": "II Biotoptypengruppen der Binnengewässer", "term": "Stehende Gewässer"}
        ],
    }
    assert list(target) == list(CORE_SCHEMA["properties"])


def test_reference_to_target_invalid():
    with pytest.raises(jsonschema.ValidationError):
        reference_to_target({"habitat": ["Mars"]}, CORE_SCHEMA)


def test_is_empty_target():
    assert _is_empty_target(reference_to_target(EMPTY_DB_REFERENCE, CORE_SCHEMA))
    assert not _is_empty_target(reference_to_target(DB_REFERENCE, CORE_SCHEMA))


def test_build_prompt():
    messages = build_prompt("Der Text.", prompt_template=PROMPT_TEMPLATE, schema=CORE_SCHEMA)

    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[0]["content"].startswith("Extrahiere nach Schema:\n")
    assert "Habitat" in messages[0]["content"] or "habitat" in messages[0]["content"]
    assert messages[1]["content"] == "Document:\nDer Text."


def test_prepare_sft_dataset(tmp_path):
    references = {"a": DB_REFERENCE, "b": EMPTY_DB_REFERENCE, "c": DB_REFERENCE}

    dataset = prepare_sft_dataset(
        ["a.pdf", "b.pdf", "c.pdf"],
        pdf_directory=tmp_path,
        references=references,
        schema=CORE_SCHEMA,
        prompt_template=PROMPT_TEMPLATE,
        pdf_reader=_fake_pdf_reader,
        text_trimmer=DocumentTrimmer(remove_references=True),
    )

    # b has an empty reference and is skipped
    assert dataset["file_name"] == ["a.pdf", "c.pdf"]
    example = dataset[0]
    assert example["prompt"][1] == {"role": "user", "content": "Document:\nText von a.pdf.\n\n"}
    assert len(example["completion"]) == 1
    assert example["completion"][0]["role"] == "assistant"
    assert json.loads(example["completion"][0]["content"]) == reference_to_target(
        DB_REFERENCE, CORE_SCHEMA
    )
    # non-ASCII characters are not escaped
    assert "Gewöhnlicher" in example["completion"][0]["content"]
    assert "text" not in dataset.column_names
    assert dataset["text_num_chars"] == [len("Text von a.pdf.\n\n"), len("Text von c.pdf.\n\n")]


def test_prepare_sft_dataset_keeps_empty_targets(tmp_path):
    dataset = prepare_sft_dataset(
        ["b.pdf"],
        pdf_directory=tmp_path,
        references={"b": EMPTY_DB_REFERENCE},
        schema=CORE_SCHEMA,
        prompt_template=PROMPT_TEMPLATE,
        pdf_reader=_fake_pdf_reader,
        skip_empty_targets=False,
    )

    assert dataset["file_name"] == ["b.pdf"]
    # without trimmer, the reference list is kept
    assert "## References" in dataset[0]["prompt"][1]["content"]


def test_prepare_sft_dataset_missing_reference(tmp_path):
    with pytest.raises(KeyError, match="No reference annotations for 1 PDF files"):
        prepare_sft_dataset(
            ["a.pdf", "x.pdf"],
            pdf_directory=tmp_path,
            references={"a": DB_REFERENCE},
            schema=CORE_SCHEMA,
            prompt_template=PROMPT_TEMPLATE,
            pdf_reader=_fake_pdf_reader,
        )


def test_sequence_lengths(tmp_path, tiny_tokenizer_path):
    tokenizer = AutoTokenizer.from_pretrained(tiny_tokenizer_path)  # nosec B615  # local directory
    dataset = prepare_sft_dataset(
        ["a.pdf"],
        pdf_directory=tmp_path,
        references={"a": DB_REFERENCE},
        schema=CORE_SCHEMA,
        prompt_template=PROMPT_TEMPLATE,
        pdf_reader=_fake_pdf_reader,
    )

    lengths = compute_sequence_lengths(dataset, tokenizer)

    messages = dataset[0]["prompt"] + dataset[0]["completion"]
    assert lengths == [len(tokenizer.apply_chat_template(messages, tokenize=True))]
    assert _check_sequence_lengths(dataset, tokenizer, max_tokens=lengths[0], split="train") == {
        "max": lengths[0],
        "mean": lengths[0],
    }
    with pytest.raises(ValueError, match="1 train examples have more than max_sequence_tokens"):
        _check_sequence_lengths(dataset, tokenizer, max_tokens=lengths[0] - 1, split="train")


def test_liger_kernel_supports_model(tiny_qwen3_moe_path):
    """liger-kernel (training_args.use_liger_kernel) works with the installed transformers and Qwen3-MoE.

    The trainer imports liger-kernel only when training starts, so an incompatible version (e.g. one
    requiring a newer transformers than vllm allows) would otherwise only fail on the cluster. Applying the
    kernels only patches the model, so this works without a GPU.
    """
    from liger_kernel.transformers import _apply_liger_kernel_to_instance
    from transformers import AutoModelForCausalLM

    model = AutoModelForCausalLM.from_pretrained(
        tiny_qwen3_moe_path
    )  # nosec B615  # local directory

    _apply_liger_kernel_to_instance(model=model)

    assert model.forward.__func__.__module__ == "liger_kernel.transformers.model.qwen3_moe"
