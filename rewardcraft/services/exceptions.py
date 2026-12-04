"""
RewardCraft AI — service-layer exceptions.

All service exceptions inherit from ServiceError so callers can catch
the base class when they need broad handling, or the specific subclass
when they need fine-grained control.
"""
from __future__ import annotations

from datetime import datetime


class ServiceError(Exception):
    """Base class for all service-layer exceptions."""


class ValidationError(ServiceError):
    """Raised when a field value fails business-rule validation.

    Attributes
    ----------
    field : str
        The name of the field that failed validation.
    message : str
        A human-readable description of what went wrong.
    """

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


class NotFoundError(ServiceError):
    """Raised when a requested entity does not exist in the database.

    Attributes
    ----------
    entity : str
        The entity type (e.g. ``"profile"``, ``"task"``).
    id : int
        The id that was not found.
    """

    def __init__(self, entity: str, id: int) -> None:
        super().__init__(f"{entity} with id={id} not found.")
        self.entity = entity
        self.id = id


class OwnershipError(ServiceError):
    """Raised when an entity exists but belongs to a different profile.

    Attributes
    ----------
    entity : str
        The entity type.
    id : int
        The id of the entity.
    """

    def __init__(self, entity: str, id: int) -> None:
        super().__init__(f"{entity} with id={id} does not belong to this profile.")
        self.entity = entity
        self.id = id


class RecurrenceLimitError(ServiceError):
    """Raised when a recurring task cannot be completed again yet.

    Attributes
    ----------
    next_available : datetime
        The earliest datetime at which the task may be completed again.
    """

    def __init__(self, next_available: datetime) -> None:
        super().__init__(
            f"Task cannot be completed again until {next_available.isoformat()}."
        )
        self.next_available = next_available


class InsufficientBalanceError(ServiceError):
    """Raised when a profile does not have enough points to redeem a reward.

    Attributes
    ----------
    shortfall : int
        How many additional points are needed.
    """

    def __init__(self, shortfall: int) -> None:
        super().__init__(f"Insufficient balance; {shortfall} more point(s) needed.")
        self.shortfall = shortfall


class RewardUnavailableError(ServiceError):
    """Raised when a reward cannot be redeemed for a reason other than balance."""
