"""JobRepository — URL-deduplicated job storage with first/last-seen tracking.

Dedup primary key is the job URL. On re-discovery we only touch ``last_seen``
and never reprocess. The ``processed`` flag (set after matching) is what stops
unknown-date jobs from being reprocessed on every run.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from jobhunterai.data.db import Database
from jobhunterai.domain.models import NormalizedJob

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class UpsertResult:
    job_id: int
    is_new: bool
    already_processed: bool


class JobRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def upsert_by_url(
        self, job: NormalizedJob, profile_id: int | None, age_days: int | None
    ) -> UpsertResult:
        """Insert a new job or touch last_seen on an existing one (dedup by URL)."""
        now = _now()
        existing = self._db.query_one(
            "SELECT id, processed FROM jobs WHERE url=?", (job.url,)
        )
        if existing is not None:
            self._db.conn.execute(
                "UPDATE jobs SET last_seen=? WHERE id=?", (now, existing["id"])
            )
            return UpsertResult(
                job_id=existing["id"],
                is_new=False,
                already_processed=bool(existing["processed"]),
            )

        from jobhunterai.domain.config_models import normalize
        from jobhunterai.scrapers.util import extract_emails

        emails = extract_emails(job.description)
        contact_email = emails[0] if emails else None
        # Cross-source dedupe key: same role from different sources collapses here.
        dedup_key = f"{normalize(job.title or '')}|{normalize(job.company or '')}"
        cur = self._db.conn.execute(
            """
            INSERT INTO jobs
                (url, source_id, source_name, company, title, location, description,
                 raw_html, posting_date, date_status, age_days, first_seen, last_seen,
                 profile_id, processed, contact_email, dedup_key)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                job.url, None, job.source_name, job.company, job.title, job.location,
                job.description, job.raw_html,
                job.posting_date.isoformat() if job.posting_date else None,
                job.date_status.value, age_days, now, now, profile_id, contact_email, dedup_key,
            ),
        )
        return UpsertResult(job_id=int(cur.lastrowid), is_new=True, already_processed=False)

    def mark_processed(self, job_id: int) -> None:
        self._db.conn.execute("UPDATE jobs SET processed=1 WHERE id=?", (job_id,))

    def get(self, job_id: int):
        return self._db.query_one("SELECT * FROM jobs WHERE id=?", (job_id,))

    def count(self) -> int:
        return self._db.query_one("SELECT COUNT(*) n FROM jobs")["n"]
