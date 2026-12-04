"""Property-based tests for rewardcraft.services.task_service."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from hypothesis import given, settings, strategies as st

from rewardcraft.db import db as _db
from rewardcraft.services import profile_service as ps
from rewardcraft.services import task_service as ts
from rewardcraft.services.exceptions import RecurrenceLimitError, ValidationError

DB = ":memory:"


def _fresh():
    _db.close_connection()
    _db.init_schema(DB)
    return ps.create_profile("P", db_path=DB)


def _mk(pid, points=10, recurrence=None, name="T"):
    return ts.create_task(pid, name, "", points, recurrence, None, None, db_path=DB)


def _balance(pid):
    return ps.load_profile(pid, db_path=DB).balance


@pytest.fixture(autouse=True, scope="module")
def _cleanup():
    yield
    _db.close_connection()


datetimes = st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2090, 1, 1))


@settings(max_examples=100, deadline=None)
@given(points=st.integers(1, 10000), start=st.integers(0, 1_000_000))
def test_property_6_balance_conservation(points, start):
    """**Validates: Requirements 4.1, 4.6**"""
    p = _fresh()
    _db.execute("UPDATE profile SET balance = ? WHERE id = ?", (start, p.id), db_path=DB)
    t = _mk(p.id, points)
    txn = ts.complete_task(p.id, t.id, db_path=DB)
    assert _balance(p.id) == start + points
    assert txn.amount == points
    assert txn.balance_after == start + points


@settings(max_examples=100, deadline=None)
@given(now=datetimes, recurrence=st.sampled_from(["daily", "weekly"]),
       points=st.integers(1, 10000), rename=st.booleans(),
       frac=st.floats(0, 0.999))
def test_property_7_recurrence(now, recurrence, points, rename, frac):
    """**Validates: Requirements 4.3, 4.4, 4.5**"""
    p = _fresh()
    t = _mk(p.id, points, recurrence, name="Orig")
    start, end = ts._period_bounds(recurrence, now)
    first = start + (end - start) * frac
    first = first.replace(microsecond=0)
    ts.complete_task(p.id, t.id, first, db_path=DB)
    bal = _balance(p.id)
    if rename:
        ts.update_task(p.id, t.id, db_path=DB, name="Renamed")
    # Second attempt, later in the same period, is blocked.
    second = max(first, end - timedelta(seconds=1))
    with pytest.raises(RecurrenceLimitError) as e:
        ts.complete_task(p.id, t.id, second, db_path=DB)
    assert e.value.next_available == end
    assert _balance(p.id) == bal
    # At the boundary it succeeds.
    ts.complete_task(p.id, t.id, end, db_path=DB)
    assert _balance(p.id) == bal + points


def test_property_7_year_end():
    """**Validates: Requirements 4.3, 4.4, 4.5**"""
    p = _fresh()
    t = _mk(p.id, 5, "daily")
    ts.complete_task(p.id, t.id, datetime(2023, 12, 31, 23, 59, 59), db_path=DB)
    ts.complete_task(p.id, t.id, datetime(2024, 1, 1, 0, 0, 0), db_path=DB)
    assert _balance(p.id) == 10


@settings(max_examples=100, deadline=None)
@given(bad=st.one_of(st.integers(max_value=0), st.integers(min_value=10001)))
def test_property_3_point_value_rejected(bad):
    """**Validates: Requirements 2.1, 2.2, 2.3, 2.4**"""
    p = _fresh()
    with pytest.raises(ValidationError):
        _mk(p.id, bad)


@settings(max_examples=100, deadline=None)
@given(names=st.lists(st.text("abcABC", min_size=1, max_size=6), max_size=8))
def test_property_5_list_sorted(names):
    """**Validates: Requirements 2.7**"""
    p = _fresh()
    for n in names:
        _mk(p.id, 1, None, n)
    got = [t.name.lower() for t in ts.list_tasks(p.id, db_path=DB)]
    assert got == sorted(got)
    assert len(got) == len(names)


@settings(max_examples=100, deadline=None)
@given(points=st.integers(1, 10000), new_points=st.integers(1, 10000))
def test_property_4_edits_deletes_preserve_history(points, new_points):
    """**Validates: Requirements 2.4, 2.5**"""
    p = _fresh()
    t = _mk(p.id, points, None, "Orig")
    ts.complete_task(p.id, t.id, datetime(2024, 1, 1, 8, 0), db_path=DB)
    q = ('SELECT id, profile_id, type, source_name, amount, balance_after, '
         'timestamp, reward_id FROM "transaction"')
    before = _db.execute(q, db_path=DB).fetchall()
    ts.update_task(p.id, t.id, db_path=DB, name="New", point_value=new_points)
    assert _db.execute(q, db_path=DB).fetchall() == before
    ts.delete_task(p.id, t.id, db_path=DB)
    assert _db.execute(q, db_path=DB).fetchall() == before
    assert _db.execute('SELECT task_id FROM "transaction"', db_path=DB).fetchone()[0] is None
