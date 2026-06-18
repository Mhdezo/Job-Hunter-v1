"""Logging configuration: rotating file + console, plus optional EventBus bridge.

``setup_logging`` is idempotent and safe to call once at startup. If an
``EventBus`` is provided, log records at INFO+ are also republished as LOG
events so the UI console (Phase 5) can display them without coupling to the
logging module.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from jobhunterai.core.events import EventBus

_LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s - %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class _EventBusHandler(logging.Handler):
    """Forwards log records to the EventBus as LOG events (for the UI console)."""

    def __init__(self, bus: EventBus) -> None:
        super().__init__(level=logging.INFO)
        self._bus = bus

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._bus.log(self.format(record), level=record.levelname, logger=record.name)
        except Exception:  # logging must never raise into the app
            self.handleError(record)


def setup_logging(
    logs_dir: Path,
    *,
    level: int = logging.INFO,
    event_bus: EventBus | None = None,
    console: bool = True,
) -> Path:
    """Configure root logging. Returns the log file path."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "jobhunter.log"

    root = logging.getLogger()
    root.setLevel(level)

    # Avoid duplicate handlers if called more than once.
    for handler in list(root.handlers):
        root.removeHandler(handler)

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    file_handler = RotatingFileHandler(
        log_file, maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    if console:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        root.addHandler(console_handler)

    if event_bus is not None:
        bus_handler = _EventBusHandler(event_bus)
        bus_handler.setFormatter(logging.Formatter("%(message)s"))
        root.addHandler(bus_handler)

    # Quiet noisy third-party loggers.
    for noisy in ("pdfminer", "PIL", "urllib3", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logging.getLogger(__name__).info("Logging initialized -> %s", log_file)
    return log_file
