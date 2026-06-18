"""Read API keys for paid/keyed job sources from data/api_keys.csv (or env).

The CSV has columns ``Name,Key`` (e.g. ``JSearch``). An environment variable
``JOBHUNTER_<NAME>_KEY`` overrides the file (handy for CI / not committing keys).
Keys are read on demand so the user can paste a key and re-run without restart.
"""

from __future__ import annotations

import csv
import logging
import os

from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)


def load_api_keys(config: AppConfig) -> dict[str, str]:
    path = config.api_keys_path
    keys: dict[str, str] = {}
    if not path.exists():
        return keys
    try:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                name = (row.get("Name") or "").strip().lower()
                key = (row.get("Key") or "").strip()
                if name:
                    keys[name] = key
    except Exception:
        logger.exception("Could not read api_keys.csv")
    return keys


def get_api_key(config: AppConfig, name: str) -> str | None:
    """Return the key for ``name`` (env override first), or None if unset/blank."""
    env = os.environ.get(f"JOBHUNTER_{name.upper()}_KEY")
    if env:
        return env.strip()
    return load_api_keys(config).get(name.lower()) or None
