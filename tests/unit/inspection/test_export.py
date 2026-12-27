"""Exercise the prediction inspection exporter with saved artifact shapes."""

import gzip
from hashlib import sha256
import json
import subprocess  # nosec B404  # Fixed import probe in the current Python interpreter.
import sys

from jsonschema import Draft202012Validator
import pytest

from kibad_llm.config import PROJ_ROOT
from kibad_llm.inspection.__main__ import main
from kibad_llm.inspection.export import Rows, prepare_inspection
from kibad_llm.inspection.references import References


def test_offline_export_does_not_import_inference_libraries() -> None:
    """Check imports in a clean process because other tests load the extractors."""
    subprocess.run(  # nosec B603
        [
            sys.executable,
            "-c",
            "import sys\n"
            "from kibad_llm.inspection.export import prepare_inspection\n"
            "prepare_inspection({'doc.pdf': {'text': 'oak', 'structured_with_metadata': {}}})\n"
            "assert not {'torch', 'vllm'}.intersection(sys.modules)",
        ],
        check=True,
        timeout=30,
    )


def test_chunk_evidence_is_matched_within_its_request():
    """Repeated evidence, overlap, missing anchors, and reasoning remain independently selectable."""
    text = "pine | 🌱 pine  tree, pine tree"
    start = text.index("🌱")
    wrapped = {
        "trees": [
            {
                "taxon": {
                    "content": "pine",
                    "evidence_anchor": "pine",
                    "first_evidence_snippet": "wrong",
                },
                "habitat": {"content": "forest", "evidence_anchor": "pine tree", "confidence": 4},
                "trend": {"content": "falling", "evidence_anchor": "missing"},
            }
        ]
    }
    result = prepare_inspection(
        {
            "sample.pdf": {
                "text": text,
                "structured": {"trees": []},
                "structured_with_metadata_list": [None, wrapped],
                "character_start_list": [0, start],
                "character_end_list": [start, len(text)],
                "reasoning_content_list": [None, "The second request contains both matches."],
            }
        }
    )
    document = result["documents"][0]
    assert document["prediction"] == {"trees": []}
    empty, request = document["requests"]
    assert empty == {"start": 0, "end": start, "extraction": None, "evidence": []}
    assert request["start"] == start
    assert request["reasoning"] == "The second request contains both matches."
    assert request["extraction"] == {
        "trees": [{"taxon": "pine", "habitat": "forest", "trend": "falling"}]
    }
    assert request["evidence"] == [
        {
            "extraction_path": ["trees", 0, "taxon"],
            "prediction_path": None,
            "anchor": "pine",
            "spans": [(2, 6), (14, 18)],
        },
        {
            "extraction_path": ["trees", 0, "habitat"],
            "prediction_path": None,
            "anchor": "pine tree",
            "spans": [(2, 12), (14, 23)],
            "confidence": 4,
        },
        {
            "extraction_path": ["trees", 0, "trend"],
            "prediction_path": None,
            "anchor": "missing",
            "spans": [],
        },
    ]


def test_identical_trend_records_keep_separate_evidence() -> None:
    """Keep distinct anchors attached to their own occurrence in the prediction."""
    row = {
        "text": "grew and rose",
        "structured": {"organism_trends": [{"Trend": "increase"}, {"Trend": "increase"}]},
        "structured_with_metadata": {
            "organism_trends": [
                {"Trend": {"content": "increase", "evidence_anchor": anchor}}
                for anchor in ("grew", "rose")
            ]
        },
    }
    document = prepare_inspection({"sample.pdf": row})["documents"][0]
    evidence = document["requests"][0]["evidence"]
    assert [item["anchor"] for item in evidence] == ["grew", "rose"]
    for i, item in enumerate(evidence):
        assert (
            item["extraction_path"] == item["prediction_path"] == ["organism_trends", i, "Trend"]
        )


def test_export_preserves_single_request_metadata() -> None:
    """Keep arbitrary extra fields without repeating document or request fields."""
    metadata = {
        "errors": ["ParseError: response needed repair"],
        "backend_metadata": {"usage": {"input_tokens": 4}},
        "messages": {"user": "Inspect the source."},
        "future_field": None,
    }
    result = prepare_inspection(
        {
            "sample.pdf": {
                "file_name": "sample.pdf",
                "text": "source",
                "text_hash": sha256(b"source").hexdigest(),
                "structured": {},
                "structured_with_metadata": {},
                "reasoning_content": "Saved reasoning",
                **metadata,
            }
        }
    )
    request = result["documents"][0]["requests"][0]
    assert request == {
        "start": 0,
        "end": 6,
        "extraction": {},
        "evidence": [],
        "reasoning": "Saved reasoning",
        "metadata": metadata,
    }


def test_export_preserves_every_aligned_request_column() -> None:
    """Retain unknown columns and their nullable entries at the original call index."""
    result = prepare_inspection(
        {
            "sample.pdf": {
                "text": "source",
                "structured": {},
                "structured_with_metadata_list": [None, {}],
                "errors_list": [["ParseError: invalid response"], []],
                "backend_metadata_list": [None, {"usage": {"input_tokens": 4}}],
                "custom_list": ["first", {"label": "second"}],
                "missing_list": None,
            }
        }
    )
    first, second = result["documents"][0]["requests"]
    assert (first["start"], first["end"], second["start"], second["end"]) == (0, 6, 0, 6)
    assert first["metadata"] == {
        "errors": ["ParseError: invalid response"],
        "backend_metadata": None,
        "custom": "first",
        "missing": None,
    }
    assert second["metadata"] == {
        "errors": [],
        "backend_metadata": {"usage": {"input_tokens": 4}},
        "custom": {"label": "second"},
        "missing": None,
    }


@pytest.mark.parametrize("final_prediction", [None, {"habitat": ["forest"]}])
def test_export_cli_joins_compressed_source_by_filename_and_flags_mismatch(
    tmp_path, monkeypatch, capsys, final_prediction
):
    """Keep filename matches and skip filenames missing from the archive.

    Args:
        tmp_path: Temporary directory for the prediction, archive, and output files.
        monkeypatch: Fixture for setting the CLI arguments.
        capsys: Fixture for reading the skipped-file warning.
        final_prediction: Saved result to round-trip, including an absent prediction.
    """
    predictions = tmp_path / "predictions.jsonl"
    sources = tmp_path / "texts.jsonl.gz"
    output = tmp_path / "inspection.json"
    text = "sample\r\nforest"
    different_text = "sample\nforest"
    habitat = {"content": "forest", "evidence_anchor": "forest", "confidence": 4}
    digest = sha256(text.encode("utf-8")).hexdigest()
    predictions.write_text(
        "\n".join(
            json.dumps(
                {
                    "file_name": name,
                    "text_hash": digest,
                    "structured": final_prediction,
                    "structured_with_metadata": {"habitat": [habitat]},
                    "reasoning_content": "The sample mentions forest.",
                    "character_end": len(text),
                }
            )
            for name in ("correct.pdf", "different.pdf", "missing.pdf")
        ),
        encoding="utf-8",
    )
    with gzip.open(sources, "wt", encoding="utf-8") as file:
        for name, content in (("correct.pdf", text), ("different.pdf", different_text)):
            file.write(
                json.dumps({"file_name": name, "text": content, "text_hash": digest}) + "\n"
            )

    monkeypatch.setattr(
        sys,
        "argv",
        ["inspection", str(predictions), "--texts", str(sources), "--output", str(output)],
    )
    main()

    result = json.loads(output.read_text(encoding="utf-8"))
    schema_path = PROJ_ROOT / "docs" / "prediction-dashboard" / "inspection.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(result)
    assert result["version"] == 1
    assert result["skipped"] == ["missing.pdf"]
    assert "Warning: skipped 1" in capsys.readouterr().err
    correct, different = result["documents"]
    assert (correct["file_name"], correct["text"]) == ("correct.pdf", text)
    assert (different["file_name"], different["text"]) == ("different.pdf", different_text)
    assert "text_hash_mismatch" not in correct
    assert different["text_hash_mismatch"] is True
    for document in (correct, different):
        assert document["prediction"] == final_prediction
        (request,) = document["requests"]
        assert (request["start"], request["end"]) == (0, len(document["text"]))
        assert request["reasoning"] == "The sample mentions forest."
        (evidence,) = request["evidence"]
        assert evidence["confidence"] == 4
        assert evidence["spans"] == [[document["text"].index("forest"), len(document["text"])]]
        assert evidence["prediction_path"] == (["habitat", 0] if final_prediction else None)


@pytest.mark.parametrize(
    "options",
    [
        ["--reference", "ref.jsonl", "--reference-format", "faktencheck"],
        ["--reference", "ref.jsonl", "--prediction-schema", "EcosystemStudyFeaturesAll"],
        ["--reference-format", "faktencheck", "--prediction-schema", "EcosystemStudyFeaturesAll"],
    ],
)
def test_comparison_requires_all_three_options(options, monkeypatch, capsys):
    """Report incomplete comparisons before trying to open any input files.

    Args:
        options: Incomplete reference and schema arguments.
        monkeypatch: Fixture for setting the CLI arguments.
        capsys: Fixture for reading the argument error.
    """
    monkeypatch.setattr(
        sys, "argv", ["inspection", "predictions.jsonl", "--output", "out.json", *options]
    )
    with pytest.raises(SystemExit, match="2"):
        main()
    assert "must be supplied together" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("name", "hint"),
    [
        ("EcosystemStudyFeaturesCore", "EcosystemStudyFeaturesCoreFields"),
        ("faktencheck-core", "kibad_llm.schema.types"),
    ],
)
def test_unknown_prediction_schema(name, hint, monkeypatch, capsys) -> None:
    """Suggest close class names without steering current Core runs to the legacy schema."""
    monkeypatch.setattr(sys, "argv", ["inspection", "--prediction-schema", name])
    with pytest.raises(SystemExit, match="2"):
        main()
    error = capsys.readouterr().err
    assert "--prediction-schema" in error
    assert name in error
    assert hint in error


@pytest.mark.parametrize(
    "value", ["{", "null", "[]", '{"taxa":"name"}', '{"taxa":["name"]}', '{"taxa":[[1]]}']
)
def test_cli_rejects_malformed_record_identities(value, monkeypatch, capsys) -> None:
    """Reject malformed JSON and incorrectly nested groups before reading files."""
    monkeypatch.setattr(sys, "argv", ["inspection", "--record-identities", value])
    with pytest.raises(SystemExit, match="2"):
        main()
    assert "argument --record-identities: Expected a JSON object" in capsys.readouterr().err


@pytest.mark.parametrize("options", [["--record-identities", "{}"], ["--include-full-reference"]])
def test_reference_options_require_comparison_inputs(options, monkeypatch, capsys) -> None:
    """Reject options that have no effect without a reference."""
    args = ["inspection", "predictions.jsonl", "--output", "out.json", *options]
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit, match="2"):
        main()
    assert f"{options[0]} requires --reference" in capsys.readouterr().err


def test_cli_forwards_record_identities_and_full_reference(tmp_path, monkeypatch) -> None:
    """Pair services by term across categories and save the extra reference field."""
    predictions = tmp_path / "predictions.jsonl"
    reference = tmp_path / "reference.jsonl"
    output = tmp_path / "inspection.json"
    predictions.write_text(
        '{"file_name":"sample.pdf","text":"water","structured_with_metadata":{},'
        '"structured":{"ecosystem_service":[{"category":"A","term":"water"}]}}',
        encoding="utf-8",
    )
    reference.write_text(
        '{"zotitem_ptr_id":"sample","notes":"review",'
        '"ecosystem_service":[{"category":"B","term":"water"}]}',
        encoding="utf-8",
    )
    args = [
        "inspection",
        str(predictions),
        "--reference",
        str(reference),
        "--reference-format",
        "faktencheck",
        "--prediction-schema",
        "EcosystemStudyFeaturesAll",
        "--record-identities",
        '{"ecosystem_service":[["term"]]}',
        "--include-full-reference",
        "--output",
        str(output),
    ]
    monkeypatch.setattr(sys, "argv", args)
    main()
    document = json.loads(output.read_text(encoding="utf-8"))["documents"][0]
    (service,) = document["comparison"]["fields"]["ecosystem_service"]["items"]
    assert service["fields"]["term"]["status"] == "correct"
    assert document["reference"]["notes"] == "review"


@pytest.mark.parametrize(
    ("overrides", "error"),
    [
        ({"unknown": ()}, "unknown"),
        ({"habitat": ()}, "record list"),
        ({"ecosystem_type": (("term",),)}, "ecosystem_type.*reference"),
        ({"taxa": ((),)}, "at least one field"),
        ({"taxa": (("species_group", "species_group"),)}, "distinct field names"),
        ({"taxa": (("typo",),)}, "schema field taxa.typo"),
        ({"taxa": (("species_group",), ("german_name",))}, "taxa.german_name.*reference"),
    ],
)
def test_validate_explicit_identities_against_schema_and_reference(overrides, error) -> None:
    """Check every explicit fallback against dataset coverage, even before the first document."""
    references = References({}, fields={"taxa": {"species_group": {}}, "habitat": {}})
    with pytest.raises(ValueError, match=error):
        prepare_inspection(
            {},
            references=references,
            prediction_schema="faktencheck-core-legacy",
            record_identities=overrides,
        )


def test_compares_only_annotated_fields_and_keeps_ungraded_evidence() -> None:
    """Align partial references by covered fields without losing evidence or indices."""
    references = References(
        {"sample": {"taxa": [{"species_group": "birds"}, {"species_group": "plants"}]}},
        fields={"taxa": {"species_group": {}}, "habitat": {}},
    )
    taxa = [
        {"species_group": "plants", "german_name": "Eiche"},
        {"species_group": "birds", "german_name": "Amsel"},
    ]
    row = {
        "text": "Eiche",
        "structured": {"taxa": taxa, "habitat": ["forest"]},
        "structured_with_metadata": {
            "taxa": [
                {
                    "species_group": "plants",
                    "german_name": {"content": "Eiche", "evidence_anchor": "Eiche"},
                }
            ]
        },
    }
    result = prepare_inspection(
        {"sample.pdf": row},
        references=references,
        prediction_schema="EcosystemStudyFeaturesCoreFields",
    )
    (document,) = result["documents"]
    assert document["prediction"] == row["structured"]
    fields = document["comparison"]["fields"]
    # An absent annotation in one row differs from an entirely unannotated field.
    assert fields["habitat"]["items"][0]["status"] == "missing-reference"
    plants, birds = fields["taxa"]["items"]
    for i, record in enumerate((plants, birds)):
        group = record["fields"]["species_group"]
        assert group["status"] == "correct"
        assert group["reference_path"] == ["taxa", 1 - i, "species_group"]
        name = record["fields"]["german_name"]
        assert name["status"] == "ungraded"
        assert name["prediction_path"] == ["taxa", i, "german_name"]
    evidence = document["requests"][0]["evidence"][0]
    assert evidence["prediction_path"] == plants["fields"]["german_name"]["prediction_path"]


def test_full_reference_only_changes_the_saved_reference() -> None:
    """Keep the original annotation for later use without changing grades or evidence."""
    reference = {"taxa": [{"species_group": "plants", "collective_term": False}]}
    references = References(
        {"sample": reference}, fields={"taxa": {"species_group": {}, "collective_term": {}}}
    )
    taxon = {"species_group": "plants", "german_name": "Eiche"}
    name = {"content": "Eiche", "evidence_anchor": "Eiche"}
    row = {
        "text": "Eiche",
        "structured": {"taxa": [taxon]},
        "structured_with_metadata": {"taxa": [{**taxon, "german_name": name}]},
    }
    predictions: Rows = {"sample.pdf": row}
    default = prepare_inspection(
        predictions, references=references, prediction_schema="faktencheck-core-legacy"
    )
    full = prepare_inspection(
        predictions,
        references=references,
        prediction_schema="faktencheck-core-legacy",
        include_full_reference=True,
    )
    (document,) = default["documents"]
    assert document["reference"] == {"taxa": [{"species_group": "plants"}]}
    assert full["documents"] == [{**document, "reference": reference}]
    (record,) = document["comparison"]["fields"]["taxa"]["items"]
    assert record["fields"]["species_group"]["status"] == "correct"
    assert record["fields"]["german_name"]["status"] == "ungraded"
    (evidence,) = document["requests"][0]["evidence"]
    assert evidence["prediction_path"] == ["taxa", 0, "german_name"]


def test_full_reference_requires_references() -> None:
    """Reject a request for the full reference when no dataset was supplied."""
    with pytest.raises(ValueError, match="full reference requires"):
        prepare_inspection({}, include_full_reference=True)


def test_only_the_document_comparison_grades_evidence() -> None:
    """Keep request evidence independent of the optional reference."""
    habitat = {"habitat": ["forest"]}
    row = {
        "text": "forest",
        "structured": habitat,
        "structured_with_metadata": {
            "habitat": [{"content": "forest", "evidence_anchor": "forest"}]
        },
    }
    predictions: Rows = {"sample.pdf": row}
    references = References({"sample": habitat}, fields={"habitat": {}})
    graded = prepare_inspection(
        predictions, references=references, prediction_schema="EcosystemStudyFeaturesCoreFields"
    )["documents"][0]
    ungraded = prepare_inspection(predictions)["documents"][0]
    assert graded["requests"] == ungraded["requests"]
    assert graded["comparison"]["fields"]["habitat"]["items"][0]["status"] == "correct"


def test_export_distinguishes_empty_reference_from_unavailable_reference() -> None:
    """Keep availability even when both documents have identical comparison trees."""
    row = {"text": "source", "structured": {"habitat": []}, "structured_with_metadata": {}}
    references = References({"known": {}}, fields={"habitat": {}})
    result = prepare_inspection(
        {"known.pdf": row, "unknown.pdf": row},
        references=references,
        prediction_schema="EcosystemStudyFeaturesCoreFields",
    )
    known, unknown = result["documents"]
    assert known["reference"] == {}
    assert unknown["reference"] is None
    assert known["comparison"] == unknown["comparison"]
    assert known["prediction"] == unknown["prediction"] == row["structured"]
    assert all("has_reference" not in document for document in result["documents"])


def test_export_uses_filename_when_hash_is_unavailable() -> None:
    """Older predictions can use archive text even without a saved hash."""
    result = prepare_inspection(
        {"sample.pdf": {"structured_with_metadata": {}}},
        {"sample.pdf": {"text": "source"}},
    )
    document = result["documents"][0]
    assert document["text"] == "source"
    assert "text_hash_mismatch" not in document


def test_export_keeps_embedded_text_on_hash_mismatch() -> None:
    """Embedded text remains preferred and shorter text can precede a saved request."""
    original = "the original text"
    result = prepare_inspection(
        {
            "sample.pdf": {
                "text": "fern",
                "text_hash": sha256(original.encode("utf-8")).hexdigest(),
                "structured_with_metadata_list": [
                    {"taxon": {"content": "fern", "evidence_anchor": "fern"}},
                    {"taxon": {"content": "oak", "evidence_anchor": "oak"}},
                ],
                "character_start_list": [0, 7],
                "character_end_list": [7, len(original)],
            }
        },
        {"sample.pdf": {"text": original}},
    )
    document = result["documents"][0]
    assert document["text"] == "fern"
    assert document["text_hash_mismatch"] is True
    first, second = document["requests"]
    assert first["end"] == 4
    assert first["evidence"][0]["spans"] == [(0, 4)]
    assert second["start"] == second["end"] == 4
    assert second["evidence"][0]["spans"] == []


@pytest.mark.parametrize("final_prediction", [[], "forest"])
def test_export_rejects_non_object_predictions(final_prediction):
    """Report the document whose saved result falls outside the inspection contract.

    Args:
        final_prediction: Non-object saved result that the exporter must reject.
    """
    with pytest.raises(ValueError, match=r"sample\.pdf: structured prediction must be"):
        prepare_inspection(
            {
                "sample.pdf": {
                    "text": "source",
                    "structured": final_prediction,
                    "structured_with_metadata": {},
                }
            }
        )


def test_source_archive_required_for_external_only_predictions():
    """An export without embedded or supplied Markdown explains how to continue."""
    with pytest.raises(ValueError, match=r"sample\.pdf.*--texts"):
        prepare_inspection({"sample.pdf": {"structured_with_metadata": {}}})


@pytest.mark.parametrize("column", ["character_end_list", "future_field_list"])
def test_misaligned_call_metadata_names_the_document(column: str):
    """Report the document and column when saved request lists are misaligned.

    Args:
        column: Saved request column to supply with the wrong length.
    """
    with pytest.raises(ValueError, match=rf"sample\.pdf: {column}"):
        prepare_inspection(
            {
                "sample.pdf": {
                    "text": "source",
                    "structured_with_metadata_list": [{}],
                    "character_start_list": [0],
                    "character_end_list": [6],
                    **{column: []},
                }
            }
        )
