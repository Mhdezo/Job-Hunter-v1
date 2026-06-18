"""Resolve which scraper plugin handles a given source.

Resolution order:
  1. Explicit: source name matches a registry key (e.g. a source literally named
     "bayt").
  2. Domain: the source base_url host matches a scraper's declared ``domains``.
  3. Fallback: the generic, config-driven CompanyCareerScraper.

The core never imports a concrete scraper directly — everything goes through the
registry, so new sites are added by dropping a plugin file + a sources.xlsx row.
"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from jobhunterai.domain.config_models import SourceRecord
from jobhunterai.scrapers.base import BaseScraper, scraper_registry

logger = logging.getLogger(__name__)

FALLBACK_KEY = "company-career"


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def resolve_scraper(source: SourceRecord, browser) -> BaseScraper:
    # 1. explicit by source name
    if source.name.strip().lower() in scraper_registry:
        cls = scraper_registry.resolve(source.name)
        return cls(source, browser)

    # 2. by domain
    host = _host(source.base_url)
    if host:
        for _key, cls in scraper_registry.all().items():
            for domain in getattr(cls, "domains", ()):  # type: ignore[attr-defined]
                if domain in host:
                    return cls(source, browser)

    # 3. fallback
    cls = scraper_registry.resolve(FALLBACK_KEY)
    logger.info("No specific scraper for '%s' (%s); using %s.",
                source.name, host or "?", FALLBACK_KEY)
    return cls(source, browser)
