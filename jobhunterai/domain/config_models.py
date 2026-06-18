"""Typed records for user-editable configuration (loaded from the xlsx files).

These are pure data carriers — no I/O. ``infra.config_store`` parses the
workbooks into these; ``services.config_service`` syncs them into the DB cache.
"""

from __future__ import annotations

from dataclasses import dataclass, field


def normalize(text: str) -> str:
    """Canonical form for matching/dedup: trimmed, lowercased, collapsed spaces."""
    return " ".join(text.strip().lower().split())


@dataclass(frozen=True)
class SkillRecord:
    skill: str
    category: str | None = None
    level: str | None = None
    years: float | None = None
    last_used: str | None = None

    @property
    def skill_norm(self) -> str:
        return normalize(self.skill)


@dataclass(frozen=True)
class SourceRecord:
    name: str
    base_url: str
    search_url: str
    priority: int = 100
    country: str | None = None
    enabled: bool = True


@dataclass(frozen=True)
class ProfileRecord:
    name: str
    job_titles: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    minimum_score: int = 70
    enabled: bool = True


@dataclass(frozen=True)
class AnswerRecord:
    pattern: str
    answer: str


@dataclass(frozen=True)
class ConfigBundle:
    """Everything loaded from the four config workbooks in one pass."""

    skills: list[SkillRecord] = field(default_factory=list)
    sources: list[SourceRecord] = field(default_factory=list)
    profiles: list[ProfileRecord] = field(default_factory=list)
    answers: list[AnswerRecord] = field(default_factory=list)
