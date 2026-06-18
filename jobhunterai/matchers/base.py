"""AbstractMatcher contract + the matcher registry.

The application depends only on this interface, never on a concrete matcher, so
future backends (Ollama / OpenAI / Claude / Gemini / embeddings) can be added
and selected without touching pipeline or UI code.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from jobhunterai.core.registry import PluginRegistry
from jobhunterai.domain.models import MatchResult, NormalizedJob, ProfileBundle


class AbstractMatcher(ABC):
    """Scores a job against a profile bundle and returns a MatchResult."""

    #: Stable identifier persisted with each result (e.g. "hybrid-v1").
    name: str = "abstract"

    @abstractmethod
    def match(self, job: NormalizedJob, bundle: ProfileBundle) -> MatchResult:
        ...


# Concrete matchers self-register here on import.
matcher_registry: PluginRegistry[AbstractMatcher] = PluginRegistry("matcher")
