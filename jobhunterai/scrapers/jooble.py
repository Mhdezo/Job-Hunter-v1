"""JoobleScraper — Jooble job-aggregator API (POST, free key, GCC coverage).

Jooble aggregates many GCC sources. The API returns short snippets (not full
JDs), so matches are scored conservatively, but it adds breadth and often a
direct apply link. Put your free key in api_keys.csv (row 'Jooble').
Get one at https://jooble.org/api/about
"""

from __future__ import annotations

import logging

from jobhunterai.core.exceptions import ScraperError
from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.scrapers.base import (
    BaseScraper,
    DescriptionResult,
    Listing,
    PartialJob,
    scraper_registry,
)
from jobhunterai.scrapers.util import http_post_json, parse_iso_date, title_is_relevant
from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)

_ENDPOINT = "https://jooble.org/api/{key}"


@scraper_registry.register("jooble")
class JoobleScraper(BaseScraper):
    key = "jooble"
    domains: tuple[str, ...] = ("jooble.org",)

    def _api_key(self) -> str:
        from jobhunterai.infra.keystore import get_api_key

        api_key = get_api_key(AppConfig.create_default(), "jooble")
        if not api_key:
            raise ScraperError(
                "Jooble API key not set. Add it to data/api_keys.csv (row 'Jooble'); "
                "get a free key at https://jooble.org/api/about."
            )
        return api_key

    def search(self, profile: ProfileRecord) -> list[Listing]:
        keywords = " ".join(profile.job_titles[:3]) or "QA Engineer"
        location = profile.locations[0] if profile.locations else "Saudi Arabia"
        from jobhunterai.infra import usage
        usage.record(self.source.name)
        data = http_post_json(_ENDPOINT.format(key=self._api_key()),
                              {"keywords": keywords, "location": location})
        jobs = data.get("jobs", []) if isinstance(data, dict) else []
        listings: list[Listing] = []
        seen: set[str] = set()
        for j in jobs:
            link = j.get("link") or ""
            if not link or link in seen:
                continue
            if not title_is_relevant(j.get("title", ""), profile.job_titles):
                continue
            seen.add(link)
            listings.append(Listing(url=link, raw=j))
        logger.info("[%s] Jooble: %d QA-relevant of %d", self.source.name, len(listings), len(jobs))
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        j = listing.raw
        return PartialJob(url=listing.url, title=j.get("title"), company=j.get("company"),
                          location=j.get("location"), posting_date=parse_iso_date(j.get("updated")))

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        return DescriptionResult(text="")  # handled in iter_jobs override

    def iter_jobs(self, profile: ProfileRecord):
        for listing in self.search(profile):
            try:
                partial = self.extract_listing(listing)
                desc = DescriptionResult(text=listing.raw.get("snippet", "") or "",
                                         posting_date=partial.posting_date)
                yield self.normalize_job(partial, desc)
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed Jooble listing %s", self.source.name, listing.url)
                continue
