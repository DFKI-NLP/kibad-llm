"""Exercise the external vLLM launcher without a Slurm cluster or GPU."""

from pathlib import Path
import subprocess  # nosec B404  # Only the repository launcher and local stubs run here.

import pytest

LAUNCHER = Path(__file__).resolve().parents[2] / "run_with_llm.sh"


def _stub(directory, name, script):
    """Put a small executable on the launcher's private PATH."""
    path = directory / name
    path.write_text("#!/bin/bash\n" + script + "\n")
    path.chmod(0o700)


@pytest.fixture
def launch(tmp_path):
    """Run the actual launcher with a local Slurm step and a controllable server and client."""
    _stub(tmp_path, "uuidgen", "echo test-job")
    _stub(tmp_path, "scancel", 'echo "$*" > cancelled')
    _stub(tmp_path, "sleep", "exec /bin/sleep 0.02")
    (tmp_path / "models").symlink_to(LAUNCHER.parent / "models")
    _stub(
        tmp_path,
        "sbatch",
        """
        echo "$*" > submission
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
        echo "$*" > step
        while [[ $1 == --* ]]; do shift; done
        exec "$@"
        """,
    )
    server = """
        echo "$*" > server
        if [[ $FAIL_START ]]; then exit 42; fi
        touch ready
        exec /bin/sleep 5
    """
    _stub(tmp_path, "uvx", server)
    _stub(tmp_path, "vllm", 'echo "$VLLM_LOGGING_CONFIG_PATH" > logging_config\n' + server)
    _stub(tmp_path, "curl", "[[ ${!#} == http://localhost:18000/v1/models && -f ready ]]")
    _stub(tmp_path, "uv", 'echo "$LLM_API_BASE $*" > client\nexit "${UV_STATUS:-0}"')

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


@pytest.mark.parametrize("options,version", [([], "0.12.0"), (["-vv", "0.17.0"], "0.17.0")])
def test_uvx_launch(launch, tmp_path, options, version):
    """Run the requested vLLM version and propagate the client's exit status."""
    result = launch(*options, UV_STATUS="23")
    assert result.returncode == 23, result
    assert not (tmp_path / "submission").exists()
    assert (
        f"vllm@{version} serve org/model --max-model-len 128 --port=18000"
        in (tmp_path / "server").read_text()
    )
    assert (tmp_path / "client").read_text().strip() == (
        "http://localhost:18000/v1 run -m kibad_llm.predict"
    )


@pytest.mark.parametrize("options", [[], ["-ci", "model.sqsh"]])
def test_failed_startup(launch, tmp_path, options):
    """Skip the client when the server exits before readiness."""
    result = launch(*options, FAIL_START="1")
    assert result.returncode != 0
    assert "exited before it became ready" in result.stdout + result.stderr
    assert not (tmp_path / "client").exists()


@pytest.mark.parametrize("custom_mounts,exit_code", [(False, 0), (True, 23)])
def test_container_launch(launch, tmp_path, custom_mounts, exit_code):
    """Only the vLLM step runs in the image. The batch job runs the client on the host."""
    mounts = f"{tmp_path}:{tmp_path}"
    options = ["-cm", mounts] if custom_mounts else []
    result = launch("--container-image", "model.sqsh", *options, UV_STATUS=str(exit_code))
    assert result.returncode == exit_code, result
    submission = (tmp_path / "submission").read_text()
    assert "--wait" in submission
    assert "--container-image" not in submission
    step = (tmp_path / "step").read_text()
    assert "--container-image=model.sqsh" in step
    assert f"--container-workdir={tmp_path}" in step
    if not custom_mounts:
        mounts = f"/ds/models/llms:/ds/models/llms,/netscratch/tester:/netscratch/tester,{mounts}"
    assert f"--container-mounts={mounts} " in step
    assert "vllm serve org/model --max-model-len 128 --port=18000" in step
    assert (tmp_path / "logging_config").read_text().strip() == "models/vllm_logging_config.json"
    assert (tmp_path / "client").read_text().strip() == (
        "http://localhost:18000/v1 run -m kibad_llm.predict"
    )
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
    assert not (tmp_path / "submission").exists()
    assert not (tmp_path / "step").exists()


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
    assert (tmp_path / "cancelled").read_text().strip() == "--name=kiba-d_test-job"
    assert not (tmp_path / "cancellation_delayed").exists()


def test_submission_failure(launch, tmp_path):
    """Report a submission failure even if Slurm never opens its log."""
    _stub(tmp_path, "sbatch", "exit 13")
    result = launch("-ci", "model.sqsh")
    assert result.returncode == 13, result
    assert "tail:" not in result.stderr
