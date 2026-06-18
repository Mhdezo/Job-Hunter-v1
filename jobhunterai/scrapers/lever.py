"""LeverScraper — public Lever postings JSON API.

Like Greenhouse, Lever exposes a clean public JSON feed with full descriptions,
so no browser/anti-bot is involved. One source row = one company.
    base_url   = https://jobs.lever.co/tamara
    search_url = tamara            (or the full URL — both work)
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

_API = "https://api.lever.co/v0/postings/{token}?mode=json"
_TOKEN_RE = re.compile(r"lever\.co/(?:postings/)?([A-Za-z0-9_-]+)")


def _token(source) -> str:
    for candidate in (source.search_url, source.base_url):
        if not candidate:
            continue
        m = _TOKEN_RE.search(candidate)
        if m:
            return m.group(1)
        if "/" not in candidate and "." not in candidate:
            return candidate.strip()
    raise ScraperError(f"Could not determine Lever token for '{source.name}'")


@scraper_registry.register("lever")
class LeverScraper(BaseScraper):
    key = "lever"
    domains: tuple[str, ...] = ("lever.co",)

    def search(self, profile: ProfileRecord) -> list[Listing]:
        data = http_get_json(_API.format(token=_token(self.source)))
        if not isinstance(data, list):
            raise ScraperError(f"Unexpected Lever response for '{self.source.name}'")
        listings: list[Listing] = []
        for post in data:
            if title_is_relevant(post.get("text", ""), profile.job_titles):
                listings.append(Listing(url=post.get("hostedUrl", ""), raw=post))
        logger.info("[%s] Lever: %d QA-relevant of %d postings",
                    self.source.name, len(listings), len(data))
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        post = listing.raw
        loc = (post.get("categories") or {}).get("location")
        return PartialJob(
            url=listing.url,
            title=post.get("text"),
            company=self.source.name,
            location=loc,
            posting_date=parse_iso_date(post.get("createdAt")),
        )

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        return DescriptionResult(text="")  # content handled in iter_jobs override

    def iter_jobs(self, profile: ProfileRecord):
        for listing in self.search(profile):
            try:
                partial = self.extract_listing(listing)
                if not partial.url:
                    continue
                post = listing.raw
                text = post.get("descriptionPlain") or strip_html(post.get("description", ""))
                desc = DescriptionResult(text=text, posting_date=partial.posting_date)
                yield self.normalize_job(partial, desc)
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed Lever posting %s",
                                 self.source.name, listing.url)
                continue
