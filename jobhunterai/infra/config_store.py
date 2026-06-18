"""Read and validate the user-editable configuration workbooks (xlsx).

The four workbooks are the source of truth. This module parses them with
openpyxl (read-only mode, low memory) into typed records from
``domain.config_models``, validating that required columns exist and coercing
cell values. Column matching is case-insensitive and whitespace-tolerant so the
files stay friendly for non-technical editing.
"""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Any

from jobhunterai.core.exceptions import ConfigError
from jobhunterai.domain.config_models import (
    AnswerRecord,
    ConfigBundle,
    ProfileRecord,
    SkillRecord,
    SourceRecord,
)
from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)

_TRUE_VALUES = {"yes", "y", "true", "1", "enabled", "on"}
_LIST_SEPARATORS = ("\n", ";", "|")


# ---------------------------------------------------------------------------
# Low-level cell/sheet helpers
# ---------------------------------------------------------------------------
def _as_bool(value: Any, default: bool = True) -> bool:
    if value is None or str(value).strip() == "":
        return default
    return str(value).strip().lower() in _TRUE_VALUES


def _as_int(value: Any, default: int) -> int:
    if value is None or str(value).strip() == "":
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _as_float(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _as_list(value: Any) -> list[str]:
    """Split a multi-value cell on newline/semicolon/pipe into items.

    Comma is NOT a separator here — it is the CSV field delimiter, and a value
    may legitimately contain a comma (e.g. 'Riyadh, Saudi Arabia').
    """
    if value is None:
        return []
    text = str(value).strip()
    if not text:
        return []
    parts = [text]
    for sep in _LIST_SEPARATORS:
        parts = [p for chunk in parts for p in chunk.split(sep)]
    return [p.strip() for p in parts if p.strip()]


def _read_rows(path: Path, required_columns: set[str]) -> list[dict[str, Any]]:
    """Read a CSV into a list of dicts keyed by normalized (lowercased) header.

    Raises ConfigError if the file is missing or required columns are absent.
    Uses utf-8-sig so files saved by Excel (with a BOM) read cleanly.
    """
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")

    try:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            rows = list(reader)
    except Exception as exc:
        raise ConfigError(f"Could not read {path.name}: {exc}") from exc

    if not rows:
        raise ConfigError(f"{path.name} is empty (no header row).")

    header = rows[0]
    col_index: dict[str, int] = {}
    for idx, cell in enumerate(header):
        label = _as_str(cell)
        if label:
            col_index[label.lower()] = idx

    missing = required_columns - set(col_index)
    if missing:
        raise ConfigError(
            f"{path.name} is missing required column(s): "
            f"{sorted(missing)}. Found: {sorted(col_index)}"
        )

    records: list[dict[str, Any]] = []
    for raw in rows[1:]:
        if not raw or all((c is None or str(c).strip() == "") for c in raw):
            continue  # skip blank rows
        records.append(
            {label: (raw[idx] if idx < len(raw) else None) for label, idx in col_index.items()}
        )
    return records


# ---------------------------------------------------------------------------
# Per-workbook loaders
# ---------------------------------------------------------------------------
class ConfigStore:
    """Loads the four configuration workbooks into typed records."""

    def __init__(self, config: AppConfig) -> None:
        self._config = config

    def load_skills(self) -> list[SkillRecord]:
        rows = _read_rows(self._config.skills_path, {"skill"})
        out: list[SkillRecord] = []
        for r in rows:
            skill = _as_str(r.get("skill"))
            if not skill:
                continue
            out.append(
                SkillRecord(
                    skill=skill,
                    category=_as_str(r.get("category")),
                    level=_as_str(r.get("level")),
                    years=_as_float(r.get("years")),
                    last_used=_as_str(r.get("last used")),
                )
            )
        logger.info("Loaded %d skills from %s", len(out), self._config.skills_path.name)
        return out

    def load_sources(self) -> list[SourceRecord]:
        rows = _read_rows(
            self._config.sources_path,
            {"website name", "base url", "search url"},
        )
        out: list[SourceRecord] = []
        for r in rows:
            name = _as_str(r.get("website name"))
            base = _as_str(r.get("base url"))
            # search_url is optional (e.g. Jooble searches by profile locations);
            # only name + base url are mandatory. Coerce to "" so it's never NULL
            # (the sources.search_url column is NOT NULL).
            search = _as_str(r.get("search url")) or ""
            if not (name and base):
                logger.warning("Skipping incomplete source row: %r", r)
                continue
            out.append(
                SourceRecord(
                    name=name,
                    base_url=base,
                    search_url=search,
                    priority=_as_int(r.get("priority"), 100),
                    country=_as_str(r.get("country")),
                    enabled=_as_bool(r.get("enabled")),
                )
            )
        logger.info("Loaded %d sources from %s", len(out), self._config.sources_path.name)
        return out

    def load_profiles(self) -> list[ProfileRecord]:
        rows = _read_rows(self._config.profiles_path, {"profile name"})
        out: list[ProfileRecord] = []
        for r in rows:
            name = _as_str(r.get("profile name"))
            if not name:
                continue
            out.append(
                ProfileRecord(
                    name=name,
                    job_titles=_as_list(r.get("job titles")),
                    locations=_as_list(r.get("locations")),
                    exclude_keywords=_as_list(r.get("exclude keywords")),
                    minimum_score=_as_int(r.get("minimum score"), 70),
                    enabled=_as_bool(r.get("enabled")),
                )
            )
        logger.info("Loaded %d search profiles from %s", len(out), self._config.profiles_path.name)
        return out

    def load_answers(self) -> list[AnswerRecord]:
        rows = _read_rows(self._config.answers_path, {"question pattern", "answer"})
        out: list[AnswerRecord] = []
        for r in rows:
            pattern = _as_str(r.get("question pattern"))
            answer = _as_str(r.get("answer"))
            if pattern and answer:
                out.append(AnswerRecord(pattern=pattern, answer=answer))
        logger.info("Loaded %d question/answer pairs from %s", len(out), self._config.answers_path.name)
        return out

    def load_all(self) -> ConfigBundle:
        return ConfigBundle(
            skills=self.load_skills(),
            sources=self.load_sources(),
            profiles=self.load_profiles(),
            answers=self.load_answers(),
        )
