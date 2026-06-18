"""InterviewPrepService — generate an interview study sheet per job (local, no LLM).

From the job description + the candidate's profile bundle it derives:
  * Likely topics      — the recognized required/preferred terms in the JD,
  * Likely questions   — template questions per topic + general QA + domain +
                         gap-probing questions (the things you'll actually be asked),
  * Strength areas     — requirements you already meet,
  * Knowledge gaps     — what you're missing (hard vs quick-to-learn),
  * Recommendations    — concrete prep actions (STAR stories, ramp answers, salary/notice).

Persists to ``interview_preps`` and saves a Markdown study sheet to data/output/.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from jobhunterai.core.exceptions import JobHunterError
from jobhunterai.data.db import Database
from jobhunterai.domain.enums import RequirementType, TermKind
from jobhunterai.domain.requirements import RequirementClassifier
from jobhunterai.domain.vocab import is_learnable, learnable_prereqs, term_kind
from jobhunterai.services.profile_service import ProfileService
from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)

_DOMAIN_QUESTIONS = {
    "Banking Domain": "What are the key risks when testing core banking transactions, and how do you mitigate them?",
    "Fintech Domain": "How do you validate regulatory compliance (e.g. SAMA / open banking) in a fintech product?",
    "Payments Domain": "Walk me through testing an end-to-end payment flow across card schemes, including chargebacks and settlement.",
    "Insurance Domain": "How do you test policy issuance and claims workflows across multiple insurance lines?",
}

_GENERAL_QA = [
    "Walk me through how you design a risk-based test strategy for a new product.",
    "How do you decide what to automate versus test manually?",
    "Describe your defect lifecycle and how you prioritize bugs under a tight release.",
    "Tell me about a time you reduced production incidents or improved release quality.",
    "Describe a time you established or improved a QA process from scratch.",
]


def _topic_question(term: str) -> str:
    kind = term_kind(term)
    if kind == TermKind.TOOL:
        return f"Describe a project where you used {term}. How did you structure it and what was hard?"
    if kind == TermKind.CERTIFICATION:
        return f"How has your {term} background shaped the way you work?"
    return f"Walk me through your hands-on experience with {term}."


@dataclass
class InterviewPrep:
    topics: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    strengths: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)


class InterviewPrepService:
    def __init__(self, db: Database, profile_service: ProfileService, config: AppConfig) -> None:
        self._db = db
        self._profiles = profile_service
        self._config = config
        self._classifier = RequirementClassifier()

    def generate(self, job_id: int) -> dict:
        job = self._db.query_one(
            "SELECT title, company, location, description, url FROM jobs WHERE id=?", (job_id,)
        )
        if job is None:
            raise JobHunterError(f"No job with id {job_id}")
        bundle = self._profiles.build_bundle()

        reqs = self._classifier.classify(job["description"] or "")
        term_types = RequirementClassifier.aggregate_terms(reqs)
        # Required first, then preferred; certifications excluded from "topics to study".
        required = [t for t, k in term_types.items() if k == RequirementType.REQUIRED]
        preferred = [t for t, k in term_types.items() if k == RequirementType.PREFERRED]
        topics = sorted(required) + sorted(t for t in preferred if t not in required)

        have = [t for t in topics if bundle.has_term(t)]
        missing = [t for t in topics if not bundle.has_term(t)]
        learnable = [t for t in missing if is_learnable(t, bundle.candidate_terms)]
        hard = [t for t in missing if t not in learnable]

        prep = InterviewPrep(
            topics=topics,
            questions=self._questions(topics, missing, bundle),
            strengths=have,
            gaps=([f"{t} (quick to learn)" for t in learnable] + hard),
            recommendations=self._recommendations(have, learnable, hard, job, bundle),
        )

        path = self._save_markdown(job, prep)
        prep_id = self._persist(job_id, prep)
        return {"interview_prep_id": prep_id, "path": str(path), "prep": prep,
                "job_title": job["title"], "company": job["company"]}

    # -- content ------------------------------------------------------------
    def _questions(self, topics: list[str], missing: list[str], bundle) -> list[str]:
        qs: list[str] = []
        # Topic questions (cap to keep it focused).
        for t in topics[:7]:
            qs.append(_topic_question(t))
        # Domain-specific.
        for domain, q in _DOMAIN_QUESTIONS.items():
            if domain in topics:
                qs.append(q)
        # Gap-probing — you WILL be asked about these.
        for t in missing[:3]:
            if is_learnable(t, bundle.candidate_terms):
                qs.append(f"We use {t}. You haven't listed it — how would you get productive quickly?")
            else:
                qs.append(f"We use {t}. What's your exposure, and how would you close that gap?")
        # General QA + behavioural.
        qs.extend(_GENERAL_QA)
        # De-dup, preserve order.
        seen, out = set(), []
        for q in qs:
            if q not in seen:
                seen.add(q)
                out.append(q)
        return out[:14]

    def _recommendations(self, have, learnable, hard, job, bundle) -> list[str]:
        recs: list[str] = []
        if have:
            recs.append(f"Prepare concrete STAR stories for your strengths: {', '.join(have[:5])}.")
        for t in learnable[:3]:
            prereqs = ", ".join(learnable_prereqs(t, bundle.candidate_terms)[:2])
            recs.append(f"Rehearse a confident ramp-up answer for {t}, citing your {prereqs} experience.")
        if hard:
            recs.append(f"Do quick prep on: {', '.join(hard[:4])} (know the basics + how you'd learn fast).")
        company = job["company"] or "the company"
        recs.append(f"Research {company} and the {job['title']} product area, recent news, and competitors.")
        salary = self._answer("salary")
        notice = self._answer("notice") or self._answer("availability")
        ready = [x for x in (f"expected salary ({salary})" if salary else None,
                             f"notice period ({notice})" if notice else None) if x]
        if ready:
            recs.append("Have your answers ready: " + ", ".join(ready) + ".")
        recs.append("Prepare 3-4 questions to ask them (team, QA maturity, release process, roadmap).")
        return recs

    def _answer(self, keyword: str) -> str | None:
        row = self._db.query_one(
            "SELECT answer FROM question_bank WHERE LOWER(pattern) LIKE ? LIMIT 1",
            (f"%{keyword.lower()}%",),
        )
        return row["answer"] if row else None

    # -- output -------------------------------------------------------------
    def _save_markdown(self, job, prep: InterviewPrep) -> "object":
        from pathlib import Path

        def bullets(items):
            return "\n".join(f"- {i}" for i in items) or "- (none)"

        md = (
            f"# Interview Prep — {job['title']}\n"
            f"**{job['company'] or '?'} · {job['location'] or '?'}**\n\n"
            f"{job['url']}\n\n"
            f"## Likely topics\n{bullets(prep.topics)}\n\n"
            f"## Likely questions\n{bullets(prep.questions)}\n\n"
            f"## Your strengths\n{bullets(prep.strengths)}\n\n"
            f"## Knowledge gaps\n{bullets(prep.gaps)}\n\n"
            f"## Preparation recommendations\n{bullets(prep.recommendations)}\n"
        )
        self._config.output_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in " -_" else "_"
                       for c in f"InterviewPrep_{job['company'] or 'Company'}_{job['title']}")
        path: Path = self._config.output_dir / ("_".join(safe.split())[:80] + ".md")
        path.write_text(md, encoding="utf-8")
        return path

    def _persist(self, job_id: int, prep: InterviewPrep) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO interview_preps (job_id, topics, questions, strengths, gaps, "
                "recommendations, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (job_id, json.dumps(prep.topics), json.dumps(prep.questions),
                 json.dumps(prep.strengths), json.dumps(prep.gaps),
                 json.dumps(prep.recommendations), now),
            )
            return int(cur.lastrowid)
