"""SQLite connection management and migration runner.

Design:
  * One ``Database`` owns a single ``sqlite3.Connection`` (WAL mode), shared
    across threads with ``check_same_thread=False``. Per the architecture, all
    WRITES are serialized through the single background Worker thread, so there
    is never concurrent writing; reads are safe under WAL.
  * Migrations are plain ``.sql`` files named ``NNNN_description.sql`` in
    ``migrations/``. The integer prefix is the version. Applied versions are
    recorded in ``schema_migrations``; startup applies any newer files in order,
    each inside its own transaction.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

MIGRATIONS_DIR: Path = Path(__file__).resolve().parent / "migrations"
_MIGRATION_RE = re.compile(r"^(\d+)_.*\.sql$")


class Database:
    """Owns the SQLite connection and applies migrations."""

    def __init__(self, db_path: Path, migrations_dir: Path = MIGRATIONS_DIR) -> None:
        self._db_path = db_path
        self._migrations_dir = migrations_dir
        self._conn: sqlite3.Connection | None = None

    # -- lifecycle ----------------------------------------------------------
    def connect(self) -> sqlite3.Connection:
        """Open the connection (idempotent) and apply pragmas."""
        if self._conn is not None:
            return self._conn

        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            self._db_path,
            check_same_thread=False,  # writes serialized via Worker; reads safe under WAL
            isolation_level=None,     # autocommit; we manage transactions explicitly
        )
        conn.row_factory = sqlite3.Row
        # Pragmas for durability + concurrency on a single-writer local app.
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        self._conn = conn
        logger.debug("Opened SQLite database at %s", self._db_path)
        return conn

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            return self.connect()
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    # -- transactions -------------------------------------------------------
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Explicit transaction context. Commits on success, rolls back on error."""
        conn = self.conn
        conn.execute("BEGIN;")
        try:
            yield conn
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        else:
            conn.execute("COMMIT;")

    # -- migrations ---------------------------------------------------------
    def _ensure_migrations_table(self) -> None:
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "  version INTEGER PRIMARY KEY,"
            "  name    TEXT NOT NULL,"
            "  applied_at TEXT NOT NULL DEFAULT (datetime('now'))"
            ");"
        )

    def _applied_versions(self) -> set[int]:
        rows = self.conn.execute("SELECT version FROM schema_migrations;").fetchall()
        return {int(r["version"]) for r in rows}

    def _discover_migrations(self) -> list[tuple[int, Path]]:
        found: list[tuple[int, Path]] = []
        for path in sorted(self._migrations_dir.glob("*.sql")):
            m = _MIGRATION_RE.match(path.name)
            if not m:
                logger.warning("Ignoring non-migration file in migrations dir: %s", path.name)
                continue
            found.append((int(m.group(1)), path))
        found.sort(key=lambda t: t[0])
        return found

    def migrate(self) -> int:
        """Apply any pending migrations in order. Returns number applied."""
        self.connect()
        self._ensure_migrations_table()
        applied = self._applied_versions()
        pending = [(v, p) for v, p in self._discover_migrations() if v not in applied]

        if not pending:
            logger.info("Database schema up to date (version %s).", max(applied, default=0))
            return 0

        for version, path in pending:
            sql = path.read_text(encoding="utf-8")
            logger.info("Applying migration %04d (%s)...", version, path.name)
            # executescript() issues its own COMMIT, so we cannot wrap it in a
            # manual BEGIN/COMMIT. Instead we embed BEGIN/COMMIT in the script
            # itself (atomic), recording the version inside the same transaction.
            safe_name = path.name.replace("'", "''")
            script = (
                "BEGIN;\n"
                f"{sql}\n"
                "INSERT INTO schema_migrations (version, name) VALUES "
                f"({version}, '{safe_name}');\n"
                "COMMIT;"
            )
            try:
                self.conn.executescript(script)
            except Exception:
                # Roll back any partial state from the failed script.
                try:
                    self.conn.execute("ROLLBACK;")
                except sqlite3.OperationalError:
                    pass
                raise
        logger.info("Applied %d migration(s); schema now at version %d.",
                    len(pending), pending[-1][0])
        return len(pending)

    # -- convenience read helpers ------------------------------------------
    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, params).fetchone()
