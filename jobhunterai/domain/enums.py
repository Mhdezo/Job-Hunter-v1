"""Domain enumerations shared across matching, tracking and reporting."""

from __future__ import annotations

from enum import Enum

from jobhunterai.settings import (
    PRIORITY_HIGH_MIN,
    PRIORITY_RECOMMENDED_MIN,
    PRIORITY_REVIEW_MIN,
)


class ApplicationStatus(str, Enum):
    FOUND = "FOUND"
    SAVED = "SAVED"
    APPLIED = "APPLIED"
    INTERVIEW = "INTERVIEW"
    REJECTED = "REJECTED"
    OFFER = "OFFER"
    ARCHIVED = "ARCHIVED"
    DUPLICATE = "DUPLICATE"  # same role seen from another source; mark to hide


class Priority(str, Enum):
    HIGH = "HIGH"          # 90-100
    RECOMMENDED = "RECOMMENDED"  # 80-89
    REVIEW = "REVIEW"      # 70-79
    IGNORE = "IGNORE"      # < 70

    @classmethod
    def from_score(cls, score: int) -> Priority:
        if score >= PRIORITY_HIGH_MIN:
            return cls.HIGH
        if score >= PRIORITY_RECOMMENDED_MIN:
            return cls.RECOMMENDED
        if score >= PRIORITY_REVIEW_MIN:
            return cls.REVIEW
        return cls.IGNORE


class Confidence(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class RequirementType(str, Enum):
    REQUIRED = "REQUIRED"
    PREFERRED = "PREFERRED"
    BONUS = "BONUS"


class TermKind(str, Enum):
    SKILL = "SKILL"
    TOOL = "TOOL"
    CERTIFICATION = "CERTIFICATION"


class DateStatus(str, Enum):
    KNOWN = "KNOWN"
    UNKNOWN = "UNKNOWN"
