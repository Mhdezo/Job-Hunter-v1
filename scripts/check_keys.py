"""Diagnose api_keys.csv without printing secret values (dev utility)."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobhunterai.settings import AppConfig  # noqa: E402

p = AppConfig.create_default().api_keys_path
print("path  :", p)
print("exists:", p.exists())
if p.exists():
    head = p.read_bytes()[:60]
    print("bytes :", head)
    with p.open(encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.reader(f)):
            masked = [row[0] if row else ""] + [f"<{len(c)} chars>" for c in row[1:]]
            print(f"row {i}:", masked)
