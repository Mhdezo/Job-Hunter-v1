"""LinkedInPostsScraper — find recruiter HIRING POSTS via a web-search API.

LinkedIn feed posts ("send your CV to X@…") have no API and are login-walled,
so we approximate via Google-indexed results: the RapidAPI *Real-Time Web Search*
API (same provider/key as JSearch). We query for hiring posts, then the JD/email
extraction pulls the recruiter email from each snippet.

Coverage is best-effort (only public, indexed posts; snippet-length text). Reuses
your JSearch RapidAPI key — just subscribe (free) to "Real-Time Web Search" on
RapidAPI, then enable this source.
"""

from __future__ import annotations

import logging
from urllib.parse import quote

from jobhunterai.core.exceptions import BlockedError, ScraperError
from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.domain.locations import COUNTRY_NAMES
from jobhunterai.scrapers.base import (
    BaseScraper,
    DescriptionResult,
    Listing,
    PartialJob,
    scraper_registry,
)
from jobhunterai.scrapers.util import http_get_json
from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)

_HOST = "real-time-web-search.p.rapidapi.com"
_ENDPOINT = "https://real-time-web-search.p.rapidapi.com/search?q={q}&limit=20"


def _organic_results(data) -> list:
    """The API nests hits at data['data']['organic_results']; be tolerant of shape."""
    if not isinstance(data, dict):
        return []
    payload = data.get("data")
    if isinstance(payload, dict):
        return payload.get("organic_results") or payload.get("results") or []
    if isinstance(payload, list):
        return payload
    return []


@scraper_registry.register("linkedin-posts")
class LinkedInPostsScraper(BaseScraper):
    key = "linkedin-posts"
    domains: tuple[str, ...] = ("real-time-web-search.p.rapidapi.com",)

    def _api_key(self) -> str:
        from jobhunterai.infra.keystore import get_api_key

        cfg = AppConfig.create_default()
        # Reuse the JSearch RapidAPI key (same account key works once subscribed).
        api_key = get_api_key(cfg, "jsearch") or get_api_key(cfg, "rapidapi")
        if not api_key:
            raise ScraperError(
                "No RapidAPI key. Put your key in data/api_keys.csv (JSearch row) and "
                "subscribe (free) to 'Real-Time Web Search' on RapidAPI."
            )
        return api_key

    def _queries(self, profile: ProfileRecord) -> list[str]:
        locations = profile.locations[:2] or ["Saudi Arabia"]
        # Normalize a country-ish location label for the search.
        out = []
        for loc in locations:
            out.append(
                f'site:linkedin.com/posts ("hiring" OR "we are hiring" OR "looking for") '
                f'(QA OR tester OR "quality engineer" OR SDET) {loc}'
            )
        return out

    def search(self, profile: ProfileRecord) -> list[Listing]:
        headers = {"X-RapidAPI-Key": self._api_key(), "X-RapidAPI-Host": _HOST}
        listings: list[Listing] = []
        seen: set[str] = set()
        for q in self._queries(profile):
            from jobhunterai.infra import usage
            usage.record(self.source.name)
            try:
                data = http_get_json(_ENDPOINT.format(q=quote(q)), headers=headers)
            except BlockedError:
                logger.warning("[%s] web-search quota/rate hit; returning %d so far.",
                               self.source.name, len(listings))
                return listings
            except ScraperError as exc:
                logger.warning("[%s] web-search query failed: %s", self.source.name, exc)
                continue
            for item in _organic_results(data):
                if not isinstance(item, dict):
                    continue
                url = item.get("url") or item.get("link") or ""
                if not url or url in seen or "linkedin.com" not in url:
                    continue
                seen.add(url)
                listings.append(Listing(url=url, raw=item))
        logger.info("[%s] web-search: %d LinkedIn hiring posts", self.source.name, len(listings))
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        item = listing.raw
        title = (item.get("title") or "LinkedIn hiring post").strip()
        return PartialJob(url=listing.url, title=title[:120],
                          company=None, location=self.source.country and
                          COUNTRY_NAMES.get(self.source.country.upper()))

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        return DescriptionResult(text="")  # handled in iter_jobs override

    def iter_jobs(self, profile: ProfileRecord):
        for listing in self.search(profile):
            try:
                partial = self.extract_listing(listing)
                snippet = listing.raw.get("snippet") or listing.raw.get("description") or ""
                # Title + snippet together so email extraction sees everything.
                text = f"{partial.title}\n{snippet}"
                yield self.normalize_job(partial, DescriptionResult(text=text))
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed post %s", self.source.name, listing.url)
                continue
