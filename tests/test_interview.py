"""Interview-prep engine tests: topics/questions/strengths/gaps/recs + persistence."""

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
    "- Must have API testing with Postman and Selenium automation.\n"
    "- Appium for mobile automation is required.\n"
    "- Experience in banking or payments is essential.\n"
    "- Strong Agile and CI/CD background.\n"
)


@pytest.fixture()
def container(tmp_path: Path) -> Container:
    c = Container.build(root=tmp_path)
    c.startup()
    yield c
    c.shutdown()


def _seed(container: Container) -> int:
    job = NormalizedJob(
        url="https://x/1", source_name="t", title="Senior QA Engineer", company="Tamara",
        location="Riyadh, Saudi Arabia", description=JD,
        posting_date=date.today(), date_status=DateStatus.KNOWN,
    )
    jid = container.job_repo.upsert_by_url(job, profile_id=None, age_days=0).job_id
    bundle = container.profile_service.build_bundle()
    container.matching_service.match_and_store(job, jid, None, bundle)
    return jid


def test_prep_generates_all_sections_and_file(container: Container) -> None:
    jid = _seed(container)
    result = container.interview_prep_service.generate(jid)
    prep = result["prep"]

    assert Path(result["path"]).exists()
    assert prep.topics and prep.questions and prep.recommendations
    # Candidate (seed skills) meets Selenium/API testing → strengths; lacks Appium → gap.
    assert any("Appium" in g for g in prep.gaps)
    assert any("quick to learn" in g.lower() for g in prep.gaps)
    # A gap-probing question about Appium should appear.
    assert any("Appium" in q for q in prep.questions)
    # Persisted.
    row = container.db.query_one("SELECT job_id FROM interview_preps WHERE id=?",
                                 (result["interview_prep_id"],))
    assert row["job_id"] == jid


def test_prep_missing_job_raises(container: Container) -> None:
    from jobhunterai.core.exceptions import JobHunterError
    with pytest.raises(JobHunterError):
        container.interview_prep_service.generate(9999)
