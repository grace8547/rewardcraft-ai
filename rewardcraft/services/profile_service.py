"""
RewardCraft AI — profile service.

Provides create/read/update operations for Profile records and a one-time
demo-data seeder.  All public functions accept an optional *db_path*
parameter that is forwarded to the database layer; pass ``":memory:"`` in
tests to keep state isolated.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone

from rewardcraft.db import db as _db
from rewardcraft.models.models import Profile
from rewardcraft.services.exceptions import NotFoundError, ValidationError

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_NAME_RE = re.compile(r"[A-Za-z0-9 _-]{1,32}")
_VALID_CATEGORIES = {"fitness", "learning", "creativity", "wellness", "general"}
_MAX_TEXT_LEN = 300


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _row_to_profile(row: tuple) -> Profile:
    """Convert a raw DB row (id, name, balance, created_at, goals,
    goal_category, constraints, reward_preferences) into a *Profile*.
    """
    return Profile(
        id=row[0],
        name=row[1],
        balance=row[2],
        created_at=datetime.fromisoformat(row[3]),
        goals=row[4],
        goal_category=row[5],
        constraints=row[6],
        reward_preferences=row[7],
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def list_profiles(db_path: str | None = None) -> list[Profile]:
    """Return every profile ordered by name (case-insensitive).

    Returns
    -------
    list[Profile]
        May be empty when no profiles have been created yet.
    """
    cur = _db.execute(
        "SELECT id, name, balance, created_at, goals, goal_category, "
        "       constraints, reward_preferences "
        "FROM profile ORDER BY name COLLATE NOCASE ASC",
        db_path=db_path,
    )
    return [_row_to_profile(row) for row in cur.fetchall()]


def create_profile(name: str, db_path: str | None = None) -> Profile:
    """Create a new profile with *name* and return it.

    Parameters
    ----------
    name:
        Must be 1–32 characters containing only letters, digits, spaces,
        hyphens, and underscores.

    Raises
    ------
    ValidationError
        If *name* fails the format check or is already in use.
    """
    if not re.fullmatch(r"[A-Za-z0-9 _-]{1,32}", name):
        raise ValidationError(
            "name",
            "Name must be 1–32 characters and contain only letters, digits, "
            "spaces, hyphens, and underscores.",
        )

    now = datetime.now(timezone.utc).isoformat()

    try:
        cur = _db.execute(
            "INSERT INTO profile (name, balance, created_at, goals, goal_category, "
            "                    constraints, reward_preferences) "
            "VALUES (?, 0, ?, '', 'general', '', '')",
            (name, now),
            db_path=db_path,
        )
    except _db.DatabaseError as exc:
        # DatabaseError wraps sqlite3.Error; check if the cause is an
        # IntegrityError (UNIQUE constraint on name).
        if exc.cause is not None and isinstance(exc.cause, sqlite3.IntegrityError):
            raise ValidationError("name", "A profile with this name already exists.") from exc
        raise

    profile_id = cur.lastrowid
    return load_profile(profile_id, db_path=db_path)


def load_profile(profile_id: int, db_path: str | None = None) -> Profile:
    """Fetch a single profile by primary key.

    Raises
    ------
    NotFoundError
        If no profile with *profile_id* exists.
    """
    cur = _db.execute(
        "SELECT id, name, balance, created_at, goals, goal_category, "
        "       constraints, reward_preferences "
        "FROM profile WHERE id = ?",
        (profile_id,),
        db_path=db_path,
    )
    row = cur.fetchone()
    if row is None:
        raise NotFoundError("profile", profile_id)
    return _row_to_profile(row)


def update_profile_context(
    profile_id: int,
    goals: str,
    goal_category: str,
    constraints: str,
    reward_preferences: str,
    db_path: str | None = None,
) -> Profile:
    """Update the onboarding-context fields for an existing profile.

    Raises
    ------
    ValidationError
        If *goal_category* is not a recognised value, or if any free-text
        field exceeds 300 characters.
    NotFoundError
        If no profile with *profile_id* exists.
    """
    if goal_category not in _VALID_CATEGORIES:
        raise ValidationError(
            "goal_category",
            f"Must be one of: {', '.join(sorted(_VALID_CATEGORIES))}.",
        )

    for field_name, value in (
        ("goals", goals),
        ("constraints", constraints),
        ("reward_preferences", reward_preferences),
    ):
        if len(value) > _MAX_TEXT_LEN:
            raise ValidationError(
                field_name,
                f"Must not exceed {_MAX_TEXT_LEN} characters.",
            )

    # Confirm the profile exists before updating.
    load_profile(profile_id, db_path=db_path)

    _db.execute(
        "UPDATE profile "
        "SET goals = ?, goal_category = ?, constraints = ?, reward_preferences = ? "
        "WHERE id = ?",
        (goals, goal_category, constraints, reward_preferences, profile_id),
        db_path=db_path,
    )
    return load_profile(profile_id, db_path=db_path)


def seed_demo_profiles(db_path: str | None = None) -> None:
    """Populate the database with two demo profiles, tasks, and rewards.

    Idempotent: does nothing when any profiles already exist.
    """
    cur = _db.execute("SELECT COUNT(*) FROM profile", db_path=db_path)
    if cur.fetchone()[0] > 0:
        return

    # ------------------------------------------------------------------
    # Profile 1 — Alex the Athlete
    # ------------------------------------------------------------------
    alex = create_profile("Alex the Athlete", db_path=db_path)
    update_profile_context(
        alex.id,
        goals="Train for a 5K run and improve sleep quality",
        goal_category="fitness",
        constraints="Max 45 minutes per day, avoid high-impact on Tuesdays",
        reward_preferences="Sports gear, healthy snacks, rest days",
        db_path=db_path,
    )

    _db.execute_many(
        "INSERT INTO task (profile_id, name, description, point_value, recurrence, "
        "                  estimated_duration_minutes, difficulty) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (
                alex.id,
                "Morning Run",
                "Run at least 2km outside",
                30,
                "daily",
                30,
                3,
            ),
            (
                alex.id,
                "Evening Stretch",
                "10-minute full-body stretch routine",
                10,
                "daily",
                15,
                1,
            ),
            (
                alex.id,
                "Long Run",
                "Run 5K or more — context: endurance training for race prep, "
                "45 min effort on tired legs",
                60,
                "weekly",
                60,
                4,
            ),
        ],
        db_path=db_path,
    )

    _db.execute_many(
        "INSERT INTO reward (profile_id, name, description, cost, desirability, "
        "                    target_redemptions_per_week) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        [
            (
                alex.id,
                "New Running Shoes",
                "Treat yourself to new gear",
                200,
                5,
                0.1,
            ),
            (
                alex.id,
                "Rest Day",
                "A guilt-free full rest day",
                50,
                4,
                1.0,
            ),
        ],
        db_path=db_path,
    )

    # ------------------------------------------------------------------
    # Profile 2 — Sam the Learner
    # ------------------------------------------------------------------
    sam = create_profile("Sam the Learner", db_path=db_path)
    update_profile_context(
        sam.id,
        goals="Complete an online Python course and read one book per month",
        goal_category="learning",
        constraints="30 minutes max per session, evenings only",
        reward_preferences="Books, coffee shop visits, new keyboard",
        db_path=db_path,
    )

    _db.execute_many(
        "INSERT INTO task (profile_id, name, description, point_value, recurrence, "
        "                  estimated_duration_minutes, difficulty) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (
                sam.id,
                "Coding Practice",
                "Complete one LeetCode or course exercise",
                20,
                "daily",
                30,
                2,
            ),
            (
                sam.id,
                "Read a Chapter",
                "Read at least one chapter of current book",
                15,
                "daily",
                20,
                1,
            ),
            (
                sam.id,
                "Project Work",
                "Work on personal Python project — context: building a web scraper, "
                "requires focused problem-solving for 90 min",
                50,
                "weekly",
                90,
                4,
            ),
        ],
        db_path=db_path,
    )

    _db.execute_many(
        "INSERT INTO reward (profile_id, name, description, cost, desirability, "
        "                    target_redemptions_per_week) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        [
            (
                sam.id,
                "New Tech Book",
                "Buy a new programming or science book",
                80,
                4,
                0.25,
            ),
            (
                sam.id,
                "Coffee Shop Session",
                "Work from a coffee shop for an afternoon",
                30,
                3,
                2.0,
            ),
        ],
        db_path=db_path,
    )
