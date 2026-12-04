"""
RewardCraft AI — reward service.

CRUD for Reward records plus atomic reward redemption (balance deduction).
All public functions accept an optional *db_path*, forwarded to the
database layer.

Timestamps are stored as naive local time, ``isoformat(timespec="seconds")``,
the same format used by ``task_service``.
"""
from __future__ import annotations

import math
import sqlite3
from datetime import datetime

from rewardcraft.db import db as _db
from rewardcraft.models.models import Reward, Transaction
from rewardcraft.services.exceptions import (
    InsufficientBalanceError,
    NotFoundError,
    OwnershipError,
    RewardUnavailableError,
    ValidationError,
)
from rewardcraft.services.timeutil import format_ts, normalize_now, parse_ts

_MAX_NAME_LEN = 100
_MAX_DESC_LEN = 500
_MIN_COST = 1
_MAX_COST = 99_999
_UPDATABLE_FIELDS = (
    "name",
    "description",
    "cost",
    "desirability",
    "target_redemptions_per_week",
)
_REWARD_COLUMNS = (
    "id, profile_id, name, description, cost, desirability, "
    "target_redemptions_per_week"
)


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_field(field: str, value: object) -> object:
    """Validate one reward field; return the normalised value."""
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
    if field == "cost":
        if not _is_int(value) or not (_MIN_COST <= value <= _MAX_COST):
            raise ValidationError(
                "cost",
                f"Cost must be an integer between {_MIN_COST} and {_MAX_COST}.",
            )
        return value
    if field == "desirability":
        if value is not None and (not _is_int(value) or not (1 <= value <= 5)):
            raise ValidationError(
                "desirability", "Desirability must be an integer between 1 and 5."
            )
        return value
    if field == "target_redemptions_per_week":
        if value is not None:
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValidationError(
                    "target_redemptions_per_week",
                    "Target redemptions per week must be a positive number.",
                )
            value = float(value)
        return value
    raise ValidationError(field, "Unknown field.")


def _row_to_reward(row: tuple) -> Reward:
    return Reward(
        id=row[0],
        profile_id=row[1],
        name=row[2],
        description=row[3],
        cost=row[4],
        desirability=row[5],
        target_redemptions_per_week=row[6],
    )


def _ts(dt: datetime) -> str:
    """Canonical timestamp string (same format as task_service)."""
    return format_ts(dt)


def _get_owned_reward(
    profile_id: int, reward_id: int, db_path: str | None
) -> Reward:
    """Load a reward, raising NotFoundError, then OwnershipError."""
    cur = _db.execute(
        f"SELECT {_REWARD_COLUMNS} FROM reward WHERE id = ?",
        (reward_id,),
        db_path=db_path,
    )
    row = cur.fetchone()
    if row is None:
        raise NotFoundError("reward", reward_id)
    reward = _row_to_reward(row)
    if reward.profile_id != profile_id:
        raise OwnershipError("reward", reward_id)
    return reward


def _require_profile(profile_id: int, db_path: str | None) -> None:
    cur = _db.execute(
        "SELECT 1 FROM profile WHERE id = ?", (profile_id,), db_path=db_path
    )
    if cur.fetchone() is None:
        raise NotFoundError("profile", profile_id)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def list_rewards(profile_id: int, db_path: str | None = None) -> list[Reward]:
    """Return the profile's rewards sorted case-insensitively by name."""
    cur = _db.execute(
        f"SELECT {_REWARD_COLUMNS} FROM reward WHERE profile_id = ? "
        "ORDER BY name COLLATE NOCASE ASC, id ASC",
        (profile_id,),
        db_path=db_path,
    )
    return [_row_to_reward(r) for r in cur.fetchall()]


def create_reward(
    profile_id: int,
    name: str,
    description: str,
    cost: int,
    desirability: int | None = None,
    target_redemptions_per_week: float | None = None,
    db_path: str | None = None,
) -> Reward:
    """Validate and insert a new reward for *profile_id*."""
    values = {
        "name": name,
        "description": description,
        "cost": cost,
        "desirability": desirability,
        "target_redemptions_per_week": target_redemptions_per_week,
    }
    clean = {k: _validate_field(k, v) for k, v in values.items()}
    _require_profile(profile_id, db_path)
    cur = _db.execute(
        "INSERT INTO reward (profile_id, name, description, cost, desirability, "
        "                    target_redemptions_per_week) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            profile_id,
            clean["name"],
            clean["description"],
            clean["cost"],
            clean["desirability"],
            clean["target_redemptions_per_week"],
        ),
        db_path=db_path,
    )
    return _get_owned_reward(profile_id, cur.lastrowid, db_path)


def update_reward(
    profile_id: int, reward_id: int, db_path: str | None = None, **fields: object
) -> Reward:
    """Update the given fields of a reward and return the updated reward."""
    unknown = [k for k in fields if k not in _UPDATABLE_FIELDS]
    if unknown:
        raise ValidationError(unknown[0], "Unknown or non-editable field.")
    _get_owned_reward(profile_id, reward_id, db_path)
    clean = {k: _validate_field(k, v) for k, v in fields.items()}
    if clean:
        assignments = ", ".join(f"{k} = ?" for k in clean)  # keys are whitelisted
        _db.execute(
            f"UPDATE reward SET {assignments} WHERE id = ?",
            (*clean.values(), reward_id),
            db_path=db_path,
        )
    return _get_owned_reward(profile_id, reward_id, db_path)


def delete_reward(
    profile_id: int, reward_id: int, db_path: str | None = None
) -> None:
    """Delete a reward; transaction history is kept (reward_id becomes NULL)."""
    _get_owned_reward(profile_id, reward_id, db_path)
    _db.execute("DELETE FROM reward WHERE id = ?", (reward_id,), db_path=db_path)


def redeem_reward(
    profile_id: int,
    reward_id: int,
    now: datetime | None = None,
    db_path: str | None = None,
) -> Transaction:
    """Deduct the reward's cost atomically and record a redemption.

    Raises
    ------
    NotFoundError, OwnershipError, RewardUnavailableError,
    InsufficientBalanceError, DatabaseError
    """
    now = normalize_now(now)
    _require_profile(profile_id, db_path)
    _get_owned_reward(profile_id, reward_id, db_path)

    conn = _db.get_connection(db_path)
    timestamp = _ts(now)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            # Re-read inside the transaction: the reward may have changed or
            # vanished since the lookup above.
            reward_row = conn.execute(
                "SELECT name, cost FROM reward WHERE id = ? AND profile_id = ?",
                (reward_id, profile_id),
            ).fetchone()
            if reward_row is None:
                raise RewardUnavailableError(
                    f"Reward {reward_id} is no longer available."
                )
            name, cost = reward_row
            bal_row = conn.execute(
                "SELECT balance FROM profile WHERE id = ?", (profile_id,)
            ).fetchone()
            if bal_row is None:
                raise NotFoundError("profile", profile_id)
            balance = bal_row[0]
            if balance < cost:
                raise InsufficientBalanceError(cost - balance)
            new_balance = balance - cost
            cur = conn.execute(
                'INSERT INTO "transaction" (profile_id, type, source_name, amount, '
                "                           balance_after, timestamp, task_id, reward_id) "
                "VALUES (?, 'redemption', ?, ?, ?, ?, NULL, ?)",
                (profile_id, name, -cost, new_balance, timestamp, reward_id),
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
        raise _db.DatabaseError(f"Reward redemption failed: {exc}", cause=exc) from exc

    return Transaction(
        id=txn_id,
        profile_id=profile_id,
        type="redemption",
        source_name=name,
        amount=-cost,
        balance_after=new_balance,
        timestamp=parse_ts(timestamp),
        task_id=None,
        reward_id=reward_id,
    )
