"""Load notification settings from the git-ignored data/notifications.csv.

CSV columns: Setting,Value. Returns a dict. Keeps secrets (bot token, SMTP
password) out of code and out of git.
"""

from __future__ import annotations

import csv
import logging
import os

from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)


def load(config: AppConfig) -> dict[str, str]:
    path = config.data_dir / "notifications.csv"
    out: dict[str, str] = {}
    if not path.exists():
        return out
    try:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                k = (row.get("Setting") or "").strip().lower()
                v = (row.get("Value") or "").strip()
                if k:
                    out[k] = v
    except Exception:
        logger.exception("Could not read notifications.csv")
    return out


def save(config: AppConfig, settings: dict[str, str]) -> None:
    """Persist settings dict back to notifications.csv (atomic)."""
    path = config.data_dir / "notifications.csv"
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Setting", "Value"])
        for k, v in settings.items():
            w.writerow([k, v])
    os.replace(tmp, path)
