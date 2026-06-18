"""ApplicationRepository — application status, history, and recruiter notes.

An ``applications`` row is created lazily the first time a job is acted on
(default status FOUND). Every status change is appended to
``application_history`` (with optional rejection_reason on the REJECTED
transition), and free-form recruiter/interaction notes go to
``application_notes`` (append-only timeline).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from jobhunterai.core.exceptions import JobHunterError
from jobhunterai.data.db import Database
from jobhunterai.domain.enums import ApplicationStatus

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class ApplicationView:
    id: int
    job_id: int
    status: str
    cv_used: str | None
    notes: str | None
    rejection_reason: str | None
    applied_at: str | None
    updated_at: str


class ApplicationRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    # -- lookup / create ----------------------------------------------------
    def get_by_job(self, job_id: int) -> ApplicationView | None:
        row = self._db.query_one("SELECT * FROM applications WHERE job_id=?", (job_id,))
        return self._to_view(row) if row else None

    def ensure_for_job(self, job_id: int) -> ApplicationView:
        existing = self.get_by_job(job_id)
        if existing:
            return existing
        if self._db.query_one("SELECT 1 FROM jobs WHERE id=?", (job_id,)) is None:
            raise JobHunterError(f"No job with id {job_id}")
        now = _now()
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO applications (job_id, status, updated_at) VALUES (?, 'FOUND', ?)",
                (job_id, now),
            )
            conn.execute(
                "INSERT INTO application_history (application_id, from_status, to_status, "
                "note, changed_at) VALUES (?, NULL, 'FOUND', 'created', ?)",
                (cur.lastrowid, now),
            )
        view = self.get_by_job(job_id)
        assert view is not None
        return view

    # -- status transitions -------------------------------------------------
    def set_status(
        self,
        job_id: int,
        new_status: ApplicationStatus,
        *,
        note: str | None = None,
        rejection_reason: str | None = None,
        cv_used: str | None = None,
    ) -> ApplicationView:
        app = self.ensure_for_job(job_id)
        now = _now()
        applied_at = now if new_status == ApplicationStatus.APPLIED else app.applied_at
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE applications SET status=?, rejection_reason=COALESCE(?, rejection_reason), "
                "cv_used=COALESCE(?, cv_used), applied_at=?, updated_at=? WHERE id=?",
                (new_status.value, rejection_reason, cv_used, applied_at, now, app.id),
            )
            conn.execute(
                "INSERT INTO application_history (application_id, from_status, to_status, "
                "note, rejection_reason, changed_at) VALUES (?, ?, ?, ?, ?, ?)",
                (app.id, app.status, new_status.value, note, rejection_reason, now),
            )
        logger.info("Job %s: %s -> %s", job_id, app.status, new_status.value)
        view = self.get_by_job(job_id)
        assert view is not None
        return view

    # -- recruiter / interaction notes -------------------------------------
    def add_note(self, job_id: int, body: str, *, kind: str = "GENERAL",
                 author: str | None = None) -> int:
        app = self.ensure_for_job(job_id)
        now = _now()
        cur = self._db.conn.execute(
            "INSERT INTO application_notes (application_id, kind, author, body, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (app.id, kind.upper(), author, body, now),
        )
        return int(cur.lastrowid)

    def list_notes(self, job_id: int) -> list[dict]:
        app = self.get_by_job(job_id)
        if not app:
            return []
        rows = self._db.query(
            "SELECT kind, author, body, created_at FROM application_notes "
            "WHERE application_id=? ORDER BY created_at",
            (app.id,),
        )
        return [dict(r) for r in rows]

    def history(self, job_id: int) -> list[dict]:
        app = self.get_by_job(job_id)
        if not app:
            return []
        rows = self._db.query(
            "SELECT from_status, to_status, note, rejection_reason, changed_at "
            "FROM application_history WHERE application_id=? ORDER BY changed_at",
            (app.id,),
        )
        return [dict(r) for r in rows]

    def list_by_status(self, status: ApplicationStatus | None = None) -> list[dict]:
        sql = (
            "SELECT a.job_id, a.status, a.rejection_reason, a.updated_at, "
            "j.title, j.company, j.location FROM applications a "
            "JOIN jobs j ON j.id=a.job_id "
        )
        params: tuple = ()
        if status is not None:
            sql += "WHERE a.status=? "
            params = (status.value,)
        sql += "ORDER BY a.updated_at DESC"
        return [dict(r) for r in self._db.query(sql, params)]

    @staticmethod
    def _to_view(row) -> ApplicationView:
        return ApplicationView(
            id=row["id"], job_id=row["job_id"], status=row["status"],
            cv_used=row["cv_used"], notes=row["notes"],
            rejection_reason=row["rejection_reason"], applied_at=row["applied_at"],
            updated_at=row["updated_at"],
        )
