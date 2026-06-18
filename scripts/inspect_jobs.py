"""Quick DB inspector for discovered jobs + match detail (dev utility)."""
import json
import sqlite3
from pathlib import Path

db = Path(__file__).resolve().parents[1] / "data" / "jobhunter.db"
c = sqlite3.connect(db)
c.row_factory = sqlite3.Row
rows = c.execute(
    "SELECT j.title, j.company, j.location, LENGTH(j.description) dl, m.score, "
    "m.priority, m.confidence, m.strengths, m.weaknesses, m.missing_skills, "
    "m.recommendations FROM jobs j JOIN match_results m ON m.job_id=j.id "
    "ORDER BY m.score DESC"
).fetchall()
print("total jobs:", c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
for r in rows:
    print("\n" + "=" * 70)
    print(f"[{r['score']} {r['priority']}/{r['confidence']}] {r['title']} — "
          f"{r['company']} ({r['location']})  desc={r['dl']}ch")
    for label in ("strengths", "weaknesses", "missing_skills", "recommendations"):
        items = json.loads(r[label] or "[]")
        if items:
            print(f"  {label}: {', '.join(items[:8])}")
