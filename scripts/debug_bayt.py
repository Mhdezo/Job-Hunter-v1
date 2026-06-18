"""Inspect Bayt's search page DOM to find the real job-link pattern (dev utility)."""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobhunterai.scrapers.browser import PlaywrightBrowser  # noqa: E402
from jobhunterai.scrapers.util import build_search_url  # noqa: E402
from jobhunterai.settings import AppConfig  # noqa: E402

url = build_search_url("https://www.bayt.com/en/saudi-arabia/jobs/{query}-jobs/",
                       query="senior qa engineer")
print("Requested:", url)

b = PlaywrightBrowser(AppConfig.create_default(), headless=False)
try:
    b.navigate(url)
    try:
        b.page.wait_for_selector("a[href*='/job']", timeout=8000)
    except Exception:
        pass
    b.scroll_to_load(3)
    print("Landed on:", b.page.url)
    print("Title    :", b.page.title())
    anchors = b.page.locator("a[href]")
    n = min(anchors.count(), 800)
    job_hrefs = []
    for i in range(n):
        h = anchors.nth(i).get_attribute("href") or ""
        if "/job" in h.lower():
            job_hrefs.append(h.split("?")[0])
    print(f"\nAnchors total={n}, job-like={len(job_hrefs)}")
    for h in job_hrefs[:25]:
        print("  ", h)
    # Show common path shapes.
    shapes = Counter("/".join(p.split("/")[:6]) for p in job_hrefs)
    print("\nCommon prefixes:")
    for shape, cnt in shapes.most_common(8):
        print(f"  {cnt:>3}  {shape}")
finally:
    b.close()
