import copy
import json
from types import SimpleNamespace
from typing import Any

from llama_index.core.base.llms.types import ChatMessage, ChatResponse, MessageRole
import pytest

from kibad_llm.extractors.base import (
    _find_anchor_match_spans,
    augment_metadata_node_with_evidence,
    check_utf8_encodable,
    extract_from_text,
    strip_metadata,
)
from kibad_llm.llms.base import LLM
from kibad_llm.llms.request import PreparedRequest, SimpleChatMessage


def test_strip_metadata_unwraps_nested_wrappers_in_objects_and_lists() -> None:
    """Unwrap nested values while preserving plain objects, nulls, and the input."""
    data = {
        "observation": {
            "count": {"content": 2, "evidence_anchor": "two oaks"},
            "species": [{"content": "oak", "evidence_anchor": "oaks"}, None],
            "note": {"content": "mixed forest"},
        },
    }
    before = copy.deepcopy(data)

    assert strip_metadata(data, content_key="content") == {
        "observation": {"count": 2, "species": ["oak", None], "note": {"content": "mixed forest"}},
    }
    assert data == before


def test_strip_metadata_custom_content_key() -> None:
    """Use the selected key to recognize and unwrap a metadata wrapper."""
    data = {"name": {"value": "Alice", "evidence_anchor": "…"}}
    assert strip_metadata(data, content_key="value") == {"name": "Alice"}


def test_check_utf8_encodable_accepts_unicode() -> None:
    """Accept well-formed Unicode in nested results."""
    check_utf8_encodable({"species": ["Eichhörnchen"]})


def test_check_utf8_encodable_reports_nested_surrogate() -> None:
    """Identify the offending string when encoding a nested result fails."""
    invalid_name = "Wild\udd7aschwein"
    with pytest.raises(UnicodeEncodeError) as error:
        check_utf8_encodable({"species": ["Rotfuchs", invalid_name]})
    assert repr(invalid_name) in error.value.reason


@pytest.mark.parametrize("key", ["system_message", "user_message", "schema_description_kwargs"])
def test_extract_from_text_rejects_top_level_prompt_settings(key: str) -> None:
    """Require prompt settings to be supplied inside the prompt template mapping."""
    unexpected_setting: dict[str, Any] = {key: None}
    with pytest.raises(TypeError, match=f"unexpected keyword argument '{key}'"):
        extract_from_text(
            text="A forest.",
            text_id="fixture",
            prompt_template={"user_message": "{document}"},
            use_guided_decoding=False,
            **unexpected_setting,
        )


def test_extract_from_text_reports_unrecognized_inline_prompt_settings() -> None:
    """Name both the misspelled option and the retired placeholder declaration."""
    with pytest.raises(TypeError) as error:
        extract_from_text(
            text="A forest.",
            text_id="fixture",
            prompt_template={
                "system_message": "{schema_description}",
                "user_message": "{document}",
                "schema_placeholder": "schema_description",
                "schema_description_kwarg": {"include_field_descriptions": False},
            },
            schema={"type": "object"},
        )
    assert "'schema_description_kwarg'" in str(error.value)
    assert "'schema_placeholder'" in str(error.value)


TEXT = (
    "Results\n\nIn mixed stands, _Fagus sylvatica_ showed higher above-ground productivity.\n"
    "Several unrelated sentences follow here. Decomposition was \u201cfaster\u201d in pure stands."
)


@pytest.mark.parametrize(
    "anchor, expected",
    [
        # verbatim, wrapping quotes, and different whitespace
        ("higher above-ground productivity", "higher above-ground productivity"),
        ('"higher above-ground\n productivity"', "higher above-ground productivity"),
    ],
)
def test_find_anchor_match_spans_matches_verbatim_variants(anchor, expected) -> None:
    spans = _find_anchor_match_spans(TEXT, anchor)
    assert [TEXT[start:end] for start, end in spans] == [expected]


def test_find_anchor_match_spans_prefers_exact_over_lenient_matches() -> None:
    text = "Mixed stands. mixed stands."
    assert _find_anchor_match_spans(text, "mixed stands") == [(14, 26)]


@pytest.mark.parametrize("anchor", ["", "  ", "\u2026", "lower productivity", "**"])
def test_find_anchor_match_spans_without_match(anchor) -> None:
    assert _find_anchor_match_spans(TEXT, anchor) == []


QUOTED_TEXT = (
    "Abstract: Mixed stands were more productive.\n\n"
    "Results: Productivity increased with species richness."
)
QUOTES = ["Mixed stands were more productive.", "Productivity increased with species richness."]


def test_augment_metadata_node_with_evidence_locates_each_anchor_of_a_list() -> None:
    """Locate every anchor of a list, aligned with the list and shifted by the offset."""
    node = {"content": "pos", "evidence_anchors": [*QUOTES, "Not in the text.", "", None]}
    out = augment_metadata_node_with_evidence(
        node, QUOTED_TEXT, token_spans=[], character_offset=100
    )

    assert out["evidence_anchors"] == node["evidence_anchors"]
    first, second, missing, empty, invalid = out["evidence_anchor_matches"]
    for quote, match in zip(QUOTES, (first, second)):
        start = QUOTED_TEXT.index(quote)
        assert match["evidence_num_matches"] == 1
        assert (match["first_evidence_start"], match["first_evidence_end"]) == (
            start + 100,
            start + len(quote) + 100,
        )
    assert missing == {"evidence_num_matches": 0}
    assert empty == invalid == {}
    # no single-anchor keys for a list of anchors
    assert "evidence_num_matches" not in out


def _quote_list_llm(anchors: list[str], seen: dict[str, Any]) -> LLM:
    """Build a test backend that records the decoding schema and returns the given anchors."""

    class TestLLM(LLM):
        """Return a fixed wrapped response without contacting a backend."""

        def call_llm_chat_with_guided_decoding(
            self, messages, *, json_schema=None, **kwargs
        ) -> ChatResponse:
            """Record the schema and return the test response."""
            seen["schema"] = json_schema
            response = {"trend": {"content": "pos", "evidence_anchors": anchors}}
            return ChatResponse(message=ChatMessage(content=json.dumps(response)))

    return TestLLM()


@pytest.mark.parametrize("evidence_before_content", [False, True])
def test_extract_from_text_requests_and_locates_a_list_of_anchors(
    evidence_before_content: bool,
) -> None:
    """Request 1 to N quotes per value, locate each, and strip them from the clean output."""
    seen: dict[str, Any] = {}
    result = extract_from_text(
        text=QUOTED_TEXT,
        text_id="test",
        prompt_template={"system_message": "{schema_description}", "user_message": "{document}"},
        schema={"type": "object", "properties": {"trend": {"type": "string"}}},
        include_evidence=True,
        evidence_anchor_max_items=3,
        evidence_anchor_description="Quotes.",
        evidence_before_content=evidence_before_content,
        llm=_quote_list_llm(QUOTES, seen),
    )

    assert result.errors == []
    wrapper_schema = seen["schema"]["properties"]["trend"]
    assert wrapper_schema["properties"]["evidence_anchors"] == {
        "type": "array",
        "items": {"type": "string"},
        "minItems": 1,
        "maxItems": 3,
        "description": "Quotes.",
    }
    expected_order = ["content", "evidence_anchors"]
    if evidence_before_content:
        expected_order.reverse()
    assert list(wrapper_schema["properties"]) == expected_order
    assert result.structured == {"trend": "pos"}
    assert isinstance(result.structured_with_metadata, dict)
    matches = result.structured_with_metadata["trend"]["evidence_anchor_matches"]
    assert [m["first_evidence_start"] for m in matches] == [QUOTED_TEXT.index(q) for q in QUOTES]


def test_extract_from_text_rejects_more_anchors_than_allowed() -> None:
    """Validate the number of quotes even if the backend ignores the schema."""
    result = extract_from_text(
        text=QUOTED_TEXT,
        text_id="test",
        prompt_template={"user_message": "{document}"},
        schema={"type": "object", "properties": {"trend": {"type": "string"}}},
        include_evidence=True,
        evidence_anchor_max_items=1,
        llm=_quote_list_llm(QUOTES, {}),
    )
    assert result.structured is None
    assert len(result.errors) == 1
    assert result.errors[0].startswith("ValidationError:")


@pytest.mark.parametrize(
    "include_evidence, max_items, message",
    [(False, 2, "requires include_evidence"), (True, 0, "must be at least 1")],
)
def test_extract_from_text_rejects_invalid_evidence_anchor_max_items(
    include_evidence: bool, max_items: int, message: str
) -> None:
    """Require evidence to be enabled and at least one quote per value."""
    with pytest.raises(ValueError, match=message):
        extract_from_text(
            text="A forest.",
            text_id="test",
            prompt_template={"user_message": "{document}"},
            schema={"type": "object", "properties": {"habitat": {"type": "string"}}},
            include_evidence=include_evidence,
            evidence_anchor_max_items=max_items,
        )


def test_backend_prepares_messages_before_extractor_records_them() -> None:
    """Send the full backend-prepared request and record only its current turn."""
    history = [SimpleChatMessage(role=MessageRole.ASSISTANT, content="Previous turn")]
    prepared_user = SimpleChatMessage(role=MessageRole.USER, content="Backend: document")

    class TestLLM(LLM):
        """Customize the prompt and provide an auxiliary input to the chat call."""

        def prepare_request(
            self, prompt_template, *, document, schema, history=()
        ) -> PreparedRequest:
            """Use the sliced document to render a backend-specific template."""
            assert document == "document"
            request = super().prepare_request(
                {**prompt_template, "user_message": "Backend: {document}"},
                document=document,
                schema=schema,
                history=history,
            )
            request.input_artifacts["context.txt"] = "Extra context"
            return request

        def call_llm_chat_with_guided_decoding(
            self, messages, *, json_schema=None, **request_kwargs
        ) -> ChatResponse:
            """Check the prepared request received by the backend."""
            assert messages == [*history, prepared_user]
            assert json_schema is None
            assert request_kwargs == {
                "seed": 42,
                "input_artifacts": {"context.txt": "Extra context"},
            }
            return ChatResponse(message=ChatMessage(role=MessageRole.ASSISTANT, content="{}"))

    request_parameters = {"seed": 42}
    result = extract_from_text(
        text="a document",
        text_id="fixture",
        character_start=2,
        prompt_template={
            "user_message": "Configured: {document}",
        },
        history=history,
        llm=TestLLM(),
        use_guided_decoding=False,
        request_parameters=request_parameters,
        return_messages=True,
        return_messages_formatted=True,
        truncate_user_message_formatted=7,
    )

    assert result.errors == []
    assert result.structured == {}
    assert result.messages == {"system": None, "user": "Configured: {document}"}
    assert result.messages_formatted == {"user": "Backend... (truncated @ 7 chars)"}
    assert request_parameters == {"seed": 42}


@pytest.mark.parametrize("use_wrapped_schema_in_prompt", [None, False, True])
@pytest.mark.parametrize("include_confidence", [False, True])
def test_extract_from_text_uses_same_schema_for_both_placeholders(
    use_wrapped_schema_in_prompt: bool | None,
    include_confidence: bool,
) -> None:
    """Show the same output shape in both prompt placeholders."""
    schema = {
        "type": "object",
        "properties": {"habitat": {"type": "string", "description": "Habitat label"}},
    }
    result = extract_from_text(
        text="A forest.",
        text_id="fixture",
        prompt_template={
            "system_message": "{schema_description}",
            "user_message": "{document}\n{schema}",
        },
        schema=schema,
        include_evidence=True,
        use_wrapped_schema_in_prompt=use_wrapped_schema_in_prompt,
        include_confidence=include_confidence,
        return_messages=True,
        return_messages_formatted=True,
        truncate_user_message_formatted=None,
    )

    assert result.messages == {
        "system": "{schema_description}",
        "user": "{document}\n{schema}",
    }
    assert result.messages_formatted is not None
    description = result.messages_formatted["system"]
    assert "Habitat label" in description
    expect_metadata = (
        include_confidence
        if use_wrapped_schema_in_prompt is None
        else use_wrapped_schema_in_prompt
    )
    assert ("evidence_anchor" in description) == expect_metadata
    expect_confidence = expect_metadata and include_confidence
    assert ("confidence:" in description) == expect_confidence
    assert (
        "How confident are you that the extracted value is correct? (1–5)" in description
    ) == expect_confidence
    document, rendered_schema = result.messages_formatted["user"].split("\n", maxsplit=1)
    assert document == "A forest."
    rendered = json.loads(rendered_schema)
    if expect_metadata:
        fields = {"content", "evidence_anchor"}
        if include_confidence:
            fields.add("confidence")
        assert set(rendered["properties"]["habitat"]["properties"]) == fields
    else:
        assert rendered == schema


@pytest.mark.parametrize(
    "prediction",
    [
        {"content": "Wald"},
        {"content": "Wald", "confidence": "3"},
        {"content": "Wald", "confidence": 0},
        {"content": "Wald", "confidence": 6},
        {"content": "Wald", "confidence": 2.5},
    ],
)
def test_extract_from_text_rejects_invalid_confidence(prediction: dict) -> None:
    """Validate confidence scores even when the backend uses no guided decoding."""

    class TestLLM(LLM):
        """Return a response that violates the confidence schema."""

        def call_llm_chat_with_guided_decoding(
            self, messages, *, json_schema=None, **kwargs
        ) -> ChatResponse:
            """Return the test response without contacting a backend."""
            assert json_schema is None
            return ChatResponse(message=ChatMessage(content=json.dumps({"habitat": prediction})))

    result = extract_from_text(
        text="Wald",
        text_id="test",
        prompt_template={"system_message": "{schema_description}", "user_message": "{document}"},
        schema={"type": "object", "properties": {"habitat": {"type": "string"}}},
        include_confidence=True,
        use_guided_decoding=False,
        llm=TestLLM(),
    )

    assert result.structured is None
    assert result.structured_with_metadata is None
    assert len(result.errors) == 1
    assert result.errors[0].startswith("ValidationError:")


@pytest.mark.parametrize(
    ("content", "return_reasoning", "validate_with_schema", "expected_error"),
    [
        ("{}", False, False, None),
        (None, False, False, "MissingResponseContentError"),
        ("", False, False, "EmptyResponseMessageError"),
        ("invalid json", False, False, "JSONDecodeError"),
        ("{}", False, True, "ValidationError"),
        ("{}", True, False, "NotImplementedError"),
    ],
)
def test_backend_metadata_survives_postprocessing_errors(
    content, return_reasoning: bool, validate_with_schema: bool, expected_error
) -> None:
    """Retain usage for responses that cannot produce a valid extraction."""
    usage = {"input_tokens": 120, "output_tokens": 30, "total_tokens": 150}

    class TestLLM(LLM):
        """Return usage independently of the response's parseable content."""

        def call_llm_chat_with_guided_decoding(self, messages, **kwargs) -> ChatResponse:
            """Return the test response without contacting a backend."""
            return ChatResponse(
                message=ChatMessage(content=content), raw=SimpleNamespace(usage=usage)
            )

    result = extract_from_text(
        text="document",
        text_id="test",
        prompt_template={"user_message": "{document}"},
        schema={"type": "object", "required": ["missing"]},
        use_guided_decoding=False,
        validate_with_schema=validate_with_schema,
        return_reasoning=return_reasoning,
        llm=TestLLM(),
    )

    assert result.backend_metadata == {"usage": usage}
    if expected_error is None:
        assert result.errors == []
    else:
        assert any(error.startswith(expected_error + ":") for error in result.errors)


def test_metadata_error_does_not_discard_structured_output() -> None:
    """Report malformed backend usage through the existing extraction error fields."""

    class TestLLM(LLM):
        """Return valid content with invalid usage metadata."""

        def call_llm_chat_with_guided_decoding(self, messages, **kwargs) -> ChatResponse:
            """Provide a response that fails only the metadata callback."""
            return ChatResponse(message=ChatMessage(content="{}"), raw={"usage": "invalid"})

    result = extract_from_text(
        text="document",
        text_id="test",
        prompt_template={"user_message": "{document}"},
        use_guided_decoding=False,
        llm=TestLLM(),
    )
    assert result.backend_metadata is None
    assert result.structured == {}
    assert len(result.errors) == 1
    assert result.errors[0].startswith("TypeError: Unsupported token usage type")
