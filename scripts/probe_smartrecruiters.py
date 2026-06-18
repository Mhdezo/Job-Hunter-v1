"""Probe MENA companies on SmartRecruiters (free public API, common in GCC).

SmartRecruiters exposes a no-auth REST API:
    https://api.smartrecruiters.com/v1/companies/{companyId}/postings?limit=100
Returns {"content": [{"name","location":{...}}], "totalFound": N}. We print live
companies + QA-relevant counts + which countries they post in, to seed sources.csv.
Dev utility (network).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobhunterai.scrapers.util import http_get_json, title_is_relevant  # noqa: E402

SR = "https://api.smartrecruiters.com/v1/companies/{t}/postings?limit=100"

# Company IDs are usually the brand name with no spaces (case-sensitive-ish).
COMPANIES = [
    "Tabby", "Tamara", "Tap", "TapPayments", "HyperPay", "Geidea", "Paymob",
    "Moyasar", "Lean", "Mozn", "Foodics", "Salla", "Zid", "Rewaa", "Nana",
    "Sary", "Lucidya", "Unifonic", "Careem", "Kitopi", "Swvl", "Yassir",
    "Trukker", "Calo", "Floward", "Noon", "Talabat", "Jahez", "HungerStation",
    "Mrsool", "Bayzat", "PropertyFinder", "Huspy", "Fresha", "Cafu", "Sumsub",
    "Valu", "Halan", "MNTHalan", "Instabug", "Vezeeta", "Sarwa", "Baraka",
    "Ziina", "MamoPay", "Tarabut", "Lendo", "stc", "stcpay", "STCPay", "Mobily",
    "Zain", "Almosafer", "Seera", "Almarai", "Jarir", "Aramco", "SABIC", "stcbank",
    "Alrajhi", "AlRajhiBank", "Riyadbank", "SNB", "ArabBank", "Mashreq", "Emaar",
    "Majid", "Chalhoub", "Landmark", "Alshaya", "Talabat", "Deliveroo", "Careem",
    "Network", "NetworkInternational", "Checkout", "PureHealth", "G42", "Presight",
    "Core42", "Bayanat", "e&", "Etisalat", "du", "Mobily", "Dell", "Oracle",
    "Visa", "Mastercard", "PayPal", "Adyen", "Stripe",
]


def country_of(posting):
    loc = posting.get("location") or {}
    return (loc.get("country") or loc.get("countryCode") or "").upper()


GCC = {"SA", "AE", "QA", "KW", "BH", "OM", "SAUDI ARABIA", "UNITED ARAB EMIRATES",
       "QATAR", "KUWAIT", "BAHRAIN", "OMAN"}

print("Probing", len(COMPANIES), "companies on SmartRecruiters...\n")
hits = []
for token in COMPANIES:
    try:
        data = http_get_json(SR.format(t=token))
    except Exception:
        continue
    if not isinstance(data, dict):
        continue
    postings = data.get("content") or []
    total = data.get("totalFound", len(postings))
    if not postings:
        continue
    qa = [p for p in postings if title_is_relevant(p.get("name", ""))]
    gcc = [p for p in postings if any(g in country_of(p) for g in GCC)]
    qa_gcc = [p for p in qa if any(g in country_of(p) for g in GCC)]
    tag = f"total={total} shown={len(postings)} QA={len(qa)} GCC={len(gcc)} QA-in-GCC={len(qa_gcc)}"
    print(f"[SR] {token:20} {tag}")
    for p in (qa_gcc or qa)[:6]:
        print(f"      - {p.get('name')}  [{country_of(p)}]")
    if qa_gcc or gcc:
        hits.append(token)

print("\nGCC-relevant live SmartRecruiters companies:", hits or "(none)")
