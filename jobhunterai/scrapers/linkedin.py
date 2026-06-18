"""LinkedInScraper — SCAFFOLD (guest job-search mode).

LinkedIn has the highest job volume for KSA QA roles but also the strongest
anti-bot, so this is a best-effort scaffold, not a guaranteed-working scraper:

  * Runs ONLY headful (`discover` without --headless). Headless is reliably blocked.
  * Uses the public *guest* job search (no login) which exposes a subset of jobs.
    For full results / many descriptions you must be logged in — the persistent
    browser context (data/.browser) keeps your session, so log into LinkedIn once
    in the visible window and re-run.
  * Selectors will need tuning as LinkedIn changes its DOM; failures are isolated
    by the pipeline (source marked BLOCKED/FAILED, run continues).

Seed source row ships DISABLED. Enable it in sources.xlsx when ready to try.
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

_JOB_HREF = re.compile(r"/jobs/view/(\d+)", re.IGNORECASE)
_MAX_LISTINGS = 25


@scraper_registry.register("linkedin")
class LinkedInScraper(BaseScraper):
    key = "linkedin"
    domains: tuple[str, ...] = ("linkedin.com",)

    def search(self, profile: ProfileRecord) -> list[Listing]:
        query = profile.job_titles[0] if profile.job_titles else "QA Engineer"
        location = profile.locations[0] if profile.locations else "Saudi Arabia"
        url = build_search_url(self.source.search_url, query=query, location=location)
        self.browser.navigate(url)
        try:
            self.browser.page.wait_for_selector("a[href*='/jobs/view/']", timeout=8000)
        except Exception:
            pass
        self.browser.scroll_to_load(rounds=6)
        return self._collect_listings()

    def _collect_listings(self) -> list[Listing]:
        page = self.browser.page
        listings: list[Listing] = []
        seen: set[str] = set()
        try:
            anchors = page.locator("a[href*='/jobs/view/']")
            count = min(anchors.count(), 400)
        except Exception:
            return listings
        for i in range(count):
            if len(listings) >= _MAX_LISTINGS:
                break
            try:
                a = anchors.nth(i)
                href = (a.get_attribute("href") or "").split("?")[0]
                if not _JOB_HREF.search(href):
                    continue
                url = absolute_url("https://www.linkedin.com", href)
                if url in seen:
                    continue
                seen.add(url)
                title = (a.inner_text(timeout=1000) or "").strip().splitlines()[0:1]
                listings.append(Listing(url=url, raw={"title": title[0] if title else None}))
            except Exception:
                continue
        return listings

    def extract_listing(self, listing: Listing) -> PartialJob:
        return PartialJob(url=listing.url, title=listing.raw.get("title"))

    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        html = self.browser.navigate(partial.url)
        page = self.browser.page
        text = main_text(page) or strip_html(html)
        company = self._first_text(page, [".topcard__org-name-link",
                                          ".topcard__flavor", "[class*='company']"])
        location = self._first_text(page, [".topcard__flavor--bullet",
                                           "[class*='location']"])
        partial.company = partial.company or company
        partial.location = partial.location or location
        return DescriptionResult(text=text, posting_date=parse_relative_date(text))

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
