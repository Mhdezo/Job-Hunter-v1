"""Scraper plugin layer. Concrete scrapers self-register on import (Phase 3).

Importing this package registers all built-in scrapers via the registry.
"""

from jobhunterai.scrapers import active_jobs as _active  # noqa: F401  (self-registration)
from jobhunterai.scrapers import ashby as _ashby  # noqa: F401
from jobhunterai.scrapers import bayt as _bayt  # noqa: F401
from jobhunterai.scrapers import company_career as _company  # noqa: F401
from jobhunterai.scrapers import greenhouse as _greenhouse  # noqa: F401
from jobhunterai.scrapers import indeed as _indeed  # noqa: F401
from jobhunterai.scrapers import jooble as _jooble  # noqa: F401
from jobhunterai.scrapers import jsearch as _jsearch  # noqa: F401
from jobhunterai.scrapers import lever as _lever  # noqa: F401
from jobhunterai.scrapers import linkedin as _linkedin  # noqa: F401
from jobhunterai.scrapers import linkedin_api as _linkedin_api  # noqa: F401
from jobhunterai.scrapers import smartrecruiters as _smartrecruiters  # noqa: F401
from jobhunterai.scrapers import websearch as _websearch  # noqa: F401
from jobhunterai.scrapers import workable as _workable  # noqa: F401
from jobhunterai.scrapers.base import BaseScraper, scraper_registry
from jobhunterai.scrapers.registry import resolve_scraper

__all__ = ["BaseScraper", "scraper_registry", "resolve_scraper"]

