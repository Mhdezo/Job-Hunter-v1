"""Phase 7 tests: demand categorization + CV Gap Analysis + Excel export."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from jobhunterai.core.container import Container
from jobhunterai.domain.enums import DateStatus
from jobhunterai.domain.models import NormalizedJob

JD = (
    "Senior QA Engineer (Riyadh fintech).\n"
    "Requirements:\n"
    "- Must have API testing with Postman and strong SQL.\n"
    "- Selenium automation required.\n"
    "- Appium for mobile automation is required.\n"
    "- ISTQB certification required.\n"
    "- Experience in banking or payments is essential.\n"
)


@pytest.fixture()
def container(tmp_path: Path) -> Container:
    c = Container.build(root=tmp_path)
    c.startup()
    yield c
    c.shutdown()


def _seed_and_match(container: Container) -> None:
    job = NormalizedJob(
        url="https://x/1", source_name="t", title="Senior QA Engineer", company="Tamara",
        location="Riyadh, Saudi Arabia", description=JD,
        posting_date=date.today(), date_status=DateStatus.KNOWN,
    )
    jid = container.job_repo.upsert_by_url(job, profile_id=None, age_days=0).job_id
    bundle = container.profile_service.build_bundle()
    container.matching_service.match_and_store(job, jid, None, bundle)


def test_demand_stats_categorized(container: Container) -> None:
    _seed_and_match(container)
    kinds = {r["kind"] for r in container.db.query("SELECT DISTINCT kind FROM demand_stats")}
    assert "TOOL" in kinds            # Selenium / Postman / Appium
    assert "CERTIFICATION" in kinds   # ISTQB
    assert "SKILL" in kinds           # API Testing / SQL / banking


def test_cv_gap_report_and_excel(container: Container) -> None:
    _seed_and_match(container)
    result = container.reporting_service.generate_cv_gap_report()
    report = result["report"]

    assert Path(result["path"]).exists()
    assert Path(result["path"]).stat().st_size > 0

    tools = {r.term for r in report.most_requested_tools}
    assert "Selenium" in tools or "Appium" in tools

    # Candidate (seed skills) lacks Appium → it should be a gap, framed as learnable.
    missing = {r.term for r in report.most_missing_skills}
    assert "Appium" in missing
    assert any("quick to learn" in s.lower() for s in report.suggestions)


def test_full_report_exports(container: Container) -> None:
    _seed_and_match(container)
    result = container.reporting_service.generate_full_report()
    assert Path(result["path"]).exists()
    assert "daily" in result and "weekly" in result
