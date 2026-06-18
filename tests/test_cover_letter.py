"""Phase 6 tests: cover-letter generation (content, files, persistence)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from jobhunterai.core.container import Container
from jobhunterai.domain.enums import DateStatus
from jobhunterai.domain.models import NormalizedJob

SAMPLE_JD = (
    "Senior QA Engineer at a Riyadh fintech.\n"
    "Requirements:\n"
    "- Must have API testing with Postman and SQL.\n"
    "- Selenium or Playwright automation required.\n"
    "- Experience in banking or payments is essential.\n"
    "- Appium for mobile automation is required.\n"
)


@pytest.fixture()
def container(tmp_path: Path) -> Container:
    c = Container.build(root=tmp_path)
    c.startup()
    # Provide a CV so the letter has a real name/contact.
    cv = c.config.cv_dir / "cv_fintech_qa.txt"
    cv.write_text(
        "Alex Candidate\n"
        "Senior QA Engineer | Fintech, Banking, Payments\n"
        "alex.candidate@example.com | +966 50 000 0000 | Riyadh, Saudi Arabia\n"
        "Experienced QA engineer with Selenium, Playwright, Postman, JMeter.\n",
        encoding="utf-8",
    )
    c.profile_service.invalidate_cache()
    yield c
    c.shutdown()


def _seed_and_match(container: Container) -> int:
    job = NormalizedJob(
        url="https://x/1", source_name="test", title="Senior QA Engineer",
        company="Tamara", location="Riyadh, Saudi Arabia",
        description=SAMPLE_JD, posting_date=date.today(), date_status=DateStatus.KNOWN,
    )
    job_id = container.job_repo.upsert_by_url(job, profile_id=None, age_days=0).job_id
    bundle = container.profile_service.build_bundle()
    container.matching_service.match_and_store(job, job_id, None, bundle)
    return job_id


def test_generate_creates_files_and_persists(container: Container) -> None:
    job_id = _seed_and_match(container)
    result = container.cover_letter_service.generate(job_id)

    assert Path(result["docx_path"]).exists()
    assert Path(result["pdf_path"]).exists()
    assert Path(result["pdf_path"]).stat().st_size > 0

    body = result["body_text"]
    assert "Tamara" in body
    assert "Senior QA Engineer" in body
    assert "Alex Candidate" in body

    # Persisted + linked to the application.
    row = container.db.query_one("SELECT job_id, cv_used FROM cover_letters WHERE id=?",
                                 (result["cover_letter_id"],))
    assert row["job_id"] == job_id
    app = container.application_repo.get_by_job(job_id)
    assert app is not None  # application row created/linked


def test_cover_letter_mentions_learnable_gap(container: Container) -> None:
    # JD requires Appium (which the CV lacks but is learnable via Selenium/automation).
    job_id = _seed_and_match(container)
    result = container.cover_letter_service.generate(job_id)
    body = result["body_text"].lower()
    # Either explicitly framed as quick-to-learn, or at least not listed as a hard blocker.
    assert "quickly" in body or "foundation" in body
