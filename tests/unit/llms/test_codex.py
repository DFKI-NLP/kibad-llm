"""Tests for file-backed Codex extraction and native usage reporting."""

from concurrent.futures import CancelledError, ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import subprocess  # nosec B404  # Used to run the fixed probe script and simulate CLI results.
from threading import Event
from unittest.mock import Mock

from hydra.utils import instantiate
from llama_index.core.base.llms.types import ChatMessage, ChatResponse, MessageRole
import pytest

from kibad_llm.extractors.base import extract_from_text, extract_from_text_lenient
from kibad_llm.llms.codex import Codex
from kibad_llm.llms.request import MissingBindingError, SimpleChatMessage
from tests.conftest import cfg_global

CODEX_PRESET = "faktencheck_core_fields_schema_with_evidence_codex"


def _make_backend(artifact_dir: Path) -> Codex:
    """Create a Codex backend with the standard test settings."""
    return Codex(
        model="test-model", reasoning_effort="high", timeout=30, artifact_dir=str(artifact_dir)
    )


def test_init_rejects_positional_arguments(monkeypatch) -> None:
    """Reject a positional model before resolving the artifact directory."""
    path = Mock()
    monkeypatch.setattr("kibad_llm.llms.codex.Path", path)

    with pytest.raises(TypeError, match="positional argument"):
        Codex(  # type: ignore[call-arg]
            "test-model", reasoning_effort="high", timeout=30, artifact_dir="artifacts"
        )

    path.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError(),
        subprocess.TimeoutExpired("codex", 10),
        subprocess.CalledProcessError(1, "codex"),
        None,
    ],
)
def test_codex_version_unavailable(tmp_path, monkeypatch, error):
    """Warn and record an unknown version if the command fails or prints nothing."""
    backend = _make_backend(tmp_path)
    run = Mock(side_effect=error, return_value=subprocess.CompletedProcess([], 0, stdout="\n"))
    warn = Mock()
    monkeypatch.setattr("kibad_llm.llms.codex.shutil.which", lambda _: "/usr/bin/codex")
    monkeypatch.setattr("kibad_llm.llms.codex.subprocess.run", run)
    monkeypatch.setattr("kibad_llm.llms.codex.warn_once", warn)

    assert backend.run_metadata == {"codex_version": "unknown"}
    warn.assert_called_once()


@pytest.mark.parametrize("include_document", [False, True])
@pytest.mark.parametrize("include_schema_file", [False, True])
def test_codex_stages_only_files_referenced_by_filename_placeholders(
    tmp_path, monkeypatch, include_document, include_schema_file
):
    """Stage and probe exactly the files referenced on a first turn, including no files."""
    backend = _make_backend(tmp_path)
    schema = {"type": "object", "properties": {"habitat": {"const": "Wälder"}}}
    document = "# Original Markdown\nWälder\n"
    user = "Read {document_filename}." if include_document else "Return the fields."
    user += "\n{schema_filename}" if include_schema_file else "\n{schema}"
    request = backend.prepare_request(
        {"user_message": user},
        document=document,
        schema=schema,
    )
    expected = {}
    if include_document:
        expected["input.md"] = document
    if include_schema_file:
        expected["schema.json"] = json.dumps(schema, ensure_ascii=False)
    assert request.input_artifacts == expected
    run_shell = subprocess.run

    def run_cli(args, *, cwd, **kwargs):
        """Check staged file contents and probe arguments, then simulate inference."""
        assert {path.name: path.read_text(encoding="utf-8") for path in cwd.iterdir()} == expected
        if args[1] == "sandbox":
            filenames = args[args.index("probe") + 1 : args.index("--")]
            assert set(filenames) == set(expected)
            protected = str(tmp_path / "unavailable-private-file")
            probe = run_shell(
                ["/bin/sh", "-ec", args[4], "probe", *filenames, "--", protected],
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=5,
            )
            assert probe.returncode == 0, probe.stderr
            if not expected:
                missing_input = run_shell(
                    ["/bin/sh", "-ec", args[4], "probe", "missing.md", "--", protected],
                    cwd=cwd,
                    capture_output=True,
                    timeout=5,
                )
                assert missing_input.returncode != 0
        else:
            Path(args[args.index("--output-last-message") + 1]).write_text("{}", encoding="utf-8")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setenv("CODEX_API_KEY", "test")
    monkeypatch.setattr("kibad_llm.llms.codex.shutil.which", lambda _: "/usr/bin/codex")
    monkeypatch.setattr("kibad_llm.llms.codex.subprocess.run", run_cli)
    kwargs = {"input_artifacts": request.input_artifacts} if request.input_artifacts else {}

    response = backend.call_llm_chat_with_guided_decoding(request.messages, **kwargs)

    assert response.message.content == "{}"


def test_codex_can_supply_the_same_schema_inline_and_as_a_file(tmp_path):
    """Create the schema file when requested alongside its inline representation."""
    backend = _make_backend(tmp_path)
    request = backend.prepare_request(
        {"user_message": "{schema_filename}\n{schema}"},
        document="Source",
        schema={"type": "string", "const": "Wälder"},
    )

    schema_file, inline_schema = request.current_messages[0].content.split("\n", maxsplit=1)
    assert request.input_artifacts == {schema_file: inline_schema}


def test_codex_renders_prompt_fragments_with_file_placeholders(tmp_path):
    """Render configured fragments in both messages while staging the requested inputs."""
    backend = _make_backend(tmp_path)
    document = "# Study\nThe observed habitat was a wetland."
    schema = {"type": "object", "properties": {"habitat": {"type": "string"}}}

    request = backend.prepare_request(
        {
            "system_message": "{instructions}\nUse {schema_filename}.",
            "user_message": "Read {document_filename} and answer in {language}.",
            "instructions": "Extract study findings.\nGive one supporting quote.",
            "language": "English",
        },
        document=document,
        schema=schema,
    )

    assert request.current_messages == [
        SimpleChatMessage(
            role=MessageRole.SYSTEM,
            content="Extract study findings.\nGive one supporting quote.\nUse schema.json.",
        ),
        SimpleChatMessage(role=MessageRole.USER, content="Read input.md and answer in English."),
    ]
    assert request.input_artifacts == {"input.md": document, "schema.json": json.dumps(schema)}


@pytest.mark.parametrize(
    "template",
    [
        "Read input.md and schema.json; {schema}",
        "{{document_filename}} {{schema_filename}}; {schema}",
    ],
)
def test_codex_does_not_attach_files_for_literals_or_rendered_values(tmp_path, template):
    """Literal filenames and placeholder text inside a schema do not request files."""
    backend = _make_backend(tmp_path)
    schema = {"description": "Literal {document_filename} and {schema_filename}"}

    request = backend.prepare_request(
        {"user_message": template},
        document="Source",
        schema=schema,
    )

    assert request.input_artifacts == {}


@pytest.mark.parametrize(
    ("preset", "include_confidence"),
    [
        (CODEX_PRESET, False),
        ("faktencheck_core_fields_schema_with_evidence_and_confidence_codex", True),
    ],
)
def test_codex_preset_stages_wrapped_schema(tmp_path, monkeypatch, preset, include_confidence):
    """Stage Markdown and wrap the supplied schema with evidence and optional confidence."""
    cfg = cfg_global(
        out_dir=tmp_path,
        overrides=[f"experiment/predict={preset}"],
    )
    extractor = instantiate(cfg.extractor, _convert_="all")
    schema = {"type": "object", "properties": {"habitat": {"type": "string"}}}
    prediction = {"content": "Wald", "evidence_anchor": "Wälder"}
    if include_confidence:
        prediction["confidence"] = 4

    def run(self, input_artifacts, prompt, artifact, events):
        """Check the staged request and return a matching extraction response."""
        assert input_artifacts["input.md"] == "Wälder"
        assert "`input.md`" in prompt
        assert "`schema.json`" in prompt
        assert ('Verwende für "confidence" eine ganze Zahl von 1 bis 5.' in prompt) == (
            include_confidence
        )
        field = json.loads(input_artifacts["schema.json"])["properties"]["habitat"]
        assert set(field["required"]) == set(prediction)
        if include_confidence:
            score = field["properties"]["confidence"]
            assert score["type"] == "integer"
            assert score["enum"] == [1, 2, 3, 4, 5]
        events.write_text('{"type": "turn.completed", "usage": {}}\n', encoding="utf-8")
        return json.dumps({"habitat": prediction})

    monkeypatch.setattr(Codex, "_run", run)
    result = extractor(text="Wälder", text_id="fixture", schema=schema)

    assert result.errors == []
    assert result.structured == {"habitat": "Wald"}
    metadata = result.structured_with_metadata["habitat"]
    assert {key: metadata[key] for key in prediction} == prediction
    assert schema == {"type": "object", "properties": {"habitat": {"type": "string"}}}


@pytest.mark.parametrize("field", ["schema", "schema_description", "schema_filename"])
def test_codex_requires_schema_for_referenced_field(tmp_path, field):
    """Name the field that requested the missing schema before inference."""
    backend = _make_backend(tmp_path)

    with pytest.raises(ValueError, match=rf"\{{{field}\}}.*requires a schema"):
        backend.prepare_request(
            {"system_message": f"Use {{{field}}}"},
            document="Source",
            schema=None,
        )
    assert not list(tmp_path.iterdir())


def test_extractor_accepts_initial_codex_turn_without_files(tmp_path, monkeypatch):
    """Allow a first-turn prompt to omit both file fields."""
    backend = _make_backend(tmp_path)

    def run(input_artifacts, prompt, artifact, events):
        """Return a model response for the fileless prompt."""
        assert input_artifacts == {}
        assert "Return an empty object." in prompt
        events.write_text('{"type": "turn.completed", "usage": {}}\n', encoding="utf-8")
        return "{}"

    monkeypatch.setattr(backend, "_run", run)
    result = extract_from_text(
        text="Source",
        text_id="fixture",
        prompt_template={"user_message": "Return an empty object."},
        use_guided_decoding=False,
        return_reasoning=True,
        llm=backend,
    )
    assert result.errors == []
    assert result.structured == {}
    assert result.reasoning_content is None


@pytest.mark.parametrize("filename", ["notes.txt", "../outside.md"])
def test_codex_rejects_unsupported_input_filenames_before_creating_artifacts(tmp_path, filename):
    """Restrict staged inputs to the backend's document and schema filenames."""
    artifact_dir = tmp_path / "codex"
    backend = _make_backend(artifact_dir)

    with pytest.raises(ValueError, match="Unsupported Codex input filenames"):
        backend.call_llm_chat_with_guided_decoding([], input_artifacts={filename: "Source"})
    assert not artifact_dir.exists()


@pytest.mark.parametrize(
    "options, message",
    [
        ({"json_schema": {}}, "does not support guided decoding"),
        ({"json_schema": {"type": "object"}}, "does not support guided decoding"),
        ({"temperature": 0.0}, "additional request parameters: temperature"),
        ({"temperature": 0.0, "seed": None}, "additional request parameters: seed, temperature"),
    ],
)
def test_codex_rejects_unsupported_options_before_creating_artifacts(
    tmp_path, monkeypatch, options, message
):
    """Reject unsupported options without starting the CLI or creating run artifacts."""
    artifact_dir = tmp_path / "codex"
    backend = _make_backend(artifact_dir)

    def run(*args):
        """Fail if an unsupported request reaches CLI execution."""
        pytest.fail("Unsupported request reached CLI execution")

    monkeypatch.setattr(backend, "_run", run)
    with pytest.raises(ValueError, match=message):
        backend.call_llm_chat_with_guided_decoding(
            [SimpleChatMessage(role=MessageRole.USER, content="Read input.md")],
            input_artifacts={"input.md": "Source Markdown"},
            **options,
        )
    assert not artifact_dir.exists()


@pytest.mark.parametrize(
    "override, message",
    [
        ("++extractor.use_guided_decoding=true", "does not support guided decoding"),
        (
            "+extractor.request_parameters.temperature=0.0",
            "additional request parameters: temperature",
        ),
    ],
)
def test_unsupported_preset_options_use_existing_error_result(
    tmp_path, monkeypatch, override, message
):
    """Record invalid configuration through the extractor without starting inference."""
    cfg = cfg_global(
        out_dir=tmp_path,
        overrides=[f"experiment/predict={CODEX_PRESET}", override],
    )

    def run(*args):
        """Fail if an invalid preset reaches CLI execution."""
        pytest.fail("Invalid preset reached CLI execution")

    monkeypatch.setattr(Codex, "_run", run)
    result = instantiate(cfg.extractor, _convert_="all")("Source Markdown", "fixture")

    assert len(result.errors) == 1
    assert result.errors[0].startswith("ValueError:")
    assert message in result.errors[0]
    assert not (tmp_path / "codex").exists()


@pytest.mark.parametrize(
    "usage",
    [
        None,
        {},
        {
            "input_tokens": 12,
            "cached_input_tokens": 4,
            "cache_write_input_tokens": 0,
            "output_tokens": 3,
            "reasoning_output_tokens": 1,
        },
    ],
)
@pytest.mark.parametrize("invalid_json", [False, True])
@pytest.mark.parametrize(
    ("summary_overrides", "expected_summary"),
    [
        ([], "concise"),
        (["extractor.llm.reasoning_summary=detailed"], "detailed"),
    ],
)
def test_file_backed_preset_stages_document_and_schema(
    tmp_path, monkeypatch, usage, invalid_json, summary_overrides, expected_summary
):
    """Stage the preset's inputs and retain reasoning and usage when JSON parsing fails."""
    cfg = cfg_global(
        out_dir=tmp_path,
        overrides=[
            f"experiment/predict={CODEX_PRESET}",
            "extractor.return_messages=true",
            "extractor.return_messages_formatted=true",
            "+extractor.truncate_user_message_formatted=null",
            *summary_overrides,
        ],
    )
    assert cfg.extractor.llm.reasoning_effort == "high"
    assert cfg.extractor.llm.reasoning_summary == expected_summary
    assert cfg.extractor.llm.timeout == 600

    quote = "Untersucht wurden Wälder."
    document = f"# Ergebnis\n\n{quote}\n"
    answer = {
        "habitat": [{"content": "Wald", "evidence_anchor": quote}],
        "taxa": [],
        "biodiversity_level": [],
        "ecosystem_type": [],
    }

    def run_cli(args, *, cwd, **kwargs):
        """Verify the staged inputs and simulate the CLI's output."""
        assert (cwd / "input.md").read_bytes() == document.encode()
        schema_text = (cwd / "schema.json").read_text(encoding="utf-8")
        schema = json.loads(schema_text)
        assert "evidence_anchor" in schema["properties"]["habitat"]["items"]["properties"]
        if args[1] == "sandbox":
            (cwd / "probe").touch()
        else:
            assert schema_text not in kwargs["input"]
            config = (cwd.parent / "state" / "config.toml").read_text(encoding="utf-8")
            assert f'model_reasoning_summary = "{expected_summary}"' in config.splitlines()
            final = Path(args[args.index("--output-last-message") + 1])
            final.write_text(
                "invalid JSON" if invalid_json else json.dumps(answer), encoding="utf-8"
            )
            events = [
                {
                    "type": "item.started",
                    "item": {"id": "item_0", "type": "reasoning", "text": "Draft summary"},
                },
                {
                    "type": "item.completed",
                    "item": {"id": "item_0", "type": "reasoning", "text": "Read the source."},
                },
                {
                    "type": "item.completed",
                    "item": {
                        "id": "item_1",
                        "type": "agent_message",
                        "text": "Checking evidence.",
                    },
                },
                {
                    "type": "item.completed",
                    "item": {
                        "id": "item_2",
                        "type": "reasoning",
                        "text": "Matched\u2028the habitat.",
                    },
                },
                {"type": "turn.completed", "usage": usage},
            ]
            for event in events:
                kwargs["stdout"].write(json.dumps(event, ensure_ascii=False) + "\n")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setenv("CODEX_API_KEY", "test")
    monkeypatch.setattr("kibad_llm.llms.codex.shutil.which", lambda _: "/usr/bin/codex")
    monkeypatch.setattr("kibad_llm.llms.codex.subprocess.run", run_cli)

    result = instantiate(cfg.extractor, _convert_="all")(document, "fixture")

    if invalid_json:
        assert len(result.errors) == 1
        assert result.errors[0].startswith("JSONDecodeError:")
    else:
        assert result.errors == []
        assert result.structured["habitat"] == ["Wald"]
    expected_metadata = {"usage": usage} if usage is not None else None
    assert result.backend_metadata == expected_metadata
    assert result.reasoning_content == "Read the source.\n\nMatched\u2028the habitat."
    assert "{schema_filename}" in result.messages["system"]
    assert "{document_filename}" in result.messages["user"]
    system = result.messages_formatted["system"]
    user = result.messages_formatted["user"]
    (prompt_file,) = tmp_path.glob("codex/*/prompt.txt")
    prompt = prompt_file.read_text(encoding="utf-8")
    assert prompt == f"system:\n{system}\n\nuser:\n{user}"
    assert prompt.count("input.md") == 1
    assert prompt.count("schema.json") == 1
    assert quote not in prompt
    assert "evidence_anchor" in system


@pytest.mark.parametrize(
    ("preset", "include_confidence"),
    [
        ("organism_trends_with_evidence_codex", False),
        ("organism_trends_with_evidence_and_confidence_codex", True),
    ],
)
def test_organism_trends_preset_stages_evidence_schema(
    tmp_path, monkeypatch, preset, include_confidence
):
    """Run the Organism Trends preset with its staged V1 schema and verify metadata."""
    cfg = cfg_global(
        out_dir=tmp_path,
        overrides=[f"experiment/predict={preset}"],
    )
    assert not cfg.extractor.use_guided_decoding
    assert cfg.extractor.validate_with_schema
    quote = "Die Artenzahl der Wirbeltiere im Wald nahm ab."
    document = f"# Ergebnisse\n\n{quote}\n"
    trend = {
        "Hauptgruppe_RoteListen": "Wirbeltiere",
        "Lebensraum": "Wald",
        "Antwortvariable": "Artenzahl",
        "Trend": "negative",
    }
    metadata: dict[str, str | int] = {"evidence_anchor": quote}
    if include_confidence:
        metadata["confidence"] = 4
    wrapped_trend = {field: {"content": value, **metadata} for field, value in trend.items()}

    def run(self, input_artifacts, prompt, artifact, events):
        """Verify both staged files and return an evidence-wrapped trend."""
        assert set(input_artifacts) == {"input.md", "schema.json"}
        assert input_artifacts["input.md"] == document
        schema = json.loads(input_artifacts["schema.json"])
        assert schema["title"] == "EcosystemStudyOrganismTrendsV1"
        trend_field = schema["$defs"]["OrganismBiodiversityTrendV1"]["properties"]["Trend"]
        expected_fields = set(wrapped_trend["Trend"])
        assert set(trend_field["properties"]) == expected_fields
        assert set(trend_field["required"]) == expected_fields
        if include_confidence:
            score = trend_field["properties"]["confidence"]
            assert score["type"] == "integer"
            assert score["enum"] == [1, 2, 3, 4, 5]
        assert "input.md" in prompt and "schema.json" in prompt
        assert quote not in prompt
        assert ('Verwende für "confidence" eine ganze Zahl von 1 bis 5.' in prompt) == (
            include_confidence
        )
        events.write_text('{"type": "turn.completed", "usage": {}}\n', encoding="utf-8")
        return json.dumps({"organism_trends": [wrapped_trend]})

    monkeypatch.setattr(Codex, "_run", run)
    result = instantiate(cfg.extractor, _convert_="all")(document, "fixture")

    assert result.errors == []
    assert result.structured == {"organism_trends": [trend]}
    trend_metadata = result.structured_with_metadata["organism_trends"][0]["Trend"]
    assert {key: trend_metadata[key] for key in wrapped_trend["Trend"]} == wrapped_trend["Trend"]
    assert trend_metadata["evidence_num_matches"] == 1
    assert len(list(tmp_path.glob("codex/*/prompt.txt"))) == 1


@pytest.mark.parametrize(
    "template, role",
    [
        ({"user_message": "Read {document}"}, MessageRole.USER),
        ({"system_message": "Read {document!s}"}, MessageRole.SYSTEM),
        ({"user_message": "Read {document[0]}"}, MessageRole.USER),
        ({"user_message": "{schema:{document}}"}, MessageRole.USER),
    ],
)
def test_codex_rejects_inline_template_before_inference(tmp_path, template, role):
    """Report the message that references the unsupported inline document field."""
    backend = Codex(
        model="test-model", reasoning_effort="medium", timeout=30, artifact_dir=str(tmp_path)
    )

    with pytest.raises(MissingBindingError) as raised:
        extract_from_text(
            text="# Fixture",
            text_id="fixture",
            prompt_template=template,
            llm=backend,
            schema={},
            use_guided_decoding=False,
        )
    assert raised.value.placeholder == "document"
    assert raised.value.role == role
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "codex_key, expected", [(None, "project-key"), ("override-key", "override-key")]
)
def test_codex_prefers_api_keys_over_saved_login(tmp_path, monkeypatch, codex_key, expected):
    """Keep the project API key ahead of the saved login and allow an explicit override."""
    login_home = tmp_path / "login"
    login_home.mkdir()
    auth = login_home / "auth.json"
    auth.write_text('{"auth_mode": "chatgpt"}', encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(login_home))
    monkeypatch.setenv("OPENAI_API_KEY", "project-key")
    if codex_key is None:
        monkeypatch.delenv("CODEX_API_KEY", raising=False)
    else:
        monkeypatch.setenv("CODEX_API_KEY", codex_key)

    def run_cli(args, *, cwd, env, **kwargs):
        """Check which credential reaches the CLI and simulate a successful call."""
        assert env["CODEX_API_KEY"] == expected
        assert not (Path(env["CODEX_HOME"]) / "auth.json").exists()
        if args[1] == "sandbox":
            (cwd / "probe").touch()
        else:
            Path(args[args.index("--output-last-message") + 1]).write_text("{}", encoding="utf-8")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr("kibad_llm.llms.codex.shutil.which", lambda _: "/usr/bin/codex")
    monkeypatch.setattr("kibad_llm.llms.codex.subprocess.run", run_cli)
    backend = _make_backend(tmp_path / "artifacts")

    assert backend.call_llm_chat_with_guided_decoding([]).message.content == "{}"
    assert list(login_home.iterdir()) == [auth]


def test_codex_skips_cancelled_request_waiting_for_login(tmp_path, monkeypatch):
    """Cancel the second document while the first holds the shared login lock."""
    import fcntl

    (tmp_path / "auth.json").write_text('{"auth_mode": "chatgpt"}', encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    started = Event()
    stop = Event()
    commands = []
    flock = fcntl.flock

    def lock(file, operation):
        """Signal cancellation only once the second request encounters the held lock."""
        try:
            flock(file, operation | fcntl.LOCK_NB)
        except BlockingIOError:
            monkeypatch.setattr(
                "kibad_llm.llms.codex.raise_if_cancelled", Mock(side_effect=CancelledError)
            )
            stop.set()
            flock(file, operation)

    def run_cli(args, *, cwd, **kwargs):
        """Keep the first inference active until another request needs the login."""
        commands.append(args[1])
        if args[1] == "sandbox":
            (cwd / "probe").touch()
        else:
            started.set()
            assert stop.wait(timeout=10)
            Path(args[args.index("--output-last-message") + 1]).write_text("{}", encoding="utf-8")
            kwargs["stdout"].write('{"type":"turn.completed","usage":{}}\n')
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(fcntl, "flock", lock)
    monkeypatch.setattr("kibad_llm.llms.codex.shutil.which", lambda _: "/usr/bin/codex")
    monkeypatch.setattr("kibad_llm.llms.codex.subprocess.run", run_cli)
    extract = partial(
        extract_from_text_lenient,
        llm=_make_backend(tmp_path / "artifacts"),
        prompt_template={"user_message": "Read {document_filename}"},
        use_guided_decoding=False,
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(extract, "First", "a.pdf")
        assert started.wait(timeout=10)
        with pytest.raises(CancelledError):
            extract("Second", "b.pdf")
        assert first.result().errors == []
    assert commands == ["sandbox", "exec"]


def test_codex_skips_inference_if_cancelled_during_probe(tmp_path, monkeypatch):
    """Check cancellation immediately before inference even with an API key."""

    def run_probe(args, *, cwd, **kwargs):
        """Simulate a successful sandbox probe during which the parent stops the run."""
        assert args[1] == "sandbox"
        (cwd / "probe").touch()
        monkeypatch.setattr(
            "kibad_llm.llms.codex.raise_if_cancelled", Mock(side_effect=CancelledError)
        )
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setenv("CODEX_API_KEY", "test")
    monkeypatch.setattr("kibad_llm.llms.codex.shutil.which", lambda _: "/usr/bin/codex")
    monkeypatch.setattr("kibad_llm.llms.codex.subprocess.run", run_probe)
    with pytest.raises(CancelledError):
        _make_backend(tmp_path).call_llm_chat_with_guided_decoding([])


@pytest.mark.parametrize("first_exit_code", [0, 1])
def test_codex_keeps_refreshed_login_between_documents(tmp_path, monkeypatch, first_exit_code):
    """Pass the refreshed login to the next document even if the first extraction fails."""
    login_home = tmp_path / "login"
    login_home.mkdir()
    auth = login_home / "auth.json"
    original = {"auth_mode": "chatgpt", "tokens": {"refresh_token": "original-token"}}
    refreshed = {"auth_mode": "chatgpt", "tokens": {"refresh_token": "replacement-token"}}
    auth.write_text(json.dumps(original), encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(login_home))
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    used_credentials = []

    def run_cli(args, *, cwd, env, **kwargs):
        """Simulate the CLI rotating the login token in its temporary state."""
        staged = Path(env["CODEX_HOME"]) / "auth.json"
        assert staged != auth
        assert (staged.stat().st_mode & 0o777) == 0o600
        if args[1] == "sandbox":
            (cwd / "probe").touch()
            return subprocess.CompletedProcess(args, 0)
        used_credentials.append(json.loads(staged.read_text(encoding="utf-8")))
        if len(used_credentials) == 1:
            staged.write_text(json.dumps(refreshed), encoding="utf-8")
            if first_exit_code:
                return subprocess.CompletedProcess(args, first_exit_code)
        Path(args[args.index("--output-last-message") + 1]).write_text("{}", encoding="utf-8")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr("kibad_llm.llms.codex.shutil.which", lambda _: "/usr/bin/codex")
    monkeypatch.setattr("kibad_llm.llms.codex.subprocess.run", run_cli)
    backend = _make_backend(tmp_path / "artifacts")

    if first_exit_code:
        with pytest.raises(ValueError, match="Codex exited with status 1"):
            backend.call_llm_chat_with_guided_decoding([])
    else:
        assert backend.call_llm_chat_with_guided_decoding([]).message.content == "{}"
    assert json.loads(auth.read_text(encoding="utf-8")) == refreshed
    assert (auth.stat().st_mode & 0o777) == 0o600
    assert backend.call_llm_chat_with_guided_decoding([]).message.content == "{}"
    assert used_credentials == [original, refreshed]


def test_codex_rejects_placeholder_alias_settings(tmp_path):
    """Report only unused settings when messages reference built-in and custom fields."""
    backend = _make_backend(tmp_path)
    with pytest.raises(TypeError) as raised:
        backend.prepare_request(
            {
                "user_message": "{instructions}\nRead {document_filename}. Use {schema}.",
                "instructions": "Extract study findings.",
                "document_filename_placeholder": "source_file",
                "schema_placeholder": "output_schema",
            },
            document="Text",
            schema={},
        )
    assert str(raised.value) == (
        "Codex prompt_template contains unrecognized settings "
        "'document_filename_placeholder', 'schema_placeholder'."
    )


@pytest.mark.parametrize(
    "field", ["document_filename", "schema_filename", "schema", "schema_description"]
)
def test_codex_rejects_duplicate_builtin_binding(tmp_path, field):
    """Reject a fragment setting that uses a built-in Codex field name."""
    backend = _make_backend(tmp_path)
    template = {"user_message": f"Use {{{field}}}.", field: "Configured value"}

    with pytest.raises(ValueError, match=rf"\{{{field}\}}.*already bound"):
        backend.prepare_request(template, document="Source", schema={"type": "object"})


def test_prepare_request_stages_files_for_the_current_turn_only(tmp_path):
    """Prepend rendered history and select staged files from the current messages."""
    backend = Codex(
        model="test-model", reasoning_effort="high", timeout=600, artifact_dir=str(tmp_path)
    )
    history = [SimpleChatMessage(role=MessageRole.USER, content="Previous turn")]
    schema = {
        "type": "object",
        "properties": {"habitat": {"type": "string", "description": "Study habitat"}},
    }
    document = "# Original Markdown\n"
    request = backend.prepare_request(
        {
            "system_message": "{schema_description}",
            "user_message": "Read {document_filename}.\n{schema}",
            "schema_description_kwargs": {"include_field_descriptions": False},
        },
        document=document,
        schema=schema,
        history=history,
    )

    system, user = request.current_messages
    assert "habitat" in system.content
    assert "Study habitat" not in system.content
    assert user.content.startswith("Read input.md.")
    assert json.loads(user.content.split("\n", maxsplit=1)[1]) == schema
    assert request.messages == [*history, system, user]
    assert history == [SimpleChatMessage(role=MessageRole.USER, content="Previous turn")]
    assert request.input_artifacts == {"input.md": document}
    assert all(document not in message.content for message in request.messages)

    followup = backend.prepare_request(
        {"user_message": "Use {schema_filename}."},
        document=document,
        schema=schema,
        history=request.messages,
    )

    assert followup.messages == [*request.messages, *followup.current_messages]
    assert followup.current_messages[0].content == "Use schema.json."
    assert followup.input_artifacts == {"schema.json": json.dumps(schema, ensure_ascii=False)}


@pytest.mark.parametrize(
    "error",
    [
        subprocess.TimeoutExpired("codex", 30),
        ValueError("Codex did not produce a final response."),
    ],
)
def test_failed_execution_uses_existing_error_result(tmp_path, monkeypatch, error):
    """Record execution failures through the existing extractor and retain CLI diagnostics."""
    backend = _make_backend(tmp_path)

    def fail(input_artifacts, prompt, artifact, events):
        """Simulate a failed CLI execution with an incomplete event log."""
        events.write_text('{"type":', encoding="utf-8")
        raise error

    monkeypatch.setattr(backend, "_run", fail)
    result = extract_from_text_lenient(
        text="Source Markdown",
        text_id="fixture",
        prompt_template={"user_message": "Read {document_filename}"},
        llm=backend,
        use_guided_decoding=False,
    )
    assert len(result.errors) == 1
    assert result.errors[0].startswith(type(error).__name__ + ":")
    assert result.backend_metadata is None
    (error_file,) = tmp_path.glob("*/error.txt")
    assert error_file.read_text(encoding="utf-8") == str(error)
    assert error_file.with_name("events.jsonl").is_file()


def test_codex_keeps_usage_after_event_with_unicode_separator(tmp_path):
    """Preserve a Unicode line separator inside a valid JSONL record."""
    backend = _make_backend(tmp_path)
    usage = {"input_tokens": 10, "output_tokens": 2}
    events = [
        {"type": "item.completed", "item": {"type": "agent_message", "text": "A\u2028B"}},
        {"type": "turn.completed", "usage": usage},
    ]
    raw = "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events)
    response = ChatResponse(message=ChatMessage(role=MessageRole.ASSISTANT, content="{}"), raw=raw)

    assert backend.get_backend_metadata_from_chat_response(response) == {"usage": usage}


@pytest.mark.parametrize(
    "raw",
    [
        '{"type": "turn.completed"}',
        '{"type": "turn.completed", "usage": null}',
    ],
)
def test_metadata_warns_when_completed_turn_usage_is_unavailable(tmp_path, monkeypatch, raw):
    """Warn about missing usage and mark the metadata as unavailable."""
    backend = _make_backend(tmp_path)
    response = ChatResponse(message=ChatMessage(role=MessageRole.ASSISTANT, content="{}"), raw=raw)
    warn = Mock()
    monkeypatch.setattr("kibad_llm.llms.codex.warn_once", warn)

    assert backend.get_backend_metadata_from_chat_response(response) is None
    warn.assert_called_once_with("Codex completed a turn without reporting token usage.")


@pytest.mark.parametrize(
    ("event_log", "expected_error"),
    [
        ('{"type":', "JSONDecodeError:"),
        ("", "ValueError: Missing Codex turn.completed event"),
        (
            '{"type": "item.completed", "usage": {"input_tokens": 10}}',
            "ValueError: Missing Codex turn.completed event",
        ),
        (
            '{"type": "turn.completed", "usage": "invalid"}',
            "TypeError: Unsupported Codex usage type",
        ),
        (
            '{"type": "turn.completed"}\n{"type": "turn.completed", "usage": {}}',
            "ValueError: Multiple Codex turn.completed events",
        ),
        ('{"type": "turn.failed"}', "ValueError: Unexpected Codex turn.failed event"),
        (
            '{"type": "turn.completed", "usage": {}}\n{"type": "turn.failed"}',
            "ValueError: Unexpected Codex turn.failed event",
        ),
    ],
)
def test_metadata_error_does_not_discard_response(
    tmp_path, monkeypatch, event_log, expected_error
):
    """Use the shared callback error handling when CLI usage cannot be parsed."""
    backend = _make_backend(tmp_path)

    def run(input_artifacts, prompt, artifact, events):
        """Return valid extraction content alongside malformed CLI events."""
        events.write_text(event_log, encoding="utf-8")
        return "{}"

    monkeypatch.setattr(backend, "_run", run)
    result = extract_from_text(
        text="Source",
        text_id="fixture",
        prompt_template={"user_message": "Read {document_filename}"},
        llm=backend,
        use_guided_decoding=False,
    )
    assert result.structured == {}
    assert result.backend_metadata is None
    assert len(result.errors) == 1
    assert result.errors[0].startswith(expected_error)
