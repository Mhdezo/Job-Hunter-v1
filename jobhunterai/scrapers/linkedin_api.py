"""LinkedInJobsApiScraper — LinkedIn job listings via RapidAPI (no anti-bot).

Pulls LinkedIn postings through a RapidAPI provider (default: Bebity's
"LinkedIn Job Search API", same family as Active Jobs DB) — reusing your JSearch
RapidAPI key. This gets LinkedIn *job listings* (not feed posts) without hitting
LinkedIn's bot wall.

Setup: subscribe (free) to the API on RapidAPI; the host is taken from the
source base_url, so you can point it at whichever LinkedIn jobs API you subscribe
to. The contract is calibrated against the live API after subscribing.

Source config: search_url = comma-separated location filters; titles from profile.
"""

from __future__ import annotations

import logging
import time
from urllib.parse import quote, urlparse

from jobhunterai.core.exceptions import BlockedError, ScraperError
from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.scrapers.base import (
    BaseScraper,
    DescriptionResult,
    Listing,
    PartialJob,
    scraper_registry,
)
from jobhunterai.scrapers.util import http_get_json, parse_iso_date, strip_html, title_is_relevant
from jobhunterai.settings import ACTIVEJOBS_MAX_TITLES, ACTIVEJOBS_RESULTS_CAP, AppConfig

logger = logging.getLogger(__name__)

_DEFAULT_HOST = "linkedin-job-search-api.p.rapidapi.com"
# Bebity-style endpoint; calibrated live after subscription.
_PATH = "/active-jb-7d?title_filter={title}&location_filter={loc}&description_type=text"


@scraper_registry.register("linkedin-api")
class LinkedInJobsApiScraper(BaseScraper):
    key = "linkedin-api"
    domains: tuple[str, ...] = ("linkedin-job-search-api.p.rapidapi.com",)

    def _host(self) -> str:
        host = urlparse(self.source.base_url).hostname
        return host or _DEFAULT_HOST

    def _api_key(self) -> str:
        from jobhunterai.infra.keystore import get_api_key

        cfg = AppConfig.create_default()
        api_key = get_api_key(cfg, "jsearch") or get_api_key(cfg, "rapidapi")
        if not api_key:
            raise ScraperError(
                "No RapidAPI key. Put your key in data/api_keys.csv (JSearch row) and "
                "subscribe (free) to a LinkedIn Jobs API on RapidAPI."
            )
        return api_key

    def _locations(self, profile: ProfileRecord) -> list[str]:
        raw = (self.source.search_url or "").strip()
        locs = [x.strip() for x in raw.split(",") if x.strip()] if raw else []
        return locs or profile.locations[:1] or ["Saudi Arabia"]

    def search(self, profile: ProfileRecord) -> list[Listing]:
        host = self._host()
        headers = {"X-RapidAPI-Key": self._api_key(), "X-RapidAPI-Host": host}
        titles = (profile.job_titles or ["QA Engineer"])[:ACTIVEJOBS_MAX_TITLES]
        listings: list[Listing] = []
        seen: set[str] = set()
        queries = 0
        for loc in self._locations(profile):
            for title in titles:
                if len(listings) >= ACTIVEJOBS_RESULTS_CAP:
                    break
                if queries:
                    time.sleep(1.2)  # this API rate-limits faster than the others
                url = f"https://{host}" + _PATH.format(
                    title=quote(f'"{title}"'), loc=quote(f'"{loc}"'))
                from jobhunterai.infra import usage
                usage.record(self.source.name)
                try:
                    data = http_get_json(url, headers=headers)
                except BlockedError:
                    logger.warning("[%s] LinkedIn API quota/rate hit after %d queries; "
                                   "returning %d.", self.source.name, queries, len(listings))
                    return listings
                except ScraperError as exc:
                    logger.warning("[%s] LinkedIn API query failed (%s/%s): %s",
                                   self.source.name, title, loc, exc)
                    continue
                queries += 1
                rows = data if isinstance(data, list) else data.get("data", [])
                for j in rows:
                    link = j.get("url") or ""
                    if not link or link in seen:
                        continue
                    if not title_is_relevant(j.get("title", ""), profile.job_titles):
                        continue
                    seen.add(link)
                    listings.append(Listing(url=link, raw=j))
        logger.info("[%s] LinkedIn API: %d unique QA jobs from %d queries",
                    self.source.name, len(listings), queries)
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        j = listing.raw
        locs = j.get("locations_derived") or []
        location = (locs[0] if isinstance(locs, list) and locs
                    else (locs if isinstance(locs, str) else None))
        return PartialJob(
            url=listing.url, title=j.get("title"),
            company=j.get("organization") or j.get("organization_name"),
            location=location, posting_date=parse_iso_date(j.get("date_posted")),
        )

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        return DescriptionResult(text="")  # handled in iter_jobs override

    @staticmethod
    def _description(j: dict) -> str:
        text = j.get("description_text") or strip_html(j.get("description") or "")
        if text:
            return text
        # Fall back to AI-derived fields (Active Jobs DB family shape).
        parts = []
        for field in ("ai_requirements_summary", "ai_core_responsibilities", "ai_key_skills"):
            v = j.get(field)
            if isinstance(v, (list, tuple)):
                parts.append(", ".join(str(x) for x in v if x))
            elif v:
                parts.append(str(v))
        email = j.get("ai_hiring_manager_email_address")
        if email:
            parts.append(f"Send your CV to {email}")
        return "\n".join(p for p in parts if p)

    def iter_jobs(self, profile: ProfileRecord):
        for listing in self.search(profile):
            try:
                partial = self.extract_listing(listing)
                if not partial.url:
                    continue
                yield self.normalize_job(partial, DescriptionResult(
                    text=self._description(listing.raw), posting_date=partial.posting_date))
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed LinkedIn API listing %s",
                                 self.source.name, listing.url)
                continue
