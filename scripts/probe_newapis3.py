"""Round 3: probe real-time-web-search (for LinkedIn Posts) + NaukriGulf search.
Finds correct endpoints, GCC relevance, and rate limits. Dev utility (network)."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobhunterai.infra.keystore import get_api_key  # noqa: E402
from jobhunterai.settings import AppConfig  # noqa: E402

KEY = get_api_key(AppConfig.create_default(), "jsearch")


def call(host, path, method="GET", data=None, ctype="application/json", timeout=40):
    url = f"https://{host}{path}"
    headers = {"x-rapidapi-key": KEY, "x-rapidapi-host": host,
               "User-Agent": "JobHunterAI-probe/1.0", "Accept": "application/json"}
    body = None
    if method == "POST":
        headers["Content-Type"] = ctype
        body = (json.dumps(data).encode() if ctype == "application/json"
                else urllib.parse.urlencode(data).encode())
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            hdrs = dict(resp.headers)
            txt = resp.read().decode("utf-8", errors="replace")
        rl = {k: v for k, v in hdrs.items() if k.lower() == "x-ratelimit-requests-limit"}
        return resp.status, rl, txt
    except urllib.error.HTTPError as exc:
        return exc.code, {}, exc.read().decode("utf-8", errors="replace")[:250]
    except Exception as exc:  # noqa: BLE001
        return None, {}, f"ERROR: {exc}"


def show(label, status, rl, txt, maxlen=500):
    print(f"\n=== {label} === HTTP {status} limit={rl or '?'}")
    try:
        data = json.loads(txt)
    except ValueError:
        print(f"  body: {txt[:maxlen]}")
        return None
    if isinstance(data, dict):
        print(f"  keys: {list(data.keys())[:12]}")
    print(f"  sample: {json.dumps(data)[:maxlen]}")
    return data


# 1) real-time-web-search — the GET /search our websearch.py uses (for LinkedIn posts)
q = urllib.parse.quote('site:linkedin.com/posts ("hiring" OR "we are hiring") '
                       '(QA OR SDET OR tester) Saudi Arabia')
s, rl, t = call("real-time-web-search.p.rapidapi.com", f"/search?q={q}&limit=10")
d = show("real-time-web-search GET /search", s, rl, t, 700)
if isinstance(d, dict):
    rows = d.get("data") or d.get("results") or []
    print(f"  results: {len(rows)}")
    for r in (rows[:4] if isinstance(rows, list) else []):
        if isinstance(r, dict):
            print(f"    - {str(r.get('title'))[:55]} | {str(r.get('url'))[:60]}")

# 2) NaukriGulf — probe given endpoints + search guesses, both hosts
for host in ("naukrigulf-job-search-api1.p.rapidapi.com",
             "naukrigulf-job-search-api.p.rapidapi.com"):
    for path in ("/suggestion?text=software",
                 "/search?keyword=qa%20engineer&location=dubai&page=1&limit=20",
                 "/jobs?keyword=qa&location=uae&page=1",
                 "/sales?page=1&limit=5"):
        s, rl, t = call(host, path)
        show(f"{host}{path[:40]}", s, rl, t, 350)
