"""Phase 1 foundation tests: bootstrap, migrations, config load + sync.

Everything runs against a throwaway temp directory so no real user data or DB
is touched. These tests pin the contracts the later phases build on.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from jobhunterai.core.container import Container
from jobhunterai.core.exceptions import ConfigError
from jobhunterai.core.registry import PluginRegistry
from jobhunterai.core.worker import Worker
from jobhunterai.data.db import Database
from jobhunterai.infra.config_store import ConfigStore
from jobhunterai.infra.seed_templates import ensure_seed_templates
from jobhunterai.settings import AppConfig


@pytest.fixture()
def container(tmp_path: Path) -> Container:
    c = Container.build(root=tmp_path)
    yield c
    c.shutdown()


def test_bootstrap_creates_db_seeds_and_syncs(container: Container) -> None:
    summary = container.startup()

    assert summary["migrations_applied"] >= 1
    assert set(summary["seeds_created"]) == {
        "skills.csv", "sources.csv", "search_profiles.csv", "answers.csv", "api_keys.csv",
    }
    assert container.config.db_path.exists()

    counts = summary["config_counts"]
    assert counts["sources"] >= 3      # seed ships company boards + aggregators
    assert counts["profiles"] == 4
    assert counts["skills"] > 0
    assert counts["answers"] > 0

    # Exactly one active profile is enforced.
    active = container.config_service.get_active_profile()
    assert active is not None


def test_migrations_are_idempotent(tmp_path: Path) -> None:
    db = Database(tmp_path / "x.db")
    first = db.migrate()       # applies all pending migrations
    assert first >= 1
    assert db.migrate() == 0   # nothing pending second time
    db.close()


def test_fts_table_and_triggers_exist(tmp_path: Path) -> None:
    db = Database(tmp_path / "x.db")
    db.migrate()
    rows = db.query(
        "SELECT name FROM sqlite_master WHERE type IN ('table','trigger')"
    )
    names = {r["name"] for r in rows}
    assert "jobs_fts" in names
    assert {"jobs_ai", "jobs_ad", "jobs_au"} <= names
    db.close()


def test_config_resync_is_idempotent(container: Container) -> None:
    container.startup()
    first = container.config_service.sync_all()
    second = container.config_service.sync_all()
    assert first == second
    # No duplicate sources after a second sync.
    n = container.db.query_one("SELECT COUNT(*) n FROM sources")["n"]
    assert n == first["sources"]


def test_missing_config_raises_configerror(tmp_path: Path) -> None:
    config = AppConfig.create_default(tmp_path)
    config.ensure_dirs()
    store = ConfigStore(config)
    with pytest.raises(ConfigError):
        store.load_skills()  # no skills.xlsx generated yet


def test_seed_templates_do_not_overwrite(tmp_path: Path) -> None:
    config = AppConfig.create_default(tmp_path)
    config.ensure_dirs()
    created_first = ensure_seed_templates(config)
    assert len(created_first) == 5
    created_second = ensure_seed_templates(config)
    assert created_second == []  # existing files left intact


def test_plugin_registry_basics() -> None:
    reg: PluginRegistry[object] = PluginRegistry("widget")

    @reg.register("Alpha")
    class Alpha:  # noqa: D401
        pass

    assert "alpha" in reg
    assert reg.resolve("ALPHA") is Alpha
    with pytest.raises(KeyError):
        reg.resolve("missing")
    with pytest.raises(ValueError):
        reg.register("alpha")(Alpha)  # duplicate


def test_worker_runs_and_returns_result() -> None:
    w = Worker()
    try:
        fut = w.submit(lambda a, b: a + b, 2, 3)
        assert fut.result(timeout=5) == 5
    finally:
        w.stop()
