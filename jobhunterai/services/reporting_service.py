"""ReportingService — assemble report data and export to Excel.

Reports: CV Gap Analysis (most-requested skills/certs/tools, most-missing,
suggested CV improvements), plus a Full report adding daily/weekly summaries,
application history, and skill-demand trends.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from jobhunterai.data.db import Database
from jobhunterai.reports import builders
from jobhunterai.reports.builders import CVGapReport, DemandRow
from jobhunterai.reports.excel_export import export_workbook
from jobhunterai.services.profile_service import ProfileService
from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)


def _demand_block(heading: str, rows: list[DemandRow]) -> tuple:
    return (
        heading,
        ["Term", "Demand (jobs)", "You missing (jobs)"],
        [[r.term, r.demand_count, r.missing_count] for r in rows] or [["(none yet)", "", ""]],
    )


class ReportingService:
    def __init__(self, db: Database, profile_service: ProfileService, config: AppConfig) -> None:
        self._db = db
        self._profiles = profile_service
        self._config = config

    def _candidate_terms(self) -> set[str]:
        try:
            return self._profiles.build_bundle().candidate_terms
        except Exception:
            return set()

    def cv_gap(self) -> CVGapReport:
        return builders.cv_gap_analysis(self._db, self._candidate_terms())

    # -- exports ------------------------------------------------------------
    def generate_cv_gap_report(self) -> dict:
        report = self.cv_gap()
        sheets = [("CV Gap Analysis", self._cv_gap_blocks(report))]
        path = self._out_path("Report_CVGap")
        export_workbook(path, sheets)
        return {"path": str(path), "report": report}

    def generate_full_report(self) -> dict:
        report = self.cv_gap()
        daily = builders.daily_summary(self._db)
        weekly = builders.weekly_summary(self._db)
        history = builders.application_history(self._db)
        trends = builders.skill_demand_trends(self._db)

        sheets = [
            ("Summary", [
                ("Daily", ["Metric", "Value"], [[k, v] for k, v in daily.items()]),
                ("Weekly", ["Metric", "Value"], [[k, v] for k, v in weekly.items()]),
            ]),
            ("CV Gap Analysis", self._cv_gap_blocks(report)),
            ("Skill Demand", [(
                "Most-requested terms across discovered jobs",
                ["Term", "Kind", "Demand (jobs)", "You missing (jobs)"],
                [[r.term, r.kind, r.demand_count, r.missing_count] for r in trends] or [["(none)", "", "", ""]],
            )]),
            ("Applications", [(
                "Application history",
                ["Job ID", "Title", "Company", "Location", "Status", "CV used",
                 "Rejection reason", "Updated"],
                [[h["job_id"], h["title"], h["company"], h["location"], h["status"],
                  h["cv_used"], h["rejection_reason"], h["updated_at"]] for h in history]
                or [["(none)", "", "", "", "", "", "", ""]],
            )]),
        ]
        path = self._out_path("Report_Full")
        export_workbook(path, sheets)
        return {"path": str(path), "report": report, "daily": daily, "weekly": weekly}

    @staticmethod
    def _cv_gap_blocks(report: CVGapReport) -> list[tuple]:
        return [
            _demand_block("Most-requested SKILLS", report.most_requested_skills),
            _demand_block("Most-requested CERTIFICATIONS", report.most_requested_certifications),
            _demand_block("Most-requested TOOLS", report.most_requested_tools),
            _demand_block("Most-frequently MISSING (your gaps)", report.most_missing_skills),
            ("Suggested CV improvements", ["#", "Suggestion"],
             [[i, s] for i, s in enumerate(report.suggestions, start=1)]),
        ]

    def _out_path(self, prefix: str) -> Path:
        ts = datetime.now().strftime("%Y%m%d_%H%M")
        return self._config.output_dir / f"{prefix}_{ts}.xlsx"
