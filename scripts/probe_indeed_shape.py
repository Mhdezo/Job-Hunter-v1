"""Dump indeed12 hit structure + job detail, to build the scraper correctly.
Spends 2 indeed12 calls. Dev utility (network)."""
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
HOST = "indeed12.p.rapidapi.com"


def call(path, timeout=90):
    req = urllib.request.Request(f"https://{HOST}{path}", headers={
        "x-rapidapi-key": KEY, "x-rapidapi-host": HOST, "Accept": "application/json",
        "User-Agent": "JobHunterAI-probe/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")[:300]
    except Exception as exc:  # noqa: BLE001
        return None, f"ERROR: {exc}"


status, body = call("/jobs/search?query=Software%20QA&location=Riyadh&page_id=1&locality=sa")
print("search HTTP", status)
data = json.loads(body) if body.strip().startswith("{") else {}
hits = data.get("hits", [])
print("count:", data.get("count"), "next_page_id:", data.get("next_page_id"))
if hits:
    print("\n--- FULL hit[0] ---")
    print(json.dumps(hits[0], indent=2)[:1200])
    jid = hits[0].get("job_id") or hits[0].get("id") or hits[0].get("jobkey")
    print("\nresolved job id:", jid)
    if jid:
        s2, b2 = call(f"/job/{jid}?locality=sa")
        print("\n--- detail HTTP", s2, "---")
        d2 = json.loads(b2) if b2.strip().startswith("{") else {}
        print("detail keys:", list(d2.keys())[:15])
        desc = d2.get("description") or {}
        if isinstance(desc, dict):
            print("description keys:", list(desc.keys()))
            print("text sample:", str(desc.get("text") or desc.get("html"))[:300])
        else:
            print("description sample:", str(desc)[:300])
