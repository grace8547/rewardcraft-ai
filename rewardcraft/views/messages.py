"""Shared exception-to-message mapping for all views (no business logic)."""
from __future__ import annotations

from rewardcraft.db.db import DatabaseError
from rewardcraft.services.exceptions import (
    InsufficientBalanceError,
    NotFoundError,
    OwnershipError,
    RecurrenceLimitError,
    RewardUnavailableError,
    ValidationError,
)


def describe_error(exc: BaseException) -> str:
    """Return a plain-English message for a service/database exception."""
    if isinstance(exc, ValidationError):
        return f"{exc.message} (field: {exc.field})"
    if isinstance(exc, OwnershipError):
        return "That item does not belong to this profile"
    if isinstance(exc, NotFoundError):
        return f"That {exc.entity} could not be found. It may have been deleted."
    if isinstance(exc, RecurrenceLimitError):
        when = exc.next_available.strftime("%Y-%m-%d %H:%M")
        return f"Already done for this period. Available again {when}"
    if isinstance(exc, InsufficientBalanceError):
        return f"You need {exc.shortfall} more points"
    if isinstance(exc, RewardUnavailableError):
        return "That reward no longer exists"
    if isinstance(exc, DatabaseError):
        return "Could not save; your balance was not changed"
    return "Something went wrong. Please try again."
