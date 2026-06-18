"""Round 2: retry indeed12 (discovery) + glassdoor-real-time (interview prep)
with corrected endpoints/timeouts. Dev utility (network)."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobhunterai.infra.keystore import get_api_key  # noqa: E402
from jobhunterai.settings import AppConfig  # noqa: E402

KEY = get_api_key(AppConfig.create_default(), "jsearch")


def call(host: str, path: str, timeout: int = 60):
    url = f"https://{host}{path}"
    req = urllib.request.Request(url, headers={
        "x-rapidapi-key": KEY, "x-rapidapi-host": host, "Accept": "application/json",
        "User-Agent": "JobHunterAI-probe/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            hdrs = dict(resp.headers)
            body = resp.read().decode("utf-8", errors="replace")
        rl = {k: v for k, v in hdrs.items() if "ratelimit" in k.lower()}
        return resp.status, rl, body
    except urllib.error.HTTPError as exc:
        return exc.code, {}, exc.read().decode("utf-8", errors="replace")[:300]
    except Exception as exc:  # noqa: BLE001
        return None, {}, f"ERROR: {exc}"


def show(label, status, rl, body, limit_keys=("X-RateLimit-Requests-Limit",
                                              "X-RateLimit-Requests-Remaining")):
    lim = {k: rl.get(k) for k in limit_keys if k in rl}
    print(f"\n=== {label} === HTTP {status} limit={lim}")
    try:
        data = json.loads(body)
    except ValueError:
        print(f"  body: {body[:200]}")
        return None
    return data


# --- indeed12: try a few endpoint/param shapes, longer timeout ---
for path in (
    "/jobs/search?query=QA%20Engineer&location=Saudi+Arabia&page_id=1&locality=sa",
    "/jobs/search?query=QA&location=Riyadh&page_id=1&locality=sa",
):
    status, rl, body = call("indeed12.p.rapidapi.com", path, timeout=90)
    data = show(f"indeed12 {path[:55]}", status, rl, body)
    if isinstance(data, dict):
        hits = data.get("hits") or data.get("data") or []
        print(f"  hits: {len(hits)}; keys={list(data.keys())[:8]}")
        for h in hits[:5]:
            print(f"    - {str(h.get('title'))[:50]:50} | {str(h.get('company_name') or h.get('company'))[:20]:20} | {h.get('location')}")
    if status == 200 and (data or {}).get("hits"):
        break

# --- glassdoor-real-time: find the working company-search shape ---
for host, path in (
    ("glassdoor-real-time.p.rapidapi.com", "/companies/search?query=Amazon"),
    ("glassdoor-real-time.p.rapidapi.com", "/companies/search?query=Careem&limit=5"),
):
    status, rl, body = call(host, path, timeout=40)
    data = show(f"glassdoor {path}", status, rl, body)
    if isinstance(data, dict):
        d = data.get("data")
        print(f"  data type={type(d).__name__}; sample={json.dumps(d)[:300] if d else d}")
