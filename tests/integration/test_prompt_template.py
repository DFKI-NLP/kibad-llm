"""Check that Hydra can select individual instructions independently of the prompt preset."""

import pytest

from tests.conftest import cfg_global


def test_study_task_override() -> None:
    """Selecting the core study task alone should reproduce the chunked core prompt."""
    selected = cfg_global(
        overrides=[
            "extractor/prompt_template=faktencheck_v1_with_chunking",
            "extractor/prompt_template/study_task="
            "analyse_study_scope_and_identify_biodiversity_findings_per_following_schema",
        ]
    )
    core = cfg_global(overrides=["extractor/prompt_template=faktencheck_core_v1_with_chunking"])
    assert selected.extractor.prompt_template == core.extractor.prompt_template


@pytest.mark.parametrize("family", ["faktencheck_v1", "faktencheck_core_v1", "organism_trends_v1"])
def test_introduction_override(family: str) -> None:
    """Selecting the plain introduction should remove only the specialist persona."""
    selected = cfg_global(
        overrides=[
            f"extractor/prompt_template={family}_with_evidence_and_persona",
            "extractor/prompt_template/introduction=read_full_text",
        ]
    )
    plain = cfg_global(overrides=[f"extractor/prompt_template={family}_with_evidence"])
    assert selected.extractor.prompt_template == plain.extractor.prompt_template


@pytest.mark.parametrize(
    ("family", "context"),
    [
        ("faktencheck_v1", "germany_focused_biodiversity_study_or_chunk"),
        ("faktencheck_core_v1", "germany_focused_biodiversity_study_or_chunk"),
        ("organism_trends_v1", "germany_focused_forest_biodiversity_study_or_chunk"),
    ],
)
def test_chunking_context_override(family: str, context: str) -> None:
    """Chunking should change only the document context of the evidence and persona prompt."""
    selected = cfg_global(
        overrides=[
            f"extractor/prompt_template={family}_with_evidence_and_persona",
            f"extractor/prompt_template/document_context={context}",
        ]
    )
    chunked = cfg_global(overrides=[f"extractor/prompt_template={family}_with_chunking"])
    assert selected.extractor.prompt_template == chunked.extractor.prompt_template


def test_habitat_overrides() -> None:
    """Changing the document context and study task should reproduce the open-land preset."""
    selected = cfg_global(
        overrides=[
            "extractor/prompt_template=organism_trends_v1_with_chunking",
            "extractor/prompt_template/document_context="
            "germany_focused_farmland_and_open_land_biodiversity_study_or_chunk",
            "extractor/prompt_template/study_task="
            "detect_farmland_and_open_land_and_identify_biodiversity_findings",
        ]
    )
    auo = cfg_global(overrides=["extractor/prompt_template=organism_trends_v1_with_chunking_AuO"])
    assert selected.extractor.prompt_template == auo.extractor.prompt_template
