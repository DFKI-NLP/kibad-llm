import json
import os
from types import SimpleNamespace
from typing import Any

from datasets import Dataset
from hydra.core.global_hydra import GlobalHydra
from hydra.core.hydra_config import HydraConfig
from hydra.utils import instantiate
from llama_index.core.base.llms.types import ChatMessage, ChatResponse
from llama_index.llms.openai_like import OpenAILike
from omegaconf import DictConfig
import pytest

from kibad_llm import extractors
from kibad_llm.config import PROJ_ROOT
from kibad_llm.extractors.base import ExtractionResult, Extractor
from kibad_llm.llms.base import LLM
from tests.conftest import WRITE_FIXTURE_DATA, cfg_global

pytestmark = pytest.mark.usefixtures("llm_chat_replay")

# strip extension to have nicer logging output, e.g. tests/test_extractors.py::test_extractor[simple]
# and exclude folders (without extension) and helper configs starting with "_"
AVAILABLE_EXTRACTORS = [
    os.path.splitext(extractor_yaml)[0]
    for extractor_yaml in os.listdir(PROJ_ROOT / "configs" / "extractor")
    if os.path.splitext(extractor_yaml)[1] != "" and not extractor_yaml.startswith("_")
]


@pytest.fixture(scope="function", params=AVAILABLE_EXTRACTORS)
def extractor_name(request) -> str:
    return request.param


@pytest.fixture(scope="function")
def cfg_predict_extractor(tmp_path, extractor_name) -> DictConfig:  # type: ignore
    overrides = [f"extractor={extractor_name}"]

    # use the gpt_oss_20b llm for testing since we monkeypatch its self.model.chat method
    overrides.append("extractor/llm=gpt_oss_20b")

    if extractor_name in ["union", "multi_pass", "conditional_union"]:
        # For union extractors, we need to define extractor overrides. Use two simple
        # setups (setup_a and setup_b) with different schemas.
        overrides.append("+extractor/schema@extractor.overrides.setup_a.schema=faktencheck_simple")
        overrides.append(
            "+extractor/schema@extractor.overrides.setup_b.schema=faktencheck_compounds_simple"
        )

    cfg = cfg_global(
        out_dir=tmp_path,
        overrides=overrides,
        config_name="predict.yaml",
    )

    yield cfg

    GlobalHydra.instance().clear()


def test_extractor(tmp_path, cfg_predict_extractor, extractor_name):

    HydraConfig().set_config(cfg_predict_extractor)

    file_name = "25ABQZIH.pdf"

    # read markdown from fixture
    markdown_path = PROJ_ROOT / "tests" / "fixtures" / "markdown" / f"{file_name}.json"
    with open(markdown_path) as f:
        markdown_data = json.load(f)
    text = markdown_data["text"]

    extractor = instantiate(cfg_predict_extractor.extractor, _convert_="all")
    assert type(extractor).__name__ in extractors.__all__
    result = extractor(text_id=file_name, text=text)
    assert isinstance(result, ExtractionResult)
    assert result.structured is result["structured"]

    expected_result_path = (
        PROJ_ROOT / "tests" / "fixtures" / "extractor" / f"{extractor_name}.{file_name}.json"
    )
    if WRITE_FIXTURE_DATA:
        # create directory if it does not exist
        expected_result_path.parent.mkdir(parents=True, exist_ok=True)
        # write fixture data
        with open(expected_result_path, "w") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

    with open(expected_result_path) as f:
        expected_result = json.load(f)

    # ensure that there are no errors
    if extractor_name == "simple":
        assert result["errors"] == []
    else:
        errors_list = result["errors_list"]
        assert errors_list == [[]] * len(errors_list)

    # check top-level keys
    assert set(result) == set(expected_result)

    # just check keys since the actual values are not deterministic
    assert set(result["structured"]) == set(expected_result["structured"])


def test_extractor_rejects_positional_offsets(cfg_predict_extractor) -> None:
    """Only the document and its ID can be passed positionally."""
    extractor = instantiate(cfg_predict_extractor.extractor, _convert_="all", llm=None)
    with pytest.raises(TypeError, match="positional argument"):
        extractor("An oak.", "fixture", 3)


@pytest.mark.parametrize("override", ["extractor/llm=dry-run", "extractor.llm=null"])
def test_dry_run_extractor(override: str) -> None:
    """Render the prompt without a backend, per-call usage or run metadata."""
    cfg = cfg_global(overrides=[override])
    extractor = instantiate(cfg.extractor, _convert_="all")
    assert isinstance(extractor, extractors.SimpleExtractor)
    assert extractor.backend_run_metadata == {}
    result = extractor("Oak stands.", "fixture", return_messages_formatted=True)
    assert result.errors == []
    assert result.messages_formatted is not None
    assert "Oak stands." in result.messages_formatted["user"]
    assert result.backend_metadata is None


def test_conditional_extractor_reuses_the_prompt_across_documents() -> None:
    """Only later passes of the same document omit the system message."""
    cfg = cfg_global(
        overrides=[
            "extractor=conditional_union",
            "extractor/llm=dry-run",
            "+extractor/schema@extractor.overrides.first.schema=faktencheck_simple",
            "+extractor/schema@extractor.overrides.second.schema=faktencheck_compounds_simple",
            "extractor.return_as_list=[messages_formatted,errors]",
        ]
    )
    extractor = instantiate(cfg.extractor, _convert_="all")
    for text in ("First document.", "Second document."):
        result = extractor(text, "fixture")
        assert result["errors_list"] == [[], []]
        first, second = result["messages_formatted_list"]
        assert text in first["system"]
        assert "system" not in second


@pytest.mark.parametrize("preset", ["repeat", "union", "conditional_union", "multi_pass"])
def test_list_passes_with_default_hydra_conversion(preset: str) -> None:
    """Run all three passes when Hydra supplies an OmegaConf ListConfig."""
    overrides = [f"extractor={preset}"]
    if preset != "repeat":
        overrides.extend(["+extractor/schema=default", "extractor.overrides=[{},{},{}]"])
    cfg = cfg_global(overrides=overrides)
    extractor = instantiate(cfg.extractor)
    result = extractor("An oak.", "fixture", llm=None)
    assert result["errors_list"] == [[], [], []]


def test_repeat_votes_across_sampling_seeds(monkeypatch) -> None:
    """Run the repeat preset's vLLM example with one dissenting vote."""
    cfg = cfg_global(
        overrides=[
            "extractor=repeat",
            "extractor/schema=document_language",
            "extractor.include_evidence=false",
            "extractor.return_reasoning=false",
            "~extractor.llm.additional_kwargs.seed",
            "extractor.overrides=[{request_parameters:{seed:42}},"
            "{request_parameters:{seed:1337}},{request_parameters:{seed:7331}}]",
        ]
    )
    seeds: list[int] = []

    def chat(self, messages, *, seed, **kwargs):
        """Record each request and check that no client default overrides its seed."""
        assert "seed" not in self.additional_kwargs
        seeds.append(seed)
        language = "de" if seed == 42 else "en"
        return ChatResponse(message=ChatMessage(content=json.dumps({"language": language})))

    monkeypatch.setattr(OpenAILike, "chat", chat)
    extractor = instantiate(cfg.extractor, _convert_="all")
    result = extractor(text="Forest birds declined.", text_id="test")

    assert seeds == [42, 1337, 7331]
    assert result["errors_list"] == [[], [], []]
    assert result["structured"] == {"language": "en"}


@pytest.mark.parametrize(
    "override",
    [
        "extractor.include_evidence=false",
        "extractor.use_wrapped_schema_in_prompt=false",
    ],
)
def test_default_prompt_accepts_json_schema_override(override: str) -> None:
    """Keep the default document message when the system message requests JSON Schema."""
    cfg = cfg_global(overrides=['extractor.prompt_template.system_message="{schema}"', override])
    extractor = instantiate(cfg.extractor, _convert_="all", llm=None)
    schema = {"type": "object", "properties": {"field": {"const": "Wälder"}}}
    document = "Two oaks grow beside the trail."
    result = extractor(
        text=document,
        text_id="fixture",
        schema=schema,
        return_messages_formatted=True,
    )

    assert result.errors == []
    messages = result.messages_formatted
    assert messages is not None
    assert json.loads(messages["system"]) == schema
    assert "Wälder" in messages["system"]
    assert document in messages["user"]


class _UsageLLM(LLM):
    """Return different usage for each call to detect dropped or combined records."""

    def __init__(self) -> None:
        """Collect expected metadata in the order of backend calls."""
        self.metadata: list[dict[str, Any]] = []

    @property
    def run_metadata(self) -> dict[str, str]:
        """Identify the backend independently of per-call usage."""
        return {"backend_version": "test"}

    def call_llm_chat_with_guided_decoding(self, messages, **kwargs) -> ChatResponse:
        """Return valid empty content and monotonically increasing usage counts."""
        count = len(self.metadata) + 1
        usage = {"prompt_tokens": count, "completion_tokens": 1, "total_tokens": count + 1}
        self.metadata.append({"usage": usage})
        return ChatResponse(message=ChatMessage(content="{}"), raw=SimpleNamespace(usage=usage))


def test_dry_run_for_one_pass() -> None:
    """Skip the backend for the first pass and record usage for the second."""
    cfg = cfg_global(
        overrides=[
            "extractor=multi_pass",
            "+extractor/schema@extractor.overrides.first.schema=faktencheck_simple",
            "+extractor/schema@extractor.overrides.second.schema=faktencheck_compounds_simple",
            "+extractor/llm@extractor.overrides.first.llm=dry-run",
        ]
    )
    backend = _UsageLLM()
    extractor = instantiate(cfg.extractor, _convert_="all", llm=backend)
    result = extractor(
        "Oak stands.",
        "fixture",
        include_evidence=False,
        validate_with_schema=False,
        return_reasoning=False,
    )
    assert result["errors_list"] == [[], []]
    assert len(backend.metadata) == 1
    assert result["backend_metadata_list"] == [None, backend.metadata[0]]


def test_extractor_preserves_backend_metadata_in_jsonl(
    tmp_path, cfg_predict_extractor, extractor_name
) -> None:
    """Keep each call's usage through the configured workflow and prediction serialization."""
    if "max_char_buffer" in cfg_predict_extractor.extractor:
        cfg_predict_extractor.extractor.max_char_buffer = 16
    HydraConfig().set_config(cfg_predict_extractor)
    configured = _UsageLLM()
    extractor = instantiate(cfg_predict_extractor.extractor, _convert_="all", llm=configured)
    assert isinstance(extractor, Extractor)
    assert extractor.backend_run_metadata == {"backend_version": "test"}
    backend = _UsageLLM()
    result = extractor(
        text_id="test",
        text="First sentence. Second sentence.",
        llm=backend,
        use_guided_decoding=False,
        validate_with_schema=False,
        return_reasoning=False,
        include_evidence=False,
        response_has_metadata=False,
    )

    output_file = tmp_path / "predictions.jsonl"
    Dataset.from_list([dict(result)]).to_json(output_file)
    saved_result = json.loads(output_file.read_text())
    assert "backend_version" not in saved_result
    assert not configured.metadata
    assert backend.metadata
    if extractor_name == "simple":
        assert saved_result["backend_metadata"] == backend.metadata[0]
        assert saved_result["errors"] == []
    else:
        assert len(backend.metadata) > 1
        assert saved_result["backend_metadata_list"] == backend.metadata
        assert saved_result["errors_list"] == [[]] * len(backend.metadata)


@pytest.mark.parametrize(
    ("extractor_name", "include_evidence", "evidence_before_content", "expected_fields"),
    [
        ("simple", False, True, ("content", "confidence")),
        ("chunking", True, False, ("content", "evidence_anchor", "confidence")),
        ("chunking", True, True, ("evidence_anchor", "content", "confidence")),
    ],
)
@pytest.mark.parametrize("prompt_template", ["default", "default_with_confidence"])
def test_extractor_preserves_confidence_in_jsonl(
    tmp_path,
    extractor_name,
    include_evidence,
    evidence_before_content,
    expected_fields,
    prompt_template,
) -> None:
    """Check schema field order, prompt rendering, and per-call scores in prediction JSONL."""
    sentence = "Forest birds declined."
    confidence_description = (
        "Rate how well the text supports this value using an integer from 1 to 5."
    )
    trend = {
        "Hauptgruppe_RoteListen": "Wirbeltiere",
        "Untergruppe_RoteListen": None,
        "Lebensraum": "Wald",
        "Antwortvariable": "Artenzahl",
        "Trend": "negative",
    }
    evidence = {"evidence_anchor": sentence} if include_evidence else {}
    scores = iter((1, 5))

    class TestLLM(LLM):
        """Return a trend with a different confidence for each call."""

        def call_llm_chat_with_guided_decoding(
            self, messages, *, json_schema=None, **kwargs
        ) -> ChatResponse:
            """Return a mock trend and verify the wrapped schema reaches the backend."""
            assert json_schema is not None
            trend_properties = json_schema["$defs"]["OrganismBiodiversityTrend"]["properties"]
            wrapped_properties = trend_properties["Trend"]["properties"]
            assert tuple(wrapped_properties) == expected_fields
            assert wrapped_properties["confidence"] == {
                "type": "integer",
                "enum": [1, 2, 3, 4, 5],
                "description": confidence_description,
            }
            assert confidence_description in messages[0].content
            score = next(scores)
            wrapped = {
                field: (
                    {"content": value, "confidence": score, **evidence}
                    if value is not None
                    else None
                )
                for field, value in trend.items()
            }
            return ChatResponse(
                message=ChatMessage(content=json.dumps({"organism_trends": [wrapped]}))
            )

    overrides = [
        f"extractor={extractor_name}",
        "extractor/schema=organism_trends",
        "extractor/llm=dry-run",
        f"extractor/prompt_template={prompt_template}",
        "+extractor.include_confidence=true",
        f"+extractor.confidence_description={confidence_description}",
        f"extractor.include_evidence={str(include_evidence).lower()}",
        f"extractor.evidence_before_content={str(evidence_before_content).lower()}",
        "extractor.return_reasoning=false",
    ]
    if extractor_name == "chunking":
        overrides.append(f"extractor.max_char_buffer={len(sentence) + 1}")
    cfg = cfg_global(out_dir=tmp_path, overrides=overrides)
    extractor = instantiate(cfg.extractor, _convert_="all")
    backend = TestLLM()
    augmentation = {"evidence_snippet_margin": 1}
    result = extractor(
        text_id="test",
        text=f"{sentence} {sentence}",
        llm=backend,
        augment_metadata_kwargs=augmentation,
    )
    assert augmentation == {"evidence_snippet_margin": 1}

    output_file = tmp_path / "predictions.jsonl"
    Dataset.from_list([dict(result)]).to_json(output_file)
    saved = json.loads(output_file.read_text())
    assert saved["structured"] == {"organism_trends": [trend]}
    if extractor_name == "simple":
        assert saved["errors"] == []
        wrapped = saved["structured_with_metadata"]["organism_trends"][0]
        assert wrapped["Trend"] == {"content": "negative", "confidence": 1}
        assert wrapped["Untergruppe_RoteListen"] is None
    else:
        assert saved["errors_list"] == [[], []]
        entries = [
            item["organism_trends"][0]["Trend"] for item in saved["structured_with_metadata_list"]
        ]
        assert [entry["confidence"] for entry in entries] == [1, 5]
        assert [entry["evidence_anchor"] for entry in entries] == [sentence, sentence]
        assert [entry["first_evidence_start"] for entry in entries] == [0, len(sentence) + 1]
