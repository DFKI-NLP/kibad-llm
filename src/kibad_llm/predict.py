"""Package entrypoint for prediction runs.

Functions:
    get_git_info: Get current git commit hash, branch name, and dirty status.
    get_run_log_dir: Get the Hydra run log directory from the HydraConfig.
    convert_pdfs_to_markdown: Convert the PDF files of a dataset to markdown (cached).
    predict: Run classification based information extraction on PDF files.
    main: Helper function to inject the hydra config into [`predict`][.predict].

"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from itertools import islice
import json
import logging
from multiprocessing import get_context
from multiprocessing.synchronize import Event
import os
from pathlib import Path
import time
from typing import TYPE_CHECKING, Any

from datasets import Dataset
from datasets.fingerprint import Hasher
import git
import hydra
from hydra.core.hydra_config import HydraConfig
from hydra.utils import instantiate
from llama_index.core import set_global_handler
from omegaconf import DictConfig, OmegaConf
from omegaconf.errors import OmegaConfBaseException
from tqdm import tqdm

from kibad_llm.config import PROJ_ROOT, RESULT_FORMAT_VERSION_KEY
from kibad_llm.dataset.compression import publish_jsonl
from kibad_llm.dataset.prediction import build_prediction_record
from kibad_llm.preprocessing import PREPROCESSING_VERSION
from kibad_llm.text_store import compute_text_hash, write_texts
from kibad_llm.utils.cancellation import (
    raise_if_cancelled,
    request_cancellation,
    set_cancellation_event,
)
from kibad_llm.utils.datasets import wrap_map_func

if TYPE_CHECKING:
    # Hydra loads the model libraries only when it instantiates the extractor.
    from kibad_llm.extractors.base import CompositeExtractor, Extractor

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


_DocumentPrediction = tuple[dict[str, str], dict[str, Any]]
_worker_extractor: Extractor | CompositeExtractor | None = None


def _initialize_worker(extractor: Extractor | CompositeExtractor, stop: Event) -> None:
    """Set up a worker before it receives its first document.

    Args:
        extractor: Callable that processes each document assigned to this worker.
        stop: Event shared by the parent and all workers to signal cancellation.
    """
    global _worker_extractor
    set_cancellation_event(stop)
    _worker_extractor = extractor


def _extract_in_worker(text: str, file_name: str) -> dict[str, Any]:
    """Extract one document and signal the other workers if interrupted.

    Args:
        text: Markdown converted from the input PDF.
        file_name: Name of the PDF passed to the extractor as the document identifier.

    Returns:
        The extractor's prediction for this document.

    Raises:
        RuntimeError: The worker has not been initialized.
        CancelledError: The run was cancelled before the document or a model request started.
        KeyboardInterrupt: The worker signals the other workers to stop and re-raises the interrupt.
    """
    if _worker_extractor is None:
        raise RuntimeError("Extraction worker has not been initialized")
    raise_if_cancelled()
    try:
        return _worker_extractor(text, file_name)
    except KeyboardInterrupt:
        # The pool can give this worker another document before the parent handles Ctrl+C.
        request_cancellation()
        raise


def _ordered_predictions(
    dataset: Dataset, pool: ProcessPoolExecutor, max_pending: int
) -> Iterator[_DocumentPrediction]:
    """Keep predictions in input order while limiting memory use behind a slow document.

    Args:
        dataset: Documents with `text` and `file_name` columns in the desired output order.
        pool: Process pool with an extractor installed in each worker.
        max_pending: Maximum number of submitted tasks whose results have yet to be yielded.

    Yields:
        Each document paired with its extractor result.
    """
    tasks = (
        (doc, pool.submit(_extract_in_worker, doc["text"], doc["file_name"])) for doc in dataset
    )
    pending = deque(islice(tasks, max_pending))
    while pending:
        document, future = pending.popleft()
        yield document, future.result()
        pending.extend(islice(tasks, 1))


@contextmanager
def _extract_from_documents(
    dataset: Dataset, extractor: Extractor | CompositeExtractor, num_proc: int | None
) -> Iterator[Iterator[_DocumentPrediction]]:
    """Manage extraction workers for the lifetime of the prediction stream.

    Args:
        dataset: Preprocessed documents with `text` and `file_name` columns.
        extractor: Callable that extracts information from one document.
        num_proc: Maximum worker count. Use the calling process for one worker or document.

    Yields:
        An iterator of documents and their JSON-serializable predictions in input order.

    Raises:
        ValueError: `num_proc` is set to a value below one.
    """
    if num_proc is not None and num_proc < 1:
        raise ValueError("extractor_num_proc must be positive or null")
    if num_proc is None or num_proc == 1 or len(dataset) <= 1:
        yield ((doc, extractor(doc["text"], doc["file_name"])) for doc in dataset)
        return

    workers = min(num_proc, len(dataset))
    context = get_context()
    stop = context.Event()
    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=context,
        initializer=_initialize_worker,
        initargs=(extractor, stop),
    ) as pool:
        try:
            yield _ordered_predictions(dataset, pool, max_pending=2 * workers)
        finally:
            # Signal workers before the executor waits for submitted tasks on exit.
            stop.set()


def predict(cfg: DictConfig) -> dict[str, Any]:
    """Run classification-based information extraction on PDF files.

    Reads all PDF files from cfg.pdf_directory, converts them to markdown,
    extracts structured information using an LLM model and a prompt template,
    and writes the results as JSON lines. Only PDF conversion uses the datasets cache.
    If cfg.text_store_dir is set, the markdown texts are also saved there by their
    hash (see `kibad_llm.text_store`).

    Args:
        cfg: OmegaConf configuration. See configs/predict.yaml for details.

    Returns:
        Metadata about the prediction process, but no prediction results.

    Raises:
        ValueError: The output path's parent is not the run directory, `extractor_num_proc`
            is below one, or an extractor returns `text` or `text_hash` at the top level.
            Also raised if the names or number of predictions differ from the selected PDFs.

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
    dataset = Dataset.from_generator(
        generator=_file_name_generator, gen_kwargs={"file_names": file_names}
    )
    logger.info(f"Processing {len(dataset)} PDF files from {cfg.pdf_directory} ...")
    if cfg.get("fast_dev_run", False) and len(dataset) > 0:
        logger.warning(
            f"fast_dev_run is set: only processing the first PDF file ({dataset[0]['file_name']}) but show extended logging ..."
        )
        dataset = dataset.take(1)
        file_names = file_names[:1]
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

    # Read one row at a time because dataset["text"] loads the entire column into a Python list.
    texts = (row["text"] for row in dataset)
    text_store_dir = cfg.get("text_store_dir", None)
    if text_store_dir is not None:
        text_hashes = write_texts(text_store_dir, texts)
    else:
        text_hashes = [compute_text_hash(text) for text in texts]

    logger.info("Instantiating Extractor ...")
    logger.info(f"Extractor config: {OmegaConf.to_container(cfg.extractor, resolve=True)}")
    extractor: Extractor | CompositeExtractor = instantiate(cfg.extractor, _convert_="all")
    # Custom Hydra targets can still be plain callables without job metadata.
    backend_metadata = getattr(extractor, "backend_run_metadata", {})

    output_dir = Path(cfg.output_dir) / formatted_time
    output_file = output_dir / cfg.output_file_name
    if output_file.parent != output_dir:
        raise ValueError("output_file_name must be a file name within the run directory")
    output_dir.mkdir(parents=True)
    partial_predictions_file = output_dir / f"{output_file.name}.partial"
    store_text = cfg.get("store_text_in_predictions", True)
    logger.info(f"Writing predictions to {partial_predictions_file} ...")
    t_start_extraction = time.perf_counter()
    with (
        _extract_from_documents(dataset, extractor, cfg.extractor_num_proc) as predictions,
        partial_predictions_file.open("x", encoding="utf-8") as stream,
    ):
        # The sorted PDF names are unique. Check both identity and count before publishing.
        rows = zip(file_names, text_hashes, predictions, strict=True)
        for expected, text_hash, (doc, prediction) in tqdm(rows, total=len(file_names)):
            row = build_prediction_record(
                doc, prediction, text_hash=text_hash, store_text=store_text
            )
            if row["file_name"] != expected:
                raise ValueError(f"Expected prediction for {expected}, got {row['file_name']}")
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
    t_delta_extraction = time.perf_counter() - t_start_extraction

    # Release any in-process model before compressing the output.
    del extractor
    publish_jsonl(partial_predictions_file, output_file)
    logger.info(f"Wrote predictions to {output_file}")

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
