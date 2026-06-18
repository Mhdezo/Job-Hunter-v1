"""Excel export for reports (openpyxl).

These workbooks are write-once OUTPUT the user opens in Excel — they are never
read back or round-tripped by the app, so xlsx here is safe (unlike the config
files, which are CSV). Written atomically (temp + os.replace).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

logger = logging.getLogger(__name__)

_HEADER_FILL = PatternFill("solid", fgColor="1F6F8B")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_TITLE_FONT = Font(bold=True, size=13)

# A "block" = (heading | None, headers: list[str], rows: list[list])
Block = tuple[str | None, list[str], list[list[Any]]]
# A "sheet" = (sheet_name, list[Block])
Sheet = tuple[str, list[Block]]


def export_workbook(path: Path, sheets: list[Sheet]) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    for name, blocks in sheets:
        ws = wb.create_sheet(title=name[:31])
        r = 1
        max_cols = 1
        for heading, headers, rows in blocks:
            if heading:
                ws.cell(row=r, column=1, value=heading).font = _TITLE_FONT
                r += 1
            if headers:
                for c, h in enumerate(headers, start=1):
                    cell = ws.cell(row=r, column=c, value=h)
                    cell.fill = _HEADER_FILL
                    cell.font = _HEADER_FONT
                max_cols = max(max_cols, len(headers))
                r += 1
            for row in rows:
                for c, val in enumerate(row, start=1):
                    ws.cell(row=r, column=c, value=val)
                max_cols = max(max_cols, len(row))
                r += 1
            r += 1  # blank spacer row between blocks
        for c in range(1, max_cols + 1):
            ws.column_dimensions[get_column_letter(c)].width = 26

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".xlsx.tmp")
    wb.save(tmp)
    os.replace(tmp, path)
    logger.info("Report workbook written: %s", path.name)
    return path
