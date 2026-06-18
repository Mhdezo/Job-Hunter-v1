"""Extract plain text from CV files (PDF / DOCX / TXT), degrading gracefully.

PDF/DOCX parsing depends on optional libraries (pdfminer.six, python-docx). If a
parser isn't installed we log a clear hint and skip that file rather than
crashing — the skills inventory remains the authoritative matching source, so
matching still works without CV text.
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_SUPPORTED = {".pdf", ".docx", ".txt", ".md"}


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    try:
        if suffix in {".txt", ".md"}:
            return path.read_text(encoding="utf-8", errors="ignore")
        if suffix == ".pdf":
            return _extract_pdf(path)
        if suffix == ".docx":
            return _extract_docx(path)
    except Exception:
        logger.exception("Failed to extract text from %s", path.name)
        return ""
    logger.debug("Unsupported CV file type skipped: %s", path.name)
    return ""


def _extract_pdf(path: Path) -> str:
    try:
        from pdfminer.high_level import extract_text as _pdf_extract
    except ImportError:
        logger.warning(
            "pdfminer.six not installed — skipping PDF '%s'. "
            "Run `pip install pdfminer.six` to include CV text in matching.",
            path.name,
        )
        return ""
    return _pdf_extract(str(path)) or ""


def _extract_docx(path: Path) -> str:
    try:
        import docx  # python-docx
    except ImportError:
        logger.warning(
            "python-docx not installed — skipping DOCX '%s'. "
            "Run `pip install python-docx` to include CV text in matching.",
            path.name,
        )
        return ""
    document = docx.Document(str(path))
    return "\n".join(p.text for p in document.paragraphs)
