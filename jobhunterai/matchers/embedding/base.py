"""EmbeddingBackend interface — a pluggable text-similarity provider.

V1 default is a dependency-free lexical TF-IDF (see ``tfidf.py``). Heavier
backends (sentence-transformers / MiniLM-ONNX) can implement the same interface
without changing the matcher.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class EmbeddingBackend(ABC):
    name: str = "abstract-embedding"

    @abstractmethod
    def similarity(self, text_a: str, text_b: str) -> float:
        """Return a similarity score in [0.0, 1.0]."""
        ...
