"""Relevance gate — keep only real SOFTWARE QA jobs, drop the noise.

Filters a NormalizedJob before it's stored/scored/notified:
  1. Block ad/paywall redirect sites (jobleads, drjob, …) — Google-ads traps.
  2. Apply the profile's Exclude Keywords against the title.
  3. Require a clear SOFTWARE-testing signal — this is what separates a software
     QA Engineer from a construction/civil "QA/QC Engineer" (which shares the
     acronym but has no Selenium / test cases / API / Agile / etc.).

Returns (ok: bool, reason: str). The pipeline skips jobs where ok is False.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.domain.models import NormalizedJob

# Job aggregators that just redirect to paid/locked sites (skip their links).
BLOCKED_DOMAINS = (
    "jobleads.com", "drjobpro.com", "drjob.ae", "drjob.io", "laimoon.com",
    "whatjobs.com", "jobrapido.com", "expatriates.com", "learn4good.com",
    "dubizzle.com", "naukrigulf.com/r/",
)

# Clear software-testing / software-engineering signals (lowercased substrings).
# A genuine software QA role will contain at least one; construction QA/QC won't.
_SOFTWARE_SIGNALS = (
    "test case", "test cases", "test plan", "test scenario", "test script",
    "test automation", "automation test", "automated test", "manual testing",
    "regression testing", "functional testing", "integration testing", "api testing",
    "selenium", "cypress", "playwright", "appium", "katalon", "sdet", "qa automation",
    "software testing", "software quality", "test engineer", "jira", "postman",
    "jmeter", "ci/cd", "cicd", "rest api", "web application", "mobile application",
    "defect", "bug tracking", "junit", "testng", "cucumber", "uat", "agile", "scrum",
    "pytest", "soapui", "zephyr", "xray", "test management", "black box", "white box",
)
# Title tokens that, alone, qualify as software-QA (even with a thin description).
_SOFTWARE_TITLE = re.compile(
    r"\b(sdet|software (test|qa|develop)|qa automation|test automation|automation (qa|test|engineer)"
    r"|qa engineer|quality assurance engineer|software tester|test engineer|test analyst"
    r"|qa analyst|qa/test)\b", re.IGNORECASE)

# Construction/other-engineering titles — exclude outright (share the QA acronym).
_CONSTRUCTION_TITLE = re.compile(
    r"\b(qa/qc|qaqc|qc engineer|quality control|civil|mechanical|electrical|welding|structural"
    r"|mep|facade|fa.?ade|alumin|materials|relay|switchgear|protection|piping|hvac|surveyor"
    r"|site engineer|commissioning|instrumentation|hse|safety officer)\b", re.IGNORECASE)


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def is_relevant(job: NormalizedJob, profile: ProfileRecord) -> tuple[bool, str]:
    title = (job.title or "")
    title_l = title.lower()
    blob = f"{title}\n{job.description or ''}".lower()

    host = _host(job.url)
    if host and any(host == d or host.endswith("." + d) or d in host for d in BLOCKED_DOMAINS):
        return False, f"ad/redirect site ({host})"

    for kw in (profile.exclude_keywords or []):
        k = kw.strip().lower()
        if k and re.search(rf"(?<![\w]){re.escape(k)}(?![\w])", title_l):
            return False, f"excluded keyword '{kw}'"

    # Construction / other-engineering titles are out, even if the body says "test".
    if _CONSTRUCTION_TITLE.search(title):
        return False, "construction/non-software title"

    if _SOFTWARE_TITLE.search(title) or any(sig in blob for sig in _SOFTWARE_SIGNALS):
        return True, "software-qa signal present"
    return False, "no software-QA signal (likely non-software/construction)"
