"""TrackingService — application status lifecycle + recruiter notes.

Thin orchestration over ApplicationRepository: validates status values, emits
events, and exposes a consolidated application detail for the UI / recruiter
mode. V1 never auto-submits — these are user-initiated tracking actions.
"""

from __future__ import annotations

import logging

from jobhunterai.core.events import EventBus
from jobhunterai.core.exceptions import JobHunterError
from jobhunterai.data.repositories.application_repo import ApplicationRepository
from jobhunterai.domain.enums import ApplicationStatus

logger = logging.getLogger(__name__)


class TrackingService:
    def __init__(self, app_repo: ApplicationRepository, event_bus: EventBus) -> None:
        self._apps = app_repo
        self._bus = event_bus

    @staticmethod
    def _parse_status(value: str) -> ApplicationStatus:
        try:
            return ApplicationStatus(value.strip().upper())
        except ValueError as exc:
            valid = ", ".join(s.value for s in ApplicationStatus)
            raise JobHunterError(f"Invalid status '{value}'. Valid: {valid}") from exc

    def set_status(self, job_id: int, status: str, *, note: str | None = None,
                   rejection_reason: str | None = None, cv_used: str | None = None):
        st = self._parse_status(status)
        view = self._apps.set_status(
            job_id, st, note=note, rejection_reason=rejection_reason, cv_used=cv_used
        )
        self._bus.status(f"Job {job_id} -> {st.value}", job_id=job_id, status=st.value)
        return view

    def mark_applied(self, job_id: int, *, cv_used: str | None = None, note: str | None = None):
        return self.set_status(job_id, ApplicationStatus.APPLIED.value, note=note, cv_used=cv_used)

    def mark_rejected(self, job_id: int, *, reason: str | None = None):
        return self.set_status(job_id, ApplicationStatus.REJECTED.value, rejection_reason=reason)

    def add_note(self, job_id: int, body: str, *, kind: str = "GENERAL",
                 author: str | None = None) -> int:
        note_id = self._apps.add_note(job_id, body, kind=kind, author=author)
        self._bus.log(f"Note added to job {job_id} ({kind})")
        return note_id

    def detail(self, job_id: int) -> dict:
        return {
            "application": self._apps.get_by_job(job_id),
            "history": self._apps.history(job_id),
            "notes": self._apps.list_notes(job_id),
        }

    def list_by_status(self, status: str | None = None) -> list[dict]:
        st = self._parse_status(status) if status else None
        return self._apps.list_by_status(st)
