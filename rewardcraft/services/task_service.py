"""
RewardCraft AI — task service.

CRUD for Task records plus atomic task completion (points award with
recurrence enforcement).  All public functions accept an optional *db_path*
as the last parameter, forwarded to the database layer.

Timestamps are stored as naive local time, ``isoformat(timespec="seconds")``,
so lexicographic string comparison equals chronological comparison.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from rewardcraft.db import db as _db
from rewardcraft.models.models import Task, Transaction
from rewardcraft.services.exceptions import (
    NotFoundError,
    OwnershipError,
    RecurrenceLimitError,
    ValidationError,
)
from rewardcraft.services.timeutil import format_ts, normalize_now, parse_ts

_MAX_NAME_LEN = 100
_MAX_DESC_LEN = 500
_MIN_POINTS = 1
_MAX_POINTS = 10_000
_VALID_RECURRENCE = (None, "daily", "weekly")
_UPDATABLE_FIELDS = (
    "name",
    "description",
    "point_value",
    "recurrence",
    "estimated_duration_minutes",
    "difficulty",
)
_TASK_COLUMNS = (
    "id, profile_id, name, description, point_value, recurrence, "
    "estimated_duration_minutes, difficulty"
)


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_field(field: str, value: object) -> object:
    """Validate one task field; return the normalised value."""
    if field == "name":
        if not isinstance(value, str) or not value.strip():
            raise ValidationError("name", "Name must not be empty.")
        value = value.strip()
        if len(value) > _MAX_NAME_LEN:
            raise ValidationError(
                "name", f"Name must not exceed {_MAX_NAME_LEN} characters."
            )
        return value
    if field == "description":
        if not isinstance(value, str):
            raise ValidationError("description", "Description must be text.")
        if len(value) > _MAX_DESC_LEN:
            raise ValidationError(
                "description",
                f"Description must not exceed {_MAX_DESC_LEN} characters.",
            )
        return value
    if field == "point_value":
        if not _is_int(value) or not (_MIN_POINTS <= value <= _MAX_POINTS):
            raise ValidationError(
                "point_value",
                f"Point value must be an integer between {_MIN_POINTS} and {_MAX_POINTS}.",
            )
        return value
    if field == "recurrence":
        if value not in _VALID_RECURRENCE:
            raise ValidationError(
                "recurrence", "Recurrence must be None, 'daily' or 'weekly'."
            )
        return value
    if field == "estimated_duration_minutes":
        if value is not None and (not _is_int(value) or value <= 0):
            raise ValidationError(
                "estimated_duration_minutes",
                "Estimated duration must be a positive integer.",
            )
        return value
    if field == "difficulty":
        if value is not None and (not _is_int(value) or not (1 <= value <= 5)):
            raise ValidationError(
                "difficulty", "Difficulty must be an integer between 1 and 5."
            )
        return value
    raise ValidationError(field, "Unknown field.")


def _row_to_task(row: tuple) -> Task:
    return Task(
        id=row[0],
        profile_id=row[1],
        name=row[2],
        description=row[3],
        point_value=row[4],
        recurrence=row[5],
        estimated_duration_minutes=row[6],
        difficulty=row[7],
    )


def _ts(dt: datetime) -> str:
    """Canonical timestamp string used for storage and range queries."""
    return format_ts(dt)


def _period_bounds(recurrence: str, now: datetime) -> tuple[datetime, datetime]:
    """Return ``(period_start, period_end)`` for *recurrence* containing *now*.

    daily: local midnight of *now* to the next midnight.
    weekly: Monday 00:00 of *now*'s week to the following Monday 00:00.
    """
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if recurrence == "daily":
        return day_start, day_start + timedelta(days=1)
    if recurrence == "weekly":
        week_start = day_start - timedelta(days=now.weekday())
        return week_start, week_start + timedelta(days=7)
    raise ValueError(f"Unsupported recurrence: {recurrence!r}")


def _get_owned_task(profile_id: int, task_id: int, db_path: str | None) -> Task:
    """Load a task, raising NotFoundError, then OwnershipError."""
    cur = _db.execute(
        f"SELECT {_TASK_COLUMNS} FROM task WHERE id = ?",
        (task_id,),
        db_path=db_path,
    )
    row = cur.fetchone()
    if row is None:
        raise NotFoundError("task", task_id)
    task = _row_to_task(row)
    if task.profile_id != profile_id:
        raise OwnershipError("task", task_id)
    return task


def _require_profile(profile_id: int, db_path: str | None) -> None:
    cur = _db.execute(
        "SELECT 1 FROM profile WHERE id = ?", (profile_id,), db_path=db_path
    )
    if cur.fetchone() is None:
        raise NotFoundError("profile", profile_id)


def _completions_in_period(
    conn: sqlite3.Connection,
    profile_id: int,
    task_id: int,
    start: datetime,
    end: datetime,
) -> int:
    return conn.execute(
        'SELECT COUNT(*) FROM "transaction" '
        "WHERE profile_id = ? AND task_id = ? AND type = 'completion' "
        "AND timestamp >= ? AND timestamp < ?",
        (profile_id, task_id, _ts(start), _ts(end)),
    ).fetchone()[0]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def list_tasks(profile_id: int, db_path: str | None = None) -> list[Task]:
    """Return the profile's tasks sorted case-insensitively by name."""
    cur = _db.execute(
        f"SELECT {_TASK_COLUMNS} FROM task WHERE profile_id = ? "
        "ORDER BY name COLLATE NOCASE ASC, id ASC",
        (profile_id,),
        db_path=db_path,
    )
    return [_row_to_task(r) for r in cur.fetchall()]


def create_task(
    profile_id: int,
    name: str,
    description: str,
    point_value: int,
    recurrence: str | None,
    estimated_duration_minutes: int | None,
    difficulty: int | None,
    db_path: str | None = None,
) -> Task:
    """Validate and insert a new task for *profile_id*."""
    values = {
        "name": name,
        "description": description,
        "point_value": point_value,
        "recurrence": recurrence,
        "estimated_duration_minutes": estimated_duration_minutes,
        "difficulty": difficulty,
    }
    clean = {k: _validate_field(k, v) for k, v in values.items()}
    _require_profile(profile_id, db_path)
    cur = _db.execute(
        "INSERT INTO task (profile_id, name, description, point_value, recurrence, "
        "                  estimated_duration_minutes, difficulty) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            profile_id,
            clean["name"],
            clean["description"],
            clean["point_value"],
            clean["recurrence"],
            clean["estimated_duration_minutes"],
            clean["difficulty"],
        ),
        db_path=db_path,
    )
    return _get_owned_task(profile_id, cur.lastrowid, db_path)


def update_task(
    profile_id: int, task_id: int, db_path: str | None = None, **fields: object
) -> Task:
    """Update the given fields of a task and return the updated task."""
    unknown = [k for k in fields if k not in _UPDATABLE_FIELDS]
    if unknown:
        raise ValidationError(unknown[0], "Unknown or non-editable field.")
    _get_owned_task(profile_id, task_id, db_path)
    clean = {k: _validate_field(k, v) for k, v in fields.items()}
    if clean:
        assignments = ", ".join(f"{k} = ?" for k in clean)  # keys are whitelisted
        _db.execute(
            f"UPDATE task SET {assignments} WHERE id = ?",
            (*clean.values(), task_id),
            db_path=db_path,
        )
    return _get_owned_task(profile_id, task_id, db_path)


def delete_task(
    profile_id: int, task_id: int, db_path: str | None = None
) -> None:
    """Delete a task; transaction history is kept (task_id becomes NULL)."""
    _get_owned_task(profile_id, task_id, db_path)
    _db.execute("DELETE FROM task WHERE id = ?", (task_id,), db_path=db_path)


def complete_task(
    profile_id: int,
    task_id: int,
    now: datetime | None = None,
    db_path: str | None = None,
) -> Transaction:
    """Award the task's points atomically, enforcing recurrence limits.

    Raises
    ------
    NotFoundError, OwnershipError, RecurrenceLimitError, DatabaseError
    """
    now = normalize_now(now)
    task = _get_owned_task(profile_id, task_id, db_path)
    _require_profile(profile_id, db_path)

    bounds: tuple[datetime, datetime] | None = None
    if task.recurrence is not None:
        bounds = _period_bounds(task.recurrence, now)
        # Fast pre-check (authoritative recheck happens inside the transaction).
        conn0 = _db.get_connection(db_path)
        if _completions_in_period(conn0, profile_id, task_id, *bounds) >= 1:
            raise RecurrenceLimitError(bounds[1])

    conn = _db.get_connection(db_path)
    timestamp = _ts(now)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT balance FROM profile WHERE id = ?", (profile_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("profile", profile_id)
            if bounds is not None:
                if _completions_in_period(conn, profile_id, task_id, *bounds) >= 1:
                    raise RecurrenceLimitError(bounds[1])
            new_balance = row[0] + task.point_value
            cur = conn.execute(
                'INSERT INTO "transaction" (profile_id, type, source_name, amount, '
                "                           balance_after, timestamp, task_id, reward_id) "
                "VALUES (?, 'completion', ?, ?, ?, ?, ?, NULL)",
                (
                    profile_id,
                    task.name,
                    task.point_value,
                    new_balance,
                    timestamp,
                    task_id,
                ),
            )
            txn_id = cur.lastrowid
            conn.execute(
                "UPDATE profile SET balance = ? WHERE id = ?",
                (new_balance, profile_id),
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    except sqlite3.Error as exc:
        raise _db.DatabaseError(f"Task completion failed: {exc}", cause=exc) from exc

    return Transaction(
        id=txn_id,
        profile_id=profile_id,
        type="completion",
        source_name=task.name,
        amount=task.point_value,
        balance_after=new_balance,
        timestamp=parse_ts(timestamp),
        task_id=task_id,
        reward_id=None,
    )
