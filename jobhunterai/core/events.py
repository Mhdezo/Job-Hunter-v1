"""A small, thread-safe publish/subscribe event bus.

Background work runs on the Worker thread and publishes events
(progress/log/status); the UI subscribes and marshals them onto the Tk main
loop (via ``after``) in Phase 5. Decoupling the producer from the consumer this
way keeps services free of any UI dependency.

Handlers should be cheap and must not raise; a misbehaving handler is logged
and isolated so it cannot break the publisher or other subscribers.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EventType(str, Enum):
    PROGRESS = "progress"   # long-running task progress updates
    LOG = "log"             # human-readable log line for the UI console
    STATUS = "status"       # state change (source blocked, run finished, …)


@dataclass(frozen=True)
class Event:
    type: EventType
    message: str
    # Optional structured payload (e.g. {"found": 12, "matched": 9}).
    data: dict = field(default_factory=dict)
    created_at: str = field(default_factory=_now)


Handler = Callable[[Event], None]


class EventBus:
    """Synchronous, thread-safe pub/sub. Dispatch happens on the publisher thread."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._subscribers: dict[EventType | None, list[Handler]] = {}

    def subscribe(self, handler: Handler, event_type: EventType | None = None) -> Callable[[], None]:
        """Register ``handler``. ``event_type=None`` subscribes to all events.

        Returns an unsubscribe callable.
        """
        with self._lock:
            self._subscribers.setdefault(event_type, []).append(handler)

        def _unsubscribe() -> None:
            with self._lock:
                handlers = self._subscribers.get(event_type)
                if handlers and handler in handlers:
                    handlers.remove(handler)

        return _unsubscribe

    def publish(self, event: Event) -> None:
        with self._lock:
            handlers = list(self._subscribers.get(event.type, []))
            handlers += list(self._subscribers.get(None, []))
        for handler in handlers:
            try:
                handler(event)
            except Exception:  # never let a subscriber break publishing
                logger.exception("Event handler raised for %s event", event.type)

    # -- ergonomic helpers --------------------------------------------------
    def log(self, message: str, **data) -> None:
        self.publish(Event(EventType.LOG, message, data))

    def progress(self, message: str, *, current: int = 0, total: int = 0, **data) -> None:
        self.publish(Event(EventType.PROGRESS, message, {"current": current, "total": total, **data}))

    def status(self, message: str, **data) -> None:
        self.publish(Event(EventType.STATUS, message, data))
