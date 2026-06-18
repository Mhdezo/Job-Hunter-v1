"""Dump the full real-time-glassdoor-data salary-estimation response (1 call)
so we display currency/period correctly. Dev utility (network)."""
from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobhunterai.infra.keystore import get_api_key  # noqa: E402
from jobhunterai.settings import AppConfig  # noqa: E402

KEY = get_api_key(AppConfig.create_default(), "jsearch")
HOST = "real-time-glassdoor-data.p.rapidapi.com"
qs = urllib.parse.urlencode({"job_title": "QA Engineer", "location": "Riyadh",
                             "location_type": "ANY", "years_of_experience": "ALL",
                             "domain": "www.glassdoor.com"})
req = urllib.request.Request(f"https://{HOST}/salary-estimation?{qs}", headers={
    "x-rapidapi-key": KEY, "x-rapidapi-host": HOST, "Accept": "application/json"})
with urllib.request.urlopen(req, timeout=40) as resp:
    data = json.loads(resp.read().decode("utf-8", errors="replace"))
print(json.dumps(data.get("data", data), indent=2)[:1500])
