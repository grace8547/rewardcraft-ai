"""
RewardCraft AI — timestamp helpers.

Policy: all stored and compared timestamps are NAIVE LOCAL WALL-CLOCK strings
in ``YYYY-MM-DDTHH:MM:SS``. Period boundaries (local midnight / Monday 00:00)
are computed with naive wall-clock arithmetic, so a local day is always
midnight to next midnight, even on 23/25-hour DST days. During the fall-back
hour two instants share one string; this is acceptable because ordering uses
the row id and recurrence is per calendar day/week.
"""
from __future__ import annotations

from datetime import datetime


def normalize_now(now: datetime | None) -> datetime:
    """Return a naive local datetime.

    None -> current local time; timezone-aware -> converted to local time with
    tzinfo dropped; naive -> returned unchanged.
    """
    if now is None:
        return datetime.now()
    if now.tzinfo is not None and now.utcoffset() is not None:
        return now.astimezone().replace(tzinfo=None)
    return now


def format_ts(dt: datetime) -> str:
    """Canonical storage string for *dt* (normalized, seconds precision)."""
    return normalize_now(dt).isoformat(timespec="seconds")


def parse_ts(s: str) -> datetime:
    """Parse an ISO string into a naive local datetime."""
    return normalize_now(datetime.fromisoformat(s))
