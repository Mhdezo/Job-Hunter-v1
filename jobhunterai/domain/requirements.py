"""Classify job-description lines into Required / Preferred / Bonus.

Heuristics combine *section context* (a "Nice to have" heading flips the default)
with *inline cue words* ("must have" → required, "a plus" → bonus). Recognized
vocabulary terms are attached to each requirement and then aggregated to a
term→type map (with precedence REQUIRED > PREFERRED > BONUS) for scoring.
"""

from __future__ import annotations

import re

from jobhunterai.domain.enums import RequirementType
from jobhunterai.domain.models import Requirement
from jobhunterai.domain.vocab import scan_terms

# Section headings that set the default classification for following lines.
_PREFERRED_HEADINGS = re.compile(
    r"\b(nice to have|nice-to-have|preferred|desirable|good to have|"
    r"bonus|advantageous|pluses|would be a plus|optional)\b",
    re.IGNORECASE,
)
_REQUIRED_HEADINGS = re.compile(
    r"\b(requirements?|qualifications?|must have|must-have|what you(?:'| wi)ll need|"
    r"required skills|essential|minimum (?:qualifications|requirements)|who you are|"
    r"skills (?:and|&) experience)\b",
    re.IGNORECASE,
)

# Inline cues on a single line.
_BONUS_CUES = re.compile(
    r"\b(a plus|is a plus|nice to have|bonus|advantage|desirable|preferred but not|"
    r"good to have|would be great)\b",
    re.IGNORECASE,
)
_PREFERRED_CUES = re.compile(
    r"\b(preferred|ideally|prefer(?:ably)?|familiarity with|exposure to|"
    r"experience with .* is desirable)\b",
    re.IGNORECASE,
)
_REQUIRED_CUES = re.compile(
    r"\b(must|required|essential|mandatory|minimum|at least|proven|strong|"
    r"solid|demonstrated|hands-on)\b",
    re.IGNORECASE,
)

_BULLET = re.compile(r"^\s*([\-\*•●▪‣o]|\d+[.)])\s+")


class RequirementClassifier:
    def classify(self, description: str) -> list[Requirement]:
        """Return one Requirement per meaningful line of the description."""
        requirements: list[Requirement] = []
        section_default = RequirementType.REQUIRED  # most JDs start with requirements

        for raw_line in description.splitlines():
            line = _BULLET.sub("", raw_line).strip()
            if len(line) < 3:
                continue

            # Heading lines flip the section default and are not themselves reqs.
            if self._looks_like_heading(line):
                if _PREFERRED_HEADINGS.search(line):
                    section_default = RequirementType.PREFERRED
                elif _REQUIRED_HEADINGS.search(line):
                    section_default = RequirementType.REQUIRED
                continue

            rtype = self._classify_line(line, section_default)
            terms = sorted(scan_terms(line).keys())
            requirements.append(Requirement(text=line, type=rtype, terms=terms))

        return requirements

    @staticmethod
    def _looks_like_heading(line: str) -> bool:
        # Short line, no terminal punctuation, matches a heading keyword.
        if len(line) > 60:
            return False
        if line.endswith((".", ",", ";")):
            return False
        return bool(_PREFERRED_HEADINGS.search(line) or _REQUIRED_HEADINGS.search(line))

    @staticmethod
    def _classify_line(line: str, section_default: RequirementType) -> RequirementType:
        if _BONUS_CUES.search(line):
            return RequirementType.BONUS
        if _PREFERRED_CUES.search(line):
            return RequirementType.PREFERRED
        if _REQUIRED_CUES.search(line):
            return RequirementType.REQUIRED
        return section_default

    @staticmethod
    def aggregate_terms(requirements: list[Requirement]) -> dict[str, RequirementType]:
        """Map each recognized term to its strongest classification.

        Precedence REQUIRED > PREFERRED > BONUS — a term required anywhere counts
        as required overall.
        """
        rank = {
            RequirementType.REQUIRED: 3,
            RequirementType.PREFERRED: 2,
            RequirementType.BONUS: 1,
        }
        out: dict[str, RequirementType] = {}
        for req in requirements:
            for term in req.terms:
                if term not in out or rank[req.type] > rank[out[term]]:
                    out[term] = req.type
        return out
