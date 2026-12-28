# How-To Run an LLM on the DFKI Cluster

- [How-To Run an LLM on the DFKI Cluster](#how-to-run-an-llm-on-the-dfki-cluster)
    - [IMPORTANT](#important)
    - [Quickstart](#quickstart)
        - [Prerequisites](#prerequisites-quickstart)
        - [Run `gpt-oss-20b`](#run-gpt-oss-20b)
    - [The two ways to use uv on Pegasus](#the-two-ways-to-use-uv-on-pegasus)
        - [Single package srun](#single-package-srun)
        - [Full project srun](#full-project-srun)
    - [All-in-one in process run script](#all-in-one-run-script-for-in_process-vllm-configs)
        - [Prerequisites](#prerequisites-all-in-one-in-process)
        - [Usage](#usage-internal)
    - [The alternatives](#the-alternatives)
        - [All-in-one run script](#all-in-one-run-external-vllm-script)
            - [Prerequisites](#prerequisites-all-in-one-external)
            - [Usage](#usage-external)
            - [Run vLLM from a container](#run-vllm-from-a-container)
        - [Run with VLLM but on Login Node](#run-with-vllm-but-on-login-node)

## IMPORTANT

If you run a new model on the cluster, you need to ensure that all other users can run the model too.
Running a new model implies that VLLM downloads and caches the model on the cluster. To do that, it creates a new directory and some files underneath the VLLM_DOWNLOAD_DIR, which in our configuration usually points to /ds/models/llms/cache. The access right to this new subdirectory and any associated files are set to "rwxr-xr-x" , which doesn't allow writing for others.
So, whenever you _have run_ a new model on the cluster, run the following command _afterwards_:

```sh
cd /ds/models/llms && chmod -R 777 ./*
```

This ensures that the downloaded files (or .lock files left over from crashes) can be used and or fixed by other users.

## Quickstart

<a id="prerequisites-quickstart"></a>

### Prerequisites

based on: [DFKI-NLP/vLLM-Starter#2 (comment)](https://github.com/DFKI-NLP/vLLM-Starter/issues/2#issuecomment-3383218249)

1. Install uv: https://docs.astral.sh/uv/getting-started/installation/
1. open a new shell (or a create a new screen: `screen -S vLLM-Starter`)

### Run `gpt-oss-20b`

Based on instructions from https://github.com/DFKI-NLP/vLLM-Starter.

start the service:

```bash
export HF_HOME="/netscratch/$USER/cache/hf"
export VLLM_CACHE_ROOT="/netscratch/$USER/cache/vllm"
srun --partition=RTXA6000-SLT \
     --job-name=vllm_serve \
     --nodes=1 \
     --ntasks=1 \
     --cpus-per-task=6 \
     --gpus-per-task=1 \
     --mem-per-cpu=4G \
     --time=0-04:00:00 \
     uvx --cache-dir /netscratch/$USER/cache/uv \
         vllm@0.12.0 serve "openai/gpt-oss-20b" \
             --download-dir=/ds/models/llms/cache \
             --port=18000
```

If you need a different version of vLLM, change `@0.12.0` to `@your.version.here` or `@latest`. [docs](https://docs.astral.sh/uv/guides/tools/#requesting-specific-versions)

Note: This may take some time, wait for `Application startup complete.`

**Important**: For models other than gpt-oss-20B, please check the respective configs in configs/extractor/llm for
additional command line arguments to vllm serve. For example, Qwen3 requires to specify the additional argument
'--reasoning-parser deepseek_r1', Nemotron-Nano uses '--trust-remote-code' etc.

query:

```bash
# Note: You may need to select a different NODE than `serv-9220`. I got it by calling `squeue -u $USER`.
curl http://serv-9220.kl.dfki.de:18000/v1/completions \
    -H "Content-Type: application/json" \
    -d '{
        "model": "openai/gpt-oss-20b",
        "prompt": "San Francisco is a",
        "max_tokens": 7,
        "temperature": 0
    }'
```

result:

```bash
{
   "id":"cmpl-daceb4b0e6cf49338a588eff564ad85a",
   "object":"text_completion",
   "created":1759957476,
   "model":"openai/gpt-oss-20b",
   "choices":[
      {
         "index":0,
         "text":" city in California, USA. It",
         "logprobs":null,
         "finish_reason":"length",
         "stop_reason":null,
         "token_ids":null,
         "prompt_logprobs":null,
         "prompt_token_ids":null
      }
   ],
   "service_tier":null,
   "system_fingerprint":null,
   "usage":{
      "prompt_tokens":4,
      "total_tokens":11,
      "completion_tokens":7,
      "prompt_tokens_details":null
   },
   "kv_transfer_params":null
}
```

## The two ways to use uv on Pegasus

In General:

- In case you want to run a gated model, log into HuggingFace and make sure you have the correct access permissions.
- Choose model, resources and max job runtime carefully.
- Check for special requirements, like chat templates, tokenisers, and allowing local code execution.

### Single package srun

If you want to do not much setup and all you need is one package, for example when using `vllm serve`, use `uvx` with the following flag and eviroment variables:

- `export HF_HOME="/netscratch/$USER/cache/hf"` this prevents the huggingface cache from filling up your home directory.
- `export VLLM_CACHE_ROOT="/netscratch/$USER/cache/vllm"` this prevents the vLLM cache from filling up your home directory.
- `--cache-dir /netscratch/$USER/cache/uv` this prevents uv from filling up your home directory.

This approach is used in the [Quickstart](#quickstart) section.

If the tool you want to use is invoked with a different name than it is installed, then use `--from <install-name>`. <br>
example:
`uvx --from rust-just just` The `rust-just` package is invoked by calling `just`.

### Full project srun

To run a uv project with any number of custom python packages in your environment, you need to set up a few things.

Firstly, you need to create directories on netscratch where the uv virtual environment and caches can live:

```bash
mkdir -p /netscratch/$USER/cache/uv
mkdir -p /netscratch/$USER/cache/uv-venvs
mkdir -p /netscratch/$USER/cache/hf
mkdir -p /netscratch/$USER/cache/vllm
```

Secondly, you need to set the environment variables for the uv cache and virtual environment to the directories you just created. This will point uv there and prevent it from causing your home directory to overflow.

```bash
export UV_CACHE_DIR="/netscratch/$USER/cache/uv"
export UV_PROJECT_ENVIRONMENT="/netscratch/$USER/cache/uv-venvs/kibad-llm"
```

Thirdly, create the virtual environment and symlink the directories so that you don't need to set the environment variables each time you open a new shell.

```bash
# create the .venv
uv sync
# link the .venv
ln -s /netscratch/$USER/cache/uv-venvs/kibad-llm ./.venv
# link the caches
ln -s /netscratch/$USER/cache/uv ~/.cache/uv
ln -s /netscratch/$USER/cache/hf ~/.cache/huggingface
ln -s /netscratch/$USER/cache/vllm ~/.cache/vllm
```

Now you can all of your python code without worrying about the uv cache, virtual environment, or huggingface/ vllm caches.

```bash
srun --your-srun-flag \
     uv run -m your.file.here
```

Before running KIBA-D experiments, check that the persistent directories below exist, that your job can write to them and that only authorized project members have access. If you already have local output directories, move them aside before creating the links. Keep the originals until you have verified the transferred contents in the results checkout, including any files already there. The results availability check alone cannot confirm that the bytes match.

From the root of `kibad-llm`, link the output directories to their absolute paths on persistent storage.

```bash
ln -s /netscratch/hennig/kiba-d/logs ./logs
ln -s /netscratch/hennig/kiba-d/predictions ./predictions
ln -s /netscratch/hennig/kiba-d/texts ./texts
```

`run_in_process.sh --ref` carries top-level symlinks into the job’s temporary snapshot under `$SLURM_TMPDIR`. Without the `texts` link, the default [text store](/docs/USAGE.md#text-store) disappears with the snapshot, which can destroy the only copy of a prediction’s Markdown input.

## All-in-one run script for in_process VLLM configs

To host an llm on the cluster and run uv code against it in a python-internal setup, without the use of an external
VLLM server, use the all-in-one run script `run_in_process.sh`. Note that this requires the use of the `*_in_process.yaml` configs
in `configs/extractor/llm` when executing `uv run -m kibad_llm.predict`. Using the `run_in_process.sh` script also
allows to run the Open AI models via their API, e.g. GPT-5, see `configs/extractor/llm/gpt_5.yaml`. This can even be done in
combination with VLLM-served models in a single experiment run, see for example the template commands in
https://github.com/DFKI-NLP/kibad-llm/issues/32 .

<a id="prerequisites-all-in-one-in-process"></a>

### Prerequisites

In order to use `run_in_process.sh` you need to have followed the steps in [Full project srun](#full-project-srun)!

In addition, set up your `.env` file:

```bash
cp .env.example .env
```

Edit `.env` and fill out the following mandatory variables:

```bash
HF_TOKEN=<your_hf_token>
OPENAI_API_KEY=<your_openai_api_key>
VLLM_DOWNLOAD_DIR=/ds/models/llms/cache
```

You can create an Open AI key at https://platform.openai.com/api-keys and Huggingface access tokens at https://huggingface.co/settings/tokens.

<a id="usage-internal"></a>

### Usage

`run_in_process.sh` uses flags with command line arguments.

- `-h | --help` displays very similar help to this.

- `pa | --partition` is the slurm partition to submit the job to. This is an optional flag and uses `"RTX6000-SLT"` per default.

- `-t | --time` is the maximum time the slurm job is allowed to run. This is an optional flag and uses one hour per default.

- `-u | --uv` is used for all `uv run` arguments. If there are multiple, make sure to wrap them in quotes like `"-m some.code"` which results in `uv run -m some.code`. This is a required flag.

The script takes care of everything start to finish and executes all code on the compute node. As soon as the job gets resources, the uv run command (e.g. `predict.py`) starts.

## The alternatives

### All-in-one run external VLLM script

To host an llm on the cluster and run uv code against it as soon as the model is ready, use the all-in-one run script `run_with_llm.sh`

<a id="prerequisites-all-in-one-external"></a>

#### Prerequisites

In order to use `run_with_llm.sh` you need to have followed the steps in [Full project srun](#full-project-srun)!

<a id="usage-external"></a>

#### Usage

By default, `run_with_llm.sh` starts vLLM with `uvx`. Use `-ci` to [run vLLM from a container](#run-vllm-from-a-container) when the model needs a build unavailable on PyPI.

```bash
./run_with_llm.sh -v "openai/gpt-oss-20b --max-model-len 131072" \
    -u "-m kibad_llm.predict extractor/llm=gpt_oss_20b pdf_directory=<path/to/pdfs>"
```

- `-v | --vllm` supplies the model and arguments to `vllm serve`. Quote them together as in the example.
- `-u | --uv` supplies the arguments to `uv run` as one quoted string.
- `-vv | --vllm-version` selects the version for `uvx` (default `0.12.0`). Use either `-vv` or `-ci`.
- `-po | --port` selects the server port (default random between 10000 and 60000).
- `-pa | --partition` selects the Slurm partition (default `RTXA6000-SLT`).
- `-t | --time` sets the job time limit (default `1-00:00:00`).
- `-h | --help` shows all options.

The script runs both vLLM and your `uv` command on the same compute node. If vLLM exits before it is ready, the script fails without starting the client. Otherwise, it runs the client, stops the server and returns the exit code of `uv run`. You can cancel the job with `Ctrl-C` or `scancel`.

#### Run vLLM from a container

Use `-ci | --container-image` with a Pyxis image or an Enroot SquashFS file. For example, the cluster already provides the `vllm/vllm-openai:qwen4` image at `/enroot/vllm-openai+qwen4.sqsh`. Choose a partition with a compatible GPU driver (this image uses CUDA 13.2).

```bash
./run_with_llm.sh -ci /enroot/vllm-openai+qwen4.sqsh -pa "<partition>" \
    -v "openai/gpt-oss-20b --max-model-len 131072" \
    -u "-m kibad_llm.predict extractor/llm=gpt_oss_20b pdf_directory=<path/to/pdfs>"
```

The launcher submits a batch job with `sbatch` and follows its output in `slurm_logs/<job name>.log`, relative to the directory you start it from. The log names its Slurm job in the line `>>> SLURM_JOB_ID <id>`. To find the log of a prediction run, search `slurm_logs/` for the `slurm_job_id` in its `job_return_value.json`. Only the vLLM step runs in the container. The `uv` client runs on the host in the same job. Pressing `Ctrl-C` or sending `SIGTERM` to the launcher cancels the batch job and stops following the log.

Supply the image directly after `-ci` and any mount list directly after `-cm`. If an option is missing its value, the launcher exits before requesting a GPU.

The default mounts include `/ds/models/llms`, `/netscratch/$USER` and the repository root. To override them, pass a comma-separated list with `-cm | --container-mounts` alongside `-ci`. Include the repository at its original path so the container can use it as its working directory and read the logging configuration.

To avoid downloading a large image for each job, you can import it once and pass the resulting file to `-ci`. This example stores a copy of the Qwen4 image on shared storage.

```bash
mkdir -p /netscratch/$USER/images
srun --partition="<any-partition>" --mem=32G --time=0-01:00:00 \
    enroot import -o /netscratch/$USER/images/vllm-openai+qwen4.sqsh \
    docker://vllm/vllm-openai:qwen4
```

### Run with VLLM but on Login Node

`run_with_llm_login_node_exec.sh` is very similar to `run_with_llm.sh`. The main difference is that this script puts vLLM on the compute node and runs your uv code locally on the login node. You need to be careful when using this script because of the strain you put on the login node.
Depending on how your uv code fails or the script is cancelled, the slurm job may need to be cancelled separately.
This script may make working on your code easier, depending on your needs, but you should probably have a quick look at how the script works in that case.
