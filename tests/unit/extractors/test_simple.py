"""Tests for the single-call extractor."""

from kibad_llm.extractors.simple import SimpleExtractor


def test_simple_extractor_applies_overrides_to_one_call() -> None:
    """Keep configured settings after an override or a failed extraction."""
    extractor = SimpleExtractor(
        prompt_template={"user_message": "Default: {document}"},
        return_messages_formatted=True,
        use_guided_decoding=False,
    )
    result = extractor(
        "An oak.",
        "first",
        character_start=3,
        character_end=6,
        prompt_template={"user_message": "{document}"},
    )
    assert result.messages_formatted == {"user": "oak"}
    assert extractor("A fir.", "second", character_start=-1).errors
    result = extractor(text="A pine.", text_id="third")
    assert result.messages_formatted == {"user": "Default: A pine."}
