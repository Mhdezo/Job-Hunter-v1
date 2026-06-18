"""AshbyScraper — public Ashby job-board API (no key, no anti-bot).

Used by many startups/scaleups (incl. some in MENA). One source row = one company;
the board token comes from the base_url/search_url, e.g.:
    base_url   = https://jobs.ashbyhq.com/Tabby
    search_url = Tabby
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

_API = "https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=false"
_TOKEN_RE = re.compile(r"ashbyhq\.com/([A-Za-z0-9_.\-]+)")


def _token(source) -> str:
    for candidate in (source.search_url, source.base_url):
        if not candidate:
            continue
        m = _TOKEN_RE.search(candidate)
        if m:
            return m.group(1)
        if "/" not in candidate and "." not in candidate:
            return candidate.strip()
    raise ScraperError(f"Could not determine Ashby board token for '{source.name}'")


@scraper_registry.register("ashby")
class AshbyScraper(BaseScraper):
    key = "ashby"
    domains: tuple[str, ...] = ("ashbyhq.com",)

    def search(self, profile: ProfileRecord) -> list[Listing]:
        data = http_get_json(_API.format(token=_token(self.source)))
        jobs = data.get("jobs", []) if isinstance(data, dict) else []
        listings = [
            Listing(url=(j.get("jobUrl") or j.get("applyUrl") or ""), raw=j)
            for j in jobs
            if title_is_relevant(j.get("title", ""), profile.job_titles)
            and (j.get("jobUrl") or j.get("applyUrl"))
        ]
        logger.info("[%s] Ashby: %d QA-relevant of %d", self.source.name, len(listings), len(jobs))
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        j = listing.raw
        return PartialJob(
            url=listing.url, title=j.get("title"), company=self.source.name,
            location=j.get("location"),
            posting_date=parse_iso_date(j.get("publishedAt") or j.get("publishedDate")),
        )

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        return DescriptionResult(text="")  # handled in iter_jobs override

    def iter_jobs(self, profile: ProfileRecord):
        for listing in self.search(profile):
            try:
                partial = self.extract_listing(listing)
                if not partial.url:
                    continue
                j = listing.raw
                text = j.get("descriptionPlain") or strip_html(j.get("descriptionHtml", ""))
                yield self.normalize_job(partial, DescriptionResult(text=text,
                                                                    posting_date=partial.posting_date))
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed Ashby listing %s", self.source.name, listing.url)
                continue
