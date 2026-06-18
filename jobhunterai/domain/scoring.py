"""Scoring rules: turn requirement coverage + semantics + location into a score.

Score is 0–100. Component weights (sum to 100, plus a small additive bonus):

    required coverage    50   (missing a Required item costs the most)
    preferred coverage   12   (missing a Preferred item costs a little)
    semantic similarity  13   (lexical TF-IDF alignment of JD vs candidate)
    title match          10
    location / country    15  (KSA > UAE > Qatar, onsite-first)
    bonus coverage       +5 additive, capped at 100 (bonus only ever helps)

Priority buckets and country weights come from ``settings``.
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher

from jobhunterai.domain.config_models import normalize
from jobhunterai.domain.enums import Confidence, Priority, RequirementType
from jobhunterai.domain.locations import is_remote, location_matches_profile
from jobhunterai.domain.models import MatchResult, NormalizedJob, ProfileBundle, Requirement
from jobhunterai.domain.requirements import RequirementClassifier
from jobhunterai.domain.vocab import learnable_prereqs
from jobhunterai.settings import COUNTRY_PRIORITY


@dataclass(frozen=True)
class ScoringWeights:
    required: float = 50.0
    preferred: float = 12.0
    semantic: float = 13.0
    title: float = 10.0
    location: float = 15.0
    bonus: float = 5.0  # additive
    # Credit (0..1) given for a missing-but-LEARNABLE required term — the
    # candidate has adjacent skills, so it's a soft gap, not a full miss.
    learnable_credit: float = 0.6


class ScoringRules:
    def __init__(self, weights: ScoringWeights | None = None) -> None:
        self.w = weights or ScoringWeights()

    def score(
        self,
        job: NormalizedJob,
        bundle: ProfileBundle,
        requirements: list[Requirement],
        semantic_similarity: float,
        matcher_name: str = "",
    ) -> MatchResult:
        term_types = RequirementClassifier.aggregate_terms(requirements)
        required = {t for t, k in term_types.items() if k == RequirementType.REQUIRED}
        preferred = {t for t, k in term_types.items() if k == RequirementType.PREFERRED}
        bonus = {t for t, k in term_types.items() if k == RequirementType.BONUS}

        matched_required = {t for t in required if bundle.has_term(t)}
        matched_preferred = {t for t in preferred if bundle.has_term(t)}
        matched_bonus = {t for t in bonus if bundle.has_term(t)}

        # Split missing required into HARD gaps and LEARNABLE (quick-to-learn)
        # gaps — the latter get partial credit because the candidate already has
        # adjacent skills (e.g. Appium/TestNG when you know Selenium + automation).
        missing_required_all = required - matched_required
        prereq_map = {
            t: learnable_prereqs(t, bundle.candidate_terms) for t in missing_required_all
        }
        soft_missing = sorted(t for t in missing_required_all if prereq_map[t])
        hard_missing = sorted(t for t in missing_required_all if not prereq_map[t])
        missing_preferred = sorted(preferred - matched_preferred)

        bonus_cov = len(matched_bonus) / len(bonus) if bonus else 0.0

        # Coverage credit requires requirement EVIDENCE. A job with NO recognized
        # required terms (empty/irrelevant/off-domain JD) is "unassessable" and
        # earns no coverage — this stops thin listings scoring on title alone.
        # When required terms exist but there are no preferred ones, preferred is
        # trivially satisfied (nothing to miss) and earns full marks.
        if required:
            effective_matched = len(matched_required) + self.w.learnable_credit * len(soft_missing)
            req_cov = effective_matched / len(required)
            pref_cov = len(matched_preferred) / len(preferred) if preferred else 1.0
            coverage_pts = self.w.required * req_cov + self.w.preferred * pref_cov
        elif preferred:
            req_cov = 0.0
            pref_cov = len(matched_preferred) / len(preferred)
            coverage_pts = (self.w.required + self.w.preferred) * pref_cov
        else:
            req_cov = pref_cov = 0.0
            coverage_pts = 0.0

        title_score = self._title_match(job.title, bundle.profile.job_titles)
        loc_score = self._location_score(job, bundle)
        sem = max(0.0, min(1.0, semantic_similarity))

        raw = (
            coverage_pts
            + self.w.semantic * sem
            + self.w.title * title_score
            + self.w.location * loc_score
            + self.w.bonus * bonus_cov
        )
        score = int(round(max(0.0, min(100.0, raw))))
        confidence = self._confidence(job, requirements)
        # An unassessable job (LOW confidence: thin JD / no recognized terms) must
        # never outrank a real match — cap it below the "Recommended" band.
        if confidence == Confidence.LOW:
            score = min(score, 65)
        priority = Priority.from_score(score)

        return MatchResult(
            score=score,
            priority=priority,
            confidence=confidence,
            strengths=self._strengths(matched_required, matched_preferred, matched_bonus),
            weaknesses=(
                [f"Missing required: {t}" for t in hard_missing]
                + [f"Quick-to-learn gap: {t}" for t in soft_missing]
            ),
            # Hard gaps first (real blockers), then soft/learnable, then preferred.
            missing_skills=hard_missing + soft_missing + missing_preferred,
            recommendations=self._recommendations(
                job, hard_missing, soft_missing, prereq_map, missing_preferred,
                title_score, loc_score,
            ),
            cv_suggested=self._suggest_cv(job, bundle),
            matcher_name=matcher_name,
            breakdown={
                "required_coverage": round(req_cov, 3),
                "preferred_coverage": round(pref_cov, 3),
                "bonus_coverage": round(bonus_cov, 3),
                "semantic": round(sem, 3),
                "title": round(title_score, 3),
                "location": round(loc_score, 3),
                "required_terms": sorted(required),
                "preferred_terms": sorted(preferred),
                "matched_required": sorted(matched_required),
                "hard_gaps": hard_missing,
                "learnable_gaps": soft_missing,
                "country": job.country,
            },
        )

    # -- components ---------------------------------------------------------
    @staticmethod
    def _title_match(job_title: str, profile_titles: list[str]) -> float:
        if not job_title or not profile_titles:
            return 0.0
        jt = normalize(job_title)
        best = 0.0
        for title in profile_titles:
            pt = normalize(title)
            if not pt:
                continue
            if pt in jt or jt in pt:
                return 1.0
            best = max(best, SequenceMatcher(None, jt, pt).ratio())
        return best

    @staticmethod
    def _location_score(job: NormalizedJob, bundle: ProfileBundle) -> float:
        country = job.country
        if country in COUNTRY_PRIORITY:
            base = COUNTRY_PRIORITY[country] / max(COUNTRY_PRIORITY.values())
        elif country is not None:  # other GCC / known country, lower priority
            base = 0.3
        else:
            base = 0.2  # unknown location — neutral-ish, don't over-penalize
        # Onsite-first search: a remote listing is fine but slightly less ideal
        # than a confirmed onsite match in a priority country.
        if is_remote(job.location, job.description):
            base = min(base, 0.6)
        if location_matches_profile(job.location, bundle.profile.locations):
            base = min(1.0, base + 0.1)
        return base

    @staticmethod
    def _confidence(job: NormalizedJob, requirements: list[Requirement]) -> Confidence:
        term_count = sum(len(r.terms) for r in requirements)
        desc_len = len(job.description or "")
        if desc_len < 200 or term_count == 0:
            return Confidence.LOW
        if desc_len >= 800 and term_count >= 5 and job.date_status.value == "KNOWN":
            return Confidence.HIGH
        return Confidence.MEDIUM

    @staticmethod
    def _strengths(matched_required, matched_preferred, matched_bonus) -> list[str]:
        out = [f"Meets required: {t}" for t in sorted(matched_required)]
        out += [f"Meets preferred: {t}" for t in sorted(matched_preferred)]
        out += [f"Bonus: {t}" for t in sorted(matched_bonus)]
        return out[:12]

    @staticmethod
    def _recommendations(
        job, hard_missing, soft_missing, prereq_map, missing_preferred,
        title_score, loc_score,
    ) -> list[str]:
        recs: list[str] = []
        for term in hard_missing[:3]:
            recs.append(f"Address required gap '{term}': add evidence to CV or upskill before applying.")
        for term in soft_missing[:3]:
            prereqs = prereq_map.get(term) or []
            if prereqs:
                recs.append(
                    f"'{term}' is quick to learn given your {', '.join(prereqs[:2])} experience — "
                    f"highlight adjacent skills in your CV/cover letter."
                )
            else:
                recs.append(f"'{term}' is a learnable gap — mention your transferable automation experience.")
        for term in missing_preferred[:2]:
            recs.append(f"Preferred '{term}' would strengthen the application if you have related experience.")
        if title_score < 0.5 and job.title:
            recs.append(f"Tailor your CV headline toward '{job.title}'.")
        if loc_score < 0.5:
            recs.append("Location is outside your priority countries (KSA/UAE/Qatar) or remote — confirm it fits.")
        return recs[:7]

    @staticmethod
    def _suggest_cv(job: NormalizedJob, bundle: ProfileBundle) -> str | None:
        if not bundle.cv_texts:
            return None
        jd = (job.title or "") + " " + (job.description or "")
        jd_n = normalize(jd)
        best_name, best_ratio = None, -1.0
        for name, text in bundle.cv_texts.items():
            ratio = SequenceMatcher(None, jd_n[:2000], normalize(text)[:2000]).ratio()
            # Filename hints (e.g. cv_fintech_qa.pdf) get a small boost on match.
            if any(tok in jd_n for tok in normalize(name).split("_")):
                ratio += 0.05
            if ratio > best_ratio:
                best_name, best_ratio = name, ratio
        return best_name
