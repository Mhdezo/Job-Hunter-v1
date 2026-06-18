"""DiscoveryService — runs the DiscoveryPipeline for the active profile.

Owns browser lifecycle for a run (start before, close after) and can dispatch
the run to the background Worker so the UI stays responsive. Progress/status is
emitted via the EventBus by the pipeline.
"""

from __future__ import annotations

import logging
from concurrent.futures import Future

from jobhunterai.core.events import EventBus
from jobhunterai.core.exceptions import ConfigError
from jobhunterai.core.worker import Worker
from jobhunterai.data.db import Database
from jobhunterai.domain.pipeline import DiscoveryPipeline, RunSummary
from jobhunterai.scrapers import resolve_scraper
from jobhunterai.scrapers.browser import PlaywrightBrowser
from jobhunterai.services.matching_service import MatchingService
from jobhunterai.services.profile_service import ProfileService

logger = logging.getLogger(__name__)


class DiscoveryService:
    def __init__(
        self,
        db: Database,
        source_repo,
        job_repo,
        matching_service: MatchingService,
        profile_service: ProfileService,
        browser: PlaywrightBrowser,
        event_bus: EventBus,
        worker: Worker,
        notification_service=None,
    ) -> None:
        self._db = db
        self._source_repo = source_repo
        self._job_repo = job_repo
        self._matching = matching_service
        self._profiles = profile_service
        self._browser = browser
        self._bus = event_bus
        self._worker = worker
        self._notify = notification_service

    def _resolve_active_profile_id(self) -> tuple[object, int]:
        row = self._db.query_one(
            "SELECT id FROM search_profiles WHERE is_active=1 AND enabled=1 LIMIT 1"
        )
        if row is None:
            raise ConfigError("No active, enabled search profile to run discovery for.")
        profile = self._profiles.get_active_profile_record()
        return profile, int(row["id"])

    def run_now(self, only: set[str] | None = None) -> RunSummary:
        """Run discovery synchronously. ``only`` limits to named sources."""
        profile, profile_id = self._resolve_active_profile_id()
        pipeline = DiscoveryPipeline(
            source_repo=self._source_repo,
            job_repo=self._job_repo,
            matching_service=self._matching,
            profile_service=self._profiles,
            resolve_scraper=resolve_scraper,
            browser=self._browser,
            event_bus=self._bus,
        )
        try:
            summary = pipeline.run(profile, profile_id, only=only)
            self._maybe_notify(summary)
            return summary
        finally:
            self._browser.close()

    def _maybe_notify(self, summary) -> None:
        """Alert configured channels about new strong matches from this run."""
        if self._notify is None or not self._notify.is_enabled():
            return
        threshold = self._notify.min_score()
        hits = [j for j in summary.notable_jobs if j["score"] >= threshold]
        if not hits:
            return
        hits.sort(key=lambda j: j["score"], reverse=True)
        lines = [f"🔔 {len(hits)} new match(es) ≥ {threshold} for your QA search:\n"]
        for j in hits[:10]:
            lines.append(f"• #{j.get('job_id', '?')} [{j['score']}/{j['priority']}] {j['title']} — "
                         f"{j['company'] or '?'}\n  {j['url']}")
        lines.append("\nReview in the app:  jobhunterai jobs   (find by the # id)")
        try:
            self._notify.notify("JobHunterAI: new matches", "\n".join(lines))
        except Exception:
            logger.exception("Notification dispatch failed")

    def run_in_background(self) -> Future:
        """Dispatch a discovery run to the single worker thread."""
        return self._worker.submit(self.run_now)

    def add_manual_job(self, *, title: str, description: str, company: str | None = None,
                       location: str | None = None, url: str | None = None) -> tuple[int, object]:
        """Add a job the user found by hand (e.g. on LinkedIn/Bayt) and score it.

        Sidesteps anti-bot entirely — the job gets the same matching, tracking,
        cover-letter and interview-prep tooling as a discovered one.
        """
        import hashlib
        from datetime import datetime

        from jobhunterai.domain.enums import DateStatus
        from jobhunterai.domain.models import NormalizedJob

        if not url:
            seed = f"{title}|{company}|{datetime.utcnow().isoformat()}"
            url = "manual://" + hashlib.md5(seed.encode()).hexdigest()[:12]  # noqa: S324
        profile, profile_id = self._resolve_active_profile_id()
        bundle = self._profiles.build_bundle(profile.name)
        job = NormalizedJob(
            url=url, source_name="manual", title=(title or "(untitled)").strip(),
            company=company, location=location, description=description or "",
            date_status=DateStatus.UNKNOWN,
        )
        res = self._job_repo.upsert_by_url(job, profile_id, age_days=None)
        result = self._matching.match_and_store(job, res.job_id, profile_id, bundle)
        self._job_repo.mark_processed(res.job_id)
        return res.job_id, result
