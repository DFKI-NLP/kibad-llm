"""Exercise the external vLLM launcher without a Slurm cluster or GPU."""

from pathlib import Path
import subprocess  # nosec B404  # Only the repository launcher and local stubs run here.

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
    _stub(tmp_path, "scancel", "touch cancelled")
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
        exec /bin/sleep 5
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

    def run(*options, **env):
        """Start a job with fixed model and client arguments."""
        return subprocess.run(  # nosec B603  # Fixed executable and test inputs.
            [
                LAUNCHER,
                "-po",
                "18000",
                "-v",
                "org/model --max-model-len 128",
                "-u",
                "-m kibad_llm.predict",
                *options,
            ],
            cwd=tmp_path,
            env={"PATH": f"{tmp_path}:/usr/bin:/bin", "USER": "tester", **env},
            capture_output=True,
            text=True,
            timeout=10,
        )

    return run


def _check_client(tmp_path):
    """Both launch modes run the same client outside the container."""
    assert _args(tmp_path, "uv") == ["run", "-m", "kibad_llm.predict"]
    assert (tmp_path / "endpoint").read_text().strip() == "http://localhost:18000/v1"
    assert (tmp_path / "client_image").read_text().strip() == ""


@pytest.mark.parametrize("options,version", [([], "0.12.0"), (["-vv", "0.17.0"], "0.17.0")])
def test_uvx_launch(launch, tmp_path, options, version):
    """Run the requested vLLM version and propagate the client's exit status."""
    result = launch(*options, UV_STATUS="23")
    assert result.returncode == 23, result
    assert not (tmp_path / "sbatch.args").exists()
    args = _args(tmp_path, "uvx")
    assert args[args.index(f"vllm@{version}") + 1 :] == SERVER_ARGS
    _check_client(tmp_path)


@pytest.mark.parametrize("options", [[], ["-ci", "model.sqsh"]])
def test_failed_startup(launch, tmp_path, options):
    """Skip the client when the server exits before readiness."""
    result = launch(*options, FAIL_START="1")
    assert result.returncode != 0
    assert "exited before it became ready" in result.stdout + result.stderr
    assert not (tmp_path / "uv.args").exists()


@pytest.mark.parametrize("custom_mounts,exit_code", [(False, 0), (True, 23)])
def test_container_launch(launch, tmp_path, custom_mounts, exit_code):
    """Only the vLLM step runs in the image. The batch job runs the client on the host."""
    mounts = f"{tmp_path}:{tmp_path}"
    options = ["-cm", mounts] if custom_mounts else []
    result = launch("--container-image", "model.sqsh", *options, UV_STATUS=str(exit_code))
    assert result.returncode == exit_code, result
    submission = _args(tmp_path, "sbatch")
    assert "--wait" in submission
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
    assert f"DONE WITH UV (exit code {exit_code})" in result.stdout


@pytest.mark.parametrize(
    "options",
    [
        ["-vv", "0.12.0", "-ci", "model.sqsh"],
        ["--container-mounts", "/data:/data"],
        ["--container-image"],
    ],
)
def test_invalid_container_options(launch, tmp_path, options):
    """Fail before allocating resources if container options conflict or lack values."""
    result = launch(*options)
    assert result.returncode == 2, result
    assert not (tmp_path / "sbatch.args").exists()
    assert not (tmp_path / "srun.args").exists()


def test_cancel_while_following_log(launch, tmp_path):
    """SIGTERM sent only to the launcher must interrupt the wait for the batch job."""
    _stub(tmp_path, "sbatch", "touch logs/slurm/kiba-d_test-job.log\nexec /bin/sleep 5")
    _stub(
        tmp_path,
        "tail",
        """
        kill -TERM "$PPID"
        for attempt in {1..100}; do
            if [[ -f cancelled ]]; then exit 0; fi
            sleep 0.02
        done
        touch cancellation_delayed
        """,
    )
    result = launch("-ci", "model.sqsh")
    assert result.returncode == 130, result
    assert _args(tmp_path, "scancel") == ["--name=kiba-d_test-job"]
    assert not (tmp_path / "cancellation_delayed").exists()


def test_submission_failure(launch, tmp_path):
    """Report a submission failure even if Slurm never opens its log."""
    _stub(tmp_path, "sbatch", "exit 13")
    result = launch("-ci", "model.sqsh")
    assert result.returncode == 13, result
    assert "tail:" not in result.stderr
