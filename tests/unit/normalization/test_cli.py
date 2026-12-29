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
    """Build a serialized normalization result for a test record.

    Args:
        value: Provider output to store, including malformed values for validation tests.
        is_normalized: Whether the provider supplied usable data before field selection.

    Returns:
        The two fields stored under the method name.
    """
    return {"value": value, "is_normalized": is_normalized}


def _run_cli(monkeypatch, *args) -> None:
    """Run the normalization CLI in the current process.

    Args:
        monkeypatch: Replace `sys.argv` for the duration of the test.
        *args: Subcommand, options and values to convert to command-line strings.
    """
    monkeypatch.setattr(sys, "argv", ["normalization", *map(str, args)])
    main()


def test_process_json_lines_file_preserves_fields_methods_and_order(tmp_path, caplog) -> None:
    """Process distinct nested values once and preserve sibling results and input order.

    Args:
        tmp_path: Directory for the nested input and normalized output.
        caplog: Capture coverage counts for distinct names and repeated occurrences.
    """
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
    """Reject malformed scalars and lists before calling the provider.

    Args:
        value: Invalid scalar or mixed list in the species field.
        tmp_path: Directory for the malformed input and intended output.
    """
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
    """Show the provider's short help or its full subcommand description.

    Args:
        monkeypatch: Supply the command line for the help request.
        capsys: Capture the parser's help text.
        args: Subcommand arguments preceding `--help`, empty for the main parser.
        expected: Provider text expected in the selected help screen.
    """
    with pytest.raises(SystemExit) as exc:
        _run_cli(monkeypatch, *args, "--help")
    assert exc.value.code == 0
    assert expected in " ".join(capsys.readouterr().out.split())


def test_main_creates_gbif_normalizer_with_default_options(monkeypatch, tmp_path) -> None:
    """Check the default output path and the complete match returned by the GBIF CLI.

    Args:
        monkeypatch: Capture the file processor's arguments and simulate a GBIF match.
        tmp_path: Parent of the input path used to derive the output filename.
    """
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
    """Count higher-rank matches even when the selected fields hide all taxon data.

    Args:
        monkeypatch: Substitute GBIF responses for the three distinct names.
        tmp_path: Directory for the scalar and list inputs and their results.
        caplog: Capture coverage counts across both input lines.
        fields: Response paths to retain after matching.
    """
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
        """Simulate a single GBIF lookup.

        Args:
            url: Match endpoint supplied by the caller.

        Keyword Args:
            params: Query parameters containing the scientific name.
            timeout: Request timeout in seconds, unused by the mock.

        Returns:
            A mock response whose JSON is the match for the requested name.
        """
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
    """Register a local provider for testing the shared CLI behavior.

    Args:
        monkeypatch: Temporarily add the provider to the method registry.

    Returns:
        A mock normalizer that records lookups and returns a fixed label.
    """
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
    """Detect incompatible output fields before normalizing or replacing a file.

    Args:
        monkeypatch: Supply the in-place normalization command.
        tmp_path: Directory for the original file and its potential backup.
        local_provider: Track whether validation stops the lookup.
        existing: Incompatible value at the output key or its nested input key.
    """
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
    """Reuse saved results and look up each missing name once across files.

    Args:
        monkeypatch: Supply both input paths to one CLI invocation.
        tmp_path: Directory for the reference file, inputs and outputs.
        local_provider: Record lookups for names absent from the references.
        caplog: Capture coverage counts for each file.
        root: Read references at the root when true, otherwise use the input parent path.
    """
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
    """Reject mismatched or ambiguous cached entries before contacting the provider.

    Args:
        monkeypatch: Supply the CLI arguments for reference reuse.
        tmp_path: Directory for the invalid references and prediction input.
        local_provider: Record any unexpected lookup after validation fails.
        names: Input field paired with the saved results.
        methods: Candidate results keyed by normalization method.
        message: Pattern identifying the expected validation error.
    """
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
    """Run the GBIF CLI with a read-only reference file.

    Args:
        monkeypatch: Set the command line through `_run_cli`.
        source: JSON Lines input containing the `names` field.
        cache: JSON Lines file of saved results.
        *options: Extra command-line arguments for this case.
    """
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


def test_gbif_options_apply_only_to_missing_names(monkeypatch, tmp_path, caplog) -> None:
    """Reuse the saved match and fallback unchanged despite different live lookup options.

    Args:
        monkeypatch: Simulate the GBIF request for the differently capitalized name.
        tmp_path: Directory for the saved results and predictions.
        caplog: Capture coverage counts for saved and newly queried names.
    """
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
    caplog.set_level(logging.INFO, logger="kibad_llm.normalization.cli")

    _run_with_cache(
        monkeypatch,
        source,
        cache,
        "--reference-parent-keys",
        "taxa",
        "--min-confidence",
        "98",
        "--fill-missing-accepted-usage",
        "--response-fields",
        "acceptedUsage.key",
    )

    get.assert_called_once_with(
        gbif.GBIF_SPECIES_MATCH_URL, params={"scientificName": "insecta"}, timeout=10
    )
    assert cache.read_text() == original
    output = json.loads((tmp_path / "predictions_names_normalized.jsonl").read_text())
    live = _result({"acceptedUsage": {"key": "123"}}, True)
    assert output["normalized"]["names"]["gbif"] == [
        _result(match, True),
        fallback,
        live,
        live,
        _result(None, False),
    ]
    assert "Normalized values found: 2" in caplog.messages
    assert "Processed 1 lines, normalized 3 values out of 5 processed." in caplog.messages


def test_gbif_cache_preserves_results_without_comparison_keys(monkeypatch, tmp_path) -> None:
    """Preserve different coverage decisions for two empty saved values.

    Args:
        monkeypatch: Disable HTTP to catch any attempt to recover missing keys.
        tmp_path: Directory for the filtered references and prediction files.
    """
    cache = tmp_path / "references.jsonl"
    names = ["Plecoptera", "Unknown"]
    saved = [_result({}, True), _result({}, False)]
    reference = {"names": names, "normalized": {"names": {"gbif": saved}}}
    cache.write_text(json.dumps(reference) + "\n")
    source = tmp_path / "input.jsonl"
    source.write_text(json.dumps({"names": names}) + "\n")
    monkeypatch.delattr("requests.sessions.Session.request")

    _run_with_cache(monkeypatch, source, cache, "--add-comparison-key")

    output = json.loads((tmp_path / "input_names_normalized.jsonl").read_text())
    assert output == reference


@pytest.mark.parametrize("destination", ["output", "input", "backup"])
def test_reference_cache_cannot_be_overwritten(monkeypatch, tmp_path, destination) -> None:
    """Reject any write that would overwrite the reference file.

    Args:
        monkeypatch: Supply the CLI arguments for the conflicting paths.
        tmp_path: Directory for the input and protected reference file.
        destination: Role of the conflicting path, either output, in-place input or backup.
    """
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
    """Keep the original file in the default backup when replacing input.

    Args:
        monkeypatch: Request in-place normalization without an explicit backup path.
        tmp_path: Directory for the input and automatically named backup.
        local_provider: Supply and record the lookup for the replacement file.
    """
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
