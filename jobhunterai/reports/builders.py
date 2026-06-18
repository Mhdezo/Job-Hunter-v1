"""Report builders — pure DB queries returning plain data structures.

Covers daily/weekly summaries, application history, skill-demand trends, and the
CV Gap Analysis. No I/O beyond reading the DB; Excel rendering lives in
``excel_export``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from jobhunterai.data.db import Database
from jobhunterai.domain.vocab import is_learnable, learnable_prereqs


@dataclass
class DemandRow:
    term: str
    kind: str
    demand_count: int
    missing_count: int


@dataclass
class CVGapReport:
    most_requested_skills: list[DemandRow] = field(default_factory=list)
    most_requested_certifications: list[DemandRow] = field(default_factory=list)
    most_requested_tools: list[DemandRow] = field(default_factory=list)
    most_missing_skills: list[DemandRow] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)


def _rows(db: Database, kind: str, order: str, limit: int) -> list[DemandRow]:
    sql = (
        "SELECT term_display, kind, demand_count, missing_count FROM demand_stats "
        f"WHERE kind=? AND {order} > 0 ORDER BY {order} DESC, term_display LIMIT ?"
    )
    return [
        DemandRow(r["term_display"], r["kind"], r["demand_count"], r["missing_count"])
        for r in db.query(sql, (kind, limit))
    ]


def cv_gap_analysis(db: Database, candidate_terms: set[str], limit: int = 12) -> CVGapReport:
    report = CVGapReport(
        most_requested_skills=_rows(db, "SKILL", "demand_count", limit),
        most_requested_certifications=_rows(db, "CERTIFICATION", "demand_count", limit),
        most_requested_tools=_rows(db, "TOOL", "demand_count", limit),
    )
    # Most frequently missing (any kind), by how often the user lacked it.
    missing = db.query(
        "SELECT term_display, kind, demand_count, missing_count FROM demand_stats "
        "WHERE missing_count > 0 ORDER BY missing_count DESC, demand_count DESC LIMIT ?",
        (limit,),
    )
    report.most_missing_skills = [
        DemandRow(r["term_display"], r["kind"], r["demand_count"], r["missing_count"])
        for r in missing
    ]
    report.suggestions = _suggestions(report.most_missing_skills, candidate_terms)
    return report


def _suggestions(missing: list[DemandRow], candidate_terms: set[str]) -> list[str]:
    out: list[str] = []
    for row in missing[:8]:
        n = row.missing_count
        roles = f"{n} role{'s' if n != 1 else ''}"
        if is_learnable(row.term, candidate_terms):
            prereqs = ", ".join(learnable_prereqs(row.term, candidate_terms)[:2])
            out.append(
                f"{row.term}: requested in {roles} you didn't fully match — quick to learn given "
                f"your {prereqs}; highlight that adjacency on your CV."
            )
        else:
            out.append(
                f"{row.term}: requested in {roles} you didn't match — consider upskilling or a short "
                f"course to close this gap."
            )
    if not out:
        out.append("No recurring skill gaps yet — discover more jobs to build the trend.")
    return out


def _count(db: Database, sql: str, params: tuple = ()) -> int:
    row = db.query_one(sql, params)
    return int(row["n"]) if row else 0


def daily_summary(db: Database, day: date | None = None) -> dict:
    day = day or date.today()
    d = day.isoformat()
    return {
        "date": d,
        "jobs_found": _count(db, "SELECT COUNT(*) n FROM jobs WHERE substr(first_seen,1,10)=?", (d,)),
        "jobs_matched": _count(db, "SELECT COUNT(*) n FROM match_results WHERE substr(created_at,1,10)=?", (d,)),
        "high_priority": _count(db, "SELECT COUNT(*) n FROM match_results WHERE priority='HIGH'"),
        "recommended": _count(db, "SELECT COUNT(*) n FROM match_results WHERE priority='RECOMMENDED'"),
        "applied_today": _count(
            db, "SELECT COUNT(*) n FROM application_history WHERE to_status='APPLIED' "
                "AND substr(changed_at,1,10)=?", (d,)),
    }


def weekly_summary(db: Database, end: date | None = None) -> dict:
    end = end or date.today()
    start = (end - timedelta(days=6)).isoformat()
    e = end.isoformat()
    rng = (start, e)
    return {
        "from": start, "to": e,
        "jobs_found": _count(db, "SELECT COUNT(*) n FROM jobs WHERE substr(first_seen,1,10) BETWEEN ? AND ?", rng),
        "jobs_matched": _count(db, "SELECT COUNT(*) n FROM match_results WHERE substr(created_at,1,10) BETWEEN ? AND ?", rng),
        "applied": _count(db, "SELECT COUNT(*) n FROM application_history WHERE to_status='APPLIED' "
                              "AND substr(changed_at,1,10) BETWEEN ? AND ?", rng),
        "interviews": _count(db, "SELECT COUNT(*) n FROM application_history WHERE to_status='INTERVIEW' "
                                 "AND substr(changed_at,1,10) BETWEEN ? AND ?", rng),
    }


def application_history(db: Database) -> list[dict]:
    rows = db.query(
        "SELECT a.job_id, j.title, j.company, j.location, a.status, a.cv_used, "
        "a.rejection_reason, a.applied_at, a.updated_at "
        "FROM applications a JOIN jobs j ON j.id=a.job_id ORDER BY a.updated_at DESC"
    )
    return [dict(r) for r in rows]


def skill_demand_trends(db: Database) -> list[DemandRow]:
    rows = db.query(
        "SELECT term_display, kind, demand_count, missing_count FROM demand_stats "
        "ORDER BY demand_count DESC, missing_count DESC"
    )
    return [DemandRow(r["term_display"], r["kind"], r["demand_count"], r["missing_count"]) for r in rows]
