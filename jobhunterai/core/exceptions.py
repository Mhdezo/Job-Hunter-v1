"""Exception hierarchy for JobHunterAI.

The pipeline distinguishes *recoverable* errors (a single source/job fails →
log, mark, continue) from *fatal* ones (bad config, DB unavailable). Scraper
plugins should raise the ``ScraperError`` family so the discovery pipeline can
isolate failures per source and never abort the whole run.
"""

from __future__ import annotations


class JobHunterError(Exception):
    """Base class for all application errors."""


class ConfigError(JobHunterError):
    """Configuration is missing or invalid (e.g. bad xlsx columns)."""


class DatabaseError(JobHunterError):
    """Database operation failed."""


# -- Scraper family (recoverable, isolated per source) ----------------------
class ScraperError(JobHunterError):
    """A scraper failed for a recoverable reason. Pipeline logs + continues."""


class BlockedError(ScraperError):
    """Source actively blocked us (CAPTCHA / login wall / bot detection)."""


class RateLimitError(ScraperError):
    """Source rate-limited us; back off and skip."""


class ScraperTimeoutError(ScraperError):
    """A scraping step exceeded its timeout."""


# -- Matcher family ---------------------------------------------------------
class MatcherError(JobHunterError):
    """A matcher implementation failed to produce a result."""
