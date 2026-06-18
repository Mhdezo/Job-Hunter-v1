"""DiscoveryPipeline — the sequential discover → filter → dedup → match flow.

Collaborators are injected (repos, matching, age filter, a scraper-resolver
callable, the browser, the event bus) so this orchestration core stays decoupled
from concrete scrapers and even from Playwright.

Failure isolation is the central guarantee: any single source raising — block
wall, timeout, parse error, anything — is logged, marks that source
BLOCKED/FAILED, and the loop CONTINUES with the next source. The pipeline never
aborts globally.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from jobhunterai.core.events import EventBus
from jobhunterai.core.exceptions import BlockedError, ScraperError
from jobhunterai.domain.age_filter import AgeDecision, AgeFilter
from jobhunterai.domain.config_models import ProfileRecord, SourceRecord
from jobhunterai.domain.enums import Priority
from jobhunterai.domain.relevance import is_relevant

logger = logging.getLogger(__name__)


@dataclass
class RunSummary:
    sources_total: int = 0
    sources_ok: int = 0
    sources_failed: int = 0
    jobs_found_new: int = 0
    jobs_seen_again: int = 0
    jobs_matched: int = 0
    jobs_skipped_old: int = 0
    jobs_filtered: int = 0
    high_priority: int = 0
    errors: list[str] = field(default_factory=list)
    notable_jobs: list[dict] = field(default_factory=list)  # NEW jobs scoring >= 80

    def as_dict(self) -> dict:
        return {
            "sources_total": self.sources_total,
            "sources_ok": self.sources_ok,
            "sources_failed": self.sources_failed,
            "jobs_found_new": self.jobs_found_new,
            "jobs_seen_again": self.jobs_seen_again,
            "jobs_matched": self.jobs_matched,
            "jobs_skipped_old": self.jobs_skipped_old,
            "jobs_filtered": self.jobs_filtered,
            "high_priority": self.high_priority,
        }


class DiscoveryPipeline:
    def __init__(
        self,
        source_repo,
        job_repo,
        matching_service,
        profile_service,
        resolve_scraper: Callable,
        browser,
        event_bus: EventBus,
        age_filter: AgeFilter | None = None,
    ) -> None:
        self._sources = source_repo
        self._jobs = job_repo
        self._matching = matching_service
        self._profiles = profile_service
        self._resolve_scraper = resolve_scraper
        self._browser = browser
        self._bus = event_bus
        self._age = age_filter or AgeFilter()

    def run(self, profile: ProfileRecord, profile_id: int,
            only: set[str] | None = None) -> RunSummary:
        summary = RunSummary()
        bundle = self._profiles.build_bundle(profile.name)
        sources = self._sources.list_enabled()
        if only:
            lower = {s.lower() for s in only}
            sources = [s for s in sources if s.name.lower() in lower]
        summary.sources_total = len(sources)
        self._bus.status(f"Discovery started: {len(sources)} source(s)", profile=profile.name)

        for source in sources:
            try:
                self._run_source(source, profile, profile_id, bundle, summary)
                self._sources.mark_ok(source.name)
                summary.sources_ok += 1
            except BlockedError as exc:
                self._handle_source_failure(source, "BLOCKED", exc, summary)
            except ScraperError as exc:
                self._handle_source_failure(source, "FAILED", exc, summary)
            except Exception as exc:  # never let one source abort the pipeline
                logger.exception("[%s] unexpected source failure", source.name)
                self._handle_source_failure(source, "FAILED", exc, summary)

        self._bus.status("Discovery finished", **summary.as_dict())
        logger.info("Discovery summary: %s", summary.as_dict())
        return summary

    def _run_source(self, source: SourceRecord, profile, profile_id, bundle, summary) -> None:
        scraper = self._resolve_scraper(source, self._browser)
        self._bus.log(f"Scraping source: {source.name}")
        for job in scraper.iter_jobs(profile):
            ok, reason = is_relevant(job, profile)
            if not ok:
                summary.jobs_filtered += 1
                logger.debug("Filtered '%s' (%s): %s", job.title, source.name, reason)
                continue
            age = self._age.evaluate(job)
            if age.decision == AgeDecision.SKIP_OLD:
                summary.jobs_skipped_old += 1
                continue

            res = self._jobs.upsert_by_url(job, profile_id, age.age_days)
            if res.is_new:
                summary.jobs_found_new += 1
            else:
                summary.jobs_seen_again += 1
                if res.already_processed:
                    continue  # dedup: never reprocess

            result = self._matching.match_and_store(job, res.job_id, profile_id, bundle)
            self._jobs.mark_processed(res.job_id)
            summary.jobs_matched += 1
            if result.priority == Priority.HIGH:
                summary.high_priority += 1
                self._bus.log(f"HIGH: {result.score} — {job.title} @ {job.company or '?'}")
            if res.is_new and result.score >= 80:
                summary.notable_jobs.append({
                    "job_id": res.job_id, "title": job.title, "company": job.company,
                    "score": result.score, "priority": result.priority.value, "url": job.url,
                })

    def _handle_source_failure(self, source, status: str, exc: Exception, summary) -> None:
        msg = f"{source.name}: {status} — {exc}"
        summary.sources_failed += 1
        summary.errors.append(msg)
        self._sources.mark_failed(source.name, status, str(exc))
        self._bus.status(f"Source {status.lower()}: {source.name}", error=str(exc))
        logger.warning("Source %s marked %s: %s", source.name, status, exc)
