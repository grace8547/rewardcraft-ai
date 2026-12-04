"""Property-based tests for rewardcraft.services.reward_service."""
from __future__ import annotations

import pytest
from hypothesis import given, settings, strategies as st

from rewardcraft.db import db as _db
from rewardcraft.services import profile_service as ps
from rewardcraft.services import reward_service as rs
from rewardcraft.services.exceptions import InsufficientBalanceError, ValidationError

DB = ":memory:"


def _fresh(balance=0):
    _db.close_connection()
    _db.init_schema(DB)
    p = ps.create_profile("P", db_path=DB)
    if balance:
        _db.execute("UPDATE profile SET balance = ? WHERE id = ?", (balance, p.id), db_path=DB)
    return p


def _balance(pid):
    return ps.load_profile(pid, db_path=DB).balance


def _txns():
    return _db.execute(
        'SELECT id, type, source_name, amount, balance_after, timestamp, task_id, reward_id '
        'FROM "transaction" ORDER BY id',
        db_path=DB,
    ).fetchall()


@pytest.fixture(autouse=True, scope="module")
def _cleanup():
    yield
    _db.close_connection()


@settings(max_examples=100, deadline=None)
@given(cost=st.integers(1, 99999), extra=st.integers(0, 1_000_000))
def test_property_8_sufficient_balance_conserves(cost, extra):
    """**Validates: Requirements 5.1, 5.6**"""
    start = cost + extra
    p = _fresh(start)
    r = rs.create_reward(p.id, "R", "", cost, db_path=DB)
    txn = rs.redeem_reward(p.id, r.id, db_path=DB)
    assert _balance(p.id) == start - cost
    assert txn.amount == -cost
    assert txn.balance_after == _balance(p.id)
    assert len(_txns()) == 1


@settings(max_examples=100, deadline=None)
@given(cost=st.integers(1, 99999), data=st.data())
def test_property_9_insufficient_balance_rejected(cost, data):
    """**Validates: Requirements 5.2, 5.8**"""
    start = data.draw(st.integers(0, cost - 1))
    p = _fresh(start)
    r = rs.create_reward(p.id, "R", "", cost, db_path=DB)
    with pytest.raises(InsufficientBalanceError) as ei:
        rs.redeem_reward(p.id, r.id, db_path=DB)
    assert ei.value.shortfall == cost - start
    assert _balance(p.id) == start
    assert _txns() == []


@settings(max_examples=100, deadline=None)
@given(
    cost=st.one_of(st.integers(max_value=0), st.integers(min_value=100000)),
    which=st.sampled_from(["cost", "name_blank", "name_long"]),
)
def test_property_3_reward_validation_rejected(cost, which):
    """**Validates: Requirements 3.1, 3.2, 3.3, 3.4**"""
    p = _fresh()
    name, c = "R", 10
    if which == "cost":
        c = cost
    elif which == "name_blank":
        name = " " * (abs(cost) % 5)
    else:
        name = "x" * (101 + abs(cost) % 50)
    with pytest.raises(ValidationError):
        rs.create_reward(p.id, name, "", c, db_path=DB)
    assert rs.list_rewards(p.id, db_path=DB) == []


@settings(max_examples=100, deadline=None)
@given(
    cost=st.integers(1, 1000),
    new_cost=st.integers(1, 99999),
    new_name=st.text("abcXYZ", min_size=1, max_size=8),
)
def test_property_4_reward_edits_deletes_preserve_history(cost, new_cost, new_name):
    """**Validates: Requirements 3.4, 3.5**"""
    p = _fresh(1000)
    r = rs.create_reward(p.id, "Orig", "", cost, db_path=DB)
    rs.redeem_reward(p.id, r.id, db_path=DB)
    before = _txns()
    rs.update_reward(p.id, r.id, db_path=DB, cost=new_cost, name=new_name)
    assert _txns() == before
    rs.delete_reward(p.id, r.id, db_path=DB)
    after = _txns()
    assert len(after) == len(before)
    # Only reward_id may change (to NULL); everything else is untouched.
    for b, a in zip(before, after):
        assert a[:7] == b[:7]
        assert a[7] is None
    assert _balance(p.id) == 1000 - cost


@settings(max_examples=100, deadline=None)
@given(names=st.lists(st.text("abcABC", min_size=1, max_size=6), max_size=8))
def test_property_5_reward_list_sorted(names):
    """**Validates: Requirements 3.7**"""
    p = _fresh()
    for n in names:
        rs.create_reward(p.id, n, "", 10, db_path=DB)
    listed = [r.name.lower() for r in rs.list_rewards(p.id, db_path=DB)]
    assert listed == sorted(listed)
    assert len(listed) == len(names)
