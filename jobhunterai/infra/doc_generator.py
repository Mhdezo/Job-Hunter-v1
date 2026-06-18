"""Render a cover letter to DOCX (python-docx) and PDF (reportlab).

PDF uses ReportLab so it never depends on MS Word being installed. Both writers
take a single ``CoverLetterDoc`` value object; the assembly (what to say) lives
in ``services.cover_letter_service`` — this module only does layout.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class CoverLetterDoc:
    candidate_name: str
    contact_line: str          # e.g. "email · phone · location"
    date_str: str
    recipient: str             # e.g. "Hiring Team, Tamara"
    subject: str               # e.g. "Application for Senior QA Engineer"
    body_paragraphs: list[str] = field(default_factory=list)
    sign_off_name: str = ""

    def as_text(self) -> str:
        lines = [self.candidate_name, self.contact_line, "", self.date_str, "",
                 self.recipient, "", self.subject, ""]
        lines += [p for p in self.body_paragraphs]
        lines += ["", "Sincerely,", self.sign_off_name]
        return "\n".join(lines)


def _safe_stem(text: str) -> str:
    keep = "".join(c if c.isalnum() or c in " -_" else "_" for c in text)
    return "_".join(keep.split())[:80] or "cover_letter"


def render_cover_letter(doc: CoverLetterDoc, output_dir: Path, stem: str) -> tuple[Path, Path]:
    """Write <stem>.docx and <stem>.pdf into output_dir. Returns their paths."""
    output_dir.mkdir(parents=True, exist_ok=True)
    base = output_dir / _safe_stem(stem)
    docx_path = base.with_suffix(".docx")
    pdf_path = base.with_suffix(".pdf")
    _render_docx(doc, docx_path)
    _render_pdf(doc, pdf_path)
    logger.info("Cover letter written: %s (+ .pdf)", docx_path.name)
    return docx_path, pdf_path


def _render_docx(doc: CoverLetterDoc, path: Path) -> None:
    from docx import Document
    from docx.shared import Pt

    d = Document()
    style = d.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    name = d.add_paragraph()
    run = name.add_run(doc.candidate_name)
    run.bold = True
    run.font.size = Pt(15)
    d.add_paragraph(doc.contact_line)
    d.add_paragraph("")
    d.add_paragraph(doc.date_str)
    d.add_paragraph(doc.recipient)
    d.add_paragraph("")
    subj = d.add_paragraph()
    subj.add_run(doc.subject).bold = True
    d.add_paragraph("")
    for para in doc.body_paragraphs:
        d.add_paragraph(para)
    d.add_paragraph("")
    d.add_paragraph("Sincerely,")
    d.add_paragraph(doc.sign_off_name)
    d.save(str(path))


def _render_pdf(doc: CoverLetterDoc, path: Path) -> None:
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=styles["Normal"], fontSize=11,
                          leading=15, alignment=TA_LEFT, spaceAfter=8)
    name_style = ParagraphStyle("name", parent=styles["Normal"], fontSize=15, leading=18,
                                spaceAfter=2)
    bold = ParagraphStyle("bold", parent=body, fontName="Helvetica-Bold")

    def esc(t: str) -> str:
        return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    flow = [
        Paragraph(f"<b>{esc(doc.candidate_name)}</b>", name_style),
        Paragraph(esc(doc.contact_line), body),
        Spacer(1, 10),
        Paragraph(esc(doc.date_str), body),
        Paragraph(esc(doc.recipient), body),
        Spacer(1, 6),
        Paragraph(esc(doc.subject), bold),
        Spacer(1, 6),
    ]
    for para in doc.body_paragraphs:
        flow.append(Paragraph(esc(para), body))
    flow += [Spacer(1, 10), Paragraph("Sincerely,", body),
             Paragraph(esc(doc.sign_off_name), body)]

    SimpleDocTemplate(
        str(path), pagesize=A4,
        leftMargin=2.2 * cm, rightMargin=2.2 * cm, topMargin=2 * cm, bottomMargin=2 * cm,
    ).build(flow)
