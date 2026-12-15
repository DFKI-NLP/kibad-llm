"""Package entrypoint for prediction runs.

Functions:
    get_git_info: Get current git commit hash, branch name, and dirty status.
    get_run_log_dir: Get the Hydra run log directory from the HydraConfig.
    create_file_name_dataset: Create a dataset with a `file_name` column.
    convert_pdfs_to_markdown: Convert the PDF files of a dataset to markdown (cached).
    predict: Run classification based information extraction on PDF files.
    main: Helper function to inject the hydra config into [`predict`][.predict].

"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
import logging
import os
from pathlib import Path
import time
from typing import Any

from datasets import Dataset
from datasets.fingerprint import Hasher
import git
import hydra
from hydra.core.hydra_config import HydraConfig
from hydra.utils import instantiate
from llama_index.core import set_global_handler
from omegaconf import DictConfig, OmegaConf
from omegaconf.errors import OmegaConfBaseException

from kibad_llm.config import PROJ_ROOT, RESULT_FORMAT_VERSION_KEY
from kibad_llm.document_trimming import trim_texts
from kibad_llm.preprocessing import PREPROCESSING_VERSION
from kibad_llm.utils.datasets import wrap_map_func

# This needs to be incremented when the format of the prediction results changes in a non-backwards-compatible
# way, e.g. if we change the structure of the output JSON lines or the expected metadata format. This allows
# us to keep track of which version of the prediction results we are working with and handle them accordingly
# in downstream processing.
PREDICT_VERSION = 1

logger = logging.getLogger(__name__)


def _file_name_generator(file_names: list[str]):
    """Yield each filename wrapped in a dict with key `"file_name"`.

    Args:
        file_names: List of filenames as strings.

    Yields:
        Each file name wrapped in a dict like `{"file_name": file_name}`.
    """
    for file_name in file_names:
        yield {"file_name": file_name}


def create_file_name_dataset(file_names: list[str]) -> Dataset:
    """Create a dataset with a `file_name` column.

    The dataset is created via a generator, so its fingerprint (and thus the cache key of all
    subsequent `map` calls) depends on the file names.

    Args:
        file_names: The file names, in the order they should appear in the dataset.

    Returns:
        The dataset.
    """
    return Dataset.from_generator(
        generator=_file_name_generator, gen_kwargs={"file_names": file_names}
    )


def _get_git_branch_name(repo: git.Repo) -> str:
    """Return the current branch name without crashing on detached HEAD checkouts.

    Args:
        repo: Repo object to perform check on (this one).

    Returns:
        Name of the current branch, or ref or name of the currently checked out commit, or "detached".
    """
    if repo.head.is_detached:
        return os.getenv("GITHUB_HEAD_REF") or os.getenv("GITHUB_REF_NAME") or "detached"

    try:
        return repo.active_branch.name
    except TypeError:
        return os.getenv("GITHUB_HEAD_REF") or os.getenv("GITHUB_REF_NAME") or "detached"


def get_git_info() -> dict[str, str | bool]:
    """Get current git commit hash, branch name, and dirty status.

    Returns:
        Dictionary with 'commit_hash', 'branch', and 'is_dirty' keys.

    Warns:
        UserWarning: If the git info couldn't be retrieved.
    """
    try:
        repo = git.Repo(search_parent_directories=True)
        return {
            "commit_hash": repo.head.object.hexsha,
            "branch": _get_git_branch_name(repo),
            "is_dirty": repo.is_dirty(),
        }
    except (git.InvalidGitRepositoryError, git.GitCommandError) as e:
        logger.warning(f"Could not get git info: {e}")
        return {
            "commit_hash": "unknown",
            "branch": "unknown",
            "is_dirty": False,
        }


def get_run_log_dir() -> str | None:
    """Get the Hydra run log directory from the HydraConfig.
    If not possible (e.g. during integration tests), returns None.

    Returns:
        The Hydra run log directory as a string, or `None` if unavailable.

    Warns:
        UserWarning: If the Hydra run log dir couldn't be retrieved.
    """
    try:
        return HydraConfig.get().runtime.output_dir
    except (ValueError, OmegaConfBaseException) as e:
        logger.warning(f"Could not get Hydra run log directory: {e}")
        return None


def convert_pdfs_to_markdown(
    dataset: Dataset,
    pdf_reader: Callable[..., str],
    base_path: Path,
    num_proc: int | None = None,
) -> Dataset:
    """Convert the PDF files of a dataset to markdown, caching the results via `datasets`.

    The default `datasets` fingerprint references module-level functions (like the PDF readers in
    `kibad_llm.preprocessing`) only by name, so it does not change when their implementation changes.
    Therefore, the fingerprint is computed explicitly and includes
    `kibad_llm.preprocessing.PREPROCESSING_VERSION`, which invalidates Markdown cached by an older
    reader implementation.

    Args:
        dataset: Dataset with a `file_name` column.
        pdf_reader: Callable that takes `file_name` and `base_path` and returns the markdown text.
        base_path: Directory that contains the PDF files.
        num_proc: Number of processes to use for the conversion.

    Returns:
        The dataset with an additional `text` column containing the markdown.
    """
    pdf_reader_wrapped = wrap_map_func(func=pdf_reader, result_key="text")
    fn_kwargs = {"base_path": base_path}
    new_fingerprint = Hasher.hash(
        {
            "previous_fingerprint": dataset._fingerprint,
            "function": pdf_reader_wrapped,
            "fn_kwargs": fn_kwargs,
            "preprocessing_version": PREPROCESSING_VERSION,
        }
    )
    return dataset.map(
        function=pdf_reader_wrapped,
        input_columns=["file_name"],
        fn_kwargs=fn_kwargs,
        num_proc=num_proc,
        new_fingerprint=new_fingerprint,
    )


def predict(cfg: DictConfig) -> dict[str, Any]:
    """Run classification-based information extraction on PDF files.

    Reads all PDF files from cfg.pdf_directory, converts them to markdown,
    optionally trims the markdown (cfg.text_trimmer, see kibad_llm.document_trimming),
    extracts structured information using an LLM model and a prompt template,
    and writes the results to cfg.output_file in JSON lines format. Caches
    intermediate results by using map from the datasets library.

    Args:
        cfg: OmegaConf configuration. See configs/predict.yaml for details.

    Returns:
        Metadata about the prediction process, but no prediction results.

    Warns:
        UserWarning: If the git repo has uncommitted changes.
        UserWarning: If the fast_dev_run option is set.
    """
    # use start time as part of output folder to avoid overwriting previous results
    formatted_time = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")

    time_start = time.time()

    # show hydra run log directory
    run_log_dir = get_run_log_dir()
    if run_log_dir is not None:
        logger.info(f"Run log directory: {run_log_dir}")

    # log git commit info
    git_info = get_git_info()
    logger.info(f"Git commit: {git_info['commit_hash']}, branch: {git_info['branch']}")
    if git_info["is_dirty"]:
        logger.warning("Git repository has uncommitted changes!")

    data_base_path = Path(cfg.pdf_directory)

    # Create the dataset based on the sorted file names. This will define the cache key.
    # IMPORTANT: This means the whole dataset will be re-processed if any file is added/removed!
    file_names = sorted(p.name for p in data_base_path.glob("*.pdf"))
    dataset = create_file_name_dataset(file_names)
    logger.info(f"Processing {len(dataset)} PDF files from {cfg.pdf_directory} ...")
    if cfg.get("fast_dev_run", False) and len(dataset) > 0:
        logger.warning(
            f"fast_dev_run is set: only processing the first PDF file ({dataset[0]['file_name']}) but show extended logging ..."
        )
        dataset = dataset.take(1)
        set_global_handler("simple")

    logger.info("Converting PDF to markdown ...")
    logger.info(f"PDF reader config: {OmegaConf.to_container(cfg.pdf_reader, resolve=True)}")
    pdf_reader = instantiate(cfg.pdf_reader, _convert_="all")
    t_start_pdf_conversion = time.perf_counter()
    dataset = convert_pdfs_to_markdown(
        dataset=dataset,
        pdf_reader=pdf_reader,
        base_path=data_base_path,
        num_proc=cfg.pdf_reader_num_proc,
    )
    t_delta_pdf_conversion = time.perf_counter() - t_start_pdf_conversion

    text_hashes = [sha256(row["text"].encode("utf-8")).hexdigest() for row in dataset]

    # Optionally trim the documents (e.g. remove reference lists and truncate to a token budget). This needs to
    # match the trimming used to train a fine-tuned model (see kibad_llm.train). Note that the text hashes
    # above are computed from the untrimmed markdown, so they still identify the PDF conversion result.
    if cfg.get("text_trimmer") is not None:
        logger.info(
            f"Text trimmer config: {OmegaConf.to_container(cfg.text_trimmer, resolve=True)}"
        )
        text_trimmer = instantiate(cfg.text_trimmer, _convert_="all")
        dataset = trim_texts(dataset, text_trimmer=text_trimmer, num_proc=cfg.pdf_reader_num_proc)

    # Defer loading the model libraries until the extraction step.
    from kibad_llm.extractors.base import get_backend_run_metadata

    logger.info("Instantiating Extractor ...")
    logger.info(f"Extractor config: {OmegaConf.to_container(cfg.extractor, resolve=True)}")
    # The extractor gets the text and file_name as input
    # and should return a json serializable dictionary with the extracted information.
    extractor: Callable[[str, str], dict[str, Any]] = instantiate(cfg.extractor, _convert_="all")
    backend_metadata = get_backend_run_metadata(extractor)

    logger.info("Extract information from markdown ...")
    t_start_extraction = time.perf_counter()
    dataset = dataset.map(
        function=extractor,
        input_columns=["text", "file_name"],
        load_from_cache_file=cfg.get("extraction_caching", False),
        # prevent hashing based on the extractor code/content if caching is disabled
        new_fingerprint="dummy" if not cfg.get("extraction_caching", False) else None,
        num_proc=cfg.extractor_num_proc,
    )
    t_delta_extraction = time.perf_counter() - t_start_extraction

    # delete the extractor (may free up GPU memory if the extractor contains a vllm in-process LLM)
    del extractor

    dataset = dataset.add_column("text_hash", text_hashes)
    if not cfg.get("store_text_in_predictions", True):
        dataset = dataset.remove_columns("text")

    # use output dir with timestamp to avoid overwriting previous results
    output_file = os.path.join(cfg.output_dir, formatted_time, cfg.output_file_name)
    logger.info(f"Writing results to {output_file} ...")
    dataset.to_json(output_file, force_ascii=False)
    result = {
        RESULT_FORMAT_VERSION_KEY: PREDICT_VERSION,
        "output_file": os.path.relpath(output_file, start=os.getcwd()),
        "output_file_absolute": os.path.abspath(output_file),
        "time_pdf_conversion": t_delta_pdf_conversion,
        "time_extraction": t_delta_extraction,
        "time_start": int(time_start),
        "time_end": int(time.time()),
        **git_info,
        **backend_metadata,
    }
    # if running on a SLURM cluster, also log the job ID for easier tracking
    job_id = os.getenv("SLURM_JOB_ID")
    if job_id is not None:
        result["slurm_job_id"] = job_id
    return result


@hydra.main(version_base="1.3", config_path=str(PROJ_ROOT / "configs"), config_name="predict.yaml")
def main(cfg: DictConfig) -> dict[str, Any]:
    """Helper function to inject the hydra config into [`predict`][..predict].

    Args:
        cfg: Prediction config provided through hydra.

    Returns:
        The unchanged output of [`predict`][..predict]
    """
    return predict(cfg)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # set env var PROJECT_ROOT
    os.environ["PROJECT_ROOT"] = str(PROJ_ROOT)
    main()
