"""Shared scraper helpers: URL building, date parsing, text extraction."""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urljoin

from jobhunterai.core.exceptions import BlockedError, ScraperError
from jobhunterai.settings import SCRAPER_PAGE_TIMEOUT_MS

logger = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def http_get_json(url: str, headers: dict[str, str] | None = None) -> Any:
    """GET a JSON endpoint (public job-board APIs). Raises ScraperError on failure."""
    hdrs = {"User-Agent": _USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    return _read_json(req, url)


def http_post_json(url: str, payload: dict, headers: dict[str, str] | None = None) -> Any:
    """POST JSON to an endpoint (e.g. Jooble). Raises ScraperError on failure."""
    hdrs = {"User-Agent": _USER_AGENT, "Accept": "application/json",
            "Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
    return _read_json(req, url)


def _read_json(req: urllib.request.Request, url: str) -> Any:
    try:
        with urllib.request.urlopen(req, timeout=SCRAPER_PAGE_TIMEOUT_MS / 1000) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 429):
            raise BlockedError(f"{url} returned HTTP {exc.code}") from exc
        raise ScraperError(f"{url} returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise ScraperError(f"Failed to fetch {url}: {exc}") from exc


def parse_iso_date(value: str | int | None) -> date | None:
    """Parse an ISO timestamp or epoch-millis into a date."""
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            # Lever uses epoch milliseconds.
            ts = value / 1000 if value > 1e12 else value
            return datetime.utcfromtimestamp(ts).date()
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except (ValueError, OverflowError, OSError):
        return None

_REL_DATE = re.compile(
    r"(\d+)\s*\+?\s*(day|days|week|weeks|month|months|hour|hours|minute|minutes)\s+ago",
    re.IGNORECASE,
)
_TODAY_WORDS = re.compile(r"\b(today|just posted|just now|hours? ago|minutes? ago)\b", re.IGNORECASE)
_YESTERDAY = re.compile(r"\byesterday\b", re.IGNORECASE)


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_EMAIL_SKIP = ("example.com", "domain.com", "email.com", "sentry", "wixpress",
               ".png", ".jpg", "noreply", "no-reply", "abuse@", "postmaster@",
               "webmaster@", "privacy@", "mailer-daemon", "@sentry")


def extract_emails(text: str | None) -> list[str]:
    """Pull application/recruiter emails from a job description (deduped, filtered)."""
    if not text:
        return []
    out: list[str] = []
    for m in _EMAIL_RE.findall(text):
        low = m.lower()
        if any(skip in low for skip in _EMAIL_SKIP):
            continue
        if low not in out:
            out.append(low)
    return out


def slugify(text: str) -> str:
    """'Senior QA Engineer' -> 'senior-qa-engineer' for URL path templates."""
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def build_search_url(template: str, *, query: str, location: str = "") -> str:
    """Fill {query}/{location} placeholders; slugify query for path-style URLs."""
    return template.replace("{query}", slugify(query)).replace(
        "{location}", slugify(location)
    )


def absolute_url(base_url: str, href: str) -> str:
    return urljoin(base_url, href)


def parse_relative_date(text: str | None, today: date | None = None) -> date | None:
    """Parse 'Posted 3 days ago' / 'today' / 'yesterday' into a date."""
    if not text:
        return None
    today = today or date.today()
    if _YESTERDAY.search(text):
        return today - timedelta(days=1)
    if _TODAY_WORDS.search(text):
        return today
    m = _REL_DATE.search(text)
    if not m:
        return None
    n = int(m.group(1))
    unit = m.group(2).lower()
    if unit.startswith("day"):
        return today - timedelta(days=n)
    if unit.startswith("week"):
        return today - timedelta(weeks=n)
    if unit.startswith("month"):
        return today - timedelta(days=30 * n)
    return today  # hours/minutes ago → today


_TAG = re.compile(r"<[^>]+>")
_SCRIPT_STYLE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_WS = re.compile(r"[ \t\r\f\v]+")


def strip_html(html: str | None) -> str:
    """Crude but robust HTML → text fallback (no extra dependency)."""
    if not html:
        return ""
    html = _SCRIPT_STYLE.sub(" ", html)
    text = _TAG.sub(" ", html)
    # collapse whitespace but keep line breaks for requirement-line detection
    lines = [_WS.sub(" ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


# QA-relevance keywords for filtering board listings (broad recall).
_QA_TITLE = re.compile(
    r"\b(qa|q\.a\.|qc|sdet|tester|testing|quality\s+assurance|quality\s+engineer|"
    r"quality\s+control|test\s+engineer|test\s+analyst|test\s+lead|automation\s+engineer|"
    r"quality\s+lead|quality\s+specialist)\b",
    re.IGNORECASE,
)


def title_is_relevant(title: str | None, extra_titles: list[str] | None = None) -> bool:
    """True if a job title looks QA-relevant (or matches a profile title token)."""
    if not title:
        return False
    if _QA_TITLE.search(title):
        return True
    low = title.lower()
    for t in extra_titles or []:
        t = t.strip().lower()
        if t and (t in low or low in t):
            return True
    return False


def main_text(page) -> str:
    """Best-effort main job text from a Playwright page, with body fallback."""
    selectors = [
        "[class*='job-description']", "[class*='jobDescription']",
        "[id*='job-description']", "[class*='description']",
        "main", "article",
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0:
                text = loc.inner_text(timeout=3000).strip()
                if len(text) > 200:
                    return text
        except Exception:
            continue
    try:
        return page.locator("body").inner_text(timeout=3000).strip()
    except Exception:
        return ""
