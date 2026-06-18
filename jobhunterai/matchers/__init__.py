"""Matcher plugin layer. AbstractMatcher + HybridMatcher and embedding backends (Phase 2).

Importing this package registers the built-in matchers via the registry.
"""

from jobhunterai.matchers import hybrid as _hybrid  # noqa: F401  (self-registration)
from jobhunterai.matchers.base import AbstractMatcher, matcher_registry

__all__ = ["AbstractMatcher", "matcher_registry"]

