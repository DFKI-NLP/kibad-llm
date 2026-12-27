"""Document extraction through the non-interactive Codex CLI."""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from functools import cached_property
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess  # nosec B404  # Required to invoke the Codex CLI.
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

from llama_index.core.base.llms.types import ChatMessage, ChatResponse, MessageRole

from kibad_llm.llms.base import (
    LLM,
    SCHEMA_DESCRIPTION_KWARGS_KEY,
    SCHEMA_DESCRIPTION_PLACEHOLDER,
    SCHEMA_PLACEHOLDER,
)
from kibad_llm.llms.request import (
    PreparedRequest,
    SimpleChatMessage,
    get_message_templates,
    get_template_placeholders,
    prepare_template_request,
)
from kibad_llm.schema.description import build_schema_description
from kibad_llm.utils.cancellation import raise_if_cancelled
from kibad_llm.utils.log import warn_once

_DOCUMENT_FILENAME_PLACEHOLDER = "document_filename"
_SCHEMA_FILENAME_PLACEHOLDER = "schema_filename"
_DOCUMENT_FILENAME = "input.md"
_SCHEMA_FILENAME = "schema.json"

CODEX_CONFIG_TEMPLATE = """
default_permissions = "document"
approval_policy = "never"
web_search = "disabled"
model_reasoning_effort = {reasoning_effort}
model_reasoning_summary = {reasoning_summary}
[shell_environment_policy]
inherit = "none"
[features]
apps = false
[plugins._default]
enabled = false
[permissions.document.filesystem]
":minimal" = "read"
{executable} = "read"
[permissions.document.filesystem.":workspace_roots"]
"." = "write"
[permissions.document.network]
enabled = false
"""


def _save_refreshed_auth(source: Path, staged: Path, original: bytes) -> None:
    """Replace the login file with a complete refresh when the source still matches."""
    try:
        refreshed = staged.read_bytes()
        if refreshed == original or source.read_bytes() != original:
            return
    except FileNotFoundError:
        return

    try:
        credentials = json.loads(refreshed)
    except (json.JSONDecodeError, UnicodeDecodeError):
        credentials = None
    if not isinstance(credentials, dict) or not credentials:
        warn_once("Codex left an invalid authentication cache. Check the saved login.")
        return

    with TemporaryDirectory(prefix=".codex-auth-", dir=source.parent) as temporary:
        replacement = Path(temporary) / "auth.json"
        replacement.touch(mode=0o600)
        replacement.write_bytes(refreshed)
        replacement.replace(source)


@contextmanager
def _stage_saved_auth(source: Path, staged: Path) -> Iterator[None]:
    """Serialize calls sharing a login and retain refreshes even if inference fails.

    Args:
        source: Saved login shared by the workers.
        staged: Path for the private copy used by this call.

    Yields:
        Control to the caller while the login lock is held and the copy is available.

    Raises:
        CancelledError: The run was cancelled before the worker acquired the lock.
    """
    import fcntl

    source = source.resolve()
    with source.with_name(".kibad-llm-auth.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        raise_if_cancelled()
        original = source.read_bytes()
        staged.touch(mode=0o600)
        staged.write_bytes(original)
        try:
            yield
        finally:
            _save_refreshed_auth(source, staged, original)


class Codex(LLM):
    """Run one isolated Codex conversation per document."""

    def __init__(
        self,
        *,
        model: str,
        reasoning_effort: str,
        timeout: float,
        artifact_dir: str,
        executable: str = "codex",
        reasoning_summary: str = "concise",
    ) -> None:
        """Configure the Codex CLI using keyword arguments only.

        Args:
            model: Model name passed to the CLI.
            reasoning_effort: Reasoning effort passed to the CLI.
            timeout: Time limit for inference in seconds.
            artifact_dir: Directory for run diagnostics and temporary workspaces.
            executable: Codex CLI executable name or path.
            reasoning_summary: Reasoning summary detail passed to the CLI.
        """
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.reasoning_summary = reasoning_summary
        self.timeout = timeout
        self.artifact_dir = Path(artifact_dir).resolve()
        self.executable = executable

    @cached_property
    def _executable_path(self) -> Path:
        """Use the same resolved CLI for version reporting and inference."""
        executable_path = shutil.which(self.executable)
        if executable_path is None:
            raise FileNotFoundError(f"Codex executable unavailable: {self.executable}")
        return Path(executable_path).resolve()

    @cached_property
    def run_metadata(self) -> dict[str, str]:
        """Cache the CLI version for the prediction run.

        Returns:
            Run metadata with `codex_version` set to the version string or `"unknown"`.

        Warns:
            UserWarning: The CLI version could not be determined.
        """
        try:
            with TemporaryDirectory(prefix="codex-version-") as home:
                result = subprocess.run(  # nosec B603
                    [self._executable_path, "--version"],
                    cwd=home,
                    env={"PATH": "/usr/bin:/bin", "HOME": home, "CODEX_HOME": home},
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
            version = result.stdout.removeprefix("codex-cli ").strip()
            if not version:
                raise ValueError("Empty version output")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            warn_once(f"Could not determine the Codex CLI version: {error}")
            version = "unknown"
        return {"codex_version": version}

    def prepare_request(
        self,
        prompt_template: Mapping[str, Any],
        *,
        document: str,
        schema: dict[str, Any] | None,
        history: Sequence[SimpleChatMessage] = (),
    ) -> PreparedRequest:
        """Render templates and attach only the document and schema files they reference.

        The document and schema filename fields are both optional on every turn.
        Referencing either field stages its file in the current call's fresh workspace.
        The schema can also be included inline. History carries rendered messages,
        so a follow-up that needs a file must reference its filename field again.

        Args:
            prompt_template: Current messages. Use `{document_filename}` for `input.md`
                and `{schema_filename}` for `schema.json`. Use `{schema}` for inline JSON
                Schema or `{schema_description}` for a readable description.
                `schema_description_kwargs` configures the description.
            document: Source Markdown to stage when the template requests the document file.
            schema: Selected prompt schema, or None when none is available.
            history: Previously rendered messages to prepend.

        Returns:
            Rendered current messages, the full conversation, and the requested input artifacts.

        Raises:
            MissingBindingError: A template references an unavailable binding.
            ValueError: A referenced schema field has no schema, or the templates
                cannot be rendered.
            TypeError: The template contains unrecognized settings, or schema serialization
                or schema description options are invalid.
        """
        templates, remaining_settings = get_message_templates(prompt_template)
        schema_description_kwargs = remaining_settings.pop(SCHEMA_DESCRIPTION_KWARGS_KEY, None)
        placeholders = get_template_placeholders(templates)
        unused_settings = set(remaining_settings) - placeholders
        if unused_settings:
            unused_settings_str = ", ".join(sorted(repr(key) for key in unused_settings))
            raise TypeError(
                f"Codex prompt_template contains unrecognized settings {unused_settings_str}."
            )

        bindings: dict[str, str] = {}

        input_artifacts: dict[str, str] = {}
        if _DOCUMENT_FILENAME_PLACEHOLDER in placeholders:
            bindings[_DOCUMENT_FILENAME_PLACEHOLDER] = _DOCUMENT_FILENAME
            input_artifacts[_DOCUMENT_FILENAME] = document

        serialized_schema = json.dumps(schema, ensure_ascii=False) if schema is not None else None
        if SCHEMA_PLACEHOLDER in placeholders:
            if serialized_schema is None:
                raise ValueError(f"Placeholder '{{{SCHEMA_PLACEHOLDER}}}' requires a schema.")
            bindings[SCHEMA_PLACEHOLDER] = serialized_schema
        if SCHEMA_DESCRIPTION_PLACEHOLDER in placeholders:
            if schema is None:
                raise ValueError(
                    f"Placeholder '{{{SCHEMA_DESCRIPTION_PLACEHOLDER}}}' requires a schema."
                )
            bindings[SCHEMA_DESCRIPTION_PLACEHOLDER] = build_schema_description(
                schema=schema, **(schema_description_kwargs or {})
            )
        if _SCHEMA_FILENAME_PLACEHOLDER in placeholders:
            if serialized_schema is None:
                raise ValueError(
                    f"Placeholder '{{{_SCHEMA_FILENAME_PLACEHOLDER}}}' requires a schema."
                )
            bindings[_SCHEMA_FILENAME_PLACEHOLDER] = _SCHEMA_FILENAME
            input_artifacts[_SCHEMA_FILENAME] = serialized_schema

        # add plain placeholder settings
        for key, value in remaining_settings.items():
            if key in placeholders:
                if key in bindings:
                    raise ValueError(
                        f"Placeholder '{{{key}}}' is already bound to an internally defined value. "
                        "Please remove the duplicate binding."
                    )
                bindings[key] = str(value)

        request = prepare_template_request(templates, bindings=bindings, history=history)
        request.input_artifacts = input_artifacts
        return request

    def get_reasoning_from_chat_response(self, response: ChatResponse) -> str | None:
        """Return the reasoning summaries emitted by the Codex CLI.

        Args:
            response: Codex response whose raw value contains the CLI's JSONL event stream.

        Returns:
            Completed reasoning summaries in event order, or None when no summary is available.
        """
        raw = response.raw
        if raw is None:
            return None

        summaries: list[str] = []
        for line in StringIO(raw):
            event = json.loads(line)
            if event.get("type") != "item.completed":
                continue
            item = event["item"]
            if item["type"] != "reasoning":
                continue
            summary = item["text"]
            if summary.strip():
                summaries.append(summary)
        return "\n\n".join(summaries) or None

    def call_llm_chat_with_guided_decoding(
        self,
        messages: list[SimpleChatMessage],
        *,
        json_schema: dict[str, Any] | None = None,
        input_artifacts: dict[str, str] | None = None,
        **request_kwargs,
    ) -> ChatResponse:
        """Execute a file-backed request and return the final text and raw CLI events.

        Schema instructions come from the configured messages; the shared extractor
        performs JSON parsing and schema validation. Guided decoding and additional
        request parameters are rejected before creating artifacts or starting the CLI.

        Args:
            messages: Prepared extraction messages, including conversation history.
            json_schema: Must be None; configure `extractor.use_guided_decoding=false`.
            input_artifacts: Requested source Markdown as `input.md` and JSON Schema as
                `schema.json`. Omit files whose filename fields were not referenced.

        Returns:
            The final response text and raw CLI events for shared postprocessing.

        Keyword Args:
            **request_kwargs (Any): Extra request parameters must be omitted.

        Raises:
            CancelledError: The worker was asked to stop before starting Codex inference.
            ValueError: Guided decoding, additional request parameters, or unsupported
                input filenames were supplied, or CLI execution failed.
        """
        if json_schema is not None:
            raise ValueError(
                "Codex does not support guided decoding. Set extractor.use_guided_decoding=false; "
                "supply schema instructions through the prompt template."
            )
        if request_kwargs:
            raise ValueError(
                "Codex does not support additional request parameters: "
                f"{', '.join(sorted(request_kwargs))}. "
                "Remove them from extractor.request_parameters."
            )
        inputs = input_artifacts or {}
        unsupported_inputs = inputs.keys() - {_DOCUMENT_FILENAME, _SCHEMA_FILENAME}
        if unsupported_inputs:
            raise ValueError(f"Unsupported Codex input filenames: {sorted(unsupported_inputs)}.")
        artifact = self.artifact_dir / uuid4().hex
        artifact.mkdir(mode=0o700, parents=True)
        events = artifact / "events.jsonl"
        prompt = "\n\n".join(f"{message.role.value}:\n{message.content}" for message in messages)
        (artifact / "prompt.txt").write_text(prompt, encoding="utf-8")
        try:
            answer = self._run(inputs, prompt, artifact, events)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            (artifact / "error.txt").write_text(str(error), encoding="utf-8")
            raise

        return ChatResponse(
            message=ChatMessage(role=MessageRole.ASSISTANT, content=answer),
            raw=events.read_text(encoding="utf-8"),
        )

    def get_backend_metadata_from_chat_response(
        self, response: ChatResponse
    ) -> dict[str, Any] | None:
        """Return the native usage reported for the completed CLI turn.

        Args:
            response: Codex response whose raw value contains the CLI's JSONL event stream.

        Returns:
            Metadata containing the CLI's usage dictionary, or None when usage is unavailable.

        Raises:
            ValueError: A CLI event is not valid JSON, the event stream does not contain exactly
                one completed turn, or it contains a failed turn.
            TypeError: Reported usage is not a JSON object.
        """
        raw = response.raw
        if raw is None:
            return None
        completed_turn = None
        for line in StringIO(raw):
            event = json.loads(line)
            event_type = event.get("type")
            if event_type == "turn.failed":
                raise ValueError("Unexpected Codex turn.failed event after a successful CLI exit.")
            if event_type == "turn.completed":
                if completed_turn is not None:
                    raise ValueError("Multiple Codex turn.completed events in one response.")
                completed_turn = event

        if completed_turn is None:
            raise ValueError("Missing Codex turn.completed event after a successful CLI exit.")
        usage = completed_turn.get("usage")
        if usage is None:
            warn_once("Codex completed a turn without reporting token usage.")
            return None
        if not isinstance(usage, dict):
            raise TypeError(f"Unsupported Codex usage type: {type(usage).__name__}")
        return {"usage": usage}

    def _run(
        self,
        input_artifacts: dict[str, str],
        prompt: str,
        artifact: Path,
        events: Path,
    ) -> str:
        """Stage private runtime state, verify isolation, and execute Codex for one document.

        Args:
            input_artifacts: Filenames and contents to place in the document workspace.
            prompt: Rendered messages to send to the CLI.
            artifact: Directory for the final response and diagnostics.
            events: Path for the CLI's JSONL event stream.

        Returns:
            The final response text.

        Raises:
            CancelledError: The worker observed cancellation after acquiring the login
                lock or immediately before starting inference.
            ValueError: Credentials are missing, the isolation probe or CLI failed,
                or the CLI produced no final response.
        """
        executable = self._executable_path
        auth_source = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "auth.json"
        with (
            TemporaryDirectory(prefix="codex-", dir=self.artifact_dir) as temporary,
            ExitStack() as cleanup,
        ):
            root = Path(temporary)
            workspace = root / "document"
            state = root / "state"
            workspace.mkdir()
            state.mkdir(mode=0o700)
            for filename, content in input_artifacts.items():
                (workspace / filename).write_text(content, encoding="utf-8")
            env = {"PATH": "/usr/bin:/bin", "HOME": str(state), "CODEX_HOME": str(state)}
            api_key = os.environ.get("CODEX_API_KEY") or os.environ.get("OPENAI_API_KEY")
            if api_key:
                env["CODEX_API_KEY"] = api_key
            elif auth_source.is_file():
                cleanup.enter_context(_stage_saved_auth(auth_source, state / "auth.json"))
            else:
                raise ValueError(
                    "Set CODEX_API_KEY or OPENAI_API_KEY, or provide a Codex auth.json file."
                )

            (state / "config.toml").write_text(
                CODEX_CONFIG_TEMPLATE.format(
                    reasoning_effort=json.dumps(self.reasoning_effort),
                    reasoning_summary=json.dumps(self.reasoning_summary),
                    executable=json.dumps(str(executable)),
                ),
                encoding="utf-8",
            )
            canary = state / "private"
            canary.touch()
            protected = [
                canary,
                state / "auth.json",
                Path.cwd() / "pyproject.toml",
                artifact / "prompt.txt",
                auth_source,
                Path.home() / ".bash_history",
            ]
            # The probe script is fixed and receives paths as positional arguments.
            probe = subprocess.run(  # nosec B603
                [
                    executable,
                    "sandbox",
                    "/bin/sh",
                    "-ec",
                    'while test "$1" != --; do test -r "$1"; shift; done; '
                    "shift; touch probe; "
                    'for path do if test -r "$path"; then echo "Readable: $path" >&2; exit 1; fi; done',
                    "probe",
                    *input_artifacts,
                    "--",
                    *map(str, protected),
                ],
                cwd=workspace,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if probe.returncode:
                raise ValueError(f"Codex isolation probe failed: {probe.stderr.strip()}")
            (workspace / "probe").unlink()
            final = artifact / "final.json"
            with (
                events.open("w", encoding="utf-8") as stdout,
                (artifact / "stderr.log").open("w", encoding="utf-8") as stderr,
            ):
                # The worker may have been cancelled during the sandbox probe.
                raise_if_cancelled()
                result = subprocess.run(  # nosec B603
                    [
                        executable,
                        "exec",
                        "--strict-config",
                        "--ephemeral",
                        "--skip-git-repo-check",
                        "--ignore-rules",
                        "--json",
                        "--model",
                        self.model,
                        "--output-last-message",
                        str(final),
                        "-",
                    ],
                    cwd=workspace,
                    env=env,
                    input=prompt,
                    text=True,
                    stdout=stdout,
                    stderr=stderr,
                    timeout=self.timeout,
                )
            if result.returncode:
                raise ValueError(
                    f"Codex exited with status {result.returncode}. See stderr.log and events.jsonl."
                )
            if not final.is_file():
                raise ValueError("Codex did not produce a final response.")
            return final.read_text(encoding="utf-8")
