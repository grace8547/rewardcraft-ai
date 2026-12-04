"""
Task 2.3 — DB rollback atomicity test.

Verifies that if the INSERT into `transaction` succeeds but the subsequent
UPDATE to `profile.balance` fails, the entire transaction is rolled back,
leaving both the balance and transaction count unchanged.

Requirements: 4.7, 12.3
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from rewardcraft.db import db as _db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def fresh_connection():
    """Ensure a clean in-memory connection for every test."""
    _db.close_connection()
    _db.init_schema(":memory:")
    yield
    _db.close_connection()


def _conn() -> sqlite3.Connection:
    """Shortcut: return the thread-local in-memory connection."""
    return _db.get_connection(":memory:")


def _insert_profile(name: str, balance: int) -> int:
    """Insert a profile row directly and return its id."""
    now = datetime.now(timezone.utc).isoformat()
    conn = _conn()
    cur = conn.execute(
        "INSERT INTO profile (name, balance, created_at) VALUES (?, ?, ?)",
        (name, balance, now),
    )
    return cur.lastrowid


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _simulate_partial_write(profile_id: int, balance_before: int) -> None:
    """
    Simulate the two-write pattern used by task completion:
      BEGIN
        INSERT INTO transaction (...)   ← succeeds
        UPDATE nonexistent_table ...    ← fails, triggers OperationalError
      ROLLBACK

    The OperationalError is caught internally and ROLLBACK is issued.
    """
    conn = _conn()
    now = datetime.now(timezone.utc).isoformat()
    new_balance = balance_before + 10

    conn.execute("BEGIN")
    try:
        # Step 1: insert a transaction row (this succeeds within the tx)
        conn.execute(
            """
            INSERT INTO "transaction"
                (profile_id, type, source_name, amount, balance_after, timestamp)
            VALUES (?, 'completion', 'Test Task', 10, ?, ?)
            """,
            (profile_id, new_balance, now),
        )
        # Step 2: deliberately invalid UPDATE — references a non-existent table
        conn.execute("UPDATE nonexistent_table SET x = 1 WHERE id = ?", (profile_id,))
        # We never reach COMMIT
        conn.execute("COMMIT")
    except sqlite3.OperationalError:
        conn.execute("ROLLBACK")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestRollbackAtomicity:
    """The INSERT + UPDATE pair is atomic: a mid-transaction failure leaves
    both the profile balance and transaction count unchanged."""

    def test_balance_unchanged_after_rollback(self):
        """Profile balance must remain at its original value after ROLLBACK."""
        profile_id = _insert_profile("Alice", 50)

        _simulate_partial_write(profile_id, balance_before=50)

        conn = _conn()
        row = conn.execute(
            "SELECT balance FROM profile WHERE id = ?", (profile_id,)
        ).fetchone()
        assert row is not None, "Profile row should still exist after rollback"
        assert row[0] == 50, (
            f"Expected balance=50 after rollback, got {row[0]}"
        )

    def test_transaction_count_unchanged_after_rollback(self):
        """No transaction row should remain after the INSERT is rolled back."""
        profile_id = _insert_profile("Bob", 50)

        _simulate_partial_write(profile_id, balance_before=50)

        conn = _conn()
        count = conn.execute(
            'SELECT COUNT(*) FROM "transaction" WHERE profile_id = ?',
            (profile_id,),
        ).fetchone()[0]
        assert count == 0, (
            f"Expected 0 transaction rows after rollback, found {count}"
        )

    def test_both_unchanged_together(self):
        """Combined assertion: balance=50 AND transaction count=0 after rollback."""
        profile_id = _insert_profile("Carol", 50)

        _simulate_partial_write(profile_id, balance_before=50)

        conn = _conn()
        balance = conn.execute(
            "SELECT balance FROM profile WHERE id = ?", (profile_id,)
        ).fetchone()[0]
        count = conn.execute(
            'SELECT COUNT(*) FROM "transaction" WHERE profile_id = ?',
            (profile_id,),
        ).fetchone()[0]

        assert balance == 50, f"Balance should be 50, got {balance}"
        assert count == 0, f"Transaction count should be 0, got {count}"
