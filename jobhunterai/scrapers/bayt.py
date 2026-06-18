"""BaytScraper — Bayt.com (largest GCC job board), KSA-first.

Bayt renders job cards server-side, which suits a single sequential browser.
Selectors are written defensively (multiple fallbacks) and any failure is
isolated by the pipeline. If Bayt changes its DOM, only this file needs tuning.

NOTE: Bayt has anti-bot protection; a headless run may hit a block wall, which
surfaces as BlockedError and marks the source BLOCKED (by design) without
stopping the rest of the run.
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

# Bayt job detail URLs look like /en/<country>/jobs/<slug>-<id>/
_JOB_HREF = re.compile(r"/jobs?/[^/]+-\d+/?$", re.IGNORECASE)
_MAX_LISTINGS = 25


@scraper_registry.register("bayt")
class BaytScraper(BaseScraper):
    key = "bayt"
    domains: tuple[str, ...] = ("bayt.com",)

    def search(self, profile: ProfileRecord) -> list[Listing]:
        query = profile.job_titles[0] if profile.job_titles else "QA Engineer"
        location = profile.locations[0] if profile.locations else ""
        url = build_search_url(self.source.search_url, query=query, location=location)
        self.browser.navigate(url)
        # Wait for job links to render, then scroll to pull in lazy-loaded cards.
        try:
            self.browser.page.wait_for_selector("a[href*='/jobs/']", timeout=8000)
        except Exception:
            pass
        self.browser.scroll_to_load(rounds=4)
        return self._collect_listings()

    def _collect_listings(self) -> list[Listing]:
        page = self.browser.page
        listings: list[Listing] = []
        seen: set[str] = set()
        try:
            anchors = page.locator("a[href*='/jobs/']")
            count = min(anchors.count(), 400)
        except Exception:
            return listings
        for i in range(count):
            if len(listings) >= _MAX_LISTINGS:
                break
            try:
                a = anchors.nth(i)
                href = a.get_attribute("href") or ""
                if not _JOB_HREF.search(href):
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
        page = self.browser.page
        text = main_text(page) or strip_html(html)

        company = self._first_text(page, ["a[href*='/companies/']", "[class*='company']"])
        location = self._first_text(page, ["[class*='location']", "[itemprop='jobLocation']"])
        posting_date = parse_relative_date(text)

        # Enrich the partial in place (company/location discovered on the detail page).
        partial.company = partial.company or company
        partial.location = partial.location or location
        return DescriptionResult(text=text, posting_date=posting_date)

    @staticmethod
    def _first_text(page, selectors: list[str]) -> str | None:
        for sel in selectors:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0:
                    txt = (loc.inner_text(timeout=1500) or "").strip()
                    if txt:
                        return txt
            except Exception:
                continue
        return None
