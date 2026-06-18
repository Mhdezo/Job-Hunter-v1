"""Delete already-stored jobs that fail the relevance gate (construction/ad sites).

Only removes jobs you haven't acted on (status FOUD/none) so tracked applications
are preserved. Dev utility.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobhunterai.core.container import Container  # noqa: E402
from jobhunterai.domain.models import NormalizedJob  # noqa: E402
from jobhunterai.domain.relevance import is_relevant  # noqa: E402

c = Container.build()
c.startup()
try:
    profile = c.profile_service.get_active_profile_record()
    rows = c.db.query("SELECT id, title, company, location, url, description FROM jobs")
    deleted = 0
    for r in rows:
        job = NormalizedJob(url=r["url"], source_name="x", title=r["title"],
                            company=r["company"], location=r["location"],
                            description=r["description"] or "")
        ok, reason = is_relevant(job, profile)
        if ok:
            continue
        app = c.db.query_one("SELECT status FROM applications WHERE job_id=?", (r["id"],))
        if app is not None and app["status"] != "FOUND":
            continue  # keep anything you've already acted on
        c.db.conn.execute("DELETE FROM jobs WHERE id=?", (r["id"],))
        deleted += 1
        print(f"  - removed #{r['id']} {r['title']}  ({reason})")
    print(f"\nPruned {deleted} irrelevant job(s). Remaining: "
          f"{c.db.query_one('SELECT COUNT(*) n FROM jobs')['n']}")
finally:
    c.shutdown()
