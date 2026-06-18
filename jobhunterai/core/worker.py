"""Single background worker thread.

The UI must never block. Long-running work (scraping, matching, report
generation) is submitted to ONE worker thread which executes tasks FIFO. A
single worker also means writes to SQLite are naturally serialized (no
concurrent writers), matching the architecture's single-writer guarantee.

``submit`` returns a ``concurrent.futures.Future`` so callers can attach
callbacks or await results; the UI typically ignores the future and listens on
the EventBus for progress instead.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

logger = logging.getLogger(__name__)

_SHUTDOWN = object()  # sentinel pushed to stop the worker loop


class Worker:
    """A FIFO single-thread task executor."""

    def __init__(self, name: str = "jobhunter-worker") -> None:
        self._queue: queue.Queue[Any] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._started = False
        self._stopping = False

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._thread.start()
        logger.debug("Worker thread started.")

    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Future:
        """Queue ``fn(*args, **kwargs)`` for execution; return its Future."""
        if self._stopping:
            raise RuntimeError("Worker is shutting down; cannot accept new tasks")
        if not self._started:
            self.start()
        future: Future = Future()
        self._queue.put((future, fn, args, kwargs))
        return future

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is _SHUTDOWN:
                self._queue.task_done()
                break
            future, fn, args, kwargs = item
            if not future.set_running_or_notify_cancel():
                self._queue.task_done()
                continue
            try:
                result = fn(*args, **kwargs)
            except BaseException as exc:  # noqa: BLE001 — propagate to the Future
                logger.exception("Worker task %s failed", getattr(fn, "__name__", fn))
                future.set_exception(exc)
            else:
                future.set_result(result)
            finally:
                self._queue.task_done()

    def stop(self, wait: bool = True) -> None:
        """Signal shutdown after draining currently-queued tasks."""
        if not self._started or self._stopping:
            return
        self._stopping = True
        self._queue.put(_SHUTDOWN)
        if wait:
            self._thread.join(timeout=10)
        logger.debug("Worker thread stopped.")

    @property
    def is_running(self) -> bool:
        return self._started and self._thread.is_alive()
