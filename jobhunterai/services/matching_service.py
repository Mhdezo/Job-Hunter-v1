"""MatchingService — runs the active matcher and (optionally) persists results.

``evaluate`` is pure (no DB writes) and used by the offline ``match`` CLI and by
tests. ``match_and_store`` is used by the discovery pipeline (Phase 3): it
persists the MatchResult and updates market demand statistics that feed the CV
Gap Analysis report.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from jobhunterai.data.db import Database
from jobhunterai.domain.models import MatchResult, NormalizedJob, ProfileBundle
from jobhunterai.matchers.base import AbstractMatcher
from jobhunterai.services.profile_service import ProfileService

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class MatchingService:
    def __init__(
        self,
        db: Database,
        profile_service: ProfileService,
        matcher: AbstractMatcher,
    ) -> None:
        self._db = db
        self._profiles = profile_service
        self._matcher = matcher

    @property
    def matcher_name(self) -> str:
        return self._matcher.name

    # -- pure evaluation ----------------------------------------------------
    def evaluate(self, job: NormalizedJob, bundle: ProfileBundle) -> MatchResult:
        return self._matcher.match(job, bundle)

    def evaluate_against_active(self, job: NormalizedJob) -> tuple[MatchResult, ProfileBundle]:
        bundle = self._profiles.build_bundle()
        return self.evaluate(job, bundle), bundle

    # -- persistence (Phase 3 discovery pipeline) ---------------------------
    def match_and_store(
        self, job: NormalizedJob, job_id: int, profile_id: int, bundle: ProfileBundle
    ) -> MatchResult:
        result = self.evaluate(job, bundle)
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO match_results
                    (job_id, profile_id, matcher_name, score, priority, confidence,
                     strengths, weaknesses, missing_skills, recommendations,
                     cv_suggested, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id, profile_id, matcher_name) DO UPDATE SET
                    score=excluded.score, priority=excluded.priority,
                    confidence=excluded.confidence, strengths=excluded.strengths,
                    weaknesses=excluded.weaknesses, missing_skills=excluded.missing_skills,
                    recommendations=excluded.recommendations,
                    cv_suggested=excluded.cv_suggested, created_at=excluded.created_at
                """,
                (
                    job_id, profile_id, result.matcher_name, result.score,
                    result.priority.value, result.confidence.value,
                    json.dumps(result.strengths), json.dumps(result.weaknesses),
                    json.dumps(result.missing_skills), json.dumps(result.recommendations),
                    result.cv_suggested, _now(),
                ),
            )
            self._update_demand(conn, result, bundle)
        return result

    @staticmethod
    def _update_demand(conn, result: MatchResult, bundle: ProfileBundle) -> None:
        """Increment demand counters per required/preferred term, tagged by kind
        (SKILL / TOOL / CERTIFICATION) so the CV Gap report can break them out."""
        from jobhunterai.domain.config_models import normalize
        from jobhunterai.domain.vocab import term_kind

        required = result.breakdown.get("required_terms", [])
        preferred = result.breakdown.get("preferred_terms", [])
        for term in set(required) | set(preferred):
            missing = 0 if bundle.has_term(term) else 1
            conn.execute(
                """
                INSERT INTO demand_stats (term_norm, term_display, kind, demand_count,
                                          missing_count, last_seen)
                VALUES (?, ?, ?, 1, ?, ?)
                ON CONFLICT(term_norm, kind) DO UPDATE SET
                    demand_count = demand_count + 1,
                    missing_count = missing_count + ?,
                    term_display = excluded.term_display,
                    last_seen = excluded.last_seen
                """,
                (normalize(term), term, term_kind(term).value, missing, _now(), missing),
            )
