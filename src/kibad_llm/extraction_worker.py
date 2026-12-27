"""Run one extractor per worker process and stop new work when the parent or a worker cancels."""

from collections.abc import Callable
from concurrent.futures import CancelledError
from multiprocessing.synchronize import Event
from typing import Any

Extractor = Callable[[str, str], dict[str, Any]]

_extractor: Extractor | None = None
_stop: Event | None = None


def initialize_worker(extractor: Extractor, stop: Event) -> None:
    """Set up a worker before it receives its first document.

    Args:
        extractor: Callable that processes each document assigned to this worker.
        stop: Event shared by the parent and all workers to signal cancellation.
    """
    global _extractor, _stop
    _extractor = extractor
    _stop = stop


def raise_if_cancelled() -> None:
    """Check for cancellation before a document or model request. Serial runs have no signal.

    Raises:
        CancelledError: The worker was asked to stop.
    """
    if _stop is not None and _stop.is_set():
        raise CancelledError


def extract_in_worker(text: str, file_name: str) -> dict[str, Any]:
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
    if _extractor is None or _stop is None:
        raise RuntimeError("Extraction worker has not been initialized")
    raise_if_cancelled()
    try:
        return _extractor(text, file_name)
    except KeyboardInterrupt:
        # The pool can give this worker another document before the parent handles Ctrl+C.
        _stop.set()
        raise
