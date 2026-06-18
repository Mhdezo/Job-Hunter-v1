"""CoverLetterService — generate a tailored cover letter per job (local, no LLM).

Content is assembled from real signals so it stays truthful:
  * matched strengths from the MatchResult → the "I cover your requirements" para;
  * learnable-gap recommendations → an honest "ramp quickly" line;
  * the Knowledge Base (data/knowledge) takes priority for narrative colour (spec);
  * the selected CV provides the candidate name/contact/headline;
  * answers.csv provides availability / notice period.

Outputs DOCX + PDF to data/output/ and records a row in ``cover_letters``,
linking it to the job's application. Never invents employer-specific claims.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timezone

from jobhunterai.core.exceptions import JobHunterError
from jobhunterai.data.db import Database
from jobhunterai.data.repositories.application_repo import ApplicationRepository
from jobhunterai.infra.doc_generator import CoverLetterDoc, render_cover_letter
from jobhunterai.services.profile_service import ProfileService
from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(\+?\d[\d\s().-]{7,}\d)")
_STRENGTH_PREFIX = re.compile(r"^(Meets required|Meets preferred|Bonus):\s*", re.IGNORECASE)


class CoverLetterService:
    def __init__(self, db: Database, profile_service: ProfileService,
                 app_repo: ApplicationRepository, config: AppConfig) -> None:
        self._db = db
        self._profiles = profile_service
        self._apps = app_repo
        self._config = config

    def generate(self, job_id: int, cv_name: str | None = None) -> dict:
        job = self._db.query_one(
            "SELECT title, company, location, description, url FROM jobs WHERE id=?", (job_id,)
        )
        if job is None:
            raise JobHunterError(f"No job with id {job_id}")
        match = self._db.query_one(
            "SELECT strengths, missing_skills, recommendations, cv_suggested "
            "FROM match_results WHERE job_id=? ORDER BY score DESC LIMIT 1", (job_id,)
        )
        bundle = self._profiles.build_bundle()

        cv_used = cv_name or (match["cv_suggested"] if match else None) \
            or (next(iter(bundle.cv_texts), None))
        cv_text = bundle.cv_texts.get(cv_used, "") if cv_used else ""
        name, contact, headline = self._parse_cv(cv_text, bundle)

        doc = CoverLetterDoc(
            candidate_name=name,
            contact_line=contact,
            date_str=date.today().strftime("%d %B %Y"),
            recipient=f"Hiring Team, {job['company']}" if job["company"] else "Hiring Team",
            subject=f"Application for {job['title']}"
                    + (f" — {job['location']}" if job["location"] else ""),
            body_paragraphs=self._build_body(job, match, bundle, headline),
            sign_off_name=name,
        )

        stem = f"CoverLetter_{(job['company'] or 'Company')}_{job['title']}"
        docx_path, pdf_path = render_cover_letter(doc, self._config.output_dir, stem)

        cover_id = self._persist(job_id, cv_used, docx_path, pdf_path, doc.as_text())
        return {
            "cover_letter_id": cover_id,
            "docx_path": str(docx_path),
            "pdf_path": str(pdf_path),
            "cv_used": cv_used,
            "body_text": doc.as_text(),
        }

    # -- content assembly ---------------------------------------------------
    @staticmethod
    def _parse_cv(cv_text: str, bundle) -> tuple[str, str, str]:
        lines = [ln.strip() for ln in cv_text.splitlines() if ln.strip()]
        name = lines[0] if lines else "Candidate"
        if name.isupper():
            name = name.title()
        headline = lines[1] if len(lines) > 1 and len(lines[1]) < 120 else ""
        email = (_EMAIL.search(cv_text) or [None])
        email = email.group(0) if hasattr(email, "group") else None
        phone_m = _PHONE.search(cv_text)
        phone = phone_m.group(0).strip() if phone_m else None
        location = (bundle.profile.locations[0] if bundle.profile.locations else None)
        contact = " · ".join(x for x in (email, phone, location) if x) or ""
        return name, contact, headline

    def _build_body(self, job, match, bundle, headline: str) -> list[str]:
        company = job["company"] or "your company"
        title = job["title"]
        paras: list[str] = []

        # 1) Intro
        intro = f"I am writing to apply for the {title} position at {company}."
        if headline:
            intro += f" As a {headline.split('|')[0].strip()}, I am confident my experience aligns closely with what you are looking for."
        paras.append(intro)

        # 2) Strengths — only real matched requirements
        strengths = self._clean_strengths(match)
        if strengths:
            shown = ", ".join(strengths[:8])
            paras.append(
                f"My background directly covers the core requirements of this role, including "
                f"{shown}. I have applied these across regulated banking, fintech and payments "
                f"environments, with a strong focus on quality, automation, and release confidence."
            )

        # 3) Knowledge base narrative (takes priority over CV wording, per spec)
        kb = (bundle.knowledge_text or "").strip()
        if kb:
            snippet = " ".join(kb.split())[:400]
            paras.append(snippet)

        # 4) Honest learnable-gap framing
        learnable = self._learnable_line(match)
        if learnable:
            paras.append(learnable)

        # 5) Close with availability
        notice = self._answer("notice") or self._answer("availability")
        close = "I would welcome the opportunity to discuss how I can contribute to your team."
        if notice:
            close = f"I am available to start within {notice.lower()}. " + close
        paras.append(close)
        return paras

    @staticmethod
    def _clean_strengths(match) -> list[str]:
        if not match or not match["strengths"]:
            return []
        out = []
        for s in json.loads(match["strengths"]):
            out.append(_STRENGTH_PREFIX.sub("", s).strip())
        # de-dup preserving order
        seen, uniq = set(), []
        for s in out:
            if s.lower() not in seen:
                seen.add(s.lower())
                uniq.append(s)
        return uniq

    @staticmethod
    def _learnable_line(match) -> str | None:
        if not match or not match["recommendations"]:
            return None
        learnable = []
        for rec in json.loads(match["recommendations"]):
            m = re.match(r"'([^']+)' is quick to learn given your ([^—]+)—", rec)
            if m:
                learnable.append((m.group(1).strip(), m.group(2).strip()))
        if not learnable:
            return None
        tools = ", ".join(t for t, _ in learnable[:3])
        adj = re.sub(r"\s*experience\s*$", "", learnable[0][1].strip())
        return (f"While {tools} are newer to my toolkit, my strong foundation in {adj} "
                f"means I can become productive with them quickly.")

    def _answer(self, keyword: str) -> str | None:
        row = self._db.query_one(
            "SELECT answer FROM question_bank WHERE LOWER(pattern) LIKE ? LIMIT 1",
            (f"%{keyword.lower()}%",),
        )
        return row["answer"] if row else None

    # -- persistence --------------------------------------------------------
    def _persist(self, job_id, cv_used, docx_path, pdf_path, body_text) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO cover_letters (job_id, cv_used, docx_path, pdf_path, body_text, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (job_id, cv_used, str(docx_path), str(pdf_path), body_text, now),
            )
            cover_id = int(cur.lastrowid)
        # Link to the application (created lazily if needed).
        app = self._apps.ensure_for_job(job_id)
        self._db.conn.execute(
            "UPDATE applications SET cover_letter_id=?, cv_used=COALESCE(cv_used, ?) WHERE id=?",
            (cover_id, cv_used, app.id),
        )
        return cover_id
