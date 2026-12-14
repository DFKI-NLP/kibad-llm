#!/usr/bin/env bash

# Variant of run_with_llm.sh that runs vLLM from a container image (via the slurm pyxis/enroot plugin) instead of a
# vLLM version installed with uvx. Use it for models that need a vLLM build that is not released on PyPI, e.g. the
# docker image vllm/vllm-openai:qwen4 for Qwen4.
#
# The job is submitted with sbatch: vLLM runs as a containerized job step on the GPU, while the uv code runs on the
# host (outside the container) in the batch step of the same job and talks to vLLM via localhost.

# default options that can be overridden by the use of flags
# random port per default to prevent script interference.
export PORT=$(shuf -i 10000-60000 -n 1)  # only ports forwarded through vpn
PARTITION="RTXA6000-SLT"
TIME=1-00:00:00
CONTAINER_IMAGE=""
CONTAINER_MOUNTS="/ds/models/llms:/ds/models/llms,/netscratch/$USER:/netscratch/$USER,$PWD:$PWD"

# flag processing for setting vars and displaying help
while [[ "$1" =~ ^- && ! "$1" == "--" ]]; do case $1 in
  -h | --help )
    echo "
    Help for the all in one cluster startup script with a containerized vLLM.
    --------------------------------------------------------------------------------
    It is recommended to pass flag values wrapped in quotes like '$0 ... -v \"model/id --trust-remote-code\" ...'

    -v  | --vllm              Arguments with which to run 'vllm serve'.
    -ci | --container-image   Container image with vLLM, e.g. a .sqsh file created with 'enroot import'
                              or a docker image like 'vllm/vllm-openai:qwen4'. Required.
    -cm | --container-mounts  Comma-separated mounts for the container.   default=$CONTAINER_MOUNTS
    -po | --port              Port to run vLLM on.                         default=random(10000-60000)
    -pa | --partition         Partition to run vLLM on.                    default=$PARTITION
    -t  | --time              Max slurm job runtime.                       default=$TIME
    -u  | --uv                uv args for the python script to run.
    "
    exit
    ;;
  -v | --vllm )
    shift; export VLLM_ARGS=$1
    ;;
  -ci | --container-image )
    shift; CONTAINER_IMAGE=$1
    ;;
  -cm | --container-mounts )
    shift; CONTAINER_MOUNTS=$1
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

if [[ -z "$CONTAINER_IMAGE" ]]; then
    echo "ERROR: --container-image is required (see --help)." >&2
    exit 1
fi
export CONTAINER_IMAGE CONTAINER_MOUNTS

# add port to vLLM arguments (works for empty VLLM_ARGS)
VLLM_ARGS="${VLLM_ARGS:+$VLLM_ARGS }--port=$PORT --download-dir=/ds/models/llms/cache --disable-uvicorn-access-log --gpu-memory-utilization 0.95"
export VLLM_ARGS

# the host environment is passed into the container, so these also apply to vLLM
export HF_HOME="/netscratch/$USER/cache/hf"
export VLLM_CACHE_ROOT="/netscratch/$USER/cache/vllm"
set -a; source models/vllm.env; set +a

# use uuid to prevent job collision
UUID="$(uuidgen)"
JOB_NAME="kiba-d_$UUID"
mkdir -p logs/slurm
LOG_FILE="logs/slurm/${JOB_NAME}.log"

echo "============================================="
echo ">>> USING PARTITION $PARTITION"
echo ">>> MAX TIME $TIME"
echo ">>> SUBMITTED $(date)"
echo ">>> VLLM_ARGS $VLLM_ARGS"
echo ">>> CONTAINER_IMAGE $CONTAINER_IMAGE"
echo ">>> CONTAINER_MOUNTS $CONTAINER_MOUNTS"
echo ">>> UV_ARGS $UV_ARGS"
echo ">>> JOB_NAME $JOB_NAME"
echo ">>> LOG_FILE $LOG_FILE"
echo "============================================="

# the batch script runs on the allocated node: vLLM is started as a containerized job step,
# the uv code runs directly in the batch step (on the host, with the project's environment)
sbatch --partition="$PARTITION" \
       --job-name="$JOB_NAME" \
       --nodes=1 \
       --ntasks=1 \
       --cpus-per-task=6 \
       --gpus-per-task=1 \
       --mem=128G \
       --oversubscribe \
       --time="$TIME" \
       --output="$LOG_FILE" \
       --export=ALL \
       --wait \
       <<'EOF' &
#!/usr/bin/env bash
# The image is called with `vllm serve` explicitly, so its entrypoint must not run in addition
# (pyxis does not run it by default).
srun --ntasks=1 \
     --container-image="$CONTAINER_IMAGE" \
     --container-mounts="$CONTAINER_MOUNTS" \
     --container-workdir="$SLURM_SUBMIT_DIR" \
     vllm serve $VLLM_ARGS &
VLLM_STEP_PID=$!

# !the name LLM_API_BASE is important as the extractors hydra config looks for it!
export LLM_API_BASE="http://localhost:${PORT}/v1"

echo ">>> WAITING FOR VLLM STARTUP"
until curl --output /dev/null --silent --fail "${LLM_API_BASE}/models"; do
    if ! kill -0 "$VLLM_STEP_PID" 2>/dev/null; then
        echo ">>> VLLM EXITED BEFORE IT BECAME READY, see the log above"
        exit 1
    fi
    sleep 5
done
echo ">>> VLLM HAS STARTED"

echo ">>> START UV: uv run $UV_ARGS"
uv run $UV_ARGS
UV_EXIT_CODE=$?
echo ">>> DONE WITH UV (exit code $UV_EXIT_CODE)"

# stop the vLLM step, so that the job ends
kill "$VLLM_STEP_PID" 2>/dev/null
wait "$VLLM_STEP_PID" 2>/dev/null

# the job succeeds or fails with the uv code, regardless of how vLLM was shut down
exit "$UV_EXIT_CODE"
EOF
SBATCH_PID=$!

# follow the job log until the job is finished; ctrl-c cancels the job
trap 'scancel --name="$JOB_NAME"; kill $SBATCH_PID 2>/dev/null; exit 130' INT TERM
until [[ -f "$LOG_FILE" ]] || ! kill -0 "$SBATCH_PID" 2>/dev/null; do sleep 2; done
tail -n +1 -f "$LOG_FILE" --pid="$SBATCH_PID"
wait "$SBATCH_PID"
