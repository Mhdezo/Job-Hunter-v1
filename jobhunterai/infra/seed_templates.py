"""Generate seed configuration workbooks on first run (idempotent).

If a config workbook is missing, we create it with the correct headers and
sensible starter data for a Senior QA in Riyadh (KSA→UAE→Qatar onsite search).
Existing files are never overwritten, so
the user's edits are always safe.

NOTE: personal answers in answers.xlsx (visa, nationality, salary, …) are
best-guess placeholders — the user should review and correct them.
"""

from __future__ import annotations

import csv
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------
_SKILLS_HEADER = ["Skill", "Category", "Level", "Years", "Last Used"]
_SKILLS_ROWS: list[list[Any]] = [
    # Testing & QA
    ["Manual & Exploratory Testing", "Testing & QA", "Expert", 4, "Current"],
    ["Functional Testing", "Testing & QA", "Expert", 4, "Current"],
    ["Regression Testing", "Testing & QA", "Expert", 4, "Current"],
    ["Integration Testing", "Testing & QA", "Expert", 4, "Current"],
    ["UAT", "Testing & QA", "Advanced", 4, "Current"],
    ["Shift-Left Testing", "Testing & QA", "Advanced", 2, "Current"],
    ["Risk-Based Test Strategy", "Testing & QA", "Advanced", 3, "Current"],
    ["STLC / SDLC", "Testing & QA", "Expert", 4, "Current"],
    ["Agile Testing", "Testing & QA", "Advanced", 4, "Current"],
    ["Defect Lifecycle Management", "Testing & QA", "Expert", 4, "Current"],
    # API & Automation
    ["Postman", "API & Automation", "Expert", 4, "Current"],
    ["SoapUI", "API & Automation", "Intermediate", 2, "2024"],
    ["Playwright", "API & Automation", "Advanced", 1, "Current"],
    ["Selenium", "API & Automation", "Advanced", 2, "Current"],
    ["Katalon Studio (Mobile)", "API & Automation", "Advanced", 1, "2025"],
    ["Page Object Model (POM)", "API & Automation", "Advanced", 1, "Current"],
    ["API-First Automation Strategy", "API & Automation", "Advanced", 1, "Current"],
    # Performance
    ["JMeter", "Performance", "Advanced", 3, "Current"],
    ["Load & Stress Testing", "Performance", "Advanced", 3, "Current"],
    # Tools
    ["Jira", "Tools", "Expert", 4, "Current"],
    ["Zephyr Scale", "Tools", "Advanced", 2, "2025"],
    ["Confluence", "Tools", "Advanced", 4, "Current"],
    ["Azure DevOps", "Tools", "Intermediate", 2, "Current"],
    ["Zoho CRM / Desk", "Tools", "Intermediate", 1, "Current"],
    # CI/CD
    ["CI/CD Pipelines (fundamentals)", "CI/CD & DevOps", "Intermediate", 2, "Current"],
    # Domains
    ["Open Banking (SAMA / Saudi Fintech)", "Domain", "Advanced", 2, "Current"],
    ["ZATCA-Compliant Platforms", "Domain", "Advanced", 1, "Current"],
    ["Payment Schemes (Visa/MC/UPI)", "Domain", "Advanced", 2, "2025"],
    ["Islamic Banking", "Domain", "Advanced", 1, "2024"],
    ["Insurance (Motor/Health/Travel/Pet)", "Domain", "Advanced", 1, "2025"],
    ["Core Banking (Finastra/Equation)", "Domain", "Advanced", 2, "2023"],
    # Programming
    ["JavaScript", "Programming", "Intermediate", 3, "Current"],
    ["Python", "Programming", "Intermediate", 2, "Current"],
    ["C / C++", "Programming", "Intermediate", 2, "2021"],
    ["Java", "Programming", "Beginner", 1, "2024"],
    # Databases
    ["Oracle (PL/SQL)", "Databases", "Intermediate", 3, "2024"],
    ["MS SQL Server (T-SQL)", "Databases", "Intermediate", 3, "Current"],
    ["PostgreSQL", "Databases", "Intermediate", 2, "Current"],
    ["IBM DB2", "Databases", "Intermediate", 2, "2023"],
    # Platforms / Data
    ["IBM AS400 / iSeries (CL)", "Platforms", "Intermediate", 2, "2023"],
    ["Power BI", "Platforms", "Beginner", 1, "2024"],
    ["REST / SOAP Web Services", "Web & Data", "Advanced", 4, "Current"],
    ["JSON / XML", "Web & Data", "Advanced", 4, "Current"],
    # Certifications (also tracked as skills for matching convenience)
    ["ISTQB Foundation Level v4.0", "Certification", "Certified", None, "2024"],
    ["ISTQB Mobile Application Testing", "Certification", "Certified", None, "2024"],
]

_SOURCES_HEADER = ["Website Name", "Base URL", "Search URL", "Priority", "Country", "Enabled"]
# Search URL uses {query} and {location} placeholders the scraper plugins fill in (Phase 3).
_SOURCES_ROWS: list[list[Any]] = [
    # Aggregator APIs (no anti-bot). JSearch = Google Jobs (LinkedIn+Bayt+company
    # sites for KSA/UAE/Qatar). Needs a free key in api_keys.csv — enable once set.
    ["JSearch", "https://jsearch.p.rapidapi.com", "sa,ae,qa,kw,bh,om", 100, "SA", "No"],
    ["Active Jobs DB", "https://active-jobs-db.p.rapidapi.com",
     "Saudi Arabia,United Arab Emirates,Qatar", 98, "SA", "No"],  # reuses RapidAPI key (tight quota: core 3)
    ["LinkedIn Jobs API", "https://linkedin-job-search-api.p.rapidapi.com",
     "Saudi Arabia,United Arab Emirates,Qatar,Kuwait,Bahrain,Oman", 97, "SA", "No"],  # reuses RapidAPI key
    ["Indeed", "https://indeed12.p.rapidapi.com", "sa,ae,qa", 96, "SA", "No"],  # indeed12; ~25/mo, frugal
    ["Jooble", "https://jooble.org", "", 90, "SA", "No"],  # needs free key in api_keys.csv
    # Company career boards via public JSON APIs — reliable, no browser/anti-bot.
    # One row = one company. search_url holds the board token (or full board URL).
    ["Tamara", "https://boards.greenhouse.io/tamara", "tamara", 95, "SA", "Yes"],
    ["Yassir", "https://jobs.lever.co/Yassir", "Yassir", 66, "SA", "Yes"],
    ["Salla", "https://salla.workable.com", "salla", 65, "SA", "Yes"],
    ["Careem", "https://boards.greenhouse.io/careem", "careem", 64, "AE", "Yes"],
    ["Fresha", "https://jobs.lever.co/fresha", "fresha", 60, "AE", "Yes"],
    ["Foodics", "https://apply.workable.com/foodics", "foodics", 58, "SA", "Yes"],
    ["Lucidya", "https://apply.workable.com/lucidya", "lucidya", 57, "SA", "Yes"],
    ["Ziina", "https://jobs.ashbyhq.com/ziina", "ziina", 56, "AE", "Yes"],
    # SmartRecruiters (public Posting API) — common ATS for GCC travel/retail/fintech.
    ["Almosafer", "https://jobs.smartrecruiters.com/Almosafer", "Almosafer", 63, "SA", "Yes"],
    ["Seera", "https://jobs.smartrecruiters.com/Seera", "Seera", 62, "SA", "Yes"],
    # Aggregators: strong anti-bot. Disabled by default — enable and run
    # `jobhunterai discover` (HEADFUL, while at the machine) to use them.
    ["Bayt", "https://www.bayt.com",
     "https://www.bayt.com/en/saudi-arabia/jobs/{query}-jobs/", 50, "SA", "No"],
    ["GulfTalent", "https://www.gulftalent.com",
     "https://www.gulftalent.com/jobs/search?q={query}&location={location}", 45, "SA", "No"],
    ["NaukriGulf", "https://www.naukrigulf.com",
     "https://www.naukrigulf.com/{query}-jobs-in-{location}", 40, "SA", "No"],
    # LinkedIn (guest mode). Highest volume, highest anti-bot — run HEADFUL,
    # log in once in the visible window. Disabled by default.
    ["LinkedIn", "https://www.linkedin.com",
     "https://www.linkedin.com/jobs/search/?keywords={query}&location={location}",
     35, "SA", "No"],
    # Recruiter HIRING POSTS via web-search API (reuses JSearch RapidAPI key).
    # Subscribe free to "Real-Time Web Search" on RapidAPI, then enable.
    ["LinkedIn Posts", "https://real-time-web-search.p.rapidapi.com", "posts", 36, "SA", "No"],
    # Generic config-driven company page (disabled until you add a real URL).
    ["Example Company Careers", "https://careers.example.com",
     "https://careers.example.com/search?keyword={query}", 30, "SA", "No"],
]

_PROFILES_HEADER = [
    "Profile Name", "Job Titles", "Locations", "Exclude Keywords", "Minimum Score", "Enabled",
]
# Multi-value cells separated by ';'. KSA-first; one profile is the natural default.
_PROFILES_ROWS: list[list[Any]] = [
    ["Senior QA — KSA",
     "Senior QA Engineer; QA Engineer; Software QA Engineer; Test Engineer; QA/QC Engineer",
     "Riyadh; Jeddah; Dammam; Saudi Arabia",
     "Junior; Intern; Graduate; Trainee; Fresh", 75, "Yes"],
    ["QA Lead — GCC",
     "QA Lead; Test Lead; QA Manager; Quality Lead; QA Team Lead",
     "Saudi Arabia; Riyadh; UAE; Dubai; Abu Dhabi; Qatar; Doha; Kuwait; Bahrain; Oman",
     "Junior; Intern; Graduate", 75, "Yes"],
    ["Automation QA — GCC",
     "Automation QA Engineer; SDET; Test Automation Engineer; QA Automation Engineer",
     "Riyadh; Saudi Arabia; Dubai; Doha; Kuwait; Bahrain; Oman",
     "Junior; Intern; Graduate", 72, "Yes"],
    ["FinTech / Banking QA — UAE",
     "QA Engineer; Senior QA Engineer; Test Analyst; Payments QA",
     "Dubai; Abu Dhabi; UAE",
     "Junior; Intern; Graduate", 75, "Yes"],
]

_API_KEYS_HEADER = ["Name", "Key"]
# Paste your free keys here, then set the matching source to Enabled=Yes in sources.csv.
_API_KEYS_ROWS: list[list[Any]] = [
    ["JSearch", ""],   # RapidAPI key from https://rapidapi.com/letscrape/api/jsearch
    ["Jooble", ""],    # free key from https://jooble.org/api/about
]

_ANSWERS_HEADER = ["Question Pattern", "Answer"]
# Placeholder defaults — the user edits answers.csv with their own details.
_ANSWERS_ROWS: list[list[Any]] = [
    ["Expected Salary", "(fill in your expected salary)"],
    ["Current Salary", "(fill in your current salary)"],
    ["Notice Period", "1 month"],
    ["Availability / Start Date", "Within 1 month"],
    ["Visa Status", "(fill in your work-authorization / visa status)"],
    ["Nationality", "(fill in your nationality)"],
    ["Current Location", "Riyadh, Saudi Arabia"],
    ["Willing to Relocate", "Yes — within KSA, and to UAE / Qatar"],
    ["Years of Experience", "(fill in your years of experience)"],
    ["Total Experience", "(fill in total years)"],
    ["Highest Education", "(fill in your highest qualification)"],
    ["Languages", "(fill in languages, e.g. Arabic, English)"],
]


# ---------------------------------------------------------------------------
# CSV writing
# ---------------------------------------------------------------------------
def _write_csv(path: Path, header: list[str], rows: list[list[Any]]) -> None:
    """Write a CSV ATOMICALLY (temp file + os.replace). utf-8-sig so Excel opens
    it cleanly; QUOTE_MINIMAL so values containing commas are quoted safely."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(header)
        for row in rows:
            writer.writerow(["" if c is None else c for c in row])
    os.replace(tmp, path)  # atomic on the same volume


def _is_readable(path: Path) -> bool:
    try:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            next(csv.reader(fh))  # at least a header row
        return True
    except Exception:
        return False


def ensure_seed_templates(config: AppConfig) -> list[Path]:
    """Create missing config files, and self-heal unreadable ones.

    If a file exists but cannot be read, it is backed up to ``<name>.corrupt-<ts>``
    and regenerated from seed. Returns the paths that were (re)written.
    """
    config.data_dir.mkdir(parents=True, exist_ok=True)
    plan = [
        (config.skills_path, _SKILLS_HEADER, _SKILLS_ROWS),
        (config.sources_path, _SOURCES_HEADER, _SOURCES_ROWS),
        (config.profiles_path, _PROFILES_HEADER, _PROFILES_ROWS),
        (config.answers_path, _ANSWERS_HEADER, _ANSWERS_ROWS),
        (config.api_keys_path, _API_KEYS_HEADER, _API_KEYS_ROWS),
    ]
    written: list[Path] = []
    for path, header, rows in plan:
        if path.exists():
            if _is_readable(path):
                continue
            # Unreadable → back up and regenerate so the app can recover.
            ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
            backup = path.with_suffix(path.suffix + f".corrupt-{ts}")
            try:
                os.replace(path, backup)
                logger.warning("Unreadable config %s backed up to %s; regenerating.",
                               path.name, backup.name)
            except OSError:
                logger.warning("Unreadable config %s could not be backed up; overwriting.",
                               path.name)
        _write_csv(path, header, rows)
        written.append(path)
        logger.info("Wrote seed config file: %s", path.name)
    return written
