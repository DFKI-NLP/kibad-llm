"""Exercise the external vLLM launcher without a Slurm cluster or GPU."""

from contextlib import suppress
import os
from pathlib import Path
import signal
import subprocess  # nosec B404  # Only the repository launcher and local stubs run here.
import time

import pytest

LAUNCHER = Path(__file__).resolve().parents[2] / "run_with_llm.sh"
SERVER_ARGS = [
    "serve",
    "org/model",
    "--max-model-len",
    "128",
    "--port=18000",
    "--download-dir=/ds/models/llms/cache",
    "--disable-uvicorn-access-log",
    "--gpu-memory-utilization",
    "0.95",
]


def _stub(directory, name, script):
    """Put a small executable on the launcher's private PATH."""
    path = directory / name
    path.write_text(
        f"""#!/bin/bash
printf '%s\\0' "$@" > {name}.args
{script}
"""
    )
    path.chmod(0o700)


def _args(tmp_path, command):
    """Read the recorded argument list without losing spaces or empty arguments."""
    return (tmp_path / f"{command}.args").read_text().split("\0")[:-1]


@pytest.fixture
def launch(tmp_path):
    """Run the actual launcher with a local Slurm step and a controllable server and client."""
    _stub(tmp_path, "uuidgen", "echo test-job")
    _stub(tmp_path, "scancel", "exit 0")
    _stub(tmp_path, "sleep", "exec /bin/sleep 0.02")
    (tmp_path / "models").symlink_to(LAUNCHER.parent / "models")
    _stub(
        tmp_path,
        "sbatch",
        """
        for arg in "$@"; do
            if [[ $arg == --output=* ]]; then log=${arg#*=}; fi
        done
        export SLURM_SUBMIT_DIR="$PWD"
        exec bash > "$log" 2>&1
        """,
    )
    _stub(
        tmp_path,
        "srun",
        """
        while [[ $1 == --* ]]; do
            if [[ $1 == --container-image=* ]]; then export TEST_IMAGE=${1#*=}; fi
            shift
        done
        exec "$@"
        """,
    )
    server = """
        echo "$TEST_IMAGE" > server_image
        if [[ $FAIL_START ]]; then exit 42; fi
        touch ready
        # Outlive the test deadline unless the launcher stops the server.
        exec /bin/sleep 60
    """
    _stub(tmp_path, "uvx", server)
    _stub(tmp_path, "vllm", 'echo "$VLLM_LOGGING_CONFIG_PATH" > logging_config\n' + server)
    _stub(tmp_path, "curl", "[[ ${!#} == http://localhost:18000/v1/models && -f ready ]]")
    _stub(
        tmp_path,
        "uv",
        """
        echo "$LLM_API_BASE" > endpoint
        echo "$TEST_IMAGE" > client_image
        exit "${UV_STATUS:-0}"
        """,
    )

    def run(*options, expected_status, on_start=None, **env):
        """Check the job result and ensure the launcher has reaped its children."""
        command = [
            LAUNCHER,
            "-po",
            "18000",
            "-v",
            "org/model --max-model-len 128",
            "-u",
            "-m kibad_llm.predict",
            *options,
        ]
        output = tmp_path / "output"
        with (
            output.open("w") as log,
            subprocess.Popen(  # nosec B603  # Fixed test inputs.
                command,
                cwd=tmp_path,
                env={"PATH": f"{tmp_path}:/usr/bin:/bin", "USER": "tester", **env},
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            ) as process,
        ):
            try:
                if on_start:
                    on_start(process, output)
                status = process.wait(timeout=10)
                assert status == expected_status, output.read_text()
                # No server, submission process or log follower should be left in the group.
                with pytest.raises(ProcessLookupError):
                    os.killpg(process.pid, 0)
            finally:
                # A failed assertion or timeout must not leave the test job running.
                with suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
        return output.read_text()

    return run


def _check_client(tmp_path):
    """Both launch modes run the same client outside the container."""
    assert _args(tmp_path, "uv") == ["run", "-m", "kibad_llm.predict"]
    assert (tmp_path / "endpoint").read_text().strip() == "http://localhost:18000/v1"
    assert (tmp_path / "client_image").read_text().strip() == ""


def test_help_uses_defaults(launch, tmp_path):
    """Show the original defaults even when --help follows an override."""
    output = launch("-pa", "other", "-t", "01:00:00", "--help", expected_status=0)
    assert "RTXA6000-SLT" in output
    assert "1-00:00:00" in output
    assert not (tmp_path / "sbatch.args").exists()
    assert not (tmp_path / "srun.args").exists()


@pytest.mark.parametrize("options,version", [([], "0.12.0"), (["-vv", "0.17.0"], "0.17.0")])
def test_uvx_launch(launch, tmp_path, options, version):
    """Run the requested vLLM version and propagate the client's exit status."""
    launch(*options, UV_STATUS="23", expected_status=23)
    assert not (tmp_path / "sbatch.args").exists()
    args = _args(tmp_path, "uvx")
    assert args[args.index(f"vllm@{version}") + 1 :] == SERVER_ARGS
    _check_client(tmp_path)


@pytest.mark.parametrize("options", [[], ["-ci", "model.sqsh"]])
def test_failed_startup(launch, tmp_path, options):
    """Skip the client when the server exits before readiness."""
    output = launch(*options, FAIL_START="1", expected_status=1)
    assert "exited before it became ready" in output
    assert not (tmp_path / "uv.args").exists()


@pytest.mark.parametrize("custom_mounts,exit_code", [(False, 0), (True, 23)])
def test_container_launch(launch, tmp_path, custom_mounts, exit_code):
    """Only the vLLM step runs in the image. The batch job runs the client on the host."""
    mounts = f"{tmp_path}:{tmp_path}"
    options = ["-cm", mounts] if custom_mounts else []
    output = launch(
        "--container-image",
        "model.sqsh",
        *options,
        UV_STATUS=str(exit_code),
        SLURM_JOB_ID="12345",
        expected_status=exit_code,
    )
    assert ">>> SLURM_JOB_ID 12345" in output
    submission = _args(tmp_path, "sbatch")
    assert "--wait" in submission
    assert "--output=slurm_logs/kiba-d_test-job.log" in submission
    assert not (tmp_path / "logs").exists()
    assert not any(arg.startswith("--container-image") for arg in submission)
    step = _args(tmp_path, "srun")
    assert "--container-image=model.sqsh" in step
    assert f"--container-workdir={tmp_path}" in step
    if not custom_mounts:
        mounts = f"/ds/models/llms:/ds/models/llms,/netscratch/tester:/netscratch/tester,{mounts}"
    assert f"--container-mounts={mounts}" in step
    assert _args(tmp_path, "vllm") == SERVER_ARGS
    assert (tmp_path / "server_image").read_text().strip() == "model.sqsh"
    assert (tmp_path / "logging_config").read_text().strip() == "models/vllm_logging_config.json"
    _check_client(tmp_path)
    assert f"DONE WITH UV (exit code {exit_code})" in output


@pytest.mark.parametrize(
    "options",
    [
        ["-vv", "0.12.0", "-ci", "model.sqsh"],
        ["--container-mounts", "/data:/data"],
        ["--container-image"],
        ["--container-image", "--vllm-version"],
        ["-ci", "model.sqsh", "-cm"],
        ["-ci", "model.sqsh", "--container-mounts", "-pa"],
    ],
)
def test_invalid_container_options(launch, tmp_path, options):
    """Fail before allocating resources if container options conflict or lack values."""
    launch(*options, expected_status=2)
    assert not (tmp_path / "sbatch.args").exists()
    assert not (tmp_path / "srun.args").exists()


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_cancel_while_following_log(launch, tmp_path, signum):
    """Signal only the launcher after real tail has printed the batch job's output."""
    _stub(tmp_path, "sbatch", "echo running > slurm_logs/kiba-d_test-job.log\nexec /bin/sleep 60")

    def cancel(process, output):
        """Wait for evidence of log forwarding before interrupting the launcher."""
        deadline = time.monotonic() + 5
        while "running" not in output.read_text().splitlines():
            if process.poll() is not None or time.monotonic() >= deadline:
                pytest.fail(f"No batch output from tail. Launcher output was {output.read_text()}")
            time.sleep(0.02)
        process.send_signal(signum)

    launch("-ci", "model.sqsh", expected_status=130, on_start=cancel)
    assert _args(tmp_path, "scancel") == ["--name=kiba-d_test-job"]


def test_submission_failure(launch, tmp_path):
    """Report a submission failure even if Slurm never opens its log."""
    _stub(tmp_path, "sbatch", "exit 13")
    output = launch("-ci", "model.sqsh", expected_status=13)
    assert "tail:" not in output
