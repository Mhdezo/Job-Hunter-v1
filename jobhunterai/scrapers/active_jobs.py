"""ActiveJobsDbScraper — Active Jobs DB (RapidAPI): direct company apply links.

Aggregates postings from 100k+ company ATS (LinkedIn, Workday, Greenhouse,
Lever, …) with the DIRECT apply URL — ideal when you just want a link to apply
on. Reuses your JSearch RapidAPI key (same account); subscribe (free) to
"Active Jobs DB" on RapidAPI, then enable this source. Separate quota from JSearch.

Source config: search_url = comma-separated location filters (names), e.g.
"Saudi Arabia,United Arab Emirates,Qatar". Titles come from the active profile.
"""

from __future__ import annotations

import logging
from urllib.parse import quote

from jobhunterai.core.exceptions import BlockedError, ScraperError
from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.scrapers.base import (
    BaseScraper,
    DescriptionResult,
    Listing,
    PartialJob,
    scraper_registry,
)
from jobhunterai.scrapers.util import http_get_json, parse_iso_date, title_is_relevant
from jobhunterai.settings import (
    ACTIVEJOBS_MAX_TITLES,
    ACTIVEJOBS_RESULTS_CAP,
    AppConfig,
)

logger = logging.getLogger(__name__)

_HOST = "active-jobs-db.p.rapidapi.com"
# Real contract: /active-ats with time_frame in {1h,24h,7d,6m} + title + location.
# 7d keeps results within the 21-day age window. Returns a JSON list.
_ENDPOINT = "https://active-jobs-db.p.rapidapi.com/active-ats?time_frame=7d&title={title}&location={loc}"


@scraper_registry.register("active-jobs")
class ActiveJobsDbScraper(BaseScraper):
    key = "active-jobs"
    domains: tuple[str, ...] = ("active-jobs-db.p.rapidapi.com",)

    def _api_key(self) -> str:
        from jobhunterai.infra.keystore import get_api_key

        cfg = AppConfig.create_default()
        api_key = get_api_key(cfg, "jsearch") or get_api_key(cfg, "rapidapi")
        if not api_key:
            raise ScraperError(
                "No RapidAPI key. Put your key in data/api_keys.csv (JSearch row) and "
                "subscribe (free) to 'Active Jobs DB' on RapidAPI."
            )
        return api_key

    def _locations(self, profile: ProfileRecord) -> list[str]:
        raw = (self.source.search_url or "").strip()
        if raw:
            locs = [x.strip() for x in raw.split(",") if x.strip()]
            if locs:
                return locs
        return profile.locations[:1] or ["Saudi Arabia"]

    def search(self, profile: ProfileRecord) -> list[Listing]:
        headers = {"X-RapidAPI-Key": self._api_key(), "X-RapidAPI-Host": _HOST}
        titles = (profile.job_titles or ["QA Engineer"])[:ACTIVEJOBS_MAX_TITLES]
        listings: list[Listing] = []
        seen: set[str] = set()
        queries = 0
        for loc in self._locations(profile):
            for title in titles:
                if len(listings) >= ACTIVEJOBS_RESULTS_CAP:
                    break
                url = _ENDPOINT.format(title=quote(f'"{title}"'), loc=quote(f'"{loc}"'))
                from jobhunterai.infra import usage
                usage.record(self.source.name)
                try:
                    data = http_get_json(url, headers=headers)
                except BlockedError:
                    logger.warning("[%s] Active Jobs DB quota/rate hit after %d queries; "
                                   "returning %d.", self.source.name, queries, len(listings))
                    return listings
                except ScraperError as exc:
                    logger.warning("[%s] Active Jobs DB query failed (%s/%s): %s",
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
        logger.info("[%s] Active Jobs DB: %d unique QA jobs from %d queries",
                    self.source.name, len(listings), queries)
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        j = listing.raw
        locs = j.get("locations_derived") or j.get("locations_raw") or []
        location = (locs[0] if isinstance(locs, list) and locs else
                    (locs if isinstance(locs, str) else None))
        return PartialJob(
            url=listing.url, title=j.get("title"),
            company=j.get("organization") or j.get("organization_name"),
            location=location, posting_date=parse_iso_date(j.get("date_posted")),
        )

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        return DescriptionResult(text="")  # handled in iter_jobs override

    @staticmethod
    def _build_description(j: dict) -> str:
        """Active Jobs DB has no full JD, but rich AI-derived fields we can match on.
        Also fold in the hiring-manager email so it's captured as contact_email."""
        parts: list[str] = []
        for field in ("ai_requirements_summary", "ai_core_responsibilities",
                      "ai_key_skills", "ai_keywords", "ai_experience_level",
                      "employment_type", "ai_work_arrangement"):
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
                text = self._build_description(listing.raw)
                yield self.normalize_job(partial, DescriptionResult(
                    text=text, posting_date=partial.posting_date))
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed Active Jobs DB listing %s",
                                 self.source.name, listing.url)
                continue
