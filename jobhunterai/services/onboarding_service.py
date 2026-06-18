"""OnboardingService — read the user's CV and suggest skills/titles to add.

Scans the parsed CV text for recognized skills/tools/certifications, compares
against the current skills inventory, and reports what's in the CV but missing
from skills.csv. ``apply()`` appends the missing ones (CSV) and re-syncs — so the
matcher and reports reflect the CV. Designed so the UI can later show a
confirm/add step.
"""

from __future__ import annotations

import csv
import logging
import os

from jobhunterai.domain.config_models import normalize
from jobhunterai.domain.vocab import scan_terms, term_kind
from jobhunterai.services.config_service import ConfigService
from jobhunterai.services.profile_service import ProfileService
from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)


class OnboardingService:
    def __init__(self, config: AppConfig, profile_service: ProfileService,
                 config_service: ConfigService) -> None:
        self._config = config
        self._profiles = profile_service
        self._config_service = config_service

    def analyze(self) -> dict:
        bundle = self._profiles.build_bundle()
        cv_text = "\n".join(bundle.cv_texts.values())
        if not cv_text.strip():
            return {"cv_files": [], "detected": [], "missing": []}
        detected = sorted(scan_terms(cv_text).keys())
        existing = bundle.skill_norms
        missing = [t for t in detected if normalize(t) not in existing]
        return {
            "cv_files": list(bundle.cv_texts),
            "detected": detected,
            "missing": missing,
        }

    def apply(self, missing: list[str]) -> int:
        """Append the given skills to skills.csv and re-sync. Returns count added."""
        if not missing:
            return 0
        path = self._config.skills_path
        # Read existing rows to preserve them.
        rows: list[list[str]] = []
        header = ["Skill", "Category", "Level", "Years", "Last Used"]
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as fh:
                reader = csv.reader(fh)
                existing = list(reader)
            if existing:
                header = existing[0]
                rows = existing[1:]
        for term in missing:
            rows.append([term, term_kind(term).value.title(), "From CV", "", ""])
        tmp = path.with_suffix(".csv.tmp")
        with tmp.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            w.writerows(rows)
        os.replace(tmp, path)
        self._config_service.sync_all()
        self._profiles.invalidate_cache()
        logger.info("Onboarding added %d skill(s) from CV", len(missing))
        return len(missing)
