"""PlaywrightBrowser — the single, persistent, sequential browser.

Non-negotiable constraints (8 GB RAM target):
  * exactly ONE browser context (persistent, so sessions/cookies survive),
  * ONE reusable page, used sequentially — no parallelism in V1,
  * aggressive default timeouts,
  * a polite delay between navigations.

Playwright is imported lazily so the rest of the app (and tests that use stub
scrapers) never require the browser to be installed.
"""

from __future__ import annotations

import logging
import time

from jobhunterai.core.exceptions import BlockedError, ScraperTimeoutError
from jobhunterai.settings import (
    SCRAPER_INTER_REQUEST_DELAY_S,
    SCRAPER_PAGE_TIMEOUT_MS,
    AppConfig,
)

logger = logging.getLogger(__name__)

# Substrings that strongly indicate an anti-bot / login wall.
_BLOCK_SIGNALS = (
    "captcha", "are you a robot", "verify you are human", "access denied",
    "unusual traffic", "cf-challenge", "px-captcha", "request blocked",
    "just a moment", "checking your browser", "enable javascript and cookies",
    "cf-mitigated", "attention required",
)


class PlaywrightBrowser:
    def __init__(self, config: AppConfig, headless: bool = True) -> None:
        self._config = config
        self._headless = headless
        self._pw = None
        self._context = None
        self._page = None
        self._last_nav = 0.0

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> None:
        if self._context is not None:
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - env without playwright
            raise ScraperTimeoutError(
                "Playwright is not installed. Run `pip install playwright` and "
                "`python -m playwright install chromium`."
            ) from exc

        user_data_dir = self._config.data_dir / ".browser"
        user_data_dir.mkdir(parents=True, exist_ok=True)

        self._pw = sync_playwright().start()
        # Persistent context = single browser instance with durable session.
        self._context = self._pw.chromium.launch_persistent_context(
            user_data_dir=str(user_data_dir),
            headless=self._headless,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
            ),
            viewport={"width": 1366, "height": 900},
        )
        self._context.set_default_timeout(SCRAPER_PAGE_TIMEOUT_MS)
        self._page = self._context.pages[0] if self._context.pages else self._context.new_page()
        logger.info("PlaywrightBrowser started (headless=%s).", self._headless)

    @property
    def page(self):
        if self._page is None:
            self.start()
        return self._page

    # -- navigation ---------------------------------------------------------
    def navigate(self, url: str) -> str:
        """Go to ``url`` (politely paced); return page HTML. Detects block walls."""
        self.start()
        # Polite inter-request delay.
        elapsed = time.monotonic() - self._last_nav
        if elapsed < SCRAPER_INTER_REQUEST_DELAY_S:
            time.sleep(SCRAPER_INTER_REQUEST_DELAY_S - elapsed)

        try:
            self._page.goto(url, wait_until="domcontentloaded")
            # Give JS-rendered listings/content a chance to settle (best-effort).
            try:
                self._page.wait_for_load_state("networkidle", timeout=6000)
            except Exception:
                pass
            self._page.wait_for_timeout(800)
        except Exception as exc:
            raise ScraperTimeoutError(f"Navigation failed for {url}: {exc}") from exc
        finally:
            self._last_nav = time.monotonic()

        html = self._page.content()
        lowered = html.lower()
        if any(sig in lowered for sig in _BLOCK_SIGNALS):
            raise BlockedError(f"Anti-bot / block wall detected at {url}")
        return html

    def scroll_to_load(self, rounds: int = 5, pause_ms: int = 700) -> None:
        """Scroll to the bottom repeatedly to trigger lazy-loaded listings."""
        if self._page is None:
            return
        for _ in range(rounds):
            try:
                self._page.mouse.wheel(0, 20000)
                self._page.wait_for_timeout(pause_ms)
            except Exception:
                break

    def open_and_wait(self, url: str) -> None:
        """Open ``url`` in the visible persistent browser and BLOCK until the user
        closes the page/window. Used for one-time manual sign-in (e.g. LinkedIn):
        the session is saved in the persistent context and reused by later runs.
        Does NOT raise on challenge pages (you may need to solve them by hand)."""
        self.start()
        try:
            self._page.goto(url, wait_until="domcontentloaded")
        except Exception:
            logger.warning("Initial navigation to %s had issues; you can still log in.", url)
        try:
            # Returns when the user closes the tab/window (no timeout).
            self._page.wait_for_event("close", timeout=0)
        except Exception:
            pass

    def close(self) -> None:
        try:
            if self._context is not None:
                self._context.close()
            if self._pw is not None:
                self._pw.stop()
        finally:
            self._pw = self._context = self._page = None
            logger.info("PlaywrightBrowser closed.")
