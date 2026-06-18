"""Phase 3 tests: age filter + DiscoveryPipeline (dedup, failure isolation).

Uses a stub scraper (no real browser/network) so the orchestration contracts are
pinned deterministically.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import pytest

from jobhunterai.core.container import Container
from jobhunterai.core.exceptions import BlockedError
from jobhunterai.domain.age_filter import AgeDecision, AgeFilter
from jobhunterai.domain.config_models import ProfileRecord, SourceRecord
from jobhunterai.domain.enums import DateStatus
from jobhunterai.domain.models import NormalizedJob
from jobhunterai.domain.pipeline import DiscoveryPipeline
from jobhunterai.scrapers.base import BaseScraper

TODAY = date.today()


def _job(url: str, title: str, location: str, posting: date | None,
         status: DateStatus = DateStatus.KNOWN) -> NormalizedJob:
    return NormalizedJob(
        url=url, source_name="stub", title=title, company="ACME",
        location=location, posting_date=posting, date_status=status,
        description=(
            "Requirements: Must have API testing with Postman and SQL. "
            "Selenium or Playwright automation required. ISTQB required. "
            "Experience in banking or fintech payments is essential. Agile team."
        ),
    )


class _StubScraper(BaseScraper):
    """Yields a fixed set of jobs regardless of profile/browser."""

    def search(self, profile): return []
    def extract_listing(self, listing): raise NotImplementedError
    def extract_description(self, partial): raise NotImplementedError

    def iter_jobs(self, profile) -> Iterator[NormalizedJob]:
        yield _job("https://j/1", "Senior QA Engineer", "Riyadh, Saudi Arabia", TODAY)
        yield _job("https://j/2", "QA Engineer", "Dubai, UAE", TODAY - timedelta(days=60))
        yield _job("https://j/3", "QA Analyst", "Doha, Qatar", None, DateStatus.UNKNOWN)


class _FailingScraper(BaseScraper):
    def search(self, profile): raise BlockedError("captcha wall")
    def extract_listing(self, listing): raise NotImplementedError
    def extract_description(self, partial): raise NotImplementedError
    def iter_jobs(self, profile): raise BlockedError("captcha wall")


@pytest.fixture()
def container(tmp_path: Path) -> Container:
    c = Container.build(root=tmp_path)
    c.startup()
    # Replace seed sources with three deterministic ones for this test.
    c.db.conn.execute("DELETE FROM sources")
    for name, prio in [("SrcA", 100), ("FailSrc", 90), ("SrcB", 80)]:
        c.db.conn.execute(
            "INSERT INTO sources(name, base_url, search_url, priority, country, enabled) "
            "VALUES (?, ?, ?, ?, 'SA', 1)",
            (name, "http://x", "http://x", prio),
        )
    yield c
    c.shutdown()


def _make_pipeline(container: Container) -> DiscoveryPipeline:
    def resolver(source: SourceRecord, browser):
        if source.name == "FailSrc":
            return _FailingScraper(source, browser)
        return _StubScraper(source, browser)

    return DiscoveryPipeline(
        source_repo=container.source_repo,
        job_repo=container.job_repo,
        matching_service=container.matching_service,
        profile_service=container.profile_service,
        resolve_scraper=resolver,
        browser=None,
        event_bus=container.event_bus,
    )


def _active(container: Container) -> tuple[ProfileRecord, int]:
    profile = container.profile_service.get_active_profile_record()
    pid = container.db.query_one("SELECT id FROM search_profiles WHERE is_active=1")["id"]
    return profile, pid


# -- age filter -------------------------------------------------------------
def test_age_filter_policy() -> None:
    af = AgeFilter()
    recent = _job("u", "t", "Riyadh", TODAY - timedelta(days=5))
    old = _job("u", "t", "Riyadh", TODAY - timedelta(days=40))
    unknown = _job("u", "t", "Riyadh", None, DateStatus.UNKNOWN)
    assert af.evaluate(recent).decision == AgeDecision.PROCESS
    assert af.evaluate(old).decision == AgeDecision.SKIP_OLD
    assert af.evaluate(unknown).decision == AgeDecision.PROCESS_ONCE


# -- pipeline ---------------------------------------------------------------
def test_pipeline_stores_dedups_and_isolates_failures(container: Container) -> None:
    pipeline = _make_pipeline(container)
    profile, pid = _active(container)
    summary = pipeline.run(profile, pid)

    # 3 enabled sources (SrcA, FailSrc, SrcB); FailSrc fails.
    assert summary.sources_total == 3
    assert summary.sources_failed == 1
    assert summary.sources_ok == 2

    # job/2 is 60 days old → skipped; job/1 + job/3 stored once (dedup across sources).
    assert summary.jobs_found_new == 2
    assert summary.jobs_skipped_old >= 1
    assert container.job_repo.count() == 2

    # Match results persisted for the 2 processed jobs.
    n_matches = container.db.query_one("SELECT COUNT(*) n FROM match_results")["n"]
    assert n_matches == 2

    # Failed source marked BLOCKED, others OK — pipeline continued.
    status = container.db.query_one("SELECT status FROM sources WHERE name='FailSrc'")["status"]
    assert status == "BLOCKED"

    # demand_stats populated (CV Gap Analysis input).
    assert container.db.query_one("SELECT COUNT(*) n FROM demand_stats")["n"] > 0


def test_linkedin_posts_scraper_extracts_email(monkeypatch) -> None:
    monkeypatch.setenv("JOBHUNTER_JSEARCH_KEY", "key")
    from jobhunterai.scrapers import websearch
    from jobhunterai.scrapers.util import extract_emails

    sample = {"data": [{
        "title": "We are hiring a QA Engineer in Riyadh",
        "url": "https://www.linkedin.com/posts/recruiter_hiring-qa-activity-123",
        "snippet": "Great opportunity! Send your CV to careers@acme.sa today.",
    }]}
    monkeypatch.setattr(websearch, "http_get_json", lambda url, headers=None: sample)

    src = SourceRecord(name="LinkedIn Posts", base_url="https://real-time-web-search.p.rapidapi.com",
                       search_url="posts", country="SA")
    scraper = websearch.LinkedInPostsScraper(src, browser=None)
    profile = ProfileRecord(name="p", job_titles=["QA Engineer"], locations=["Riyadh"])
    jobs = list(scraper.iter_jobs(profile))

    assert len(jobs) == 1
    assert "careers@acme.sa" in extract_emails(jobs[0].description)


def test_manual_add_job_scores_and_stores(container: Container) -> None:
    jd = ("Senior QA Engineer (Riyadh fintech). Requirements: API testing with Postman, "
          "Selenium automation, banking domain, Agile. Appium required.")
    job_id, result = container.discovery_service.add_manual_job(
        title="Senior QA Engineer", description=jd, company="SomeCo",
        location="Riyadh, Saudi Arabia",
    )
    assert job_id > 0
    assert 0 <= result.score <= 100
    # Stored + matched + processed (won't be reprocessed).
    row = container.db.query_one("SELECT source_name, processed FROM jobs WHERE id=?", (job_id,))
    assert row["source_name"] == "manual"
    assert row["processed"] == 1
    assert container.db.query_one("SELECT COUNT(*) n FROM match_results WHERE job_id=?",
                                  (job_id,))["n"] == 1


def test_all_scrapers_registered() -> None:
    import jobhunterai.scrapers as s  # triggers self-registration
    keys = set(s.scraper_registry.keys())
    assert {"bayt", "company-career", "greenhouse", "lever", "linkedin", "jsearch",
            "linkedin-posts", "jooble", "ashby", "workable", "active-jobs",
            "linkedin-api"} <= keys


def test_active_jobs_parses_and_filters(monkeypatch) -> None:
    monkeypatch.setenv("JOBHUNTER_JSEARCH_KEY", "key")
    from jobhunterai.scrapers import active_jobs

    sample = [
        {"title": "Senior QA Engineer", "organization": "Acme", "url": "https://acme.com/apply/1",
         "locations_derived": ["Riyadh, Saudi Arabia"], "date_posted": "2026-06-12T00:00:00",
         "ai_key_skills": ["Selenium", "API testing"], "ai_requirements_summary": "QA for banking.",
         "ai_hiring_manager_email_address": "careers@acme.sa"},
        {"title": "Sales Manager", "organization": "X", "url": "https://x.com/2",
         "locations_derived": ["Dubai"], "ai_key_skills": ["sales"]},
    ]
    monkeypatch.setattr(active_jobs, "http_get_json", lambda url, headers=None: sample)

    src = SourceRecord(name="Active Jobs DB", base_url="https://active-jobs-db.p.rapidapi.com",
                       search_url="Saudi Arabia", country="SA")
    scraper = active_jobs.ActiveJobsDbScraper(src, browser=None)
    profile = ProfileRecord(name="p", job_titles=["QA Engineer"], locations=["Riyadh"])
    jobs = list(scraper.iter_jobs(profile))

    assert len(jobs) == 1                       # sales manager filtered out
    assert jobs[0].company == "Acme"
    assert jobs[0].url == "https://acme.com/apply/1"
    assert jobs[0].country == "SA"
    assert "careers@acme.sa" in jobs[0].description   # hiring-manager email folded in


def test_jsearch_parses_api_and_filters(monkeypatch) -> None:
    monkeypatch.setenv("JOBHUNTER_JSEARCH_KEY", "test-key")
    from jobhunterai.scrapers import jsearch

    sample = {"data": [
        {"job_title": "Senior QA Engineer", "employer_name": "Tamara", "job_city": "Riyadh",
         "job_country": "SA", "job_description": "API testing, Selenium, banking.",
         "job_apply_link": "https://x/1", "job_posted_at_datetime_utc": "2026-06-10T00:00:00Z"},
        {"job_title": "Head Chef", "employer_name": "Resto", "job_apply_link": "https://x/2",
         "job_description": "cook"},
    ]}
    monkeypatch.setattr(jsearch, "http_get_json", lambda url, headers=None: sample)

    src = SourceRecord(name="JSearch", base_url="https://jsearch.p.rapidapi.com",
                       search_url="sa", country="SA")
    scraper = jsearch.JSearchScraper(src, browser=None)
    profile = ProfileRecord(name="p", job_titles=["QA Engineer"], locations=["Riyadh"])
    jobs = list(scraper.iter_jobs(profile))

    assert len(jobs) == 1                       # the chef is filtered out
    assert jobs[0].title == "Senior QA Engineer"
    assert jobs[0].company == "Tamara"
    assert jobs[0].country == "SA"
    assert "Selenium" in jobs[0].description


def test_pipeline_rerun_does_not_reprocess(container: Container) -> None:
    pipeline = _make_pipeline(container)
    profile, pid = _active(container)
    pipeline.run(profile, pid)
    second = pipeline.run(profile, pid)
    assert second.jobs_found_new == 0          # all deduped
    assert second.jobs_seen_again >= 2
    assert container.job_repo.count() == 2     # no duplicates created
