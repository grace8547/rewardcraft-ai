"""
RewardCraft AI — SQLite database helpers.

Provides thread-local connection management and thin wrappers around
sqlite3 operations.  All sqlite3.Error exceptions are re-raised as
DatabaseError so callers never need to import sqlite3 directly.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from rewardcraft import config

# ---------------------------------------------------------------------------
# Thread-local storage — one connection per thread.
# ---------------------------------------------------------------------------
_local = threading.local()


# ---------------------------------------------------------------------------
# Custom exception
# ---------------------------------------------------------------------------

class DatabaseError(Exception):
    """Wraps sqlite3.Error (and OSError for file-read failures).

    Attributes
    ----------
    cause : Exception | None
        The original exception that triggered this error, if any.
    """

    def __init__(self, message: str, cause: Exception | None = None) -> None:
        super().__init__(message)
        self.cause = cause


# ---------------------------------------------------------------------------
# Connection management
# ---------------------------------------------------------------------------

def _is_closed(conn: sqlite3.Connection) -> bool:
    """Return True if *conn* is no longer usable."""
    try:
        conn.execute("SELECT 1")
        return False
    except Exception:
        return True


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Return a thread-local sqlite3 connection, creating one if necessary.

    Parameters
    ----------
    db_path:
        Path to the SQLite database file.  Defaults to ``config.DB_PATH``
        when *None*.

    Raises
    ------
    DatabaseError
        If the connection cannot be opened or the PRAGMAs fail.
    """
    resolved_path = db_path if db_path is not None else config.DB_PATH

    existing: sqlite3.Connection | None = getattr(_local, "connection", None)
    if existing is not None and not _is_closed(existing):
        return existing

    try:
        conn = sqlite3.connect(resolved_path, check_same_thread=False)
        # Manual transaction control — the caller issues BEGIN/COMMIT/ROLLBACK.
        conn.isolation_level = None
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
    except sqlite3.Error as exc:
        raise DatabaseError(f"Failed to open database at '{resolved_path}': {exc}", cause=exc) from exc

    _local.connection = conn
    return conn


def close_connection() -> None:
    """Close and remove the thread-local connection, if one exists.

    Safe to call even when no connection has been opened.  Primarily
    useful in tests to reset state between test cases.
    """
    conn: sqlite3.Connection | None = getattr(_local, "connection", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
        _local.connection = None


# ---------------------------------------------------------------------------
# DML / query helpers
# ---------------------------------------------------------------------------

def execute(
    sql: str,
    params: tuple = (),
    db_path: str | None = None,
) -> sqlite3.Cursor:
    """Execute *sql* with *params* and return the resulting cursor.

    Raises
    ------
    DatabaseError
        On any sqlite3.Error.
    """
    try:
        conn = get_connection(db_path)
        return conn.execute(sql, params)
    except DatabaseError:
        raise
    except sqlite3.Error as exc:
        raise DatabaseError(f"Query failed: {exc}", cause=exc) from exc


def execute_many(
    sql: str,
    rows: list[tuple],
    db_path: str | None = None,
) -> None:
    """Execute *sql* once for each row in *rows*.

    Raises
    ------
    DatabaseError
        On any sqlite3.Error.
    """
    try:
        conn = get_connection(db_path)
        conn.executemany(sql, rows)
    except DatabaseError:
        raise
    except sqlite3.Error as exc:
        raise DatabaseError(f"Batch execution failed: {exc}", cause=exc) from exc


# ---------------------------------------------------------------------------
# Schema initialisation
# ---------------------------------------------------------------------------

def init_schema(db_path: str | None = None) -> None:
    """Create all tables and indexes defined in ``db/schema.sql``.

    Idempotent — safe to call on every application start because every
    DDL statement in schema.sql uses ``IF NOT EXISTS``.

    Raises
    ------
    DatabaseError
        If the schema file cannot be read or the SQL cannot be executed.
    """
    schema_path = Path(__file__).parent / "schema.sql"
    try:
        sql_text = schema_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DatabaseError(f"Cannot read schema file '{schema_path}': {exc}", cause=exc) from exc

    try:
        conn = get_connection(db_path)
        conn.executescript(sql_text)
    except DatabaseError:
        raise
    except sqlite3.Error as exc:
        raise DatabaseError(f"Schema initialisation failed: {exc}", cause=exc) from exc
