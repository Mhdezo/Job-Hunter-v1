"""SmartRecruitersScraper — public SmartRecruiters Posting API (no key, no anti-bot).

SmartRecruiters is one of the most common ATSs among GCC employers (travel,
retail, fintech) that Greenhouse/Lever/Ashby/Workable don't cover. The public
API needs no auth:
    list:   https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100
    detail: https://api.smartrecruiters.com/v1/companies/{token}/postings/{id}

One source row = one company. Token from base_url/search_url, e.g.:
    base_url   = https://jobs.smartrecruiters.com/Almosafer
    search_url = Almosafer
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

_LIST = "https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100"
_PUBLIC = "https://jobs.smartrecruiters.com/{token}/{pid}"
_TOKEN_RE = re.compile(r"smartrecruiters\.com/([A-Za-z0-9_.\-]+)")


def _token(source) -> str:
    for candidate in (source.search_url, source.base_url):
        if not candidate:
            continue
        m = _TOKEN_RE.search(candidate)
        if m and m.group(1) not in ("api", "jobs", "www"):
            return m.group(1)
        if "/" not in candidate and "." not in candidate:
            return candidate.strip()  # bare token
    raise ScraperError(f"Could not determine SmartRecruiters token for '{source.name}'")


def _location(posting: dict) -> str | None:
    loc = posting.get("location") or {}
    parts = [loc.get("city"), (loc.get("country") or "").upper() or None]
    if loc.get("remote"):
        parts.append("Remote")
    return ", ".join(p for p in parts if p) or None


@scraper_registry.register("smartrecruiters")
class SmartRecruitersScraper(BaseScraper):
    key = "smartrecruiters"
    domains: tuple[str, ...] = ("smartrecruiters.com",)

    def search(self, profile: ProfileRecord) -> list[Listing]:
        token = _token(self.source)
        data = http_get_json(_LIST.format(token=token))
        postings = data.get("content", []) if isinstance(data, dict) else []
        listings: list[Listing] = []
        for p in postings:
            if not title_is_relevant(p.get("name", ""), profile.job_titles):
                continue
            pid = p.get("id") or p.get("uuid")
            if not pid:
                continue
            p["_token"] = token
            listings.append(Listing(url=_PUBLIC.format(token=token, pid=pid), raw=p))
        logger.info("[%s] SmartRecruiters: %d QA-relevant of %d",
                    self.source.name, len(listings), len(postings))
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        p = listing.raw
        return PartialJob(
            url=listing.url,
            title=p.get("name"),
            company=self.source.name,
            location=_location(p),
            posting_date=parse_iso_date(p.get("releasedDate") or p.get("createdOn")),
        )

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        return DescriptionResult(text="")  # handled in iter_jobs override

    def _detail_text(self, posting: dict) -> str:
        ref = posting.get("ref")
        if not ref:
            return ""
        try:
            detail = http_get_json(ref)
        except ScraperError:
            return ""
        sections = ((detail.get("jobAd") or {}).get("sections") or {}) if isinstance(detail, dict) else {}
        chunks = []
        for key in ("jobDescription", "qualifications", "additionalInformation", "companyDescription"):
            sec = sections.get(key) or {}
            if sec.get("text"):
                chunks.append(strip_html(sec["text"]))
        return "\n\n".join(c for c in chunks if c)

    def iter_jobs(self, profile: ProfileRecord):
        for listing in self.search(profile):
            try:
                partial = self.extract_listing(listing)
                if not partial.url:
                    continue
                text = self._detail_text(listing.raw)
                yield self.normalize_job(
                    partial, DescriptionResult(text=text, posting_date=partial.posting_date)
                )
            except ScraperError:
                raise
            except Exception:
                logger.exception("[%s] failed SmartRecruiters listing %s",
                                 self.source.name, listing.url)
                continue
