"""RecruiterSearchService — near-instant recruiter-call lookup via SQLite FTS5.

When a recruiter calls about a role, search by company / position / keyword and
get the full picture instantly: the job, match score, application status, CV
used, and the notes timeline. Backed by the ``jobs_fts`` virtual table (bm25
ranking), joined to applications/match_results/notes via scalar subqueries.
"""

from __future__ import annotations

import logging
import re

from jobhunterai.data.db import Database
from jobhunterai.data.repositories.application_repo import ApplicationRepository

logger = logging.getLogger(__name__)


def _fts_query(text: str) -> str:
    """Build a safe FTS5 MATCH expression: prefix-match each word token (AND)."""
    tokens = re.findall(r"\w+", text, flags=re.UNICODE)
    if not tokens:
        return '""'
    return " ".join(f'"{t}"*' for t in tokens)


class RecruiterSearchService:
    def __init__(self, db: Database, app_repo: ApplicationRepository) -> None:
        self._db = db
        self._apps = app_repo

    def search(self, query: str, limit: int = 15) -> list[dict]:
        rows = self._db.query(
            """
            SELECT j.id, j.title, j.company, j.location, j.url,
                   (SELECT MAX(score) FROM match_results mr WHERE mr.job_id=j.id)   AS score,
                   (SELECT priority FROM match_results mr WHERE mr.job_id=j.id
                        ORDER BY score DESC LIMIT 1)                                AS priority,
                   (SELECT status FROM applications ap WHERE ap.job_id=j.id)        AS status,
                   (SELECT cv_used FROM applications ap WHERE ap.job_id=j.id)       AS cv_used,
                   (SELECT COUNT(*) FROM application_notes n
                        JOIN applications ap ON ap.id=n.application_id
                        WHERE ap.job_id=j.id)                                       AS note_count
            FROM jobs_fts f
            JOIN jobs j ON j.id = f.rowid
            WHERE jobs_fts MATCH ?
            ORDER BY bm25(jobs_fts)
            LIMIT ?
            """,
            (_fts_query(query), limit),
        )
        return [dict(r) for r in rows]

    def detail(self, job_id: int) -> dict:
        """Full recruiter-call context for one job."""
        job = self._db.query_one(
            "SELECT id, title, company, location, url, description, posting_date, contact_email "
            "FROM jobs WHERE id=?", (job_id,)
        )
        if job is None:
            return {}
        match = self._db.query_one(
            "SELECT score, priority, confidence, strengths, weaknesses, missing_skills, "
            "recommendations, cv_suggested FROM match_results WHERE job_id=? "
            "ORDER BY score DESC LIMIT 1", (job_id,)
        )
        return {
            "job": dict(job),
            "match": dict(match) if match else None,
            "application": self._apps.get_by_job(job_id),
            "notes": self._apps.list_notes(job_id),
            "history": self._apps.history(job_id),
        }
