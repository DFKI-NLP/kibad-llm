"""Share a cancellation event across processes without passing it through every call."""

from concurrent.futures import CancelledError
from multiprocessing.synchronize import Event

_event: Event | None = None


def set_cancellation_event(event: Event) -> None:
    """Configure cancellation for the lifetime of this worker process.

    Args:
        event: Stop signal shared by the parent and all workers in the pool.
    """
    global _event
    _event = event


def request_cancellation() -> None:
    """Signal all workers to stop starting new work.

    Raises:
        RuntimeError: This process has no cancellation event.
    """
    if _event is None:
        raise RuntimeError("No cancellation event is configured")
    _event.set()


def raise_if_cancelled() -> None:
    """Check for cancellation before starting work. Processes without an event continue.

    Raises:
        CancelledError: A process has requested cancellation.
    """
    if _event is not None and _event.is_set():
        raise CancelledError
