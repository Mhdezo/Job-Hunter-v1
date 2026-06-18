"""Smoke-test dashboard construction without entering mainloop (dev utility)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobhunterai.core.container import Container  # noqa: E402
from jobhunterai.ui import theme  # noqa: E402
from jobhunterai.ui.app_window import JobHunterApp  # noqa: E402

c = Container.build()
c.startup()
theme.init_appearance()
app = JobHunterApp(c)
app.withdraw()  # don't pop a window during the smoke test
for _ in range(3):
    app.update()
for key in ("dashboard", "search", "jobs", "recruiter", "reports", "interview", "config"):
    app.select_view(key)
    app.update()
app.destroy()
c.shutdown()
print("UI smoke OK — all views constructed.")
