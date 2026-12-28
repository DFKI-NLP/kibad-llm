import json
import logging
import sys
from unittest.mock import Mock, call

import pytest

from kibad_llm.normalization import gbif
from kibad_llm.normalization.cli import (
    _normalize_values,
    _process_json_object,
    main,
    process_json_lines_file,
)
from kibad_llm.normalization.types import NormalizationResult


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            "Fagus sylvatica L.",
            ({"normalized": "Fagus sylvatica L."}, 1, 1),
        ),
        (
            ["Abies alba Mill.", "Pinus sylvestris L."],
            ([{"normalized": "Abies alba Mill."}, None], 2, 1),
        ),
    ],
)
def test_normalize_values_returns_normalized_values_and_statistics(
    value: str | list[str],
    expected: tuple[dict[str, str] | list[dict[str, str] | None], int, int],
) -> None:
    """Unwrap single values and lists while collecting statistics."""

    def normalize(name: str) -> NormalizationResult:
        """Return a successful match for every name except pine."""
        if name == "Pinus sylvestris L.":
            return NormalizationResult(value=None, is_normalized=False)
        return NormalizationResult(value={"normalized": name}, is_normalized=True)

    assert _normalize_values(value, normalizer=normalize) == expected


def test_process_json_object_rejects_non_string_list_entries() -> None:
    """Reject mixed input lists before normalization."""
    with pytest.raises(TypeError, match="Values lists must contain only strings"):
        _process_json_object(
            {"species": ["Abies alba Mill.", {"species": "Pinus sylvestris L."}]},
            [],
            "species",
            "normalized_species",
            normalizer=lambda _: NormalizationResult(value={}, is_normalized=True),
        )


def test_process_json_object_normalizes_values_in_nested_dicts_and_lists() -> None:
    """Preserve nested input order and count successful normalizations."""
    json_object = {
        "groups": [
            {
                "observations": {
                    "entries": [
                        {"species": ["Abies alba Mill.", "Pinus sylvestris L."]},
                        {"species": "Fagus sylvatica L."},
                    ]
                }
            }
        ]
    }
    normalize = Mock(
        side_effect=[
            NormalizationResult(value={"normalized": "Abies alba Mill."}, is_normalized=True),
            NormalizationResult(value=None, is_normalized=False),
            NormalizationResult(value={"normalized": "Fagus sylvatica L."}, is_normalized=True),
        ]
    )

    assert _process_json_object(
        json_object,
        ["groups", "observations", "entries"],
        "species",
        "normalized_species",
        normalizer=normalize,
    ) == (3, 2)

    assert json_object == {
        "groups": [
            {
                "observations": {
                    "entries": [
                        {
                            "species": ["Abies alba Mill.", "Pinus sylvestris L."],
                            "normalized_species": [{"normalized": "Abies alba Mill."}, None],
                        },
                        {
                            "species": "Fagus sylvatica L.",
                            "normalized_species": {"normalized": "Fagus sylvatica L."},
                        },
                    ]
                }
            }
        ]
    }
    assert normalize.call_args_list == [
        call("Abies alba Mill."),
        call("Pinus sylvestris L."),
        call("Fagus sylvatica L."),
    ]


def test_process_json_lines_file_writes_normalized_json_line_and_statistics(
    caplog,
    tmp_path,
) -> None:
    """Write successful and missing values and count only successful normalizations."""
    input_path = tmp_path / "input.jsonl"
    output_path = tmp_path / "output.jsonl"
    input_path.write_text('{"species": "Dörjes"}\n{"species": "Unknown"}\n', encoding="utf-8")
    normalization_by_input = {
        "Dörjes": NormalizationResult(value={"normalized": "Dörjes"}, is_normalized=True),
        "Unknown": NormalizationResult(value=None, is_normalized=False),
    }
    caplog.set_level(logging.INFO, logger="kibad_llm.normalization.cli")
    process_json_lines_file(
        input_path=input_path,
        output_path=output_path,
        read_key="species",
        write_key="normalized_species",
        normalizer=normalization_by_input.__getitem__,
    )

    assert output_path.read_text(encoding="utf-8") == (
        '{"species": "Dörjes", "normalized_species": {"normalized": "Dörjes"}}\n'
        '{"species": "Unknown", "normalized_species": null}\n'
    )
    assert "Processed 2 lines, normalized 1 values out of 2 processed." in caplog.messages


def test_process_json_lines_file_counts_by_status_when_values_are_identical(
    caplog, tmp_path
) -> None:
    """Write only the values and count successful inputs and occurrences by status."""
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    source.write_text('{"names": ["match", "fallback", "missing", "match"]}\n')
    normalization_by_input = {
        "match": NormalizationResult(value={}, is_normalized=True),
        "fallback": NormalizationResult(value={}, is_normalized=False),
        "missing": NormalizationResult(value=None, is_normalized=False),
    }
    caplog.set_level(logging.INFO, logger="kibad_llm.normalization.cli")

    process_json_lines_file(
        input_path=source,
        output_path=output,
        read_key="names",
        write_key="normalized",
        normalizer=normalization_by_input.__getitem__,
    )

    assert json.loads(output.read_text())["normalized"] == [{}, {}, None, {}]
    assert "Normalized values found: 1" in caplog.messages
    assert "Processed 1 lines, normalized 2 values out of 4 processed." in caplog.messages


def test_process_json_lines_file_writes_default_jsonl_beside_input(tmp_path) -> None:
    """Write the selected output and leave the input file in place."""
    input_path = tmp_path / "input.jsonl"
    input_path.write_text('{"species": "Abies alba Mill."}\n')
    output_path = tmp_path / "input_species_normalized.jsonl"

    process_json_lines_file(
        input_path=input_path,
        output_path=output_path,
        read_key="species",
        write_key="species_normalized",
        normalizer=lambda _: NormalizationResult(
            value={"normalized": "Abies alba"}, is_normalized=True
        ),
    )

    assert output_path.read_text() == (
        '{"species": "Abies alba Mill.", "species_normalized": {"normalized": "Abies alba"}}\n'
    )


def test_process_json_lines_file_replaces_input_and_writes_backup(tmp_path) -> None:
    """Preserve the original JSON Lines file when replacing its contents."""
    input_path = tmp_path / "input.jsonl"
    backup_path = tmp_path / "input_species_backup.jsonl"
    original_content = '{"species": "Abies alba Mill."}\n'
    input_path.write_text(original_content)

    process_json_lines_file(
        input_path=input_path,
        output_path=backup_path,
        read_key="species",
        write_key="species_normalized",
        normalizer=lambda _: NormalizationResult(
            value={"normalized": "Abies alba"}, is_normalized=True
        ),
        replace_input=True,
    )

    assert backup_path.read_text() == original_content
    assert input_path.read_text() == (
        '{"species": "Abies alba Mill.", "species_normalized": {"normalized": "Abies alba"}}\n'
    )


@pytest.mark.parametrize(
    ("args", "expected"), [([], gbif.METHOD.help), (["gbif"], gbif.METHOD.description)]
)
def test_main_shows_provider_help(monkeypatch, capsys, args, expected) -> None:
    """Use the provider's short help and full subcommand description."""
    monkeypatch.setattr(sys, "argv", ["normalization", *args, "--help"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 0
    assert expected in " ".join(capsys.readouterr().out.split())


def test_main_creates_gbif_normalizer_with_default_options(monkeypatch, tmp_path) -> None:
    """The GBIF CLI returns the complete match and its normalization status by default."""
    process = Mock()
    response = Mock()
    response.json.return_value = {
        "usage": {"canonicalName": "Abies alba"},
        "diagnostics": {"matchType": "EXACT"},
    }
    get = Mock(return_value=response)
    monkeypatch.setattr("kibad_llm.normalization.cli.process_json_lines_file", process)
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", get)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "normalization",
            "gbif",
            "--input-paths",
            str(tmp_path / "input.jsonl"),
            "--read-key",
            "species",
        ],
    )

    main()

    process.assert_called_once()
    process_arguments = dict(process.call_args.kwargs)
    normalizer = process_arguments.pop("normalizer")
    assert process_arguments == {
        "input_path": tmp_path / "input.jsonl",
        "read_key": "species",
        "output_path": tmp_path / "input_species_normalized.jsonl",
        "write_key": "gbif_normalized",
        "parent_keys": [],
        "encoding": "utf-8",
        "replace_input": False,
    }
    assert normalizer("Abies alba Mill.") == NormalizationResult(
        value={
            "usage": {"canonicalName": "Abies alba"},
            "diagnostics": {"matchType": "EXACT"},
            "classification": {},
        },
        is_normalized=True,
    )
    get.assert_called_once_with(
        gbif.GBIF_SPECIES_MATCH_URL,
        params={"scientificName": "Abies alba Mill."},
        timeout=10,
    )


@pytest.mark.parametrize(
    "fields", [["acceptedUsage.key", "comparisonKey"], ["acceptedUsage.key"], ["usage.authorship"]]
)
def test_gbif_comparison_counts_ignore_fallbacks_after_field_selection(
    monkeypatch, tmp_path, caplog, fields
) -> None:
    """Keep fallback values in JSON but count only GBIF identifiers, including for lists."""
    source = tmp_path / "input.jsonl"
    source.write_text(
        '{"taxa": [{"name": "Plecoptera"}, {"name": "Unknown"}]}\n'
        '{"taxa": [{"name": ["Insecta", "Plecoptera", "Insecta"]}]}\n'
    )
    usage = {"key": "216", "canonicalName": "Insecta", "status": "ACCEPTED"}
    matches = {
        "Insecta": {"usage": usage, "diagnostics": {"matchType": "EXACT"}},
        "Plecoptera": {"usage": usage, "diagnostics": {"matchType": "HIGHERRANK"}},
        "Unknown": {"diagnostics": {"matchType": "NONE"}},
    }

    def match_name(url, *, params, timeout):
        """Return a GBIF response for the requested scientific name."""
        response = Mock()
        response.json.return_value = matches[params["scientificName"]]
        return response

    get = Mock(side_effect=match_name)
    monkeypatch.setattr("kibad_llm.normalization.gbif.requests.get", get)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "normalization",
            "gbif",
            "--input-paths",
            str(source),
            "--read-key",
            "name",
            "--parent-keys",
            "taxa",
            "--fill-missing-accepted-usage",
            "--add-comparison-key",
            "--response-fields",
            *fields,
        ],
    )
    caplog.set_level(logging.INFO, logger="kibad_llm.normalization.cli")

    main()

    rows = (tmp_path / "input_name_normalized.jsonl").read_text().splitlines()
    exact: dict = {"acceptedUsage": {"key": "216"}} if "acceptedUsage.key" in fields else {}
    higher = exact.copy()
    unknown: dict = {}
    if "comparisonKey" in fields:
        exact["comparisonKey"] = "gbif:216"
        higher["comparisonKey"] = "name:Plecoptera"
        unknown["comparisonKey"] = "name:Unknown"
    assert [t["gbif_normalized"] for t in json.loads(rows[0])["taxa"]] == [higher, unknown]
    assert json.loads(rows[1])["taxa"][0]["gbif_normalized"] == [exact, higher, exact]
    assert get.call_count == 3
    assert "Normalized values found: 1" in caplog.messages
    assert "Processed 2 lines, normalized 2 values out of 5 processed." in caplog.messages


def test_main_replaces_input_and_uses_default_backup_path(monkeypatch, tmp_path) -> None:
    process = Mock()
    monkeypatch.setattr("kibad_llm.normalization.cli.process_json_lines_file", process)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "normalization",
            "gbif",
            "--input-paths",
            str(tmp_path / "input.jsonl"),
            "--read-key",
            "species",
            "--replace-input",
        ],
    )

    main()

    process.assert_called_once()
    process_arguments = dict(process.call_args.kwargs)
    process_arguments.pop("normalizer")
    assert process_arguments == {
        "input_path": tmp_path / "input.jsonl",
        "read_key": "species",
        "output_path": tmp_path / "input_species_backup.jsonl",
        "write_key": "gbif_normalized",
        "parent_keys": [],
        "encoding": "utf-8",
        "replace_input": True,
    }
