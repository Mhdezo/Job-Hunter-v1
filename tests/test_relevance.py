"""Relevance gate tests: keep software QA, drop construction + ad sites."""

from __future__ import annotations

from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.domain.models import NormalizedJob
from jobhunterai.domain.relevance import is_relevant

PROFILE = ProfileRecord(name="p", job_titles=["QA Engineer"], locations=["Riyadh"],
                        exclude_keywords=["Junior", "Intern"])


def _job(title, desc, url="https://co.com/jobs/1"):
    return NormalizedJob(url=url, source_name="t", title=title, description=desc)


def test_software_qa_is_relevant():
    ok, _ = is_relevant(_job(
        "Senior QA Engineer",
        "Selenium and API testing, write test cases, CI/CD, Agile, Jira."), PROFILE)
    assert ok


def test_software_qa_by_title_only():
    ok, _ = is_relevant(_job("SDET", "Join our team."), PROFILE)
    assert ok


def test_construction_qaqc_is_filtered():
    ok, reason = is_relevant(_job(
        "QA/QC Engineer",
        "Inspect concrete and welding on site, materials testing, ITP, method statements, "
        "civil construction quality control."), PROFILE)
    assert not ok
    assert "construction" in reason.lower() or "software" in reason.lower()


def test_bare_qa_title_kept_with_thin_description():
    ok, _ = is_relevant(_job("QA Engineer", "Join our growing team in Riyadh."), PROFILE)
    assert ok


def test_ad_redirect_site_is_blocked():
    ok, reason = is_relevant(_job(
        "QA Engineer", "Selenium test automation.", url="https://www.jobleads.com/job/123"), PROFILE)
    assert not ok
    assert "ad/redirect" in reason.lower()


def test_excluded_keyword_in_title():
    ok, reason = is_relevant(_job(
        "Junior QA Engineer", "Selenium test automation, test cases."), PROFILE)
    assert not ok
    assert "junior" in reason.lower()
