"""Phase 4 tests: application tracking (status/history/notes) + recruiter FTS search."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from jobhunterai.core.container import Container
from jobhunterai.core.exceptions import JobHunterError
from jobhunterai.domain.enums import DateStatus
from jobhunterai.domain.models import NormalizedJob


@pytest.fixture()
def container(tmp_path: Path) -> Container:
    c = Container.build(root=tmp_path)
    c.startup()
    yield c
    c.shutdown()


def _seed_job(container: Container, *, title="Senior QA Engineer", company="Tamara",
              location="Riyadh, Saudi Arabia", url="https://x/1") -> int:
    job = NormalizedJob(
        url=url, source_name="test", title=title, company=company, location=location,
        description="QA role: API testing, Selenium automation, banking domain.",
        posting_date=date.today(), date_status=DateStatus.KNOWN,
    )
    return container.job_repo.upsert_by_url(job, profile_id=None, age_days=0).job_id


# -- status + history -------------------------------------------------------
def test_status_transitions_record_history(container: Container) -> None:
    job_id = _seed_job(container)
    ts = container.tracking_service
    ts.mark_applied(job_id, cv_used="cv_fintech_qa.pdf")
    ts.set_status(job_id, "INTERVIEW", note="phone screen booked")
    view = ts.set_status(job_id, "REJECTED", rejection_reason="position filled internally")

    assert view.status == "REJECTED"
    assert view.rejection_reason == "position filled internally"
    assert view.applied_at is not None  # set on APPLIED

    history = container.application_repo.history(job_id)
    transitions = [(h["from_status"], h["to_status"]) for h in history]
    assert ("NULL" if False else None, "FOUND") in transitions or transitions[0][1] == "FOUND"
    assert ("FOUND", "APPLIED") in transitions
    assert ("APPLIED", "INTERVIEW") in transitions
    assert ("INTERVIEW", "REJECTED") in transitions
    # rejection reason captured on the transition too
    assert any(h["rejection_reason"] == "position filled internally" for h in history)


def test_invalid_status_rejected(container: Container) -> None:
    job_id = _seed_job(container)
    with pytest.raises(JobHunterError):
        container.tracking_service.set_status(job_id, "BOGUS")


# -- recruiter notes --------------------------------------------------------
def test_recruiter_notes_timeline(container: Container) -> None:
    job_id = _seed_job(container)
    ts = container.tracking_service
    ts.add_note(job_id, "Recruiter Sara called, asked about notice period.",
                kind="RECRUITER_CALL", author="Sara")
    ts.add_note(job_id, "Sent updated CV by email.", kind="EMAIL")
    notes = container.application_repo.list_notes(job_id)
    assert len(notes) == 2
    assert notes[0]["kind"] == "RECRUITER_CALL"
    assert notes[0]["author"] == "Sara"


# -- recruiter FTS search ---------------------------------------------------
def test_recruiter_fts_search_finds_by_company_and_role(container: Container) -> None:
    j1 = _seed_job(container, title="Senior QA Engineer", company="Tamara",
                   url="https://x/1")
    _seed_job(container, title="Backend Developer", company="Lean",
              location="Riyadh", url="https://x/2")
    container.tracking_service.mark_applied(j1, cv_used="cv_fintech_qa.pdf")
    container.tracking_service.add_note(j1, "Great call with the hiring manager.",
                                        kind="RECRUITER_CALL")

    by_company = container.recruiter_service.search("Tamara")
    assert any(h["id"] == j1 for h in by_company)
    hit = next(h for h in by_company if h["id"] == j1)
    assert hit["status"] == "APPLIED"
    assert hit["note_count"] == 1

    by_role = container.recruiter_service.search("QA engineer")
    assert any(h["id"] == j1 for h in by_role)

    # Detail returns full context.
    detail = container.recruiter_service.detail(j1)
    assert detail["job"]["company"] == "Tamara"
    assert detail["application"].status == "APPLIED"
    assert len(detail["notes"]) == 1


def test_recruiter_search_handles_empty_and_garbage(container: Container) -> None:
    _seed_job(container)
    assert container.recruiter_service.search("") == []
    # Punctuation-only / FTS operators must not raise.
    assert isinstance(container.recruiter_service.search('"); DROP'), list)
