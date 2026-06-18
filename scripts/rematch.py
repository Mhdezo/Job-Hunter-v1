"""Re-score all stored jobs with the current matcher (no re-scraping).

Rebuilds match_results + demand_stats from the jobs already in the DB, so scoring
changes and demand categorization take effect without hitting the network.
Applications, notes and history are preserved.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobhunterai.core.container import Container  # noqa: E402
from jobhunterai.domain.enums import DateStatus  # noqa: E402
from jobhunterai.domain.models import NormalizedJob  # noqa: E402

c = Container.build()
c.startup()
try:
    c.db.conn.execute("DELETE FROM demand_stats")
    bundle = c.profile_service.build_bundle()
    rows = c.db.query("SELECT * FROM jobs")
    for r in rows:
        posting = date.fromisoformat(r["posting_date"]) if r["posting_date"] else None
        job = NormalizedJob(
            url=r["url"], source_name=r["source_name"], title=r["title"],
            company=r["company"], location=r["location"], description=r["description"] or "",
            posting_date=posting, date_status=DateStatus(r["date_status"]),
        )
        result = c.matching_service.match_and_store(job, r["id"], r["profile_id"], bundle)
        print(f"  job {r['id']}: {result.score}/{result.priority.value}  {r['title']}")
    print(f"Re-matched {len(rows)} job(s); demand_stats rebuilt.")
finally:
    c.shutdown()
