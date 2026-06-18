"""BaseScraper contract + scraper DTOs + registry.

Every site is a plugin implementing the four mandated primitives:
    search()              -> list[Listing]       (search-result handles)
    extract_listing()     -> PartialJob          (card-level fields)
    extract_description() -> DescriptionResult   (full JD text + date)
    normalize_job()       -> NormalizedJob

The default ``iter_jobs`` template method wires these together and isolates
per-listing failures so one bad card never aborts a source. Source-level
failures (CAPTCHA, timeouts) are raised as ScraperError/BlockedError for the
DiscoveryPipeline to catch, mark the source, and continue.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date

from jobhunterai.core.exceptions import ScraperError
from jobhunterai.core.registry import PluginRegistry
from jobhunterai.domain.config_models import ProfileRecord, SourceRecord
from jobhunterai.domain.enums import DateStatus
from jobhunterai.domain.models import NormalizedJob

logger = logging.getLogger(__name__)


@dataclass
class Listing:
    """A handle to one search result (at minimum a URL)."""

    url: str
    raw: dict = field(default_factory=dict)  # any card data already captured


@dataclass
class PartialJob:
    url: str
    title: str | None = None
    company: str | None = None
    location: str | None = None
    posting_date: date | None = None
    date_status: DateStatus = DateStatus.UNKNOWN


@dataclass
class DescriptionResult:
    text: str
    posting_date: date | None = None
    raw_html: str | None = None


class BaseScraper(ABC):
    """Abstract scraper. ``browser`` is the shared single PlaywrightBrowser."""

    #: registry key (also used to resolve a scraper for a source)
    key: str = "base"

    def __init__(self, source: SourceRecord, browser) -> None:
        self.source = source
        self.browser = browser

    # -- the four mandated primitives --------------------------------------
    @abstractmethod
    def search(self, profile: ProfileRecord) -> list[Listing]:
        ...

    @abstractmethod
    def extract_listing(self, listing: Listing) -> PartialJob:
        ...

    @abstractmethod
    def extract_description(self, partial: PartialJob) -> DescriptionResult:
        ...

    def normalize_job(self, partial: PartialJob, desc: DescriptionResult) -> NormalizedJob:
        """Default normalization; override only if a site needs special handling."""
        from jobhunterai.domain.locations import COUNTRY_NAMES, infer_country

        posting_date = partial.posting_date or desc.posting_date
        date_status = DateStatus.KNOWN if posting_date else DateStatus.UNKNOWN

        # Location fallback: if not extracted and not inferable from the description,
        # use the source's search country (we know which country we searched).
        location = partial.location or None
        if not location or infer_country(location) is None:
            location = location or COUNTRY_NAMES.get(self.source.country or "", None)

        return NormalizedJob(
            url=partial.url,
            source_name=self.source.name,
            title=(partial.title or "").strip() or "(untitled)",
            company=(partial.company or None),
            location=location,
            description=desc.text or "",
            posting_date=posting_date,
            date_status=date_status,
            raw_html=desc.raw_html,
        )

    # -- template method ----------------------------------------------------
    def iter_jobs(self, profile: ProfileRecord) -> Iterator[NormalizedJob]:
        """Drive search -> listing -> description -> normalize.

        Source-level errors propagate (pipeline handles). Per-listing errors are
        logged and skipped so a single bad card is non-fatal.
        """
        listings = self.search(profile)
        logger.info("[%s] search returned %d listing(s)", self.source.name, len(listings))
        for listing in listings:
            try:
                partial = self.extract_listing(listing)
                if not partial.url:
                    continue
                desc = self.extract_description(partial)
                yield self.normalize_job(partial, desc)
            except ScraperError:
                raise  # source-level problem — let the pipeline isolate the source
            except Exception:
                logger.exception("[%s] failed to process listing %s",
                                 self.source.name, listing.url)
                continue


# Concrete scrapers self-register here on import.
scraper_registry: PluginRegistry[BaseScraper] = PluginRegistry("scraper")
