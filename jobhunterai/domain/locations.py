"""GCC location helpers: infer country code and score onsite/region fit.

Supports the KSA → UAE → Qatar priority. Country codes follow ISO-2
(SA/AE/QA/…). Recognizes common city and country spellings used in GCC job ads.
"""

from __future__ import annotations

# city / country phrase  ->  ISO-2 country code
_LOCATION_MAP: dict[str, str] = {
    # Saudi Arabia
    "saudi arabia": "SA", "ksa": "SA", "k.s.a": "SA", "saudi": "SA",
    "riyadh": "SA", "jeddah": "SA", "jiddah": "SA", "dammam": "SA",
    "khobar": "SA", "al khobar": "SA", "dhahran": "SA", "mecca": "SA",
    "makkah": "SA", "medina": "SA", "madinah": "SA", "neom": "SA",
    "tabuk": "SA", "abha": "SA", "jubail": "SA", "qassim": "SA",
    # United Arab Emirates
    "united arab emirates": "AE", "uae": "AE", "u.a.e": "AE", "emirates": "AE",
    "dubai": "AE", "abu dhabi": "AE", "sharjah": "AE", "ajman": "AE",
    "ras al khaimah": "AE", "fujairah": "AE", "al ain": "AE", "umm al quwain": "AE",
    # Qatar
    "qatar": "QA", "doha": "QA", "al rayyan": "QA", "lusail": "QA",
    # Other GCC (lower priority / context)
    "kuwait": "KW", "bahrain": "BH", "manama": "BH", "oman": "OM", "muscat": "OM",
}

# ISO-2 -> display name (used as a location fallback from the source country).
COUNTRY_NAMES: dict[str, str] = {
    "SA": "Saudi Arabia", "AE": "United Arab Emirates", "QA": "Qatar",
    "KW": "Kuwait", "BH": "Bahrain", "OM": "Oman",
}

# Indicators that a role is remote rather than onsite.
_REMOTE_TOKENS = ("remote", "work from home", "wfh", "telecommute")


def infer_country(location: str | None) -> str | None:
    """Best-effort ISO-2 country code from a free-text location string."""
    if not location:
        return None
    text = location.lower()
    # Longest phrases first so "abu dhabi" wins over "dhabi"-less partials.
    for phrase in sorted(_LOCATION_MAP, key=len, reverse=True):
        if phrase in text:
            return _LOCATION_MAP[phrase]
    return None


def is_remote(location: str | None, description: str | None = None) -> bool:
    blob = f"{location or ''} {description or ''}".lower()
    return any(tok in blob for tok in _REMOTE_TOKENS)


def location_matches_profile(location: str | None, profile_locations: list[str]) -> bool:
    """True if the job location overlaps any of the profile's target locations."""
    if not location or not profile_locations:
        return False
    loc = location.lower()
    job_country = infer_country(location)
    for target in profile_locations:
        t = target.lower().strip()
        if t and t in loc:
            return True
        if job_country and infer_country(target) == job_country:
            return True
    return False
