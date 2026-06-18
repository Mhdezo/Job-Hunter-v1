"""Dependency-injection container / composition root.

Builds and wires the application's long-lived objects in one place so the rest
of the code depends on injected collaborators, never on global singletons. This
makes the system testable (point ``AppConfig`` at a tmp dir) and keeps the
startup sequence explicit.

Lifecycle:
    container = Container.build()
    container.startup()   # dirs, logging, DB migrate, seeds, config sync
    ...
    container.shutdown()  # stop worker, close DB
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from jobhunterai.core.events import EventBus
from jobhunterai.core.worker import Worker
from jobhunterai.data.db import Database
from jobhunterai.infra.config_store import ConfigStore
from jobhunterai.infra.file_store import FileStore
from jobhunterai.infra.logging_setup import setup_logging
from jobhunterai.data.repositories.application_repo import ApplicationRepository
from jobhunterai.data.repositories.job_repo import JobRepository
from jobhunterai.data.repositories.source_repo import SourceRepository
from jobhunterai.infra.seed_templates import ensure_seed_templates
from jobhunterai.matchers.base import AbstractMatcher, matcher_registry
from jobhunterai.scrapers.browser import PlaywrightBrowser
from jobhunterai.services.config_service import ConfigService
from jobhunterai.services.cover_letter_service import CoverLetterService
from jobhunterai.services.discovery_service import DiscoveryService
from jobhunterai.services.interview_prep_service import InterviewPrepService
from jobhunterai.services.matching_service import MatchingService
from jobhunterai.services.notification_service import NotificationService
from jobhunterai.services.onboarding_service import OnboardingService
from jobhunterai.services.profile_service import ProfileService
from jobhunterai.services.recruiter_service import RecruiterSearchService
from jobhunterai.services.reporting_service import ReportingService
from jobhunterai.services.salary_service import SalaryService
from jobhunterai.services.tracking_service import TrackingService
from jobhunterai.settings import AppConfig

# Importing the matchers package self-registers the built-in matchers.
import jobhunterai.matchers  # noqa: F401,E402

# The active matcher for V1 (selectable by name; swappable in future phases).
DEFAULT_MATCHER = "hybrid-v1"

logger = logging.getLogger(__name__)


@dataclass
class Container:
    config: AppConfig
    event_bus: EventBus
    worker: Worker
    db: Database
    config_store: ConfigStore
    config_service: ConfigService
    file_store: FileStore
    profile_service: ProfileService
    matcher: AbstractMatcher
    matching_service: MatchingService
    job_repo: JobRepository
    source_repo: SourceRepository
    application_repo: ApplicationRepository
    browser: PlaywrightBrowser
    discovery_service: DiscoveryService
    tracking_service: TrackingService
    recruiter_service: RecruiterSearchService
    cover_letter_service: CoverLetterService
    reporting_service: ReportingService
    interview_prep_service: InterviewPrepService
    notification_service: NotificationService
    onboarding_service: OnboardingService
    salary_service: SalaryService

    # -- construction -------------------------------------------------------
    @classmethod
    def build(
        cls,
        root: Path | None = None,
        matcher_name: str = DEFAULT_MATCHER,
        headless: bool = True,
    ) -> Container:
        config = AppConfig.create_default(root)
        event_bus = EventBus()
        worker = Worker()
        db = Database(config.db_path)
        config_store = ConfigStore(config)
        config_service = ConfigService(config_store, db)
        file_store = FileStore(config)
        profile_service = ProfileService(db, file_store)
        matcher = matcher_registry.resolve(matcher_name)()
        matching_service = MatchingService(db, profile_service, matcher)
        job_repo = JobRepository(db)
        source_repo = SourceRepository(db)
        application_repo = ApplicationRepository(db)
        browser = PlaywrightBrowser(config, headless=headless)
        notification_service = NotificationService(config)
        discovery_service = DiscoveryService(
            db, source_repo, job_repo, matching_service, profile_service,
            browser, event_bus, worker, notification_service,
        )
        tracking_service = TrackingService(application_repo, event_bus)
        recruiter_service = RecruiterSearchService(db, application_repo)
        cover_letter_service = CoverLetterService(
            db, profile_service, application_repo, config
        )
        reporting_service = ReportingService(db, profile_service, config)
        interview_prep_service = InterviewPrepService(db, profile_service, config)
        onboarding_service = OnboardingService(config, profile_service, config_service)
        salary_service = SalaryService(config)
        return cls(
            config=config,
            event_bus=event_bus,
            worker=worker,
            db=db,
            config_store=config_store,
            config_service=config_service,
            file_store=file_store,
            profile_service=profile_service,
            matcher=matcher,
            matching_service=matching_service,
            job_repo=job_repo,
            source_repo=source_repo,
            application_repo=application_repo,
            browser=browser,
            discovery_service=discovery_service,
            tracking_service=tracking_service,
            recruiter_service=recruiter_service,
            cover_letter_service=cover_letter_service,
            reporting_service=reporting_service,
            interview_prep_service=interview_prep_service,
            notification_service=notification_service,
            onboarding_service=onboarding_service,
            salary_service=salary_service,
        )

    # -- lifecycle ----------------------------------------------------------
    def startup(self) -> dict:
        """Run the full bootstrap sequence. Returns a status summary."""
        self.config.ensure_dirs()
        log_file = setup_logging(self.config.logs_dir, event_bus=self.event_bus)
        logger.info("Starting JobHunterAI bootstrap...")

        applied = self.db.migrate()
        created = ensure_seed_templates(self.config)
        if created:
            logger.info(
                "Seeded %d config workbook(s): %s",
                len(created), ", ".join(p.name for p in created),
            )

        counts = self.config_service.sync_all()
        self.worker.start()

        summary = {
            "db_path": str(self.config.db_path),
            "log_file": str(log_file),
            "migrations_applied": applied,
            "seeds_created": [p.name for p in created],
            "config_counts": counts,
            "active_profile": (self.config_service.get_active_profile() or {}).get("name"),
        }
        self.event_bus.status("Bootstrap complete", **summary)
        logger.info("Bootstrap complete.")
        return summary

    def shutdown(self) -> None:
        logger.info("Shutting down...")
        self.worker.stop(wait=True)
        try:
            self.browser.close()
        except Exception:
            logger.debug("Browser close during shutdown raised (ignored).", exc_info=True)
        self.db.close()
