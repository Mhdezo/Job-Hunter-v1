"""Runtime domain models for discovery and matching (pure data, light logic)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from jobhunterai.domain.config_models import ProfileRecord, normalize
from jobhunterai.domain.enums import (
    Confidence,
    DateStatus,
    Priority,
    RequirementType,
)
from jobhunterai.domain.locations import infer_country
from jobhunterai.domain.vocab import expand_implications, normalize_text, scan_terms


@dataclass
class NormalizedJob:
    """A job after a scraper has normalized it (the matcher's input)."""

    url: str
    source_name: str
    title: str
    company: str | None = None
    location: str | None = None
    description: str = ""
    posting_date: date | None = None
    date_status: DateStatus = DateStatus.KNOWN
    raw_html: str | None = None

    @property
    def country(self) -> str | None:
        return infer_country(self.location)


@dataclass
class SkillView:
    """A skill the candidate has, from any provenance (inventory/cv/knowledge/confirmed)."""

    name: str
    level: str | None = None
    years: float | None = None
    source: str = "inventory"

    @property
    def norm(self) -> str:
        return normalize(self.name)


@dataclass
class ProfileBundle:
    """Merged matching context: profile + skills inventory + CV text + knowledge.

    A term/skill counts as *available* if it appears in ANY source (the spec's
    "skill exists in inventory but not CV still counts"). We build one normalized
    corpus and pre-scan it once for known vocabulary terms.
    """

    profile: ProfileRecord
    skills: list[SkillView] = field(default_factory=list)
    knowledge_text: str = ""
    cv_texts: dict[str, str] = field(default_factory=dict)

    # computed in __post_init__
    corpus: str = field(init=False, default="")
    candidate_terms: set[str] = field(init=False, default_factory=set)
    skill_norms: set[str] = field(init=False, default_factory=set)

    def __post_init__(self) -> None:
        parts: list[str] = []
        for s in self.skills:
            parts.append(s.name)
            if s.level:
                parts.append(s.level)
        parts.append(self.knowledge_text or "")
        parts.extend(self.cv_texts.values())
        self.corpus = normalize_text(" \n ".join(p for p in parts if p))
        # Recognized terms + capability implications (e.g. Postman ⇒ API Testing).
        self.candidate_terms = expand_implications(set(scan_terms(self.corpus).keys()))
        self.skill_norms = {s.norm for s in self.skills}

    def has_term(self, canonical: str) -> bool:
        return canonical in self.candidate_terms


@dataclass
class Requirement:
    """A single classified requirement line from a job description."""

    text: str
    type: RequirementType
    terms: list[str] = field(default_factory=list)  # canonical vocabulary terms


@dataclass
class MatchResult:
    """The outcome of matching a job against a profile."""

    score: int
    priority: Priority
    confidence: Confidence
    strengths: list[str] = field(default_factory=list)
    weaknesses: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    cv_suggested: str | None = None
    matcher_name: str = ""
    breakdown: dict = field(default_factory=dict)  # transparent score components
