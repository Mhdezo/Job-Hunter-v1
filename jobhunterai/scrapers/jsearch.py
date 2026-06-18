"""JSearchScraper — Google-for-Jobs via the JSearch RapidAPI.

This is the highest-coverage automated source for the GCC: a single API call
returns jobs aggregated from LinkedIn, Bayt, Indeed and company sites for
Saudi Arabia / UAE / Qatar — as clean JSON, with no anti-bot wall.

Setup: put your free RapidAPI key in data/api_keys.csv (row ``JSearch``), then
set the JSearch source to Enabled=Yes in sources.csv. The source ``country``
column (sa/ae/qa) selects the market; the active profile supplies the query.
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
    JSEARCH_MAX_TITLES,
    JSEARCH_NUM_PAGES,
    JSEARCH_RESULTS_CAP,
    AppConfig,
)

logger = logging.getLogger(__name__)

_HOST = "jsearch.p.rapidapi.com"
_ENDPOINT = ("https://jsearch.p.rapidapi.com/search?query={q}&page=1"
             "&num_pages={pages}&country={cc}")


@scraper_registry.register("jsearch")
class JSearchScraper(BaseScraper):
    key = "jsearch"
    domains: tuple[str, ...] = ("jsearch.p.rapidapi.com",)

    def _api_key(self) -> str:
        from jobhunterai.infra.keystore import get_api_key

        api_key = get_api_key(AppConfig.create_default(), "jsearch")
        if not api_key:
            raise ScraperError(
                "JSearch API key not set. Add it to data/api_keys.csv (row 'JSearch'), "
                "get a free key at https://rapidapi.com/letscrape/api/jsearch."
            )
        return api_key

    def _countries(self) -> list[str]:
        """Country codes from the source's Search URL (comma-separated), e.g. 'sa,ae,qa'."""
        raw = (self.source.search_url or self.source.country or "sa")
        codes = [c.strip().lower() for c in raw.split(",") if c.strip()]
        codes = [c for c in codes if len(c) == 2]
        return codes or ["sa"]

    def search(self, profile: ProfileRecord) -> list[Listing]:
        api_key = self._api_key()
        headers = {"X-RapidAPI-Key": api_key, "X-RapidAPI-Host": _HOST}
        titles = (profile.job_titles or ["QA Engineer"])[:JSEARCH_MAX_TITLES]
        countries = self._countries()

        listings: list[Listing] = []
        seen: set[str] = set()
        total_results = 0
        queries = 0
        # Fan out across every title × country. Each call = 1 RapidAPI request.
        for cc in countries:
            for title in titles:
                if len(listings) >= JSEARCH_RESULTS_CAP:
                    break
                url = _ENDPOINT.format(q=quote(title), pages=JSEARCH_NUM_PAGES, cc=cc)
                from jobhunterai.infra import usage
                usage.record(self.source.name)
                try:
                    data = http_get_json(url, headers=headers)
                except BlockedError:
                    # Quota/rate hit (HTTP 429/403) — keep what we have, stop querying.
                    logger.warning("[%s] JSearch quota/rate limit reached after %d queries; "
                                   "returning %d jobs so far.", self.source.name, queries, len(listings))
                    return listings
                except ScraperError as exc:
                    logger.warning("[%s] JSearch query failed (%s in %s): %s",
                                   self.source.name, title, cc, exc)
                    continue
                queries += 1
                jobs = data.get("data", []) if isinstance(data, dict) else []
                total_results += len(jobs)
                for j in jobs:
                    link = j.get("job_apply_link") or j.get("job_google_link") or ""
                    if not link or link in seen:
                        continue
                    if not title_is_relevant(j.get("job_title", ""), profile.job_titles):
                        continue
                    seen.add(link)
                    j["_cc"] = cc  # remember which country this query targeted
                    listings.append(Listing(url=link, raw=j))
        logger.info("[%s] JSearch: %d unique QA-relevant jobs from %d queries (%d raw results, "
                    "countries=%s, titles=%d)", self.source.name, len(listings), queries,
                    total_results, ",".join(countries), len(titles))
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        from jobhunterai.domain.locations import COUNTRY_NAMES

        j = listing.raw
        city = j.get("job_city") or j.get("job_state")
        # Normalize the country to a name infer_country understands. JSearch may
        # return a 2-letter code or nothing — fall back to the query country.
        raw_country = (j.get("job_country") or "").strip()
        cc = (j.get("_cc") or "").upper()
        country = (COUNTRY_NAMES.get(raw_country.upper())
                   or COUNTRY_NAMES.get(cc)
                   or (raw_country if len(raw_country) > 2 else None))
        location = ", ".join(x for x in (city, country) if x) or None
        return PartialJob(
            url=listing.url, title=j.get("job_title"), company=j.get("employer_name"),
            location=location, posting_date=parse_iso_date(j.get("job_posted_at_datetime_utc")),
        )

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        return DescriptionResult(text="")  # content handled in iter_jobs override

    def iter_jobs(self, profile: ProfileRecord):
        for listing in self.search(profile):
            try:
                partial = self.extract_listing(listing)
                if not partial.url:
                    continue
                desc = DescriptionResult(text=listing.raw.get("job_description", "") or "",
                                         posting_date=partial.posting_date)
                yield self.normalize_job(partial, desc)
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed JSearch listing %s", self.source.name, listing.url)
                continue
