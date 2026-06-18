"""GreenhouseScraper — public Greenhouse job-board JSON API.

Many MENA tech/fintech companies host careers on Greenhouse. The public API
returns all jobs (with full HTML content in one call), so this needs no browser
and faces no anti-bot wall — the reliable "company career page" path.

A source row represents ONE company board. The board token is taken from the
source's search_url/base_url, e.g.:
    base_url   = https://boards.greenhouse.io/tabby
    search_url = tabby            (or the full board URL — both work)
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
from jobhunterai.scrapers.util import (
    http_get_json,
    parse_iso_date,
    strip_html,
    title_is_relevant,
)

logger = logging.getLogger(__name__)

_API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
_TOKEN_RE = re.compile(r"greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_-]+)")


def _token(source) -> str:
    for candidate in (source.search_url, source.base_url):
        if not candidate:
            continue
        m = _TOKEN_RE.search(candidate)
        if m:
            return m.group(1)
        if "/" not in candidate and "." not in candidate:
            return candidate.strip()  # bare token
    raise ScraperError(f"Could not determine Greenhouse board token for '{source.name}'")


@scraper_registry.register("greenhouse")
class GreenhouseScraper(BaseScraper):
    key = "greenhouse"
    domains: tuple[str, ...] = ("greenhouse.io",)

    def search(self, profile: ProfileRecord) -> list[Listing]:
        data = http_get_json(_API.format(token=_token(self.source)))
        listings: list[Listing] = []
        for job in data.get("jobs", []):
            title = job.get("title", "")
            if not title_is_relevant(title, profile.job_titles):
                continue
            listings.append(Listing(url=job.get("absolute_url", ""), raw=job))
        logger.info("[%s] Greenhouse: %d QA-relevant of %d jobs",
                    self.source.name, len(listings), len(data.get("jobs", [])))
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        job = listing.raw
        loc = (job.get("location") or {}).get("name")
        return PartialJob(
            url=listing.url,
            title=job.get("title"),
            company=self.source.name,
            location=loc,
            posting_date=parse_iso_date(job.get("updated_at")),
        )

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        # Greenhouse returns content inline (HTML, often entity-encoded).
        # We already have it in the listing; re-find via URL is unnecessary, but
        # the pipeline calls this per listing — so we stash content on the partial.
        return DescriptionResult(text="")  # replaced by iter_jobs override below

    def iter_jobs(self, profile: ProfileRecord):
        # Override: content is already in the search payload — no per-job fetch.
        for listing in self.search(profile):
            try:
                partial = self.extract_listing(listing)
                if not partial.url:
                    continue
                content_html = listing.raw.get("content", "")
                desc = DescriptionResult(
                    text=strip_html(content_html),
                    posting_date=partial.posting_date,
                )
                yield self.normalize_job(partial, desc)
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed Greenhouse listing %s",
                                 self.source.name, listing.url)
                continue
