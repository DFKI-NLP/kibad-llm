#!/usr/bin/env bash

# default options that can be overridden by the use of flags
# random port per default to prevent script interference.
export PORT=$(shuf -i 10000-60000 -n 1)  # only ports forwarded through vpn
PARTITION="RTXA6000-SLT"
TIME=1-00:00:00
export VLLM_VERSION="0.12.0"

# flag processing for setting vars and displaying help
while [[ "$1" =~ ^- && ! "$1" == "--" ]]; do case $1 in
  -h | --help )
    echo "
    Help for the all in one cluster startup script.
    --------------------------------------------------------------------------------
    It is recommended to pass flag values wrapped in quotes like '$0 ... -v \"model/id --trust-remote-code\" ...'

    -v  | --vllm            Arguments with which to run vLLM.
    -vv | --vllm-version    vLLM version to run.                    default=$VLLM_VERSION
    -po | --port            Port to run vLLM on.                    default=random(10000-60000)
    -pa | --partition       Partition to run vLLM on.               default=$PARTITION
    -t  | --time            Max slurm jub runtime.                  default=$TIME
    -u  | --uv              uv args for the python script to run.
    "
    exit
    ;;
  -v | --vllm )
    shift; export VLLM_ARGS=$1
    ;;
  -vv | --vllm-version )
    shift; export VLLM_VERSION=$1
    ;;
  -po | --port )
    shift; export PORT=$1
    ;;
  -pa | --partition )
    shift; PARTITION=$1
    ;;
  -t | --time )
    shift; TIME=$1
    ;;
  -u | --uv )
    shift; export UV_ARGS=$1
    ;;
esac; shift; done
if [[ "$1" == '--' ]]; then shift; fi

# add download dir and port to vLLM arguments (works for empty VLLM_ARGS)
VLLM_ARGS="${VLLM_ARGS:+$VLLM_ARGS }--port=$PORT --download-dir=/ds/models/llms/cache --disable-uvicorn-access-log --gpu-memory-utilization 0.95"
export VLLM_ARGS

export HF_HOME="/netscratch/$USER/cache/hf"
export VLLM_CACHE_ROOT="/netscratch/$USER/cache/vllm"

# use uuid to prevent job collision
UUID="$(uuidgen)"
JOB_NAME="kiba-d_$UUID"

echo "============================================="
echo ">>> USING PARTITION $PARTITION"
echo ">>> MAX TIME $TIME"
echo ">>> SUBMITTED $(date)"
echo ">>> VLLM_ARGS $VLLM_ARGS"
echo ">>> VLLM_VERSION $VLLM_VERSION"
echo ">>> UV_ARGS $UV_ARGS"
echo ">>> JOB_NAME $JOB_NAME"
echo "============================================="

job(){
    uvx --cache-dir /netscratch/$USER/cache/uv --env-file models/vllm.env \
        vllm@$VLLM_VERSION serve $VLLM_ARGS &

    local server_pid=$!

    # !the name LLM_API_BASE is important as the extractors hydra config looks for it!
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

export -f job

srun --partition=$PARTITION \
     --job-name="$JOB_NAME" \
     --nodes=1 \
     --ntasks=1 \
     --cpus-per-task=6 \
     --gpus-per-task=1 \
     --mem=128G \
     --oversubscribe \
     --time=$TIME \
     bash -c job
