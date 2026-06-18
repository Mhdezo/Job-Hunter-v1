"""Track monthly API request counts per source (free-tier awareness).

Each keyed API request is counted into ``data/api_usage.json`` keyed by
month (YYYY-MM) and source name, so the user can see how much of each free
quota is left and avoid hammering an exhausted API. File-based (no DB handle
needed in scrapers); thread-safe; a no-op under pytest so tests don't pollute it.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone

from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)
_LOCK = threading.Lock()

# Approximate FREE-tier monthly request limits (for display/guidance only).
KNOWN_LIMITS: dict[str, int] = {
    "JSearch": 200,
    "Active Jobs DB": 50,
    "LinkedIn Jobs API": 100,
    "Jooble": 500,
    "LinkedIn Posts": 100,
    "Indeed": 25,  # indeed12 free tier — tiny; search + detail both count
    "Salary": 100,  # real-time-glassdoor-data salary-estimation (intelligence, cached)
}


def _path():
    return AppConfig.create_default().data_dir / "api_usage.json"


def _month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _load() -> dict:
    p = _path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def record(name: str, n: int = 1) -> None:
    """Increment this month's request count for ``name`` (no-op under pytest)."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    with _LOCK:
        data = _load()
        month = data.setdefault(_month(), {})
        month[name] = int(month.get(name, 0)) + n
        try:
            _path().write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            logger.debug("Could not persist api_usage.json", exc_info=True)


def snapshot() -> dict[str, int]:
    """This month's {source: count}."""
    return dict(_load().get(_month(), {}))


def remaining(name: str) -> int | None:
    """Approx remaining free requests this month, or None if limit unknown."""
    limit = KNOWN_LIMITS.get(name)
    if limit is None:
        return None
    return max(0, limit - snapshot().get(name, 0))
