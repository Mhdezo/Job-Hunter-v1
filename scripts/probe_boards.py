"""Probe MENA companies across ATS platforms for live boards with QA roles.

Covers Greenhouse, Lever, Ashby, Workable. Prints live boards and QA-relevant
counts so we can seed the hits into sources.csv. Dev utility (network).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobhunterai.scrapers.util import http_get_json, strip_html, title_is_relevant  # noqa: E402

GH = "https://boards-api.greenhouse.io/v1/boards/{t}/jobs"
LV = "https://api.lever.co/v0/postings/{t}?mode=json"
ASHBY = "https://api.ashbyhq.com/posting-api/job-board/{t}?includeCompensation=false"
WORKABLE = "https://apply.workable.com/api/v1/widget/accounts/{t}?details=true"

# Broad MENA tech/fintech/startup list (lowercase; Ashby also tried capitalized).
COMPANIES = [
    "tabby", "tamara", "tap", "hyperpay", "geidea", "paymob", "moyasar", "lean",
    "mozn", "foodics", "salla", "zid", "rewaa", "nana", "sary", "lucidya", "unifonic",
    "careem", "kitopi", "swvl", "yassir", "trukker", "calo", "floward", "noon",
    "talabat", "jahez", "hungerstation", "mrsool", "bayzat", "propertyfinder", "huspy",
    "fresha", "cafu", "alma", "sumsub", "deel", "swatx", "valu", "halan", "instabug",
    "vezeeta", "sarwa", "baraka", "ziina", "mamopay", "tarabut", "lendo", "raqamyah",
    "manafa", "lamaa", "moneyhash", "postpay", "tweeq", "barq", "stcpay", "alinma",
    "quara", "sukuk", "thmanyah", "merit", "rasan", "wahed", "malaa", "abyat",
]


def probe(platform, url_tmpl, token, extract):
    try:
        data = http_get_json(url_tmpl.format(t=token))
    except Exception:
        return None
    return extract(data)


def gh(data):
    jobs = data.get("jobs", []) if isinstance(data, dict) else []
    return jobs, [j["title"] for j in jobs if title_is_relevant(j.get("title", ""))]


def lv(data):
    if not isinstance(data, list):
        return None
    return data, [p["text"] for p in data if title_is_relevant(p.get("text", ""))]


def ashby(data):
    jobs = data.get("jobs", []) if isinstance(data, dict) else []
    return jobs, [j["title"] for j in jobs if title_is_relevant(j.get("title", ""))]


def workable(data):
    jobs = data.get("jobs", []) if isinstance(data, dict) else []
    return jobs, [j["title"] for j in jobs if title_is_relevant(j.get("title", ""))]


PLATFORMS = [("greenhouse", GH, gh), ("lever", LV, lv),
             ("ashby", ASHBY, ashby), ("workable", WORKABLE, workable)]

print("Probing", len(COMPANIES), "companies x", len(PLATFORMS), "platforms...\n")
for token in COMPANIES:
    variants = {token}
    variants.add(token.capitalize())  # Ashby is case-sensitive
    for platform, tmpl, extract in PLATFORMS:
        for tk in variants:
            res = probe(platform, tmpl, tk, extract)
            if not res:
                continue
            alljobs, qa = res
            if alljobs:
                tag = f"QA={len(qa)}" if qa else "no-QA"
                print(f"[{platform:10}] {tk:18} jobs={len(alljobs):<4} {tag}")
                for t in qa[:6]:
                    print(f"      - {t}")
            break  # found a live variant for this platform
