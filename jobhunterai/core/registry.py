"""Generic plugin registry.

Used by both scrapers and matchers (Phases 2/3). Concrete plugins self-register
at import time via the ``register`` decorator; the registry stays agnostic of
any concrete type, satisfying the rule that the core must not depend on specific
websites or matcher implementations.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class PluginRegistry(Generic[T]):
    """A keyed registry of plugin classes/factories."""

    def __init__(self, kind: str) -> None:
        self._kind = kind  # human label for errors, e.g. "scraper"
        self._items: dict[str, type[T]] = {}

    def register(self, key: str) -> Callable[[type[T]], type[T]]:
        """Decorator: ``@registry.register("linkedin")`` registers a class."""
        key_norm = key.strip().lower()

        def _decorator(cls: type[T]) -> type[T]:
            if key_norm in self._items:
                raise ValueError(f"{self._kind} '{key_norm}' is already registered")
            self._items[key_norm] = cls
            return cls

        return _decorator

    def add(self, key: str, cls: type[T]) -> None:
        """Imperative registration (useful in tests)."""
        self._items[key.strip().lower()] = cls

    def get(self, key: str) -> type[T] | None:
        return self._items.get(key.strip().lower())

    def resolve(self, key: str) -> type[T]:
        cls = self.get(key)
        if cls is None:
            raise KeyError(
                f"No {self._kind} registered for '{key}'. "
                f"Available: {sorted(self._items)}"
            )
        return cls

    def keys(self) -> list[str]:
        return sorted(self._items)

    def all(self) -> dict[str, type[T]]:
        return dict(self._items)

    def __contains__(self, key: str) -> bool:
        return key.strip().lower() in self._items

    def __len__(self) -> int:
        return len(self._items)
