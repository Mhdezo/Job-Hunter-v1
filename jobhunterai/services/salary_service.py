"""SalaryService — market salary estimates for a role+location (intelligence only).

Uses the real-time-glassdoor-data RapidAPI (reuses the JSearch RapidAPI key).
This is PURELY INFORMATIONAL: it is never used to filter or re-rank jobs — a low
or missing salary must never hide or down-rank a job.

Quota-aware by design (free tier ~100/mo):
  * results are cached on disk (data/salary_cache.json) keyed by (title, location),
    so opening the same/similar roles costs nothing;
  * every live call is usage-tracked ("Salary"); on quota/rate-limit or any error
    it degrades gracefully to None (the UI just shows nothing).

Call it lazily (e.g. when the user opens a job's Details), NOT for every card.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.parse
from dataclasses import asdict, dataclass

from jobhunterai.core.exceptions import BlockedError, ScraperError
from jobhunterai.infra.keystore import get_api_key
from jobhunterai.scrapers.util import http_get_json
from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)

_HOST = "real-time-glassdoor-data.p.rapidapi.com"
_ENDPOINT = "https://real-time-glassdoor-data.p.rapidapi.com/salary-estimation?{qs}"
_CACHE_FILE = "salary_cache.json"
_CACHE_TTL_S = 60 * 60 * 24 * 30  # 30 days — salary bands move slowly
_SOURCE_NAME = "Salary"


@dataclass
class SalaryBand:
    title: str
    location: str
    currency: str
    period: str          # e.g. "MONTH" / "YEAR"
    min_salary: float | None
    median_salary: float | None
    max_salary: float | None
    confidence: str | None = None
    updated_at: str | None = None
    link: str | None = None

    def summary(self) -> str:
        """One-line human label, e.g. 'SAR 9,250–14,250 / month (median 11,000)'."""
        per = (self.period or "").lower()
        per = {"month": "month", "year": "year", "hour": "hour"}.get(per, per or "")
        cur = self.currency or ""

        def fmt(v):
            return f"{int(v):,}" if v is not None else "?"

        rng = f"{cur} {fmt(self.min_salary)}-{fmt(self.max_salary)}".strip()
        if per:
            rng += f" / {per}"
        if self.median_salary is not None:
            rng += f"  (median {fmt(self.median_salary)})"
        return rng


def _norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


class SalaryService:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._cache_path = config.data_dir / _CACHE_FILE

    # -- public API ---------------------------------------------------------
    def estimate(self, title: str | None, location: str | None) -> SalaryBand | None:
        """Return a cached/looked-up salary band, or None if unavailable.

        Never raises — intelligence is best-effort and optional.
        """
        if not title:
            return None
        loc = location or "Saudi Arabia"
        key = f"{_norm(title)}|{_norm(loc)}"
        cache = self._load_cache()
        hit = cache.get(key)
        if hit and (time.time() - hit.get("_ts", 0)) < _CACHE_TTL_S:
            band = hit.get("band")
            return SalaryBand(**band) if band else None  # cached "no data" stays None

        band = self._fetch(title, loc)
        cache[key] = {"_ts": time.time(), "band": asdict(band) if band else None}
        self._save_cache(cache)
        return band

    # -- internals ----------------------------------------------------------
    def _fetch(self, title: str, location: str) -> SalaryBand | None:
        api_key = get_api_key(self.config, "jsearch") or get_api_key(self.config, "rapidapi")
        if not api_key:
            return None
        qs = urllib.parse.urlencode({
            "job_title": title, "location": location, "location_type": "ANY",
            "years_of_experience": "ALL", "domain": "www.glassdoor.com",
        })
        headers = {"X-RapidAPI-Key": api_key, "X-RapidAPI-Host": _HOST}
        try:
            from jobhunterai.infra import usage
            usage.record(_SOURCE_NAME)
            data = http_get_json(_ENDPOINT.format(qs=qs), headers=headers)
        except (BlockedError, ScraperError) as exc:
            logger.info("Salary lookup unavailable (%s): %s", _SOURCE_NAME, exc)
            return None
        except Exception:
            logger.debug("Salary lookup failed", exc_info=True)
            return None
        d = data.get("data") if isinstance(data, dict) else None
        if not isinstance(d, dict) or d.get("median_salary") is None:
            return None
        return SalaryBand(
            title=d.get("job_title") or title,
            location=d.get("location") or location,
            currency=d.get("salary_currency") or "",
            period=d.get("salary_period") or "",
            min_salary=d.get("min_salary"),
            median_salary=d.get("median_salary"),
            max_salary=d.get("max_salary"),
            confidence=d.get("confidence"),
            updated_at=d.get("salaries_updated_at"),
            link=d.get("link"),
        )

    def _load_cache(self) -> dict:
        try:
            with self._cache_path.open(encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def _save_cache(self, cache: dict) -> None:
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._cache_path.with_suffix(".json.tmp")
            with tmp.open("w", encoding="utf-8") as fh:
                json.dump(cache, fh)
            tmp.replace(self._cache_path)
        except OSError:
            logger.debug("Could not write salary cache", exc_info=True)
