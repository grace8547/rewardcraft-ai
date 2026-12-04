"""
RewardCraft AI — domain dataclasses.

All dataclasses are plain data containers with no business logic.
Validation lives in the service layer.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class Profile:
    """A named local identity with its own independent reward economy."""
    id: int
    name: str                   # 1-32 chars; letters, digits, spaces, hyphens, underscores
    balance: int                # >= 0, non-negative integer (points)
    created_at: datetime
    # Onboarding context fields (all default to empty / "general")
    goals: str                  # free-text, up to 300 chars
    goal_category: str          # "fitness"|"learning"|"creativity"|"wellness"|"general"
    constraints: str            # free-text, up to 300 chars
    reward_preferences: str     # free-text, up to 300 chars


@dataclass
class ProfileContext:
    """Subset of Profile used by the suggestion subsystem."""
    goals: str
    goal_category: str          # "fitness"|"learning"|"creativity"|"wellness"|"general"
    constraints: str
    reward_preferences: str


@dataclass
class Task:
    """A unit of work defined by the user, worth a fixed number of points."""
    id: int
    profile_id: int
    name: str                               # 1-100 chars, non-whitespace-only
    description: str                        # up to 500 chars
    point_value: int                        # 1-10,000 inclusive
    recurrence: str | None                  # None | "daily" | "weekly"
    estimated_duration_minutes: int | None  # optional; must be > 0 if provided
    difficulty: int | None                  # optional; 1-5 scale if provided


@dataclass
class Reward:
    """An incentive item the user can redeem using their points."""
    id: int
    profile_id: int
    name: str                                   # 1-100 chars
    description: str                            # up to 500 chars
    cost: int                                   # 1-99,999 inclusive (points)
    desirability: int | None                    # optional; 1-5 scale (1=low, 5=high)
    target_redemptions_per_week: float | None   # optional; > 0


@dataclass
class Transaction:
    """An immutable record of a single balance change."""
    id: int
    profile_id: int
    type: str                   # "completion" | "redemption"
    source_name: str            # historical snapshot of task/reward name at event time
    amount: int                 # positive = earned (completion), negative = spent (redemption)
    balance_after: int          # >= 0
    timestamp: datetime
    task_id: int | None         # set on completion rows; None on redemption rows
    reward_id: int | None       # set on redemption rows; None on completion rows


@dataclass
class Suggestion:
    """A proposed point value or redemption cost from the suggestion subsystem."""
    value: int
    reasoning: str              # non-empty plain text explanation
    source: str                 # "Gemini AI" | "Rule-based Estimate"
