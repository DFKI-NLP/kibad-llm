"""Integration tests for the evidence-snippet experiments (predict and judge) with scripted LLMs.

The experiments are defined in configs/experiment/predict/*_evidence_snippets.yaml and
configs/experiment/evaluate/*_snippet_judge.yaml. Real model outputs need a live backend, so the LLMs are
replaced by scripted ones; the configs, prompts, schemas and reference files are the real ones.
"""

import json
from typing import Any

from datasets import Dataset
from hydra.core.global_hydra import GlobalHydra
from hydra.utils import instantiate
from llama_index.core.base.llms.types import ChatMessage, ChatResponse
from omegaconf import open_dict
import pandas as pd
import pytest

from kibad_llm.config import PROJ_ROOT
from kibad_llm.extractors.snippets import CompactText
from kibad_llm.llms.base import LLM
from tests.conftest import cfg_global

# In the fixture, this sentence is set in bold across a line break: "**THG-Emissionen aus Moorböden können nur
# durch**\n**Wiedervernässung reduziert werden.**"
ANCHOR = "THG-Emissionen aus Moorböden können nur durch Wiedervernässung reduziert werden."
# a second sentence from the same paragraph, quoted as a separate finding
SECOND_ANCHOR = "Moorböden sind v.a. in der norddeutschen Tiefebene und im Alpenvorland verbreitet"

EXPERIMENTS = {
    # predict experiment: (evaluate experiment, label field, reference file, reference id column)
    "ecosystemservice_evidence_snippets": (
        "ecosystem_service_snippet_judge",
        "ecosystem_service_trends",
        "data/interim/ecosystem_services/wald_devset_processed.csv",
    ),
    "organism_trends_evidence_snippets": (
        "organism_trends_snippet_judge",
        "organism_trends",
        "data/external/organism_trends/Referenz_Wald_korrigiert_angepasst.csv",
    ),
}


def _notes() -> dict[str, str]:
    """Return complete notes as the model would."""
    return {
        "document_language": "Deutsch",
        "study_topic": "Photovoltaik auf Moorböden",
        "study_design": "",
        "study_area": "Deutschland",
        "time_period": "",
        "organisms": "",
        "variables": "THG-Emissionen",
        "current_section": "Hintergrund",
        "open_points": "",
    }


def _finding(anchor: str) -> dict[str, Any]:
    """Return a finding marked by one anchor."""
    return {
        "section": "Hintergrund",
        "section_type": "introduction",
        "finding": f"Aussage zu: {anchor[:30]}",
        "context": "",
        "figure_or_table": "",
        "anchors": [anchor],
    }


class ScriptedExtractionLLM(LLM):
    """Answer snippet calls with findings for the anchors in the chunk, aggregation calls with one group of all
    findings, and label calls with no labels."""

    def __init__(self, label_field: str) -> None:
        """Store the label field of the task schema."""
        self.label_field = label_field
        self.calls: list[tuple[str, str]] = []

    def call_llm_chat_with_guided_decoding(self, messages, **kwargs) -> ChatResponse:
        """Return a schema-conform response for the snippet pass, the aggregation step or the label pass."""
        system, user = messages[0].content, messages[-1].content
        content: dict[str, Any]
        if "Belegstellen" in system:
            self.calls.append(("snippets", user))
            findings = [
                _finding(anchor)
                for anchor in (ANCHOR, SECOND_ANCHOR)
                if CompactText.compact(anchor) in CompactText.compact(user)
            ]
            content = {"notes": _notes(), "findings": findings}
        elif "Fasse die Textstellen zu Gruppen zusammen" in system:
            self.calls.append(("aggregation", user))
            ids = [line[3:] for line in user.splitlines() if line.startswith("## F")]
            content = {"groups": [{"finding_ids": ids, "finding": "Moorböden", "context": ""}]}
        else:
            self.calls.append(("labels", user))
            content = {self.label_field: []}
        return ChatResponse(message=ChatMessage(content=json.dumps(content)))


class AlwaysMatchJudge(LLM):
    """Rate every candidate in the prompt as a match and record the prompts."""

    def __init__(self) -> None:
        """Initialize the prompt record."""
        self.prompts: list[str] = []

    def call_llm_chat_with_guided_decoding(self, messages, **kwargs) -> ChatResponse:
        """Return a match for each candidate id found in the prompt."""
        prompt = messages[-1].content
        self.prompts.append(prompt)
        ids = [
            line.split()[-1] for line in prompt.splitlines() if line.startswith("## Textstelle ")
        ]
        judgements = [
            {
                "candidate_id": i,
                "rationale": "same",
                "verdict": "match",
                "result_agreement": "agrees",
            }
            for i in ids
        ]
        return ChatResponse(message=ChatMessage(content=json.dumps({"judgements": judgements})))


@pytest.mark.parametrize("predict_experiment", list(EXPERIMENTS))
def test_evidence_snippet_experiment(tmp_path, predict_experiment: str) -> None:
    """Run a predict experiment on a fixture document, then judge its snippets with the evaluate experiment."""
    evaluate_experiment, label_field, reference_file = EXPERIMENTS[predict_experiment]
    text = json.loads((PROJ_ROOT / "tests/fixtures/markdown/25ABQZIH.pdf.json").read_text())[
        "text"
    ]

    # --- prediction ---
    cfg = cfg_global(
        out_dir=tmp_path,
        overrides=[f"experiment/predict={predict_experiment}", "extractor/llm=dry-run"],
    )
    extractor = instantiate(cfg.extractor, _convert_="all")
    GlobalHydra.instance().clear()
    llm = ScriptedExtractionLLM(label_field)
    result = extractor(text=text, text_id="25ABQZIH.pdf", llm=llm, return_reasoning=False)

    kinds = [kind for kind, _ in llm.calls]
    assert kinds == ["snippets", "snippets", "aggregation", "labels"]
    assert "Noch keine Notizen" in llm.calls[0][1]
    assert "- Thema: Photovoltaik auf Moorböden" in llm.calls[1][1]
    assert result["errors_list"] == [[]] * 4, result["errors_list"]

    structured = result["structured"]
    assert set(structured) == {
        label_field,
        "study_notes",
        "evidence_findings",
        "evidence_findings_raw",
    }
    assert structured[label_field] == []
    raw = structured["evidence_findings_raw"]
    assert [c["id"] for c in raw] == ["F1", "F2"]
    assert [c["anchors"][0]["match"] for c in raw] == ["normalized", "exact"]
    assert "**Wiedervernässung reduziert werden.**" in raw[0]["snippets"][0]["text"]
    assert len(raw[0]["snippets"][0]["text"]) <= cfg.extractor.max_snippet_chars

    # both findings are in the same paragraph, so the merged card has one snippet covering both
    (card,) = structured["evidence_findings"]
    assert card["member_ids"] == ["F1", "F2"] and card["finding"] == "Moorböden"
    (snippet,) = card["snippets"]
    assert all(r["snippets"][0]["text"] in snippet["text"] for r in raw)
    assert snippet["text"] in llm.calls[3][1] and "## Textstelle A1" in llm.calls[3][1]

    # the result can be written as a prediction line
    prediction_file = tmp_path / "predictions.jsonl"
    Dataset.from_list([{"file_name": "25ABQZIH.pdf", **result}]).to_json(prediction_file)

    # --- judging: reuse the prediction for a document that has gold entries ---
    gold_key = str(pd.read_csv(PROJ_ROOT / reference_file, usecols=["Key"])["Key"].iloc[0])
    line = json.loads(prediction_file.read_text().splitlines()[0])
    with open(prediction_file, "a") as f:
        f.write(json.dumps({**line, "file_name": f"{gold_key}.pdf"}) + "\n")

    cfg = cfg_global(
        out_dir=tmp_path,
        config_name="evaluate.yaml",
        overrides=[
            f"experiment/evaluate={evaluate_experiment}",
            "extractor/llm@metric.llm=dry-run",
        ],
    )
    with open_dict(cfg):
        cfg.dataset.predictions.file = str(prediction_file)
        cfg.dataset.allow_missing_predictions = True
        cfg.metric.details_file = str(tmp_path / "judgements.json")
    dataset = instantiate(cfg.dataset, _convert_="all")
    judge = AlwaysMatchJudge()
    metric = instantiate(cfg.metric, _convert_="all", llm=judge)
    text_fields = list(cfg.metric.text_fields)
    GlobalHydra.instance().clear()

    for record_id, example in dataset.items():
        metric.update(
            prediction=example["prediction"], reference=example["reference"], record_id=record_id
        )
    scores: dict[str, Any] = metric.compute()

    n_gold = scores["counts"]["gold_entries"]
    assert n_gold >= 1
    assert scores["counts"]["records_without_gold"] == 1
    assert scores["strict"]["recall"] == 1.0 and scores["strict"]["precision"] == 1.0
    assert scores["result_agreement"]["agrees"] == n_gold
    assert len(judge.prompts) == n_gold
    prompt = judge.prompts[0]
    assert "# Gold-Eintrag" in prompt and "## Textstelle A1" in prompt
    assert any(f"- {field}: " in prompt for field in text_fields)
    assert (tmp_path / "judgements.json").exists()


class ScriptedV2LLM(LLM):
    """Answer the calls of the second experiment version with schema-conform responses."""

    def call_llm_chat_with_guided_decoding(self, messages, **kwargs) -> ChatResponse:
        """Return findings with comparisons, groups with roles, or one relation."""
        system, user = messages[0].content, messages[-1].content
        content: dict[str, Any]
        if "Belegstellen" in system:
            comparison = {
                "explanatory_variable": "Wiedervernässung",
                "compared_levels": "",
                "response_variable": "THG-Emissionen",
                "response_is_endpoint": True,
            }
            content = {
                "notes": _notes(),
                "findings": [
                    {**_finding(anchor), **comparison}
                    for anchor in (ANCHOR, SECOND_ANCHOR)
                    if CompactText.compact(anchor) in CompactText.compact(user)
                ],
            }
        elif "Fasse die Textstellen zu Gruppen zusammen" in system:
            ids = [line[3:] for line in user.splitlines() if line.startswith("## F")]
            content = {
                "groups": [{"finding_ids": ids, "finding": "x", "context": "", "role": "main"}]
            }
        else:
            content = {
                "ecosystem_service_trends": [
                    {
                        key: {"content": value, "evidence_anchor": ANCHOR}
                        for key, value in {
                            "Themenkomplex": "Kohlenstoffkreislauf",
                            "ÖSL": "Zersetzung",
                            "Biodiv_Facette": "Artidentität",
                            "Einfluss": "ja",
                        }.items()
                    }
                    | {"Arten": []}
                ]
            }
        return ChatResponse(message=ChatMessage(content=json.dumps(content)))


def test_ecosystemservice_evidence_snippets_v2(tmp_path) -> None:
    """The second version runs with the real configs, can be written for documents with and without findings, and
    every label variant can be evaluated."""
    text = json.loads((PROJ_ROOT / "tests/fixtures/markdown/25ABQZIH.pdf.json").read_text())[
        "text"
    ]
    cfg = cfg_global(
        out_dir=tmp_path,
        overrides=[
            "experiment/predict=ecosystemservice_evidence_snippets_v2",
            "extractor/llm=dry-run",
        ],
    )
    extractor = instantiate(cfg.extractor, _convert_="all")
    GlobalHydra.instance().clear()
    gold_key = str(
        pd.read_csv(PROJ_ROOT / EXPERIMENTS["ecosystemservice_evidence_snippets"][2])["Key"].iloc[
            0
        ]
    )
    # write the prediction like kibad_llm.predict does
    dataset = Dataset.from_list(
        [
            {"file_name": f"{gold_key}.pdf", "text": text},
            {"file_name": "no_findings.pdf", "text": "Nothing relevant. " * 50},
        ]
    ).map(
        lambda row: extractor(
            text=row["text"], text_id=row["file_name"], llm=ScriptedV2LLM(), return_reasoning=False
        )
    )
    prediction_file = tmp_path / "predictions.jsonl"
    dataset.to_json(prediction_file, force_ascii=False)
    line, empty = (json.loads(x) for x in prediction_file.read_text().splitlines())

    assert all(errors == [] for errors in line["errors_list"]), line["errors_list"]
    assert line["call_names_list"][-5:] == [
        "aggregation",
        "label_document",
        "label_evidence",
        "label_head_only",
        "label_per_group_A1",
    ]
    (card,) = line["structured"]["evidence_findings"]
    assert card["role"] == "main" and card["explanatory_variable"] == "Wiedervernässung"
    assert empty["structured"]["ecosystem_service_trends"] is None

    for key in ("structured", *(f"labels_{v}" for v in cfg.extractor.label_variants)):
        assert line[key]["ecosystem_service_trends"][0]["ÖSL"] == "Zersetzung"
        eval_cfg = cfg_global(
            out_dir=tmp_path,
            config_name="evaluate.yaml",
            overrides=[
                "experiment/evaluate=ecosystem_service",
                f"dataset.predictions.file={prediction_file}",
                f"dataset.predictions.preprocess.key={key}",
                "+dataset.allow_missing_predictions=true",
            ],
        )
        data = instantiate(eval_cfg.dataset, _convert_="all")
        metric = instantiate(eval_cfg.metric, _convert_="all")
        GlobalHydra.instance().clear()
        for record_id, example in data.items():
            metric.update(
                prediction=example["prediction"],
                reference=example["reference"],
                record_id=record_id,
            )
        assert metric.compute()["ALL"]["support"] >= 1
