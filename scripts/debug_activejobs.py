"""Confirm Active Jobs DB /active-ats data shape (dev utility)."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobhunterai.infra.keystore import get_api_key  # noqa: E402
from jobhunterai.settings import AppConfig  # noqa: E402

key = get_api_key(AppConfig.create_default(), "jsearch")
H = {"x-rapidapi-key": key, "x-rapidapi-host": "active-jobs-db.p.rapidapi.com"}

for title, loc in [('"QA Engineer"', '"Saudi Arabia"'), ('"QA"', '"United Arab Emirates"')]:
    path = (f"/active-ats?time_frame=7d&title={quote(title)}&location={quote(loc)}")
    url = "https://active-jobs-db.p.rapidapi.com" + path
    req = urllib.request.Request(url, headers=H)
    print(f"\n=== title={title} loc={loc}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        print("  HTTP", e.code, "->", e.read().decode("utf-8", "replace")[:200])
        continue
    rows = data if isinstance(data, list) else data.get("data", [])
    print("  rows:", len(rows) if isinstance(rows, list) else type(data).__name__)
    if isinstance(rows, list) and rows:
        print("  keys:", sorted(rows[0].keys()))
        s = rows[0]
        print("  sample:", {k: s.get(k) for k in
              ("title", "organization", "url", "locations_derived", "date_posted")})
