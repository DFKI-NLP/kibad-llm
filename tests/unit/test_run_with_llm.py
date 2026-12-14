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
    _stub(tmp_path, "sleep", "exec /bin/sleep 0.02")
    _stub(tmp_path, "srun", 'while [[ $1 == --* ]]; do shift; done\nexec "$@"')
    _stub(
        tmp_path,
        "uvx",
        """
        echo "$*" > server
        if [[ $FAIL_START ]]; then exit 42; fi
        touch ready
        exec /bin/sleep 5
        """,
    )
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
    assert (
        f"vllm@{version} serve org/model --max-model-len 128 --port=18000"
        in (tmp_path / "server").read_text()
    )
    assert (tmp_path / "client").read_text().strip() == (
        "http://localhost:18000/v1 run -m kibad_llm.predict"
    )


def test_failed_startup(launch, tmp_path):
    """Skip the client when the server exits before readiness."""
    result = launch(FAIL_START="1")
    assert result.returncode != 0
    assert "exited before it became ready" in result.stderr
    assert not (tmp_path / "client").exists()
