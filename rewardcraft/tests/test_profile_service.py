"""
Task 3.4 — Unit tests for profile_service.

Each test uses a fresh in-memory database so tests are fully isolated.
"""
from __future__ import annotations

import pytest

from rewardcraft.db import db as _db
from rewardcraft.services import profile_service
from rewardcraft.services.exceptions import NotFoundError, ValidationError


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def fresh_db():
    """Provide a clean in-memory schema for every test."""
    _db.close_connection()
    _db.init_schema(":memory:")
    yield
    _db.close_connection()


def _db_path():
    """Return the in-memory path so service calls share the same connection."""
    return ":memory:"


# ---------------------------------------------------------------------------
# create_profile — valid names
# ---------------------------------------------------------------------------

class TestCreateProfileValid:
    def test_single_char_name(self):
        p = profile_service.create_profile("A", ":memory:")
        assert p.name == "A"

    def test_max_length_name(self):
        name = "A" * 32
        p = profile_service.create_profile(name, ":memory:")
        assert p.name == name

    def test_all_allowed_chars(self):
        p = profile_service.create_profile("valid-name_1 2", ":memory:")
        assert p.name == "valid-name_1 2"

    def test_new_profile_balance_is_zero(self):
        p = profile_service.create_profile("Tester", ":memory:")
        assert p.balance == 0

    def test_new_profile_goal_category_default(self):
        p = profile_service.create_profile("Tester", ":memory:")
        assert p.goal_category == "general"

    def test_new_profile_context_fields_empty(self):
        p = profile_service.create_profile("Tester", ":memory:")
        assert p.goals == ""
        assert p.constraints == ""
        assert p.reward_preferences == ""


# ---------------------------------------------------------------------------
# create_profile — invalid names
# ---------------------------------------------------------------------------

class TestCreateProfileInvalid:
    def test_too_long_name(self):
        with pytest.raises(ValidationError) as exc_info:
            profile_service.create_profile("A" * 33, ":memory:")
        assert exc_info.value.field == "name"

    def test_empty_name(self):
        with pytest.raises(ValidationError) as exc_info:
            profile_service.create_profile("", ":memory:")
        assert exc_info.value.field == "name"

    def test_bad_char_at_sign(self):
        with pytest.raises(ValidationError) as exc_info:
            profile_service.create_profile("bad@name", ":memory:")
        assert exc_info.value.field == "name"

    def test_duplicate_name(self):
        profile_service.create_profile("Alice", ":memory:")
        with pytest.raises(ValidationError) as exc_info:
            profile_service.create_profile("Alice", ":memory:")
        assert exc_info.value.field == "name"
        assert "already exists" in exc_info.value.message


# ---------------------------------------------------------------------------
# load_profile
# ---------------------------------------------------------------------------

class TestLoadProfile:
    def test_not_found(self):
        with pytest.raises(NotFoundError) as exc_info:
            profile_service.load_profile(9999, ":memory:")
        assert exc_info.value.id == 9999

    def test_returns_correct_profile(self):
        created = profile_service.create_profile("Bob", ":memory:")
        loaded = profile_service.load_profile(created.id, ":memory:")
        assert loaded.id == created.id
        assert loaded.name == "Bob"


# ---------------------------------------------------------------------------
# update_profile_context
# ---------------------------------------------------------------------------

class TestUpdateProfileContext:
    def test_valid_update(self):
        p = profile_service.create_profile("Charlie", ":memory:")
        updated = profile_service.update_profile_context(
            p.id,
            goals="Run a 5K",
            goal_category="fitness",
            constraints="",
            reward_preferences="",
            db_path=":memory:",
        )
        assert updated.goal_category == "fitness"
        assert updated.goals == "Run a 5K"

    def test_invalid_goal_category(self):
        p = profile_service.create_profile("Dave", ":memory:")
        with pytest.raises(ValidationError) as exc_info:
            profile_service.update_profile_context(
                p.id,
                goals="",
                goal_category="bad",
                constraints="",
                reward_preferences="",
                db_path=":memory:",
            )
        assert exc_info.value.field == "goal_category"

    def test_goals_too_long(self):
        p = profile_service.create_profile("Eve", ":memory:")
        with pytest.raises(ValidationError) as exc_info:
            profile_service.update_profile_context(
                p.id,
                goals="x" * 301,
                goal_category="general",
                constraints="",
                reward_preferences="",
                db_path=":memory:",
            )
        assert exc_info.value.field == "goals"

    def test_constraints_too_long(self):
        p = profile_service.create_profile("Frank", ":memory:")
        with pytest.raises(ValidationError) as exc_info:
            profile_service.update_profile_context(
                p.id,
                goals="",
                goal_category="general",
                constraints="x" * 301,
                reward_preferences="",
                db_path=":memory:",
            )
        assert exc_info.value.field == "constraints"

    def test_reward_preferences_too_long(self):
        p = profile_service.create_profile("Grace", ":memory:")
        with pytest.raises(ValidationError) as exc_info:
            profile_service.update_profile_context(
                p.id,
                goals="",
                goal_category="general",
                constraints="",
                reward_preferences="x" * 301,
                db_path=":memory:",
            )
        assert exc_info.value.field == "reward_preferences"

    def test_not_found(self):
        with pytest.raises(NotFoundError):
            profile_service.update_profile_context(
                9999,
                goals="",
                goal_category="general",
                constraints="",
                reward_preferences="",
                db_path=":memory:",
            )


# ---------------------------------------------------------------------------
# seed_demo_profiles
# ---------------------------------------------------------------------------

class TestSeedDemoProfiles:
    def test_creates_two_profiles(self):
        profile_service.seed_demo_profiles(":memory:")
        profiles = profile_service.list_profiles(":memory:")
        assert len(profiles) == 2

    def test_correct_goal_categories(self):
        profile_service.seed_demo_profiles(":memory:")
        profiles = profile_service.list_profiles(":memory:")
        categories = {p.goal_category for p in profiles}
        assert "fitness" in categories
        assert "learning" in categories

    def test_each_profile_has_at_least_three_tasks(self):
        profile_service.seed_demo_profiles(":memory:")
        profiles = profile_service.list_profiles(":memory:")
        conn = _db.get_connection(":memory:")
        for p in profiles:
            count = conn.execute(
                "SELECT COUNT(*) FROM task WHERE profile_id = ?", (p.id,)
            ).fetchone()[0]
            assert count >= 3, f"Profile '{p.name}' has only {count} task(s)"

    def test_each_profile_has_at_least_two_rewards(self):
        profile_service.seed_demo_profiles(":memory:")
        profiles = profile_service.list_profiles(":memory:")
        conn = _db.get_connection(":memory:")
        for p in profiles:
            count = conn.execute(
                "SELECT COUNT(*) FROM reward WHERE profile_id = ?", (p.id,)
            ).fetchone()[0]
            assert count >= 2, f"Profile '{p.name}' has only {count} reward(s)"

    def test_at_least_one_task_has_long_description(self):
        profile_service.seed_demo_profiles(":memory:")
        conn = _db.get_connection(":memory:")
        rows = conn.execute("SELECT description FROM task").fetchall()
        assert any(len(row[0]) >= 10 for row in rows), (
            "Expected at least one task with description >= 10 chars"
        )

    def test_idempotent_called_twice(self):
        profile_service.seed_demo_profiles(":memory:")
        profile_service.seed_demo_profiles(":memory:")
        profiles = profile_service.list_profiles(":memory:")
        assert len(profiles) == 2


# ---------------------------------------------------------------------------
# list_profiles — ordering
# ---------------------------------------------------------------------------

class TestListProfiles:
    def test_case_insensitive_alphabetical_order(self):
        # Insert in reverse order to prove sorting is applied.
        for name in ("Zara", "alice", "Mike"):
            profile_service.create_profile(name, ":memory:")
        profiles = profile_service.list_profiles(":memory:")
        names = [p.name for p in profiles]
        assert names == sorted(names, key=lambda n: n.lower()), (
            f"Expected case-insensitive order, got {names}"
        )

    def test_empty_returns_empty_list(self):
        result = profile_service.list_profiles(":memory:")
        assert result == []
