"""Probe newly-subscribed RapidAPI endpoints with TARGETED GCC+QA queries.

Goal: confirm the correct endpoint + that filtered queries return relevant data
(not firehose dumps), and read each API's rate-limit headers so we know the real
free-tier limits. ONE call per API (each has its own quota). Dev utility (network).
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobhunterai.infra.keystore import get_api_key  # noqa: E402
from jobhunterai.settings import AppConfig  # noqa: E402

KEY = get_api_key(AppConfig.create_default(), "jsearch") or get_api_key(
    AppConfig.create_default(), "rapidapi")
if not KEY:
    print("No RapidAPI key in data/api_keys.csv (JSearch row).")
    sys.exit(1)

# (label, host, path+query) — targeted to QA + Saudi Arabia where the API supports it.
PROBES = [
    ("indeed12",
     "indeed12.p.rapidapi.com",
     "/jobs/search?query=QA%20Engineer&location=Saudi%20Arabia&locality=sa&page_id=1"),
    ("linkedin-jobs-api2",
     "linkedin-jobs-api2.p.rapidapi.com",
     "/active-jb-24h?title_filter=%22QA%20Engineer%22&location_filter=%22Saudi%20Arabia%22"),
    ("job-posting-feed-api",
     "job-posting-feed-api.p.rapidapi.com",
     "/active-ats?title_filter=%22QA%20Engineer%22&location_filter=%22Saudi%20Arabia%22"
     "&description_format=text"),
    ("jobs-api14",
     "jobs-api14.p.rapidapi.com",
     "/v2/list?query=QA%20Engineer%20Saudi%20Arabia&location=Saudi%20Arabia&autoTranslateLocation=false"),
    ("glassdoor-real-time (company search)",
     "glassdoor-real-time.p.rapidapi.com",
     "/companies/search?query=tabby"),
    ("real-time-glassdoor-data (salary)",
     "real-time-glassdoor-data.p.rapidapi.com",
     "/salary-estimation?job_title=QA%20Engineer&location=Riyadh&location_type=ANY"
     "&years_of_experience=ALL&domain=www.glassdoor.com"),
]


def probe(label: str, host: str, path: str) -> None:
    url = f"https://{host}{path}"
    req = urllib.request.Request(url, headers={
        "x-rapidapi-key": KEY, "x-rapidapi-host": host,
        "Accept": "application/json", "User-Agent": "JobHunterAI-probe/1.0",
    })
    print(f"\n=== {label} ===\n{path[:90]}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            status = resp.status
            hdrs = dict(resp.headers)
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:300]
        print(f"  HTTP {exc.code}: {body}")
        return
    except Exception as exc:  # noqa: BLE001
        print(f"  ERROR: {exc}")
        return
    # rate-limit headers (RapidAPI uses X-RateLimit-*)
    rl = {k: v for k, v in hdrs.items() if "ratelimit" in k.lower() or "rate-limit" in k.lower()}
    print(f"  HTTP {status} | limits: {rl or 'none reported'}")
    try:
        data = json.loads(body)
    except ValueError:
        print(f"  non-JSON body: {body[:200]}")
        return
    # Find the list of jobs in common shapes.
    rows = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for k in ("hits", "data", "jobs", "results", "content"):
            if isinstance(data.get(k), list):
                rows = data[k]
                break
    if rows is None:
        keys = list(data.keys())[:12] if isinstance(data, dict) else type(data).__name__
        print(f"  shape: {keys}")
        print(f"  sample: {json.dumps(data)[:400]}")
        return
    print(f"  rows returned: {len(rows)}")
    for r in rows[:4]:
        if not isinstance(r, dict):
            print(f"    - {r}")
            continue
        title = r.get("title") or r.get("name") or r.get("job_title") or "?"
        loc = (r.get("location") or r.get("locations_derived") or r.get("formatted_location")
               or r.get("city") or "?")
        comp = (r.get("company") or r.get("company_name") or r.get("organization")
                or r.get("employer") or "?")
        print(f"    - {str(title)[:55]:55} | {str(comp)[:22]:22} | {str(loc)[:30]}")


for label, host, path in PROBES:
    probe(label, host, path)
