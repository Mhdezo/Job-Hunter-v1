"""SourceRepository — read enabled sources and update their run status."""

from __future__ import annotations

from datetime import datetime, timezone

from jobhunterai.data.db import Database
from jobhunterai.domain.config_models import SourceRecord


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SourceRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def list_enabled(self) -> list[SourceRecord]:
        """Enabled sources, highest priority first."""
        rows = self._db.query(
            "SELECT name, base_url, search_url, priority, country, enabled "
            "FROM sources WHERE enabled=1 ORDER BY priority DESC, name"
        )
        return [
            SourceRecord(
                name=r["name"], base_url=r["base_url"], search_url=r["search_url"],
                priority=r["priority"], country=r["country"], enabled=bool(r["enabled"]),
            )
            for r in rows
        ]

    def mark_ok(self, name: str) -> None:
        self._db.conn.execute(
            "UPDATE sources SET status='OK', last_run_at=?, last_error=NULL WHERE name=?",
            (_now(), name),
        )

    def mark_failed(self, name: str, status: str, error: str) -> None:
        """status is 'BLOCKED' or 'FAILED'."""
        self._db.conn.execute(
            "UPDATE sources SET status=?, last_run_at=?, last_error=? WHERE name=?",
            (status, _now(), error[:500], name),
        )
