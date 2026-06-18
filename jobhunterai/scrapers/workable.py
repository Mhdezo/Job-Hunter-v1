"""WorkableScraper — public Workable widget API (no key, no anti-bot).

Common for MENA SMEs. One source row = one company; token from base_url/search_url:
    base_url   = https://apply.workable.com/swatx
    search_url = swatx
"""

from __future__ import annotations

import logging
import re

from jobhunterai.core.exceptions import ScraperError
from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.scrapers.base import (
    BaseScraper,
    DescriptionResult,
    Listing,
    PartialJob,
    scraper_registry,
)
from jobhunterai.scrapers.util import http_get_json, parse_iso_date, strip_html, title_is_relevant

logger = logging.getLogger(__name__)

_API = "https://apply.workable.com/api/v1/widget/accounts/{token}?details=true"
_TOKEN_RE = re.compile(r"workable\.com/([A-Za-z0-9_.\-]+)")


def _token(source) -> str:
    for candidate in (source.search_url, source.base_url):
        if not candidate:
            continue
        m = _TOKEN_RE.search(candidate)
        if m and m.group(1) not in ("api", "apply"):
            return m.group(1)
        if "/" not in candidate and "." not in candidate:
            return candidate.strip()
    raise ScraperError(f"Could not determine Workable token for '{source.name}'")


@scraper_registry.register("workable")
class WorkableScraper(BaseScraper):
    key = "workable"
    domains: tuple[str, ...] = ("workable.com",)

    def search(self, profile: ProfileRecord) -> list[Listing]:
        data = http_get_json(_API.format(token=_token(self.source)))
        jobs = data.get("jobs", []) if isinstance(data, dict) else []
        listings = [
            Listing(url=(j.get("url") or j.get("shortlink") or ""), raw=j)
            for j in jobs
            if title_is_relevant(j.get("title", ""), profile.job_titles)
            and (j.get("url") or j.get("shortlink"))
        ]
        logger.info("[%s] Workable: %d QA-relevant of %d", self.source.name, len(listings), len(jobs))
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        j = listing.raw
        location = ", ".join(x for x in (j.get("city"), j.get("country")) if x) or None
        return PartialJob(url=listing.url, title=j.get("title"), company=self.source.name,
                          location=location, posting_date=parse_iso_date(j.get("published_on")))

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        return DescriptionResult(text="")  # handled in iter_jobs override

    def iter_jobs(self, profile: ProfileRecord):
        for listing in self.search(profile):
            try:
                partial = self.extract_listing(listing)
                if not partial.url:
                    continue
                text = strip_html(listing.raw.get("description", ""))
                yield self.normalize_job(partial, DescriptionResult(text=text,
                                                                    posting_date=partial.posting_date))
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed Workable listing %s", self.source.name, listing.url)
                continue
