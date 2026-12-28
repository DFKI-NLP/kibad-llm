import copy
import json
from unittest.mock import Mock

from hydra.utils import instantiate
from llama_index.core.base.llms.types import MessageRole
from openai.resources.responses import Responses
from pydantic import BaseModel
import pytest

from kibad_llm.config import PROJ_ROOT
from kibad_llm.llms.openai import OpenAI, make_openai_strict_json_schema
from kibad_llm.llms.request import SimpleChatMessage
from tests.conftest import WRITE_FIXTURE_DATA, cfg_global
from tests.unit.schema import (
    ALL_MODELS,
    camel_case_to_snake_case,
)


def test_init_rejects_positional_arguments(monkeypatch) -> None:
    """Reject a positional model before constructing the LlamaIndex client."""
    client = Mock()
    monkeypatch.setattr("kibad_llm.llms.openai.OpenAIResponses", client)

    with pytest.raises(TypeError, match="positional argument"):
        OpenAI("gpt-5")  # type: ignore[call-arg]

    client.assert_not_called()


def test_init_forwards_keyword_arguments(monkeypatch) -> None:
    """Pass all named options through to the underlying client."""
    client = Mock()
    monkeypatch.setattr("kibad_llm.llms.openai.OpenAIResponses", client)
    options = {"model": "gpt-5", "timeout": 30, "reasoning_options": {"summary": "auto"}}

    backend = OpenAI(**options)

    client.assert_called_once_with(**options)
    assert backend.model is client.return_value


def test_gpt_6_1_sol_request(monkeypatch) -> None:
    """Check the parameters that reach the Responses API after LlamaIndex applies defaults."""
    cfg = cfg_global(overrides=["extractor/llm=gpt_6_1_sol"])
    backend = instantiate(cfg.extractor.llm, _convert_="all", api_key="test")
    create = Mock(return_value=Mock(output=[]))
    monkeypatch.setattr(Responses, "create", create)

    backend.call_llm_chat_with_guided_decoding(
        [SimpleChatMessage(role=MessageRole.USER, content="Oak stands.")]
    )

    create.assert_called_once()
    request = create.call_args.kwargs
    assert request["model"] == "gpt-6.1-sol"
    assert request["reasoning"] == {"effort": "high", "summary": "detailed"}
    assert request.get("temperature") is None
    assert request.get("top_p") is None


@pytest.mark.parametrize("model_cls", list(ALL_MODELS))
def test_make_openai_strict_json_for_models(model_cls: type[BaseModel]):
    # schema = model_cls.model_json_schema(by_alias=False)
    fixture_fn = f"{camel_case_to_snake_case(model_cls.__name__)}.json"
    path_schema = PROJ_ROOT / "tests" / "fixtures" / "schema" / fixture_fn
    # load schema from fixture
    with open(path_schema) as f:
        schema = json.load(f)

    result = make_openai_strict_json_schema(schema)

    path_expected = PROJ_ROOT / "tests" / "fixtures" / "schema_strict" / fixture_fn
    if WRITE_FIXTURE_DATA:
        path_expected.parent.mkdir(parents=True, exist_ok=True)
        with open(path_expected, "w") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

    with open(path_expected) as f:
        expected = json.load(f)
    assert result == expected


def test_object_gets_required_and_additional_properties_false() -> None:
    schema = {
        "type": "object",
        "properties": {
            "b": {"type": "string"},
            "a": {"type": "integer"},
        },
    }

    patched = make_openai_strict_json_schema(schema)

    # required must include every property key (and preserve order of properties)
    assert patched["required"] == ["b", "a"]
    # strict mode requires forbidding extra keys
    assert patched["additionalProperties"] is False


def test_removes_default_everywhere() -> None:
    schema = {
        "type": "object",
        "properties": {
            "x": {"type": "string", "default": "hello"},
            "y": {
                "type": "object",
                "properties": {"z": {"type": "integer", "default": 7}},
            },
        },
    }

    patched = make_openai_strict_json_schema(schema)

    assert "default" not in patched["properties"]["x"]
    assert "default" not in patched["properties"]["y"]["properties"]["z"]


def test_ref_with_sibling_keywords_is_moved_into_anyof() -> None:
    schema = {
        "type": "object",
        "properties": {
            "species_group": {
                "$ref": "#/$defs/SpeciesGroupEnum",
                "description": "Taxonomische Gruppe der Art",
            }
        },
        "$defs": {
            "SpeciesGroupEnum": {"type": "string", "enum": ["A", "B"]},
        },
    }

    patched = make_openai_strict_json_schema(schema)
    prop = patched["properties"]["species_group"]

    assert "$ref" not in prop
    assert prop["anyOf"][0] == {"$ref": "#/$defs/SpeciesGroupEnum"}
    assert prop["description"] == "Taxonomische Gruppe der Art"


def test_ref_is_prepended_when_anyof_already_exists() -> None:
    schema = {
        "type": "object",
        "properties": {
            "term": {
                "anyOf": [{"type": "null"}],
                "$ref": "#/$defs/TermEnum",
                "description": "some desc",
            }
        },
        "$defs": {"TermEnum": {"type": "string", "enum": ["X", "Y"]}},
    }

    patched = make_openai_strict_json_schema(schema)
    term = patched["properties"]["term"]

    assert "$ref" not in term
    assert term["anyOf"][0] == {"$ref": "#/$defs/TermEnum"}
    assert {"type": "null"} in term["anyOf"]
    assert term["description"] == "some desc"


def test_ref_without_siblings_is_left_as_ref() -> None:
    schema = {"$ref": "#/$defs/Foo"}

    patched = make_openai_strict_json_schema(schema)

    assert patched["$ref"] == "#/$defs/Foo"


def test_ref_with_defs_sibling_is_rewritten_to_anyof() -> None:
    schema = {"$ref": "#/$defs/Foo", "$defs": {"Foo": {"type": "string"}}}

    patched = make_openai_strict_json_schema(schema)

    assert "$ref" not in patched
    assert patched["anyOf"][0] == {"$ref": "#/$defs/Foo"}
    assert patched["$defs"] == {"Foo": {"type": "string"}}


def test_patches_defs_objects_recursively() -> None:
    schema = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"$ref": "#/$defs/Thing"}}},
        "$defs": {
            "Thing": {
                "type": "object",
                "properties": {"name": {"type": "string", "default": "n/a"}},
            }
        },
    }

    patched = make_openai_strict_json_schema(schema)
    thing = patched["$defs"]["Thing"]

    assert thing["required"] == ["name"]
    assert thing["additionalProperties"] is False
    assert "default" not in thing["properties"]["name"]


def test_does_not_mutate_input_schema() -> None:
    schema = {
        "type": "object",
        "properties": {
            "x": {"type": "string", "default": "hello"},
            "y": {"$ref": "#/$defs/Y", "description": "desc"},
        },
        "$defs": {"Y": {"type": "string"}},
    }
    original = copy.deepcopy(schema)

    _ = make_openai_strict_json_schema(schema)

    assert schema == original, "make_openai_strict_json_schema must not mutate its input"
