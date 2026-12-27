"""Tests for the cancellation signal shared by workers."""

from concurrent.futures import CancelledError
from multiprocessing import Event

import pytest

from kibad_llm.utils import cancellation


def test_cancellation_without_event():
    """Serial calls can check for cancellation but cannot signal a pool."""
    cancellation.raise_if_cancelled()
    with pytest.raises(RuntimeError, match="No cancellation event"):
        cancellation.request_cancellation()


def test_worker_signals_and_checks_the_shared_event(monkeypatch):
    """A worker's cancellation request reaches the parent and stops subsequent work."""
    monkeypatch.setattr(cancellation, "_event", None)
    stop = Event()
    cancellation.set_cancellation_event(stop)
    cancellation.raise_if_cancelled()

    cancellation.request_cancellation()

    assert stop.is_set()
    with pytest.raises(CancelledError):
        cancellation.raise_if_cancelled()
