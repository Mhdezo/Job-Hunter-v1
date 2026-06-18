"""Application entry point.

Commands:
  (no args)            Bootstrap + Phase-1 self-check (DB, seeds, config sync).
  match <jd_file>      Score a job-description text file against the active
                       profile and print the MatchResult. Offline; no scraping.
                       Options: --title, --location, --company, --profile.

Run:  python -m jobhunterai [command] [options]
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from jobhunterai.core.container import Container
from jobhunterai.core.exceptions import JobHunterError
from jobhunterai.domain.models import MatchResult, NormalizedJob

logger = logging.getLogger(__name__)


def _force_utf8_console() -> None:
    """Render UTF-8 (em-dashes, Arabic, …) cleanly on the Windows console."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass


# ---------------------------------------------------------------------------
# Reports / printers
# ---------------------------------------------------------------------------
def _print_bootstrap_report(container: Container, summary: dict) -> None:
    db = container.db
    counts = {
        "sources": db.query_one("SELECT COUNT(*) n FROM sources")["n"],
        "search_profiles": db.query_one("SELECT COUNT(*) n FROM search_profiles")["n"],
        "skills": db.query_one("SELECT COUNT(*) n FROM skills")["n"],
        "question_bank": db.query_one("SELECT COUNT(*) n FROM question_bank")["n"],
    }
    active = container.config_service.get_active_profile()
    print("\n" + "=" * 64)
    print(" JobHunterAI — Foundation self-check")
    print("=" * 64)
    print(f"  DB                : {summary['db_path']}")
    print(f"  Log file          : {summary['log_file']}")
    print(f"  Migrations applied: {summary['migrations_applied']}")
    seeds = summary["seeds_created"]
    print(f"  Seed workbooks    : {', '.join(seeds) if seeds else '(already present)'}")
    print("  DB row counts     :")
    for table, n in counts.items():
        print(f"      - {table:<16}: {n}")
    print(f"  Active profile    : {active['name'] if active else '(none)'}")
    print(f"  Active matcher    : {container.matcher.name}")
    print("=" * 64)
    print(" Try:  python -m jobhunterai match <job_description.txt>")
    print("=" * 64 + "\n")


def _print_match_result(job: NormalizedJob, result: MatchResult, profile_name: str) -> None:
    bar = "=" * 64
    print("\n" + bar)
    print(f" MATCH  —  {job.title or '(untitled)'}")
    if job.company or job.location:
        print(f"         {job.company or ''}{'  ·  ' if job.company and job.location else ''}"
              f"{job.location or ''}  [{job.country or 'location?'}]")
    print(bar)
    print(f"  Score        : {result.score}/100   →  {result.priority.value}")
    print(f"  Confidence   : {result.confidence.value}")
    print(f"  Profile      : {profile_name}")
    print(f"  Matcher      : {result.matcher_name}")
    if result.cv_suggested:
        print(f"  Suggested CV : {result.cv_suggested}")

    def _section(label: str, items: list[str]) -> None:
        if items:
            print(f"\n  {label}:")
            for it in items:
                print(f"      • {it}")

    _section("Strengths", result.strengths)
    _section("Weaknesses", result.weaknesses)
    _section("Missing skills", result.missing_skills)
    _section("Recommendations", result.recommendations)

    b = result.breakdown
    print("\n  Score breakdown:")
    for key in ("required_coverage", "preferred_coverage", "bonus_coverage",
                "semantic", "title", "location"):
        if key in b:
            print(f"      - {key:<20}: {b[key]}")
    print(bar + "\n")


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
def _cmd_match(container: Container, args: argparse.Namespace) -> int:
    path = Path(args.jd_file)
    if not path.exists():
        print(f"\n[ERROR] Job-description file not found: {path}\n", file=sys.stderr)
        return 1
    description = path.read_text(encoding="utf-8", errors="ignore")
    title = args.title or _guess_title(description)

    job = NormalizedJob(
        url=f"file://{path.resolve()}",
        source_name="manual",
        title=title,
        company=args.company,
        location=args.location,
        description=description,
    )
    bundle = container.profile_service.build_bundle(args.profile)
    result = container.matching_service.evaluate(job, bundle)
    _print_match_result(job, result, bundle.profile.name)
    return 0


def _cmd_onboard(container: Container, args: argparse.Namespace) -> int:
    data = container.onboarding_service.analyze()
    bar = "=" * 64
    print("\n" + bar)
    print(" CV ONBOARDING")
    print(bar)
    if not data["cv_files"]:
        print("  No CV found. Put your CV (PDF/DOCX) in data/cv/ and re-run.")
        print(bar + "\n")
        return 0
    print(f"  CV(s): {', '.join(data['cv_files'])}")
    print(f"  Skills detected in CV: {len(data['detected'])}")
    if data["missing"]:
        print(f"\n  In your CV but NOT in skills.csv ({len(data['missing'])}):")
        print("      " + ", ".join(data["missing"]))
        if args.apply:
            n = container.onboarding_service.apply(data["missing"])
            print(f"\n  ✔ Added {n} skill(s) to skills.csv and re-synced.")
        else:
            print("\n  Run `py -3 -m jobhunterai onboard --apply` to add them.")
    else:
        print("\n  Your skills.csv already covers everything detected in the CV. ✔")
    print(bar + "\n")
    return 0


def _cmd_telegram_setup(container: Container, args: argparse.Namespace) -> int:
    from jobhunterai.infra import notify_config
    svc = container.notification_service
    chats = svc.get_chat_ids()
    print("\n" + "=" * 60)
    if not chats:
        print(" No Telegram chats found yet.")
        print(" 1) Open Telegram and message your bot: t.me/JobHunting00_bot")
        print("    (send any text, e.g. 'hi')")
        print(" 2) Re-run:  py -3 -m jobhunterai telegram-setup")
        print("=" * 60 + "\n")
        return 0
    print(" Found these chats (will receive alerts):")
    for c in chats:
        print(f"   - {c['chat_id']}  {c.get('name') or ''} @{c.get('username') or ''}")
    cfg = notify_config.load(container.config)
    cfg["telegram_chat_ids"] = ",".join(str(c["chat_id"]) for c in chats)
    notify_config.save(container.config, cfg)
    print(f"\n Saved {len(chats)} chat id(s) to notifications.csv. Telegram alerts are ON.")
    print("=" * 60 + "\n")
    return 0


def _cmd_notify_test(container: Container, args: argparse.Namespace) -> int:
    result = container.notification_service.notify(
        "JobHunterAI test", "✅ Notifications are working. You'll get alerts for new strong matches.")
    print(f"\nNotification result: {result}\n")
    return 0


def _cmd_usage(container: Container, args: argparse.Namespace) -> int:
    from jobhunterai.infra import usage
    snap = usage.snapshot()
    bar = "=" * 60
    print("\n" + bar)
    print(" API USAGE THIS MONTH (keyed sources; company boards are unlimited)")
    print(bar)
    names = sorted(set(usage.KNOWN_LIMITS) | set(snap))
    for name in names:
        used = snap.get(name, 0)
        limit = usage.KNOWN_LIMITS.get(name)
        if limit:
            left = max(0, limit - used)
            flag = "  ⚠ LOW" if left <= limit * 0.15 else ""
            print(f"  {name:<18} {used:>4} / {limit} used   ({left} left){flag}")
        else:
            print(f"  {name:<18} {used:>4} used   (limit unknown)")
    print(bar)
    print(" Tip: `discover --sources \"JSearch,LinkedIn Jobs API\"` to run only chosen APIs.")
    print(bar + "\n")
    return 0


def _cmd_discover(container: Container, args: argparse.Namespace) -> int:
    only = None
    if getattr(args, "sources", None):
        only = {s.strip() for s in args.sources.split(",") if s.strip()}
        print(f"\nRunning discovery for sources: {', '.join(sorted(only))}")
    else:
        print("\nRunning discovery for the active profile (all enabled sources)...")
    print("Failures per source are isolated; API usage is tracked (see `usage`).\n")
    summary = container.discovery_service.run_now(only=only)
    d = summary.as_dict()
    bar = "=" * 64
    print(bar)
    print(" DISCOVERY SUMMARY")
    print(bar)
    for key, val in d.items():
        print(f"  {key:<18}: {val}")
    if summary.errors:
        print("\n  Source issues:")
        for e in summary.errors:
            print(f"      • {e}")
    # Show the current top matches.
    rows = container.db.query(
        "SELECT j.title, j.company, j.location, m.score, m.priority "
        "FROM match_results m JOIN jobs j ON j.id=m.job_id "
        "ORDER BY m.score DESC LIMIT 10"
    )
    if rows:
        print("\n  Top matches so far:")
        for r in rows:
            print(f"      [{r['score']:>3} {r['priority']:<11}] {r['title']} "
                  f"— {r['company'] or '?'} ({r['location'] or '?'})")
    print(bar + "\n")
    return 0


def _cmd_jobs(container: Container, args: argparse.Namespace) -> int:
    where = ["m.score >= ?"]
    params: list = [args.min]
    if args.priority:
        where.append("m.priority = ?")
        params.append(args.priority.upper())
    rows = container.db.query(
        "SELECT j.id, j.title, j.company, j.location, j.url, j.contact_email, j.dedup_key, "
        "j.source_name, m.score, m.priority, m.confidence, COALESCE(a.status, 'FOUND') AS status "
        "FROM jobs j JOIN match_results m ON m.job_id = j.id "
        "LEFT JOIN applications a ON a.job_id = j.id "
        f"WHERE {' AND '.join(where)} ORDER BY m.score DESC",
        tuple(params),
    )
    groups = _collapse_duplicates(rows)
    bar = "=" * 70
    print("\n" + bar)
    print(f" SAVED JOBS  ({len(groups)} unique of {len(rows)} listings, score ≥ {args.min}"
          + (f", priority={args.priority.upper()}" if args.priority else "") + ")")
    print(bar)
    if not groups:
        print("  (none yet — run `jobhunterai discover` first)")
    for best, dupes in groups:
        print(f"\n  #{best['id']:<4} [{best['score']:>3} {best['priority']:<11} "
              f"{best['confidence']:<6} {best['status']:<9}] {best['title']}")
        print(f"        {best['company'] or '?'}  ·  {best['location'] or '?'}")
        if dupes:
            others = ", ".join(sorted({d["source_name"] for d in dupes if d["source_name"]}))
            print(f"        (also via: {others})")
        if best["contact_email"]:
            print(f"        ✉ apply to: {best['contact_email']}")
        print(f"        {best['url']}")
    print("\n" + bar + "\n")
    return 0


def _collapse_duplicates(rows: list) -> list:
    """Group rows (already score-desc) by dedup_key; return [(best_row, [dupes])]."""
    from collections import OrderedDict
    groups: "OrderedDict[str, list]" = OrderedDict()
    for r in rows:
        key = r["dedup_key"] or f"url:{r['url']}"
        groups.setdefault(key, []).append(r)
    return [(g[0], g[1:]) for g in groups.values()]


def _cmd_login(container: Container, args: argparse.Namespace) -> int:
    print("\nA browser window will open. Log in to the site, solve any check, then "
          "CLOSE the window to save your session.\n")
    container.browser.open_and_wait(args.url)
    print("Session saved (data/.browser). Future 'discover' runs will reuse it.\n")
    return 0


def _cmd_add(container: Container, args: argparse.Namespace) -> int:
    description = ""
    if args.file:
        p = Path(args.file)
        if not p.exists():
            print(f"\n[ERROR] File not found: {p}\n", file=sys.stderr)
            return 1
        description = p.read_text(encoding="utf-8", errors="ignore")
    title = args.title or _guess_title(description)
    job_id, result = container.discovery_service.add_manual_job(
        title=title, description=description, company=args.company,
        location=args.location, url=args.url,
    )
    bar = "=" * 64
    print("\n" + bar)
    print(f" ADDED job {job_id}: {title}")
    print(bar)
    print(f"  Score : {result.score}/100 → {result.priority.value} ({result.confidence.value})")
    if result.missing_skills:
        print(f"  Gaps  : {', '.join(result.missing_skills[:8])}")
    print(f"\n  Next: jobhunterai cover {job_id}   |   jobhunterai prep {job_id}   |   "
          f"jobhunterai apply {job_id}")
    print(bar + "\n")
    return 0


def _cmd_prep(container: Container, args: argparse.Namespace) -> int:
    result = container.interview_prep_service.generate(args.job_id)
    prep = result["prep"]
    bar = "=" * 70
    print("\n" + bar)
    print(f" INTERVIEW PREP — {result['job_title']} @ {result['company'] or '?'}")
    print(bar)

    def _sec(label, items):
        print(f"\n  {label}:")
        for it in items:
            print(f"      • {it}")
        if not items:
            print("      (none)")

    _sec("Likely topics", prep.topics)
    _sec("Likely questions", prep.questions)
    _sec("Your strengths", prep.strengths)
    _sec("Knowledge gaps", prep.gaps)
    _sec("Preparation recommendations", prep.recommendations)
    print(f"\n  Study sheet saved: {result['path']}")
    print(bar + "\n")
    return 0


def _cmd_report(container: Container, args: argparse.Namespace) -> int:
    svc = container.reporting_service
    if args.type == "full":
        result = svc.generate_full_report()
    else:
        result = svc.generate_cv_gap_report()
    report = result["report"]
    bar = "=" * 70
    print("\n" + bar)
    print(" CV GAP ANALYSIS")
    print(bar)

    def _section(label, rows):
        print(f"\n  {label}:")
        if not rows:
            print("      (none yet — discover more jobs)")
        for r in rows[:8]:
            print(f"      • {r.term:<28} demand={r.demand_count}  missing={r.missing_count}")

    _section("Most-requested skills", report.most_requested_skills)
    _section("Most-requested certifications", report.most_requested_certifications)
    _section("Most-requested tools", report.most_requested_tools)
    _section("Your most-frequent gaps", report.most_missing_skills)
    print("\n  Suggested CV improvements:")
    for s in report.suggestions:
        print(f"      • {s}")
    print(f"\n  Saved Excel report: {result['path']}")
    print(bar + "\n")
    return 0


def _cmd_cover(container: Container, args: argparse.Namespace) -> int:
    result = container.cover_letter_service.generate(args.job_id, cv_name=args.cv)
    bar = "=" * 70
    print("\n" + bar)
    print(f" COVER LETTER GENERATED — job {args.job_id}")
    print(bar)
    print(f"  CV used : {result['cv_used'] or '—'}")
    print(f"  DOCX    : {result['docx_path']}")
    print(f"  PDF     : {result['pdf_path']}")
    print(bar)
    print(result["body_text"])
    print(bar + "\n")
    return 0


def _cmd_apply(container: Container, args: argparse.Namespace) -> int:
    view = container.tracking_service.mark_applied(args.job_id, cv_used=args.cv, note=args.note)
    print(f"\n✔ Job {args.job_id} marked APPLIED (cv: {view.cv_used or '—'}).\n")
    return 0


def _cmd_status(container: Container, args: argparse.Namespace) -> int:
    view = container.tracking_service.set_status(
        args.job_id, args.status, note=args.note, rejection_reason=args.reason
    )
    extra = f" (reason: {view.rejection_reason})" if view.rejection_reason else ""
    print(f"\n✔ Job {args.job_id} → {view.status}{extra}.\n")
    return 0


def _cmd_note(container: Container, args: argparse.Namespace) -> int:
    container.tracking_service.add_note(
        args.job_id, " ".join(args.text), kind=args.kind, author=args.author
    )
    print(f"\n✔ Note added to job {args.job_id} ({args.kind}).\n")
    return 0


def _cmd_track(container: Container, args: argparse.Namespace) -> int:
    rows = container.tracking_service.list_by_status(args.status)
    bar = "=" * 70
    print("\n" + bar)
    print(f" TRACKED APPLICATIONS ({len(rows)}"
          + (f", status={args.status.upper()}" if args.status else "") + ")")
    print(bar)
    for r in rows:
        rej = f"  reason: {r['rejection_reason']}" if r.get("rejection_reason") else ""
        print(f"  [{r['status']:<9}] job {r['job_id']}: {r['title']} — "
              f"{r['company'] or '?'} ({r['location'] or '?'}){rej}")
    if not rows:
        print("  (none)")
    print(bar + "\n")
    return 0


def _cmd_recruiter(container: Container, args: argparse.Namespace) -> int:
    if args.detail is not None:
        d = container.recruiter_service.detail(args.detail)
        if not d:
            print(f"\nNo job with id {args.detail}.\n")
            return 1
        _print_recruiter_detail(d)
        return 0
    hits = container.recruiter_service.search(" ".join(args.query))
    bar = "=" * 70
    print("\n" + bar)
    print(f" RECRUITER SEARCH: '{' '.join(args.query)}'  ({len(hits)} hits)")
    print(bar)
    for h in hits:
        score = h["score"] if h["score"] is not None else "—"
        print(f"\n  job {h['id']} · [{score}/{h['priority'] or '—'}] · "
              f"status={h['status'] or 'FOUND'} · notes={h['note_count']}")
        print(f"      {h['title']} — {h['company'] or '?'} ({h['location'] or '?'})")
        print(f"      {h['url']}")
    if not hits:
        print("  (no matches — try fewer/broader terms)")
    print("\n" + bar + "\n")
    return 0


def _print_recruiter_detail(d: dict) -> None:
    job, match, app = d["job"], d.get("match"), d.get("application")
    bar = "=" * 70
    print("\n" + bar)
    print(f" {job['title']} — {job['company'] or '?'} ({job['location'] or '?'})")
    print(bar)
    print(f"  URL    : {job['url']}")
    if match:
        print(f"  Match  : {match['score']}/100 {match['priority']} ({match['confidence']})")
        if match.get("cv_suggested"):
            print(f"  CV fit : {match['cv_suggested']}")
    if app:
        print(f"  Status : {app.status}" + (f"  (rejected: {app.rejection_reason})"
                                            if app.rejection_reason else ""))
        print(f"  CV used: {app.cv_used or '—'}")
    notes = d.get("notes") or []
    if notes:
        print("\n  Notes timeline:")
        for n in notes:
            who = f" — {n['author']}" if n.get("author") else ""
            print(f"    [{n['created_at'][:16]}] ({n['kind']}){who}: {n['body']}")
    hist = d.get("history") or []
    if hist:
        print("\n  Status history:")
        for h in hist:
            print(f"    [{h['changed_at'][:16]}] {h['from_status'] or '—'} → {h['to_status']}")
    print(bar + "\n")


def _guess_title(description: str) -> str:
    for line in description.splitlines():
        line = line.strip()
        if line:
            return line[:120]
    return "(untitled)"


# ---------------------------------------------------------------------------
# Entry
# ---------------------------------------------------------------------------
def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jobhunterai", description="JobHunterAI")
    sub = parser.add_subparsers(dest="command")

    m = sub.add_parser("match", help="Score a JD text file against the active profile")
    m.add_argument("jd_file", help="Path to a .txt/.md job description")
    m.add_argument("--title", help="Job title (else inferred from first line)")
    m.add_argument("--company", help="Company name")
    m.add_argument("--location", help="Job location (e.g. 'Riyadh, Saudi Arabia')")
    m.add_argument("--profile", help="Search profile name (else the active one)")

    d = sub.add_parser("discover", help="Run discovery for the active profile (live scraping)")
    d.add_argument("--headless", action="store_true",
                   help="Run the browser headless (default: visible, more reliable vs anti-bot)")
    d.add_argument("--sources", help="Comma-separated source names to run (else all enabled)")

    sub.add_parser("usage", help="Show this month's API request usage vs free limits")
    ob = sub.add_parser("onboard", help="Read your CV and suggest skills to add to your profile")
    ob.add_argument("--apply", action="store_true", help="Add the detected skills to skills.csv")
    sub.add_parser("telegram-setup", help="Discover & save Telegram chat IDs for alerts")
    sub.add_parser("notify-test", help="Send a test notification to configured channels")

    j = sub.add_parser("jobs", help="List saved jobs with match scores and links")
    j.add_argument("--min", type=int, default=0, help="Minimum match score (default 0)")
    j.add_argument("--priority", help="Filter by priority: HIGH|RECOMMENDED|REVIEW|IGNORE")

    ap = sub.add_parser("apply", help="Mark a job as APPLIED")
    ap.add_argument("job_id", type=int)
    ap.add_argument("--cv", help="CV filename used")
    ap.add_argument("--note", help="Optional note")

    st = sub.add_parser("status", help="Set a job's application status")
    st.add_argument("job_id", type=int)
    st.add_argument("status",
                    help="FOUND|SAVED|APPLIED|INTERVIEW|REJECTED|OFFER|ARCHIVED|DUPLICATE")
    st.add_argument("--reason", help="Rejection reason (when REJECTED)")
    st.add_argument("--note", help="Optional note for the history entry")

    nt = sub.add_parser("note", help="Add a recruiter/interaction note to a job")
    nt.add_argument("job_id", type=int)
    nt.add_argument("text", nargs="+", help="Note text")
    nt.add_argument("--kind", default="GENERAL",
                    help="GENERAL|RECRUITER_CALL|EMAIL|INTERVIEW")
    nt.add_argument("--author", help="Recruiter/contact name")

    tr = sub.add_parser("track", help="List tracked applications")
    tr.add_argument("--status", help="Filter by status")

    rc = sub.add_parser("recruiter", help="Recruiter-call FTS search (by company/role/keyword)")
    rc.add_argument("query", nargs="*", help="Search terms")
    rc.add_argument("--detail", type=int, help="Show full context for a job id")

    cv = sub.add_parser("cover", help="Generate a tailored cover letter (DOCX+PDF) for a job")
    cv.add_argument("job_id", type=int)
    cv.add_argument("--cv", help="CV filename to base it on (else best-fit / first)")

    rp = sub.add_parser("report", help="Generate CV Gap Analysis (and full) Excel report")
    rp.add_argument("--type", choices=["cv-gap", "full"], default="cv-gap")

    pp = sub.add_parser("prep", help="Generate an interview study sheet for a job")
    pp.add_argument("job_id", type=int)

    lg = sub.add_parser("login", help="Open a browser to sign into a site (LinkedIn); saves session")
    lg.add_argument("--url", default="https://www.linkedin.com/login")

    ad = sub.add_parser("add", help="Manually add a job you found (paste its description) and score it")
    ad.add_argument("--title", help="Job title (else inferred from the description)")
    ad.add_argument("--company")
    ad.add_argument("--location")
    ad.add_argument("--url")
    ad.add_argument("--file", help="Path to a .txt/.md file with the job description")

    sub.add_parser("ui", help="Launch the desktop dashboard (default when no command given)")
    return parser


def main(argv: list[str] | None = None) -> int:
    _force_utf8_console()
    args = _build_parser().parse_args(argv)

    # The dashboard and `discover` use a VISIBLE browser (more reliable vs anti-bot);
    # other CLI commands stay headless. `discover --headless` forces headless.
    if args.command == "discover":
        headless = bool(getattr(args, "headless", False))
    elif args.command in (None, "ui", "login"):
        headless = False  # visible browser (dashboard, and manual LinkedIn sign-in)
    else:
        headless = True
    container = Container.build(headless=headless)
    try:
        summary = container.startup()
        if args.command in (None, "ui"):
            from jobhunterai.ui.app_window import run_app
            run_app(container)
            return 0
        if args.command == "match":
            return _cmd_match(container, args)
        if args.command == "discover":
            return _cmd_discover(container, args)
        if args.command == "usage":
            return _cmd_usage(container, args)
        if args.command == "onboard":
            return _cmd_onboard(container, args)
        if args.command == "telegram-setup":
            return _cmd_telegram_setup(container, args)
        if args.command == "notify-test":
            return _cmd_notify_test(container, args)
        if args.command == "jobs":
            return _cmd_jobs(container, args)
        if args.command == "apply":
            return _cmd_apply(container, args)
        if args.command == "status":
            return _cmd_status(container, args)
        if args.command == "note":
            return _cmd_note(container, args)
        if args.command == "track":
            return _cmd_track(container, args)
        if args.command == "recruiter":
            return _cmd_recruiter(container, args)
        if args.command == "cover":
            return _cmd_cover(container, args)
        if args.command == "report":
            return _cmd_report(container, args)
        if args.command == "prep":
            return _cmd_prep(container, args)
        if args.command == "login":
            return _cmd_login(container, args)
        if args.command == "add":
            return _cmd_add(container, args)
        _print_bootstrap_report(container, summary)
        # Phase 5+ : container-driven UI launches here.
        return 0
    except JobHunterError as exc:
        logger.error("Command failed: %s", exc)
        print(f"\n[ERROR] {exc}\n", file=sys.stderr)
        return 1
    except Exception:
        logger.exception("Unexpected error")
        raise
    finally:
        container.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
