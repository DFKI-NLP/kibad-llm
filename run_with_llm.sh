#!/usr/bin/env bash

# Start an external vLLM server and run the uv client on the same Slurm node.
DEFAULT_PARTITION="RTXA6000-SLT"
DEFAULT_TIME=1-00:00:00
DEFAULT_VLLM_VERSION="0.12.0"

print_help() {
    cat <<EOF
    Run vLLM and a uv client on the cluster. Quote each argument list, for example
    $0 -v "model/id --trust-remote-code" -u "-m kibad_llm.predict"

    -v  | --vllm              Arguments to vllm serve.
    -vv | --vllm-version      Version to install with uvx (default $DEFAULT_VLLM_VERSION).
    -ci | --container-image   Use a Pyxis image instead of -vv, e.g. /enroot/vllm-openai+qwen4.sqsh.
    -cm | --container-mounts  Override the comma-separated mounts (requires -ci).
    -po | --port              Server port (default random in 10000-60000).
    -pa | --partition         Slurm partition (default $DEFAULT_PARTITION).
    -t  | --time              Maximum job runtime (default $DEFAULT_TIME).
    -u  | --uv                Arguments to uv run.
EOF
}

# This function runs on the compute node in both launch modes.
run_job() {
    # predict saves this id as slurm_job_id, which links a run to the output of its job.
    echo ">>> SLURM_JOB_ID $SLURM_JOB_ID"

    if [[ -n "$CONTAINER_IMAGE" ]]; then
        # Apply the vLLM environment only to the container step, leaving uv on the host.
        (
            set -a
            source models/vllm.env || exit 1
            set +a
            exec srun --ntasks=1 --container-image="$CONTAINER_IMAGE" \
                --container-mounts="$CONTAINER_MOUNTS" --container-workdir="$SLURM_SUBMIT_DIR" \
                --no-container-entrypoint vllm serve $VLLM_ARGS
        ) &
    else
        uvx --cache-dir "/netscratch/$USER/cache/uv" --env-file models/vllm.env \
            "vllm@$VLLM_VERSION" serve $VLLM_ARGS &
    fi
    local server_pid=$!

    # Hydra's external LLM configs read this endpoint.
    export LLM_API_BASE="http://localhost:${PORT}/v1"

    echo ">>> WAITING FOR VLLM STARTUP"
    until curl --output /dev/null --silent --fail "${LLM_API_BASE}/models"; do
        if ! kill -0 "$server_pid" 2>/dev/null; then
            echo ">>> vLLM exited before it became ready" >&2
            return 1
        fi
        sleep 5
    done
    echo ">>> VLLM HAS STARTED"

    echo ">>> START UV: uv run $UV_ARGS"
    uv run $UV_ARGS
    local uv_status=$?
    echo ">>> DONE WITH UV (exit code $uv_status)"

    # Shut down the server without masking the client's exit status.
    kill "$server_pid" 2>/dev/null
    wait "$server_pid" 2>/dev/null
    return "$uv_status"
}

cancel_job() {
    scancel --name="$JOB_NAME"
    kill "$@" 2>/dev/null
    wait "$@" 2>/dev/null
    exit 130
}

submit_container_job() {
    local log_file="slurm_logs/${JOB_NAME}.log"
    local batch_pid tail_pid job_status

    mkdir -p slurm_logs || exit 1
    touch "$log_file" || exit 1
    echo ">>> LOG_FILE $log_file"

    # Run the client in the host batch step so only the server uses Pyxis.
    sbatch "${SLURM_ARGS[@]}" --output="$log_file" --export=ALL --wait <<EOF &
#!/usr/bin/env bash
$(declare -f run_job)
run_job
EOF
    batch_pid=$!

    # Bash can run the trap during wait, but defers it while a foreground tail is running.
    trap 'cancel_job "$batch_pid" "$tail_pid"' INT TERM
    tail -n +1 -f "$log_file" --pid="$batch_pid" &
    tail_pid=$!
    wait "$batch_pid"
    job_status=$?
    wait "$tail_pid"  # Let tail print the last lines of the job log.
    trap - INT TERM
    return "$job_status"
}

PARTITION=$DEFAULT_PARTITION
TIME=$DEFAULT_TIME
PORT=""
VLLM_VERSION=""
CONTAINER_IMAGE=""
CONTAINER_MOUNTS=""

while (( $# )); do
    case "$1" in
        -h | --help)
            print_help
            exit 0
            ;;
        --) break ;;
    esac
    # Only the argument lists passed to vLLM and uv can start with a flag.
    if [[ -z "$2" || ( "$2" == -* && ! "$1" =~ ^(-v|--vllm|-u|--uv)$ ) ]]; then
        echo "Missing value for $1 (see --help)." >&2
        exit 2
    fi
    case "$1" in
        -v  | --vllm)             VLLM_ARGS=$2 ;;
        -vv | --vllm-version)     VLLM_VERSION=$2 ;;
        -ci | --container-image)  CONTAINER_IMAGE=$2 ;;
        -cm | --container-mounts) CONTAINER_MOUNTS=$2 ;;
        -po | --port)             PORT=$2 ;;
        -pa | --partition)        PARTITION=$2 ;;
        -t  | --time)             TIME=$2 ;;
        -u  | --uv)               UV_ARGS=$2 ;;
        *) echo "Unknown option $1 (see --help)." >&2; exit 2 ;;
    esac
    shift 2
done

if [[ -n "$CONTAINER_IMAGE" && -n "$VLLM_VERSION" ]]; then
    echo "--container-image and --vllm-version are mutually exclusive." >&2
    exit 2
fi
if [[ -z "$CONTAINER_IMAGE" && -n "$CONTAINER_MOUNTS" ]]; then
    echo "--container-mounts requires --container-image." >&2
    exit 2
fi

# Resolve defaults only after checking for explicitly conflicting options.
if [[ -z "$PORT" ]]; then
    PORT=$(shuf -i 10000-60000 -n 1) || exit 1  # only ports forwarded through VPN
fi
if [[ -n "$CONTAINER_IMAGE" ]]; then
    export CONTAINER_MOUNTS="${CONTAINER_MOUNTS:-/ds/models/llms:/ds/models/llms,/netscratch/$USER:/netscratch/$USER,$PWD:$PWD}"
else
    export VLLM_VERSION="${VLLM_VERSION:-$DEFAULT_VLLM_VERSION}"
fi
VLLM_ARGS="${VLLM_ARGS:+$VLLM_ARGS }--port=$PORT --download-dir=/ds/models/llms/cache --disable-uvicorn-access-log --gpu-memory-utilization 0.95"
export PORT VLLM_ARGS UV_ARGS CONTAINER_IMAGE
export HF_HOME="/netscratch/$USER/cache/hf"
export VLLM_CACHE_ROOT="/netscratch/$USER/cache/vllm"

UUID=$(uuidgen) || exit 1
JOB_NAME="kiba-d_$UUID"
SLURM_ARGS=(
    --partition="$PARTITION" --job-name="$JOB_NAME" --time="$TIME"
    --nodes=1 --ntasks=1 --cpus-per-task=6 --gpus-per-task=1 --mem=128G --oversubscribe
)

echo "============================================="
echo ">>> USING PARTITION $PARTITION"
echo ">>> MAX TIME $TIME"
echo ">>> SUBMITTED $(date)"
echo ">>> VLLM_ARGS $VLLM_ARGS"
if [[ -n "$CONTAINER_IMAGE" ]]; then
    echo ">>> CONTAINER_IMAGE $CONTAINER_IMAGE"
    echo ">>> CONTAINER_MOUNTS $CONTAINER_MOUNTS"
else
    echo ">>> VLLM_VERSION $VLLM_VERSION"
fi
echo ">>> UV_ARGS $UV_ARGS"
echo ">>> JOB_NAME $JOB_NAME"
echo "============================================="

if [[ -n "$CONTAINER_IMAGE" ]]; then
    submit_container_job
else
    export -f run_job
    exec srun "${SLURM_ARGS[@]}" bash -c run_job
fi
