"""Probe the Bebity LinkedIn Job Search API to learn its contract (dev utility)."""
from __future__ import annotations

import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobhunterai.infra.keystore import get_api_key  # noqa: E402
from jobhunterai.settings import AppConfig  # noqa: E402

key = get_api_key(AppConfig.create_default(), "jsearch")
HOST = "linkedin-job-search-api.p.rapidapi.com"
H = {"x-rapidapi-key": key, "x-rapidapi-host": HOST}
t, loc = quote('"QA Engineer"'), quote('"Saudi Arabia"')

paths = [
    f"/active-jb-7d?title_filter={t}&location_filter={loc}&description_type=text",
    f"/active-jb-7d?title={t}&location={loc}",
    f"/active-jb-24h?title_filter={t}&location_filter={loc}",
    f"/active-ats-7d?title_filter={t}&location_filter={loc}",
]
for path in paths:
    url = f"https://{HOST}{path}"
    print("\n===", path[:60])
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=30) as r:
            body = r.read().decode("utf-8", "replace")
            print("  200 len", len(body), "->", body[:240])
    except urllib.error.HTTPError as e:
        print("  HTTP", e.code, "->", e.read().decode("utf-8", "replace")[:240])
    except Exception as e:
        print("  ERR", e)
