"""Filesystem access for CV versions and the knowledge base."""

from __future__ import annotations

import logging
from pathlib import Path

from jobhunterai.infra.cv_parser import extract_text
from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)

_CV_SUFFIXES = {".pdf", ".docx", ".txt"}
_KNOWLEDGE_SUFFIXES = {".md", ".txt"}


class FileStore:
    def __init__(self, config: AppConfig) -> None:
        self._config = config

    def list_cv_files(self) -> list[Path]:
        if not self._config.cv_dir.exists():
            return []
        return sorted(
            p for p in self._config.cv_dir.iterdir()
            if p.is_file() and p.suffix.lower() in _CV_SUFFIXES
        )

    def load_cv_texts(self) -> dict[str, str]:
        """Return {filename: extracted_text} for all CVs (empty text if unparsable)."""
        texts: dict[str, str] = {}
        for path in self.list_cv_files():
            text = extract_text(path)
            texts[path.name] = text
            logger.info("Loaded CV '%s' (%d chars)", path.name, len(text))
        return texts

    def load_knowledge_text(self) -> str:
        """Concatenate all knowledge-base notes into one block."""
        if not self._config.knowledge_dir.exists():
            return ""
        blocks: list[str] = []
        for path in sorted(self._config.knowledge_dir.iterdir()):
            if path.is_file() and path.suffix.lower() in _KNOWLEDGE_SUFFIXES:
                blocks.append(path.read_text(encoding="utf-8", errors="ignore"))
        text = "\n\n".join(blocks)
        if text:
            logger.info("Loaded knowledge base (%d chars)", len(text))
        return text
