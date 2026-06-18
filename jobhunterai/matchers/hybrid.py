"""HybridMatcher — V1 matcher = rule-based requirement coverage + lexical embedding.

Pipeline per job:
  1. RequirementClassifier extracts & classifies requirements (Required/Preferred/Bonus).
  2. EmbeddingBackend gives a JD-vs-candidate semantic similarity.
  3. ScoringRules combines coverage + semantics + title + location into a MatchResult.

Registered as ``hybrid-v1`` so it can be selected by name and swapped later.
"""

from __future__ import annotations

from jobhunterai.domain.models import MatchResult, NormalizedJob, ProfileBundle
from jobhunterai.domain.requirements import RequirementClassifier
from jobhunterai.domain.scoring import ScoringRules, ScoringWeights
from jobhunterai.matchers.base import AbstractMatcher, matcher_registry
from jobhunterai.matchers.embedding.base import EmbeddingBackend
from jobhunterai.matchers.embedding.tfidf import TfidfBackend


@matcher_registry.register("hybrid-v1")
class HybridMatcher(AbstractMatcher):
    name = "hybrid-v1"

    def __init__(
        self,
        embedder: EmbeddingBackend | None = None,
        weights: ScoringWeights | None = None,
    ) -> None:
        self._classifier = RequirementClassifier()
        self._scoring = ScoringRules(weights)
        self._embedder = embedder or TfidfBackend()

    def match(self, job: NormalizedJob, bundle: ProfileBundle) -> MatchResult:
        requirements = self._classifier.classify(job.description or "")
        semantic = self._embedder.similarity(job.description or "", bundle.corpus)
        return self._scoring.score(
            job, bundle, requirements, semantic, matcher_name=self.name
        )
