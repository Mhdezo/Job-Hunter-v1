"""Generic, config-driven scraper for company career pages (first-class source).

It knows no site-specific layout: it opens the configured search URL, harvests
anchors that look like job postings, then opens each to extract the description.
Selector-free and resilient — good enough to turn an arbitrary careers page into
candidate jobs, and a safe fallback for any unrecognized source.
"""

from __future__ import annotations

import logging
import re

from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.scrapers.base import (
    BaseScraper,
    DescriptionResult,
    Listing,
    PartialJob,
    scraper_registry,
)
from jobhunterai.scrapers.util import (
    absolute_url,
    build_search_url,
    main_text,
    parse_relative_date,
    strip_html,
)

logger = logging.getLogger(__name__)

_JOB_HREF = re.compile(r"/(jobs?|careers?|vacanc\w*|positions?|openings?|apply)\b", re.IGNORECASE)
_MAX_LISTINGS = 25


@scraper_registry.register("company-career")
class CompanyCareerScraper(BaseScraper):
    key = "company-career"
    domains: tuple[str, ...] = ()  # fallback — matches nothing by domain

    def search(self, profile: ProfileRecord) -> list[Listing]:
        query = profile.job_titles[0] if profile.job_titles else "QA Engineer"
        location = profile.locations[0] if profile.locations else ""
        url = build_search_url(self.source.search_url, query=query, location=location)
        self.browser.navigate(url)  # raises BlockedError/Timeout on trouble
        return self._collect_listings()

    def _collect_listings(self) -> list[Listing]:
        page = self.browser.page
        listings: list[Listing] = []
        seen: set[str] = set()
        try:
            anchors = page.locator("a[href]")
            count = min(anchors.count(), 400)
        except Exception:
            return listings
        for i in range(count):
            if len(listings) >= _MAX_LISTINGS:
                break
            try:
                a = anchors.nth(i)
                href = a.get_attribute("href") or ""
                if not href or not _JOB_HREF.search(href):
                    continue
                url = absolute_url(self.source.base_url, href)
                if url in seen:
                    continue
                seen.add(url)
                title = (a.inner_text(timeout=1000) or "").strip()
                listings.append(Listing(url=url, raw={"title": title}))
            except Exception:
                continue
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        return PartialJob(url=listing.url, title=listing.raw.get("title") or None)

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        html = self.browser.navigate(partial.url)
        text = main_text(self.browser.page) or strip_html(html)
        return DescriptionResult(text=text, posting_date=parse_relative_date(text))
