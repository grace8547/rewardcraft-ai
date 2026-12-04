"""Unit tests for rewardcraft.services.reward_service."""
from __future__ import annotations

from datetime import datetime

import pytest

from rewardcraft.db import db as _db
from rewardcraft.services import profile_service as ps
from rewardcraft.services import reward_service as rs
from rewardcraft.services.exceptions import (
    InsufficientBalanceError,
    NotFoundError,
    OwnershipError,
    RewardUnavailableError,
    ValidationError,
)

DB = ":memory:"


@pytest.fixture(autouse=True)
def fresh_db():
    _db.close_connection()
    _db.init_schema(DB)
    yield
    _db.close_connection()


def _profile(name="Ann", balance=0):
    p = ps.create_profile(name, db_path=DB)
    if balance:
        _set_balance(p.id, balance)
    return p


def _set_balance(pid, balance):
    _db.execute("UPDATE profile SET balance = ? WHERE id = ?", (balance, pid), db_path=DB)


def _balance(pid):
    return ps.load_profile(pid, db_path=DB).balance


def _txn_count():
    return _db.execute('SELECT COUNT(*) FROM "transaction"', db_path=DB).fetchone()[0]


def _reward(pid, name="R", cost=10, **kw):
    return rs.create_reward(
        pid, name, kw.get("description", ""), cost,
        kw.get("desirability"), kw.get("freq"), db_path=DB,
    )


# --- validation -----------------------------------------------------------

@pytest.mark.parametrize("cost", [1, 99999])
def test_cost_boundaries_accepted(cost):
    p = _profile()
    assert _reward(p.id, cost=cost).cost == cost


@pytest.mark.parametrize("cost", [0, 100000, -5, True, 1.5, "10"])
def test_cost_rejected(cost):
    p = _profile()
    with pytest.raises(ValidationError) as ei:
        _reward(p.id, cost=cost)
    assert ei.value.field == "cost"


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_name_rejected(name):
    p = _profile()
    with pytest.raises(ValidationError) as ei:
        _reward(p.id, name=name)
    assert ei.value.field == "name"


def test_name_100_chars_accepted_and_stripped():
    p = _profile()
    assert _reward(p.id, name="  " + "x" * 100 + "  ").name == "x" * 100


def test_description_too_long_rejected():
    p = _profile()
    with pytest.raises(ValidationError):
        _reward(p.id, description="d" * 501)


@pytest.mark.parametrize("d", [0, 6, True, 2.5])
def test_desirability_rejected(d):
    p = _profile()
    with pytest.raises(ValidationError) as ei:
        _reward(p.id, desirability=d)
    assert ei.value.field == "desirability"


@pytest.mark.parametrize("f", [0, -1, -0.5, float("nan"), float("inf"), True])
def test_frequency_rejected(f):
    p = _profile()
    with pytest.raises(ValidationError) as ei:
        _reward(p.id, freq=f)
    assert ei.value.field == "target_redemptions_per_week"


def test_optional_fields_accepted():
    p = _profile()
    r = _reward(p.id, desirability=5, freq=0.5)
    assert (r.desirability, r.target_redemptions_per_week) == (5, 0.5)


def test_update_uses_same_validation():
    p = _profile()
    r = _reward(p.id)
    for field, bad in [("cost", 0), ("cost", 100000), ("name", " "),
                       ("desirability", 6), ("target_redemptions_per_week", float("nan"))]:
        with pytest.raises(ValidationError):
            rs.update_reward(p.id, r.id, db_path=DB, **{field: bad})
    updated = rs.update_reward(p.id, r.id, db_path=DB, cost=99999, name="New")
    assert (updated.cost, updated.name) == (99999, "New")


def test_update_unknown_field_checked_first():
    p = _profile()
    with pytest.raises(ValidationError):
        rs.update_reward(p.id, 9999, db_path=DB, bogus=1)
    with pytest.raises(NotFoundError):
        rs.update_reward(p.id, 9999, db_path=DB, cost=5)


def test_create_for_missing_profile():
    with pytest.raises(NotFoundError):
        _reward(999)


# --- listing ----------------------------------------------------------------

def test_list_sorted_case_insensitively():
    p = _profile()
    for n in ["banana", "Apple", "cherry", "apple"]:
        _reward(p.id, name=n)
    names = [r.name for r in rs.list_rewards(p.id, db_path=DB)]
    assert [n.lower() for n in names] == ["apple", "apple", "banana", "cherry"]


def test_same_name_rewards_independent():
    p = _profile(balance=100)
    a = _reward(p.id, name="Same", cost=10)
    b = _reward(p.id, name="Same", cost=30)
    assert a.id != b.id
    txn = rs.redeem_reward(p.id, b.id, db_path=DB)
    assert (txn.reward_id, txn.amount) == (b.id, -30)
    assert _balance(p.id) == 70
    rs.delete_reward(p.id, a.id, db_path=DB)
    assert [r.id for r in rs.list_rewards(p.id, db_path=DB)] == [b.id]


# --- redemption -------------------------------------------------------------

def test_successful_redemption():
    p = _profile(balance=100)
    r = _reward(p.id, name="Movie", cost=40)
    now = datetime(2024, 5, 6, 12, 30, 15)
    txn = rs.redeem_reward(p.id, r.id, now=now, db_path=DB)
    assert _balance(p.id) == 60
    assert txn.type == "redemption"
    assert txn.amount == -40
    assert txn.balance_after == 60
    assert txn.reward_id == r.id
    assert txn.task_id is None
    assert txn.source_name == "Movie"
    assert txn.timestamp == now
    row = _db.execute(
        'SELECT timestamp, amount FROM "transaction" WHERE id = ?', (txn.id,), db_path=DB
    ).fetchone()
    assert row == ("2024-05-06T12:30:15", -40)


def test_exact_balance_redemption():
    p = _profile(balance=50)
    r = _reward(p.id, cost=50)
    txn = rs.redeem_reward(p.id, r.id, db_path=DB)
    assert txn.balance_after == 0
    assert _balance(p.id) == 0


def test_repeated_redemption_creates_separate_rows():
    p = _profile(balance=100)
    r = _reward(p.id, cost=30)
    rs.redeem_reward(p.id, r.id, db_path=DB)
    rs.redeem_reward(p.id, r.id, db_path=DB)
    assert _txn_count() == 2
    assert _balance(p.id) == 40


def test_insufficient_balance():
    p = _profile(balance=30)
    r = _reward(p.id, cost=50)
    with pytest.raises(InsufficientBalanceError) as ei:
        rs.redeem_reward(p.id, r.id, db_path=DB)
    assert ei.value.shortfall == 20
    assert _balance(p.id) == 30
    assert _txn_count() == 0
    assert not _db.get_connection(DB).in_transaction


def test_missing_reward_not_found():
    p = _profile(balance=10)
    with pytest.raises(NotFoundError) as ei:
        rs.redeem_reward(p.id, 12345, db_path=DB)
    assert ei.value.entity == "reward"


def test_missing_profile_not_found():
    with pytest.raises(NotFoundError) as ei:
        rs.redeem_reward(999, 1, db_path=DB)
    assert ei.value.entity == "profile"


def test_reward_deleted_between_lookup_and_transaction(monkeypatch):
    p = _profile(balance=100)
    r = _reward(p.id, cost=10)
    real = rs._get_owned_reward

    def lookup_then_delete(profile_id, reward_id, db_path):
        found = real(profile_id, reward_id, db_path)
        _db.execute("DELETE FROM reward WHERE id = ?", (reward_id,), db_path=db_path)
        return found

    monkeypatch.setattr(rs, "_get_owned_reward", lookup_then_delete)
    with pytest.raises(RewardUnavailableError):
        rs.redeem_reward(p.id, r.id, db_path=DB)
    assert _balance(p.id) == 100
    assert _txn_count() == 0
    assert not _db.get_connection(DB).in_transaction


def test_cost_changed_between_lookup_and_transaction_uses_current_cost(monkeypatch):
    p = _profile(balance=100)
    r = _reward(p.id, cost=10)
    real = rs._get_owned_reward

    def lookup_then_change(profile_id, reward_id, db_path):
        found = real(profile_id, reward_id, db_path)
        _db.execute("UPDATE reward SET cost = 60 WHERE id = ?", (reward_id,), db_path=db_path)
        return found

    monkeypatch.setattr(rs, "_get_owned_reward", lookup_then_change)
    txn = rs.redeem_reward(p.id, r.id, db_path=DB)
    assert txn.amount == -60
    assert _balance(p.id) == 40


# --- ownership --------------------------------------------------------------

def test_cross_profile_operations_rejected_without_side_effects():
    a = _profile("A", balance=100)
    b = _profile("B", balance=100)
    r = _reward(a.id, name="Mine", cost=10)
    with pytest.raises(OwnershipError):
        rs.redeem_reward(b.id, r.id, db_path=DB)
    with pytest.raises(OwnershipError):
        rs.update_reward(b.id, r.id, db_path=DB, cost=5)
    with pytest.raises(OwnershipError):
        rs.delete_reward(b.id, r.id, db_path=DB)
    assert _balance(a.id) == 100 and _balance(b.id) == 100
    assert _txn_count() == 0
    after = rs.list_rewards(a.id, db_path=DB)
    assert [(x.name, x.cost) for x in after] == [("Mine", 10)]


# --- delete / rollback --------------------------------------------------------

def test_delete_preserves_transaction_with_null_reward_id():
    p = _profile(balance=100)
    r = _reward(p.id, name="Gone", cost=25)
    txn = rs.redeem_reward(p.id, r.id, db_path=DB)
    rs.delete_reward(p.id, r.id, db_path=DB)
    row = _db.execute(
        'SELECT reward_id, source_name, amount FROM "transaction" WHERE id = ?',
        (txn.id,), db_path=DB,
    ).fetchone()
    assert row == (None, "Gone", -25)
    assert rs.list_rewards(p.id, db_path=DB) == []


def test_rollback_when_balance_update_fails():
    p = _profile(balance=100)
    r = _reward(p.id, cost=40)
    conn = _db.get_connection(DB)
    conn.execute(
        "CREATE TRIGGER fail_balance BEFORE UPDATE OF balance ON profile "
        "BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )
    with pytest.raises(_db.DatabaseError):
        rs.redeem_reward(p.id, r.id, db_path=DB)
    assert not conn.in_transaction
    assert _txn_count() == 0
    conn.execute("DROP TRIGGER fail_balance")
    assert _balance(p.id) == 100
