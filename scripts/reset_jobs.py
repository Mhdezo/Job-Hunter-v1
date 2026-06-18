"""Clear discovered jobs + derived data (keeps config/keys). Dev utility."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobhunterai.settings import AppConfig  # noqa: E402

db = AppConfig.create_default().db_path
c = sqlite3.connect(db)
for table in ("match_results", "application_notes", "application_history", "applications",
              "cover_letters", "interview_preps", "jobs", "demand_stats"):
    c.execute(f"DELETE FROM {table}")
c.commit()
print("Cleared. jobs now:", c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
c.close()
