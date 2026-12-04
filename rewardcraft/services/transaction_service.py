"""
RewardCraft AI — transaction service.

Read-only, paginated access to a profile's transaction history
(newest first).
"""
from __future__ import annotations

from rewardcraft.db import db as _db
from rewardcraft.services.timeutil import parse_ts
from rewardcraft.models.models import Transaction
from rewardcraft.services.exceptions import NotFoundError, ValidationError

_MAX_PAGE_SIZE = 500
_TXN_COLUMNS = (
    "id, profile_id, type, source_name, amount, balance_after, "
    "timestamp, task_id, reward_id"
)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _row_to_transaction(row: tuple) -> Transaction:
    return Transaction(
        id=row[0],
        profile_id=row[1],
        type=row[2],
        source_name=row[3],
        amount=row[4],
        balance_after=row[5],
        timestamp=parse_ts(row[6]),
        task_id=row[7],
        reward_id=row[8],
    )


def get_transactions(
    profile_id: int,
    page: int = 1,
    page_size: int = 50,
    db_path: str | None = None,
) -> tuple[list[Transaction], int]:
    """Return ``(transactions_for_page, total_count)``, newest first.

    Raises
    ------
    ValidationError
        If *page* < 1, *page_size* < 1 or > 500, or either is not an int.
    NotFoundError
        If the profile does not exist.
    """
    if not _is_int(page) or page < 1:
        raise ValidationError("page", "Page must be an integer >= 1.")
    if not _is_int(page_size) or not (1 <= page_size <= _MAX_PAGE_SIZE):
        raise ValidationError(
            "page_size",
            f"Page size must be an integer between 1 and {_MAX_PAGE_SIZE}.",
        )
    exists = _db.execute(
        "SELECT 1 FROM profile WHERE id = ?", (profile_id,), db_path=db_path
    ).fetchone()
    if exists is None:
        raise NotFoundError("profile", profile_id)

    total = _db.execute(
        'SELECT COUNT(*) FROM "transaction" WHERE profile_id = ?',
        (profile_id,),
        db_path=db_path,
    ).fetchone()[0]
    rows = _db.execute(
        f'SELECT {_TXN_COLUMNS} FROM "transaction" WHERE profile_id = ? '
        "ORDER BY id DESC LIMIT ? OFFSET ?",
        (profile_id, page_size, (page - 1) * page_size),
        db_path=db_path,
    ).fetchall()
    return [_row_to_transaction(r) for r in rows], total
