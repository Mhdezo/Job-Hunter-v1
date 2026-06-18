"""List all Tamara QA roles with link + age (dev utility)."""
from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobhunterai.scrapers.util import http_get_json, title_is_relevant  # noqa: E402

data = http_get_json("https://boards-api.greenhouse.io/v1/boards/tamara/jobs?content=true")
for j in data.get("jobs", []):
    if not title_is_relevant(j.get("title", "")):
        continue
    loc = (j.get("location") or {}).get("name", "?")
    upd = j.get("updated_at", "")
    age = "?"
    try:
        d = datetime.fromisoformat(upd.replace("Z", "+00:00")).date()
        age = (date.today() - d).days
    except Exception:
        pass
    print(f"- {j.get('title','').strip()}  [{loc}]  age={age}d")
    print(f"    {j.get('absolute_url','')}")
