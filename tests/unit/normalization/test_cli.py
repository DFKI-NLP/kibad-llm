"""Exercise JSON Lines normalization and reference reuse through the public API and CLI."""

import json
import logging
import sys
from unittest.mock import Mock, call

import pytest

from kibad_llm.normalization import gbif
from kibad_llm.normalization.cli import (
    NORMALIZATION_METHODS,
    main,
    process_json_lines_file,
)
from kibad_llm.normalization.types import NormalizationMethod, NormalizationResult


def _result(value, is_normalized: bool) -> dict:
    """Return the expected JSON object for one input and provider."""
    return {"value": value, "is_normalized": is_normalized}


def _run_cli(monkeypatch, *args) -> None:
    """Run the CLI with paths and options in their command-line order."""
    monkeypatch.setattr(sys, "argv", ["normalization", *map(str, args)])
    main()


def test_process_json_lines_file_preserves_fields_methods_and_order(tmp_path, caplog) -> None:
    """Process nested values once and skip missing or null fields without changing siblings."""
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    sibling = _result({"label": "saved"}, True)
    entries: list[dict] = [
        {
            "species": ["Unknown", "Dörjes", "Unknown"],
            "normalized": {"species": {"other": [sibling] * 3}, "genus": {"local": sibling}},
        },
        {"species": "Dörjes", "normalized": None},
        {"species": []},
        {"species": None},
        {},
    ]
    source.write_text(json.dumps({"groups": [{"entries": entries}]}) + "\n", encoding="utf-8")
    match = _result({"name": "Dörjes"}, True)
    missing = _result(None, False)
    normalize = Mock(
        side_effect={
            "Dörjes": NormalizationResult(**match),
            "Unknown": NormalizationResult(**missing),
        }.__getitem__
    )
    caplog.set_level(logging.INFO, logger="kibad_llm.normalization.cli")

    process_json_lines_file(
        input_path=source,
        output_path=output,
        read_key="species",
        write_key="normalized",
        normalizer=normalize,
        method="local",
        parent_keys=["groups", "entries"],
    )

    entries[0]["normalized"]["species"]["local"] = [missing, match, missing]
    entries[1]["normalized"] = {"species": {"local": match}}
    entries[2]["normalized"] = {"species": {"local": []}}
    assert json.loads(output.read_text(encoding="utf-8")) == {"groups": [{"entries": entries}]}
    assert normalize.call_args_list == [call("Dörjes"), call("Unknown")]
    assert "Normalized values found: 1" in caplog.messages
    assert "Processed 1 lines, normalized 2 values out of 4 processed." in caplog.messages


@pytest.mark.parametrize("value", [42, ["Abies alba", {"species": "Pinus sylvestris"}]])
def test_process_json_lines_file_rejects_non_strings(value, tmp_path) -> None:
    """Reject malformed scalars and lists before calling the provider."""
    source = tmp_path / "input.jsonl"
    source.write_text(json.dumps({"species": value}) + "\n")
    normalize = Mock()
    with pytest.raises(TypeError, match="string"):
        process_json_lines_file(
            input_path=source,
            output_path=tmp_path / "output.jsonl",
            read_key="species",
            write_key="normalized",
            normalizer=normalize,
            method="local",
        )
    normalize.assert_not_called()


@pytest.mark.parametrize(
    ("args", "expected"), [([], gbif.METHOD.help), (["gbif"], gbif.METHOD.description)]
)
def test_main_shows_provider_help(monkeypatch, capsys, args, expected) -> None:
    """Use the provider's short help and full subcommand description."""
    with pytest.raises(SystemExit) as exc:
        _run_cli(monkeypatch, *args, "--help")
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

    _run_cli(
        monkeypatch, "gbif", "--input-paths", tmp_path / "input.jsonl", "--read-key", "species"
    )

    process.assert_called_once()
    process_arguments = dict(process.call_args.kwargs)
    normalizer = process_arguments.pop("normalizer")
    assert process_arguments == {
        "input_path": tmp_path / "input.jsonl",
        "read_key": "species",
        "output_path": tmp_path / "input_species_normalized.jsonl",
        "write_key": "normalized",
        "method": "gbif",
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
def test_gbif_counts_partial_matches_after_field_selection(
    monkeypatch, tmp_path, caplog, fields
) -> None:
    """Count higher-rank matches even when the selected fields hide all taxon data."""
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
    caplog.set_level(logging.INFO, logger="kibad_llm.normalization.cli")

    _run_cli(
        monkeypatch,
        "gbif",
        "--input-paths",
        source,
        "--read-key",
        "name",
        "--parent-keys",
        "taxa",
        "--fill-missing-accepted-usage",
        "--add-comparison-key",
        "--response-fields",
        *fields,
    )

    rows = (tmp_path / "input_name_normalized.jsonl").read_text().splitlines()
    exact: dict = {"acceptedUsage": {"key": "216"}} if "acceptedUsage.key" in fields else {}
    higher = exact.copy()
    unknown: dict = {}
    if "comparisonKey" in fields:
        exact["comparisonKey"] = "gbif:216"
        higher["comparisonKey"] = "name:Plecoptera"
        unknown["comparisonKey"] = "name:Unknown"
    exact_result = _result(exact, True)
    higher_result = _result(higher, True)
    assert [t["normalized"]["name"]["gbif"] for t in json.loads(rows[0])["taxa"]] == [
        higher_result,
        _result(unknown, False),
    ]
    assert json.loads(rows[1])["taxa"][0]["normalized"]["name"]["gbif"] == [
        exact_result,
        higher_result,
        exact_result,
    ]
    assert get.call_count == 3
    assert "Normalized values found: 2" in caplog.messages
    assert "Processed 2 lines, normalized 4 values out of 5 processed." in caplog.messages


@pytest.fixture
def local_provider(monkeypatch) -> Mock:
    """Register a provider without GBIF options or reference processing."""
    normalize = Mock(return_value=NormalizationResult(value={"label": "new"}, is_normalized=True))
    method = NormalizationMethod(
        add_arguments=lambda parser: None,
        create_normalizer=lambda args: normalize,
        help="Local lookup",
        description="Normalize labels locally.",
    )
    monkeypatch.setitem(NORMALIZATION_METHODS, "local", method)
    return normalize


@pytest.mark.parametrize("existing", ["old result", {"labels": 42}])
def test_invalid_output_path_preserves_input(monkeypatch, tmp_path, local_provider, existing):
    """Detect incompatible output fields before normalizing or replacing a file."""
    source = tmp_path / "input.jsonl"
    original = json.dumps({"labels": "Unknown", "normalized": existing}) + "\n"
    source.write_text(original)
    with pytest.raises(ValueError, match="normalized.labels"):
        _run_cli(
            monkeypatch,
            "local",
            "--input-paths",
            source,
            "--read-key",
            "labels",
            "--replace-input",
        )
    local_provider.assert_not_called()
    assert source.read_text() == original
    assert not (tmp_path / "input_labels_backup.jsonl").exists()


@pytest.mark.parametrize("root", [False, True])
def test_reference_cache_reuses_complete_results_across_files(
    monkeypatch, tmp_path, local_provider, caplog, root
) -> None:
    """Use the prediction parents by default and read root entries with an explicit empty path."""
    cache = tmp_path / "references.jsonl"
    saved = [_result(None, False), _result({}, True), _result({}, False)]
    names = ["Unknown", "Match", "Fallback"]
    reference = {"labels": names, "results": {"labels": {"local": saved}}}
    original = json.dumps(reference if root else {"items": [reference]}) + "\n"
    cache.write_text(original)
    first, second = tmp_path / "first.jsonl", tmp_path / "second.jsonl"
    for source in (first, second):
        source.write_text(json.dumps({"items": [{"labels": [*names, "match", "Match"]}]}) + "\n")
    caplog.set_level(logging.INFO, logger="kibad_llm.normalization.cli")

    _run_cli(
        monkeypatch,
        "local",
        "--input-paths",
        first,
        second,
        "--read-key",
        "labels",
        "--write-key",
        "results",
        "--parent-keys",
        "items",
        "--reference-path",
        cache,
        *(["--reference-parent-keys"] if root else []),
    )

    local_provider.assert_called_once_with("match")
    assert cache.read_text() == original
    for source in (first, second):
        output = source.with_name(f"{source.stem}_labels_normalized.jsonl")
        results = json.loads(output.read_text())["items"][0]["results"]["labels"]["local"]
        assert results == [*saved, _result({"label": "new"}, True), saved[1]]
    assert caplog.messages.count("Normalized values found: 2") == 2
    assert caplog.messages.count("Processed 1 lines, normalized 3 values out of 5 processed.") == 2


@pytest.mark.parametrize(
    ("names", "methods", "message"),
    [
        (None, {}, "No reference results"),
        ("A", {"other": _result(None, False)}, "Missing result at normalized.names.local"),
        ("A", {"local": {"value": {}}}, "is_normalized"),
        ("A", {"local": {"is_normalized": True}}, "value"),
        ("A", {"local": {"value": {}, "is_normalized": 1}}, "is_normalized"),
        ("A", {"local": _result("invalid", True)}, "value"),
        (["A", "B"], {"local": [_result({}, True)]}, "one result per input"),
        (["A", "A"], {"local": [_result({}, True), _result({}, False)]}, "Conflicting results"),
        (["A", "A"], {"local": [_result({}, False), _result(None, False)]}, "Conflicting results"),
    ],
)
def test_reference_cache_rejects_invalid_results(
    monkeypatch, tmp_path, local_provider, names, methods, message
) -> None:
    """Reject mismatched or ambiguous cached entries before contacting the provider."""
    cache = tmp_path / "references.jsonl"
    cache.write_text(json.dumps({"names": names, "normalized": {"names": methods}}) + "\n")
    source = tmp_path / "input.jsonl"
    source.write_text('{"names": "A"}\n')
    with pytest.raises(ValueError, match=message):
        _run_cli(
            monkeypatch,
            "local",
            "--input-paths",
            source,
            "--read-key",
            "names",
            "--reference-path",
            cache,
        )
    local_provider.assert_not_called()


def _run_with_cache(monkeypatch, source, cache, *options) -> None:
    """Run the GBIF CLI on a file of names with a read-only reference cache."""
    _run_cli(
        monkeypatch,
        "gbif",
        "--input-paths",
        source,
        "--read-key",
        "names",
        "--reference-path",
        cache,
        *options,
    )


@pytest.mark.parametrize("add_comparison_key", [False, True])
def test_gbif_cache_queries_only_missing_names(monkeypatch, tmp_path, caplog, add_comparison_key):
    """Keep cached fallbacks and count matches before filtering out comparison keys."""
    cache = tmp_path / "references.jsonl"
    match = {
        "usage": {"key": "216"},
        "diagnostics": {"matchType": "EXACT", "confidence": 97},
        "comparisonKey": "gbif:216",
    }
    taxon = {"names": "Insecta", "normalized": {"names": {"gbif": _result(match, True)}}}
    fallback = _result({"comparisonKey": "name:Unknown"}, False)
    unknown = {"names": "Unknown", "normalized": {"names": {"gbif": fallback}}}
    original = json.dumps({"taxa": [taxon, unknown, taxon]}) + "\n"
    cache.write_text(original)
    source = tmp_path / "predictions.jsonl"
    source.write_text('{"names": ["Insecta", "Unknown", "insecta", "insecta", " "]}\n')
    response = Mock()
    response.json.return_value = {
        "usage": {"key": "123"},
        "diagnostics": {"matchType": "VARIANT", "confidence": 98},
    }
    get = Mock(return_value=response)
    monkeypatch.setattr(gbif.requests, "get", get)
    options = [
        "--reference-parent-keys",
        "taxa",
        "--min-confidence",
        "97",
        "--fill-missing-accepted-usage",
    ]
    if add_comparison_key:
        options.append("--add-comparison-key")
    caplog.set_level(logging.INFO, logger="kibad_llm.normalization.cli")

    _run_with_cache(monkeypatch, source, cache, *options, "--response-fields", "acceptedUsage.key")

    get.assert_called_once_with(
        gbif.GBIF_SPECIES_MATCH_URL, params={"scientificName": "insecta"}, timeout=10
    )
    assert cache.read_text() == original
    output = json.loads((tmp_path / "predictions_names_normalized.jsonl").read_text())
    live = _result({"acceptedUsage": {"key": "123"}}, True)
    assert output["normalized"]["names"]["gbif"] == [
        _result({"acceptedUsage": {"key": "216"}}, True),
        _result({} if add_comparison_key else None, False),
        live,
        live,
        _result(None, False),
    ]
    assert "Normalized values found: 2" in caplog.messages
    assert "Processed 1 lines, normalized 3 values out of 5 processed." in caplog.messages


@pytest.mark.parametrize(
    ("value", "options", "message"),
    [
        (None, ["--add-comparison-key"], "Missing comparisonKey"),
        ({"usage": {"key": "216"}}, ["--add-comparison-key"], "Missing comparisonKey"),
        ({"comparisonKey": "name:Other"}, ["--add-comparison-key"], "comparisonKey"),
        ({"comparisonKey": "gbif:216"}, [], "Only a comparison key"),
        (
            {
                "comparisonKey": "gbif:216",
                "usage": {"key": "216"},
                "diagnostics": {"confidence": 97},
            },
            ["--min-confidence", "98"],
            "--min-confidence",
        ),
    ],
)
def test_gbif_cache_rejects_unusable_references(monkeypatch, tmp_path, value, options, message):
    """Verify GBIF-specific options and cached keys before querying the service."""
    cache = tmp_path / "references.jsonl"
    saved = _result(value, value is not None)
    reference = {"names": "Insecta", "normalized": {"names": {"gbif": saved}}}
    cache.write_text(json.dumps(reference) + "\n")
    source = tmp_path / "input.jsonl"
    source.write_text('{"names": "Insecta"}\n')
    monkeypatch.delattr("requests.sessions.Session.request")
    with pytest.raises(ValueError, match=message):
        _run_with_cache(monkeypatch, source, cache, *options)


@pytest.mark.parametrize("field", ["comparisonKey", "usage.authorship"])
def test_gbif_cache_keeps_partial_matches_after_field_selection(monkeypatch, tmp_path, field):
    """Only the saved status distinguishes a partial match from an input-only fallback."""
    cache = tmp_path / "references.jsonl"
    names = ["Plecoptera", "Unknown"]
    saved = [
        _result({"comparisonKey": f"name:{name}"} if field == "comparisonKey" else {}, matched)
        for name, matched in zip(names, [True, False], strict=True)
    ]
    reference = {"names": names, "normalized": {"names": {"gbif": saved}}}
    cache.write_text(json.dumps(reference) + "\n")
    source = tmp_path / "input.jsonl"
    source.write_text(json.dumps({"names": names}) + "\n")
    monkeypatch.delattr("requests.sessions.Session.request")

    _run_with_cache(monkeypatch, source, cache, "--add-comparison-key", "--response-fields", field)

    output = json.loads((tmp_path / "input_names_normalized.jsonl").read_text())
    assert output == reference


@pytest.mark.parametrize("destination", ["output", "input", "backup"])
def test_reference_cache_cannot_be_overwritten(monkeypatch, tmp_path, destination) -> None:
    """Protect the cache as an output, an in-place input and a backup path."""
    cache = tmp_path / "references.jsonl"
    cache.write_text('{"names": null}\n')
    source = tmp_path / "input.jsonl"
    source.write_text('{"names": ""}\n')
    with pytest.raises(ValueError, match="Cannot overwrite or replace.*--reference-path"):
        if destination == "input":
            _run_with_cache(monkeypatch, cache, cache, "--replace-input")
        else:
            options = ["--replace-input"] if destination == "backup" else []
            _run_with_cache(monkeypatch, source, cache, *options, "--output-paths", cache)
    assert cache.read_text() == '{"names": null}\n'
    assert source.read_text() == '{"names": ""}\n'


def test_main_replaces_input_and_uses_default_backup_path(monkeypatch, tmp_path, local_provider):
    """Keep the original file in the default backup when replacing input."""
    source = tmp_path / "input.jsonl"
    original = '{"species": "Abies alba"}\n'
    source.write_text(original)

    _run_cli(
        monkeypatch, "local", "--input-paths", source, "--read-key", "species", "--replace-input"
    )

    local_provider.assert_called_once_with("Abies alba")
    assert (tmp_path / "input_species_backup.jsonl").read_text() == original
    result = json.loads(source.read_text())["normalized"]["species"]["local"]
    assert result == _result({"label": "new"}, True)
