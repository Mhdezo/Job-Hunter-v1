"""ConfigService — syncs the xlsx config (source of truth) into the DB cache.

Sync policy (idempotent, safe to run on every load / hot-reload):
  * sources           : upsert by name; rows absent from the file are removed.
                        Runtime fields (status/last_run_at/last_error) preserved.
  * search_profiles   : upsert by name; ``is_active`` preserved. If nothing is
                        active afterwards, the first enabled profile is activated.
  * skills            : the ``inventory`` provenance is fully replaced from file;
                        ``confirmed`` skills (added via interactive validation)
                        are left untouched.
  * question_bank     : replaced wholesale from answers.xlsx.

All writes happen inside one transaction so a bad reload never leaves a partial
state.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from jobhunterai.data.db import Database
from jobhunterai.domain.config_models import ConfigBundle, normalize
from jobhunterai.infra.config_store import ConfigStore

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConfigService:
    def __init__(self, store: ConfigStore, db: Database) -> None:
        self._store = store
        self._db = db

    # -- loading ------------------------------------------------------------
    def sync_all(self) -> dict[str, int]:
        """Load all workbooks and sync them into the DB. Returns counts."""
        bundle = self._store.load_all()
        with self._db.transaction() as conn:
            self._sync_sources(conn, bundle)
            self._sync_profiles(conn, bundle)
            self._sync_skills(conn, bundle)
            self._sync_answers(conn, bundle)
        summary = {
            "sources": len(bundle.sources),
            "profiles": len(bundle.profiles),
            "skills": len(bundle.skills),
            "answers": len(bundle.answers),
        }
        logger.info("Config synced to DB: %s", summary)
        return summary

    # -- per-table sync -----------------------------------------------------
    @staticmethod
    def _sync_sources(conn, bundle: ConfigBundle) -> None:
        names = [s.name for s in bundle.sources]
        for s in bundle.sources:
            conn.execute(
                """
                INSERT INTO sources (name, base_url, search_url, priority, country, enabled)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    base_url=excluded.base_url,
                    search_url=excluded.search_url,
                    priority=excluded.priority,
                    country=excluded.country,
                    enabled=excluded.enabled
                """,
                (s.name, s.base_url, s.search_url, s.priority, s.country, int(s.enabled)),
            )
        # Remove sources no longer present in the file.
        if names:
            placeholders = ",".join("?" * len(names))
            conn.execute(f"DELETE FROM sources WHERE name NOT IN ({placeholders})", tuple(names))
        else:
            conn.execute("DELETE FROM sources")

    @staticmethod
    def _sync_profiles(conn, bundle: ConfigBundle) -> None:
        names = [p.name for p in bundle.profiles]
        for p in bundle.profiles:
            conn.execute(
                """
                INSERT INTO search_profiles
                    (name, job_titles, locations, exclude_keywords, minimum_score, enabled)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    job_titles=excluded.job_titles,
                    locations=excluded.locations,
                    exclude_keywords=excluded.exclude_keywords,
                    minimum_score=excluded.minimum_score,
                    enabled=excluded.enabled
                """,
                (
                    p.name,
                    json.dumps(p.job_titles),
                    json.dumps(p.locations),
                    json.dumps(p.exclude_keywords),
                    p.minimum_score,
                    int(p.enabled),
                ),
            )
        if names:
            placeholders = ",".join("?" * len(names))
            conn.execute(
                f"DELETE FROM search_profiles WHERE name NOT IN ({placeholders})", tuple(names)
            )
        else:
            conn.execute("DELETE FROM search_profiles")

        # Ensure exactly-one active rule has a sensible default in V1.
        active = conn.execute(
            "SELECT COUNT(*) AS n FROM search_profiles WHERE is_active=1 AND enabled=1"
        ).fetchone()["n"]
        if active == 0:
            row = conn.execute(
                "SELECT id FROM search_profiles WHERE enabled=1 ORDER BY id LIMIT 1"
            ).fetchone()
            if row is not None:
                conn.execute("UPDATE search_profiles SET is_active=0")
                conn.execute("UPDATE search_profiles SET is_active=1 WHERE id=?", (row["id"],))

    @staticmethod
    def _sync_skills(conn, bundle: ConfigBundle) -> None:
        # Replace inventory provenance only; keep confirmed/cv/knowledge rows.
        conn.execute("DELETE FROM skills WHERE source='inventory'")
        for s in bundle.skills:
            conn.execute(
                """
                INSERT INTO skills (skill, skill_norm, category, level, years, last_used, source)
                VALUES (?, ?, ?, ?, ?, ?, 'inventory')
                ON CONFLICT(skill_norm, source) DO UPDATE SET
                    skill=excluded.skill, category=excluded.category,
                    level=excluded.level, years=excluded.years, last_used=excluded.last_used
                """,
                (s.skill, normalize(s.skill), s.category, s.level, s.years, s.last_used),
            )

    @staticmethod
    def _sync_answers(conn, bundle: ConfigBundle) -> None:
        conn.execute("DELETE FROM question_bank")
        for a in bundle.answers:
            conn.execute(
                "INSERT INTO question_bank (pattern, answer) VALUES (?, ?)",
                (a.pattern, a.answer),
            )

    # -- active profile helpers --------------------------------------------
    def get_active_profile(self) -> dict | None:
        row = self._db.query_one(
            "SELECT * FROM search_profiles WHERE is_active=1 AND enabled=1 LIMIT 1"
        )
        return dict(row) if row else None

    def set_active_profile(self, name: str) -> None:
        with self._db.transaction() as conn:
            conn.execute("UPDATE search_profiles SET is_active=0")
            conn.execute("UPDATE search_profiles SET is_active=1 WHERE name=?", (name,))
