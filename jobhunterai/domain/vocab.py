"""Curated QA/tech vocabulary + a phrase scanner.

Used to recognize skills, tools and certifications inside free-text job
descriptions (and CV/knowledge text). This is *seed* knowledge: the user's own
skills inventory (skills.xlsx) is layered on top at runtime, so the system is
not limited to this list — it just gives the matcher and demand stats a strong
baseline understanding of the QA domain.

Each canonical term maps to a kind and a set of aliases. Matching is
whole-word/phrase, case-insensitive, over a normalized text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from jobhunterai.domain.enums import TermKind


@dataclass(frozen=True)
class Term:
    canonical: str
    kind: TermKind
    aliases: tuple[str, ...]


def _t(canonical: str, kind: TermKind, *aliases: str) -> Term:
    return Term(canonical=canonical, kind=kind, aliases=(canonical, *aliases))


# ---------------------------------------------------------------------------
# Vocabulary (extend freely; user skills.xlsx augments this at runtime)
# ---------------------------------------------------------------------------
_TERMS: list[Term] = [
    # -- Tools --------------------------------------------------------------
    _t("Selenium", TermKind.TOOL, "selenium webdriver"),
    _t("Playwright", TermKind.TOOL),
    _t("Cypress", TermKind.TOOL),
    _t("Katalon", TermKind.TOOL, "katalon studio"),
    _t("Appium", TermKind.TOOL),
    _t("Postman", TermKind.TOOL),
    _t("SoapUI", TermKind.TOOL, "soap ui"),
    _t("REST Assured", TermKind.TOOL, "rest-assured", "restassured"),
    _t("JMeter", TermKind.TOOL, "apache jmeter"),
    _t("Gatling", TermKind.TOOL),
    _t("LoadRunner", TermKind.TOOL, "load runner"),
    _t("k6", TermKind.TOOL),
    _t("Jira", TermKind.TOOL),
    _t("Zephyr", TermKind.TOOL, "zephyr scale"),
    _t("TestRail", TermKind.TOOL, "test rail"),
    _t("Xray", TermKind.TOOL),
    _t("Confluence", TermKind.TOOL),
    _t("Azure DevOps", TermKind.TOOL, "azure devops", "ado", "vsts"),
    _t("Jenkins", TermKind.TOOL),
    _t("GitLab CI", TermKind.TOOL, "gitlab ci", "gitlab-ci"),
    _t("GitHub Actions", TermKind.TOOL, "github actions"),
    _t("Git", TermKind.TOOL),
    _t("Docker", TermKind.TOOL),
    _t("Kubernetes", TermKind.TOOL, "k8s"),
    _t("Grafana", TermKind.TOOL),
    _t("Splunk", TermKind.TOOL),
    _t("Kibana", TermKind.TOOL),
    _t("Burp Suite", TermKind.TOOL, "burp", "burpsuite"),
    _t("OWASP ZAP", TermKind.TOOL, "owasp zap", "zap"),
    _t("Cucumber", TermKind.TOOL),
    _t("Pytest", TermKind.TOOL, "py.test"),
    _t("TestNG", TermKind.TOOL, "test ng"),
    _t("JUnit", TermKind.TOOL),
    _t("Zoho CRM", TermKind.TOOL, "zoho", "zoho desk"),
    _t("Power BI", TermKind.TOOL, "powerbi"),
    # -- Skills -------------------------------------------------------------
    _t("Manual Testing", TermKind.SKILL, "manual testing", "manual qa"),
    _t("Functional Testing", TermKind.SKILL, "functional testing"),
    _t("Regression Testing", TermKind.SKILL, "regression testing", "regression"),
    _t("Integration Testing", TermKind.SKILL, "integration testing"),
    _t("Exploratory Testing", TermKind.SKILL, "exploratory testing"),
    _t("UAT", TermKind.SKILL, "user acceptance testing", "uat"),
    _t("API Testing", TermKind.SKILL, "api testing", "api automation"),
    _t("Test Automation", TermKind.SKILL, "test automation", "automation testing",
       "automated testing", "qa automation"),
    _t("Mobile Testing", TermKind.SKILL, "mobile testing", "mobile app testing"),
    _t("Performance Testing", TermKind.SKILL, "performance testing", "load testing",
       "stress testing"),
    _t("Security Testing", TermKind.SKILL, "security testing", "penetration testing",
       "pen testing"),
    _t("Accessibility Testing", TermKind.SKILL, "accessibility testing", "a11y"),
    _t("ETL Testing", TermKind.SKILL, "etl testing", "data testing"),
    _t("Database Testing", TermKind.SKILL, "database testing", "db testing"),
    _t("Agile", TermKind.SKILL, "agile", "scrum", "kanban"),
    _t("Shift-Left Testing", TermKind.SKILL, "shift-left", "shift left"),
    _t("BDD", TermKind.SKILL, "behaviour driven development",
       "behavior driven development", "gherkin"),
    _t("TDD", TermKind.SKILL, "test driven development"),
    _t("CI/CD", TermKind.SKILL, "ci/cd", "cicd", "continuous integration",
       "continuous delivery", "continuous deployment"),
    _t("Microservices Testing", TermKind.SKILL, "microservices"),
    _t("Test Strategy", TermKind.SKILL, "test strategy", "test planning",
       "risk-based testing"),
    _t("Test Case Design", TermKind.SKILL, "test case design", "test design"),
    _t("Defect Management", TermKind.SKILL, "defect management", "defect lifecycle",
       "bug tracking"),
    _t("SQL", TermKind.SKILL, "sql", "pl/sql", "t-sql"),
    _t("Python", TermKind.SKILL),
    _t("JavaScript", TermKind.SKILL, "javascript", "js", "typescript"),
    _t("Java", TermKind.SKILL),
    _t("REST API", TermKind.SKILL, "rest", "restful", "rest api", "soap"),
    _t("Microsoft Azure", TermKind.SKILL, "azure"),
    _t("AWS", TermKind.SKILL, "amazon web services"),
    _t("Linux", TermKind.SKILL),
    # -- Domains (treated as skills) ---------------------------------------
    _t("Banking Domain", TermKind.SKILL, "core banking", "banking"),
    _t("Fintech Domain", TermKind.SKILL, "fintech", "open banking"),
    _t("Payments Domain", TermKind.SKILL, "payments", "payment schemes", "card schemes"),
    _t("Insurance Domain", TermKind.SKILL, "insurance", "insurtech"),
    # -- Certifications -----------------------------------------------------
    _t("ISTQB Foundation", TermKind.CERTIFICATION, "istqb", "istqb foundation",
       "istqb ctfl", "ctfl"),
    _t("ISTQB Advanced", TermKind.CERTIFICATION, "istqb advanced", "ctal"),
    _t("ISTQB Agile Tester", TermKind.CERTIFICATION, "istqb agile"),
    _t("CSTE", TermKind.CERTIFICATION),
    _t("Certified Scrum Master", TermKind.CERTIFICATION, "csm", "scrum master certified"),
    _t("AWS Certified", TermKind.CERTIFICATION, "aws certification"),
    _t("Azure Certified", TermKind.CERTIFICATION, "az-900", "microsoft certified azure"),
]


# ---------------------------------------------------------------------------
# Capability implications: owning a TOOL implies the SKILL it delivers.
# Applied to the CANDIDATE side only (capability inference), never to JD
# requirements. Keys/values are canonical term names.
# ---------------------------------------------------------------------------
IMPLIES: dict[str, tuple[str, ...]] = {
    "Postman": ("API Testing",),
    "SoapUI": ("API Testing",),
    "REST Assured": ("API Testing", "Test Automation"),
    "Selenium": ("Test Automation",),
    "Playwright": ("Test Automation",),
    "Cypress": ("Test Automation",),
    "Katalon": ("Test Automation", "Mobile Testing"),
    "Appium": ("Test Automation", "Mobile Testing"),
    "Cucumber": ("BDD", "Test Automation"),
    "Pytest": ("Test Automation",),
    "TestNG": ("Test Automation",),
    "JUnit": ("Test Automation",),
    "JMeter": ("Performance Testing",),
    "Gatling": ("Performance Testing",),
    "LoadRunner": ("Performance Testing",),
    "k6": ("Performance Testing",),
    "Burp Suite": ("Security Testing",),
    "OWASP ZAP": ("Security Testing",),
}


def expand_implications(terms: set[str]) -> set[str]:
    """Add implied capability skills for any tools present in ``terms``."""
    expanded = set(terms)
    for term in terms:
        expanded.update(IMPLIES.get(term, ()))
    return expanded


# ---------------------------------------------------------------------------
# Learnable adjacency: a missing tool/skill is "quick to learn" if the candidate
# already holds an adjacent capability (same family / transferable mindset).
# E.g. with Selenium + Test Automation, Appium and TestNG are fast to pick up.
# Keys = term that might be missing; values = adjacent prerequisites that make
# it learnable (candidate needs ANY one of them).
# ---------------------------------------------------------------------------
ADJACENCY: dict[str, tuple[str, ...]] = {
    "Appium": ("Test Automation", "Mobile Testing", "Selenium", "Katalon", "Playwright"),
    "TestNG": ("Test Automation", "Java", "Selenium", "JUnit", "Pytest"),
    "JUnit": ("Test Automation", "Java", "TestNG", "Selenium"),
    "Cypress": ("Test Automation", "Playwright", "Selenium", "JavaScript"),
    "Playwright": ("Test Automation", "Selenium", "Cypress"),
    "Selenium": ("Test Automation", "Playwright", "Cypress", "Katalon"),
    "Katalon": ("Test Automation", "Selenium", "Mobile Testing"),
    "REST Assured": ("API Testing", "Java", "Postman"),
    "SoapUI": ("API Testing", "Postman"),
    "Cucumber": ("BDD", "Test Automation"),
    "Pytest": ("Test Automation", "Python"),
    "Gatling": ("Performance Testing", "JMeter"),
    "k6": ("Performance Testing", "JMeter"),
    "LoadRunner": ("Performance Testing", "JMeter"),
}


def learnable_prereqs(term: str, candidate_terms: set[str]) -> list[str]:
    """Adjacent capabilities the candidate has that make ``term`` quick to learn."""
    return [p for p in ADJACENCY.get(term, ()) if p in candidate_terms]


def is_learnable(term: str, candidate_terms: set[str]) -> bool:
    return bool(learnable_prereqs(term, candidate_terms))


#: canonical term name -> its kind (SKILL / TOOL / CERTIFICATION)
_CANONICAL_KIND: dict[str, TermKind] = {t.canonical: t.kind for t in _TERMS}


def term_kind(canonical: str) -> TermKind:
    """Kind of a canonical term; defaults to SKILL for unknown/implied terms."""
    return _CANONICAL_KIND.get(canonical, TermKind.SKILL)


def normalize_text(text: str) -> str:
    """Lowercase + collapse whitespace; keep alnum, +, #, /, ., - for tech tokens."""
    text = text.lower()
    text = re.sub(r"[^\w+#/.\- ]+", " ", text)
    return " ".join(text.split())


# Pre-compile one regex per alias (whole-word/phrase, boundary-aware).
def _compile(alias: str) -> re.Pattern[str]:
    escaped = re.escape(alias.lower())
    # Allow flexible whitespace inside multi-word aliases.
    escaped = escaped.replace(r"\ ", r"\s+")
    return re.compile(rf"(?<![\w]){escaped}(?![\w])")


_ALIAS_PATTERNS: list[tuple[re.Pattern[str], Term]] = [
    (_compile(alias), term) for term in _TERMS for alias in term.aliases
]


def scan_terms(text: str) -> dict[str, Term]:
    """Return {canonical: Term} for every vocabulary term found in ``text``."""
    if not text:
        return {}
    norm = normalize_text(text)
    found: dict[str, Term] = {}
    for pattern, term in _ALIAS_PATTERNS:
        if term.canonical in found:
            continue
        if pattern.search(norm):
            found[term.canonical] = term
    return found


def term_present(text: str, term: Term) -> bool:
    """True if any alias of ``term`` appears in ``text``."""
    norm = normalize_text(text)
    return any(_compile(alias).search(norm) for alias in term.aliases)
