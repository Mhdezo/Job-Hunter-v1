"""IndeedScraper — Indeed via the indeed12 RapidAPI (GCC job search).

Indeed has strong GCC coverage, but the free tier is TINY (~25 requests/month)
and KSA results are heavy with construction "QA/QC" roles. So this source is
deliberately frugal:
  * a small, targeted fan-out (INDEED_MAX_TITLES titles x localities);
  * the search hit has NO description, so we drop irrelevant hits via the
    relevance filter FIRST, then fetch the full JD for only the top survivors
    (INDEED_DETAIL_FETCHES per run). The rest are kept title-only (still a lead
    with an apply link). Every request (search + detail) is usage-tracked.

Reuses your JSearch RapidAPI key (same account); subscribe (free) to "indeed12"
on RapidAPI. Source config: search_url = comma-separated localities/countries,
e.g. "sa,ae,qa" or "Saudi Arabia,United Arab Emirates,Qatar".
"""

from __future__ import annotations

import logging
from urllib.parse import quote

from jobhunterai.core.exceptions import BlockedError, ScraperError
from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.domain.locations import COUNTRY_NAMES, infer_country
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
from jobhunterai.settings import (
    INDEED_DETAIL_FETCHES,
    INDEED_MAX_TITLES,
    INDEED_RESULTS_CAP,
    AppConfig,
)

logger = logging.getLogger(__name__)

_HOST = "indeed12.p.rapidapi.com"
_SEARCH = "https://indeed12.p.rapidapi.com/jobs/search?query={q}&location={loc}&page_id=1&locality={cc}"
_DETAIL = "https://indeed12.p.rapidapi.com/job/{jid}?locality={cc}"


def _localities(source) -> list[tuple[str, str]]:
    """Parse search_url into (locality_code, location_name) pairs, e.g. ('sa','Saudi Arabia')."""
    raw = (source.search_url or "").strip()
    tokens = [t.strip() for t in raw.split(",") if t.strip()] or ["sa"]
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for tok in tokens:
        cc = (infer_country(tok) or (tok.upper() if len(tok) == 2 else "")).upper()
        if not cc or cc in seen:
            continue
        seen.add(cc)
        out.append((cc.lower(), COUNTRY_NAMES.get(cc, tok)))
    return out or [("sa", "Saudi Arabia")]


@scraper_registry.register("indeed")
class IndeedScraper(BaseScraper):
    key = "indeed"
    domains: tuple[str, ...] = ("indeed12.p.rapidapi.com",)

    def _api_key(self) -> str:
        from jobhunterai.infra.keystore import get_api_key

        cfg = AppConfig.create_default()
        api_key = get_api_key(cfg, "jsearch") or get_api_key(cfg, "rapidapi")
        if not api_key:
            raise ScraperError(
                "No RapidAPI key. Put your key in data/api_keys.csv (JSearch row) and "
                "subscribe (free) to 'indeed12' on RapidAPI."
            )
        return api_key

    def _headers(self) -> dict[str, str]:
        return {"X-RapidAPI-Key": self._api_key(), "X-RapidAPI-Host": _HOST}

    def search(self, profile: ProfileRecord) -> list[Listing]:
        headers = self._headers()
        titles = (profile.job_titles or ["QA Engineer"])[:INDEED_MAX_TITLES]
        listings: list[Listing] = []
        seen: set[str] = set()
        for cc, loc_name in _localities(self.source):
            for title in titles:
                if len(listings) >= INDEED_RESULTS_CAP:
                    break
                url = _SEARCH.format(q=quote(title), loc=quote(loc_name), cc=cc)
                from jobhunterai.infra import usage
                usage.record(self.source.name)
                try:
                    data = http_get_json(url, headers=headers)
                except BlockedError:
                    logger.warning("[%s] Indeed quota/rate hit; returning %d so far.",
                                   self.source.name, len(listings))
                    return listings
                except ScraperError as exc:
                    logger.warning("[%s] Indeed query failed (%s/%s): %s",
                                   self.source.name, title, cc, exc)
                    continue
                hits = data.get("hits", []) if isinstance(data, dict) else []
                for h in hits:
                    jid = h.get("id")
                    if not jid or jid in seen:
                        continue
                    # Drop construction QA/QC + non-software titles BEFORE spending
                    # any detail-fetch quota on them.
                    if not title_is_relevant(h.get("title", ""), profile.job_titles):
                        continue
                    seen.add(jid)
                    h["_cc"] = cc
                    listings.append(Listing(url=self._job_url(jid, cc), raw=h))
        logger.info("[%s] Indeed: %d relevant hits kept", self.source.name, len(listings))
        return listings

    @staticmethod
    def _job_url(jid: str, cc: str) -> str:
        sub = cc if cc else "www"
        return f"https://{sub}.indeed.com/viewjob?jk={jid}"

    def extract_listing(self, listing: Listing) -> PartialJob:
        h = listing.raw
        return PartialJob(
            url=listing.url,
            title=h.get("title"),
            company=h.get("company_name"),
            location=h.get("location"),
            posting_date=parse_iso_date(h.get("pub_date_ts_milli")),
        )

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        return DescriptionResult(text="")  # handled in iter_jobs override

    def _fetch_detail_text(self, jid: str, cc: str) -> tuple[str, str | None]:
        """Return (description_text, better_url) from the job detail endpoint."""
        from jobhunterai.infra import usage

        usage.record(self.source.name)
        try:
            d = http_get_json(_DETAIL.format(jid=jid, cc=cc), headers=self._headers())
        except (ScraperError, BlockedError):
            return "", None
        if not isinstance(d, dict):
            return "", None
        desc = d.get("description")
        text = strip_html(desc if isinstance(desc, str) else (desc or {}).get("text", ""))
        url = d.get("indeed_final_url") or d.get("apply_url")
        return text, url

    def iter_jobs(self, profile: ProfileRecord):
        listings = self.search(profile)
        budget = INDEED_DETAIL_FETCHES
        for listing in listings:
            try:
                partial = self.extract_listing(listing)
                if not partial.url:
                    continue
                text = ""
                if budget > 0:
                    text, better_url = self._fetch_detail_text(listing.raw["id"], listing.raw["_cc"])
                    budget -= 1
                    if better_url:
                        partial.url = better_url
                yield self.normalize_job(
                    partial, DescriptionResult(text=text, posting_date=partial.posting_date)
                )
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed Indeed listing %s", self.source.name, listing.url)
                continue
