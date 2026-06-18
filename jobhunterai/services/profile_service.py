"""ProfileService — assembles a ProfileBundle (matching context) from DB + files.

Combines the active search profile, the full skills cache (all provenances),
the knowledge base and CV text into the single ``ProfileBundle`` the matcher
consumes. CV/knowledge are loaded lazily and cached for the lifetime of the
service so repeated matches in one run don't re-parse files.
"""

from __future__ import annotations

import json
import logging

from jobhunterai.core.exceptions import ConfigError
from jobhunterai.data.db import Database
from jobhunterai.domain.config_models import ProfileRecord
from jobhunterai.domain.models import ProfileBundle, SkillView
from jobhunterai.infra.file_store import FileStore

logger = logging.getLogger(__name__)


def _json_list(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        data = json.loads(value)
        return [str(x) for x in data] if isinstance(data, list) else []
    except (ValueError, TypeError):
        return []


class ProfileService:
    def __init__(self, db: Database, file_store: FileStore) -> None:
        self._db = db
        self._file_store = file_store
        self._cv_texts: dict[str, str] | None = None
        self._knowledge: str | None = None

    # -- profile records ----------------------------------------------------
    def get_active_profile_record(self) -> ProfileRecord:
        row = self._db.query_one(
            "SELECT * FROM search_profiles WHERE is_active=1 AND enabled=1 LIMIT 1"
        )
        if row is None:
            raise ConfigError("No active, enabled search profile found.")
        return self._row_to_profile(row)

    def get_profile_record(self, name: str) -> ProfileRecord:
        row = self._db.query_one("SELECT * FROM search_profiles WHERE name=?", (name,))
        if row is None:
            raise ConfigError(f"Search profile not found: {name}")
        return self._row_to_profile(row)

    @staticmethod
    def _row_to_profile(row) -> ProfileRecord:
        return ProfileRecord(
            name=row["name"],
            job_titles=_json_list(row["job_titles"]),
            locations=_json_list(row["locations"]),
            exclude_keywords=_json_list(row["exclude_keywords"]),
            minimum_score=row["minimum_score"],
            enabled=bool(row["enabled"]),
        )

    # -- skills + files -----------------------------------------------------
    def _load_skills(self) -> list[SkillView]:
        rows = self._db.query(
            "SELECT skill, level, years, source FROM skills ORDER BY skill"
        )
        return [
            SkillView(name=r["skill"], level=r["level"], years=r["years"], source=r["source"])
            for r in rows
        ]

    def _cached_cv_texts(self) -> dict[str, str]:
        if self._cv_texts is None:
            self._cv_texts = self._file_store.load_cv_texts()
        return self._cv_texts

    def _cached_knowledge(self) -> str:
        if self._knowledge is None:
            self._knowledge = self._file_store.load_knowledge_text()
        return self._knowledge

    def invalidate_cache(self) -> None:
        """Drop cached CV/knowledge text (call after files change / hot reload)."""
        self._cv_texts = None
        self._knowledge = None

    # -- bundle -------------------------------------------------------------
    def build_bundle(self, profile_name: str | None = None) -> ProfileBundle:
        profile = (
            self.get_profile_record(profile_name)
            if profile_name
            else self.get_active_profile_record()
        )
        bundle = ProfileBundle(
            profile=profile,
            skills=self._load_skills(),
            knowledge_text=self._cached_knowledge(),
            cv_texts=self._cached_cv_texts(),
        )
        logger.info(
            "Built ProfileBundle '%s': %d skills, %d CV file(s), %d known terms",
            profile.name, len(bundle.skills), len(bundle.cv_texts), len(bundle.candidate_terms),
        )
        return bundle
