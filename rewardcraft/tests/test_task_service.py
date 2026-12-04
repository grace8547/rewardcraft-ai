"""Unit tests for rewardcraft.services.task_service."""
from __future__ import annotations

from datetime import datetime

import pytest

from rewardcraft.db import db as _db
from rewardcraft.services import profile_service as ps
from rewardcraft.services import task_service as ts
from rewardcraft.services.exceptions import (
    NotFoundError,
    OwnershipError,
    RecurrenceLimitError,
    ValidationError,
)

DB = ":memory:"


@pytest.fixture(autouse=True)
def fresh_db():
    _db.close_connection()
    _db.init_schema(DB)
    yield
    _db.close_connection()


def _profile(name="Ann"):
    return ps.create_profile(name, db_path=DB)


def _task(pid, name="T", points=10, recurrence=None, **kw):
    return ts.create_task(
        pid, name, kw.get("description", ""), points, recurrence,
        kw.get("duration"), kw.get("difficulty"), db_path=DB,
    )


def _balance(pid):
    return ps.load_profile(pid, db_path=DB).balance


def _txn_count():
    return _db.execute('SELECT COUNT(*) FROM "transaction"', db_path=DB).fetchone()[0]


# --- validation -----------------------------------------------------------

@pytest.mark.parametrize("pv", [1, 10000])
def test_point_value_boundaries_accepted(pv):
    p = _profile()
    assert _task(p.id, points=pv).point_value == pv


@pytest.mark.parametrize("pv", [0, 10001, True, 1.5])
def test_point_value_rejected(pv):
    p = _profile()
    with pytest.raises(ValidationError) as e:
        _task(p.id, points=pv)
    assert e.value.field == "point_value"


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_bad_names_rejected(name):
    p = _profile()
    with pytest.raises(ValidationError):
        _task(p.id, name=name)


def test_name_stripped_and_100_ok():
    p = _profile()
    assert _task(p.id, name="  " + "x" * 100 + " ").name == "x" * 100


@pytest.mark.parametrize("d", [0, 6])
def test_difficulty_rejected(d):
    p = _profile()
    with pytest.raises(ValidationError):
        _task(p.id, difficulty=d)


def test_duration_zero_rejected():
    p = _profile()
    with pytest.raises(ValidationError):
        _task(p.id, duration=0)


def test_bad_recurrence_and_description():
    p = _profile()
    with pytest.raises(ValidationError):
        _task(p.id, recurrence="monthly")
    with pytest.raises(ValidationError):
        _task(p.id, description="d" * 501)


def test_update_validation_and_unknown_field():
    p = _profile()
    t = _task(p.id)
    with pytest.raises(ValidationError):
        ts.update_task(p.id, t.id, db_path=DB, point_value=0)
    with pytest.raises(ValidationError):
        ts.update_task(p.id, t.id, db_path=DB, name=" ")
    with pytest.raises(ValidationError):
        ts.update_task(p.id, t.id, db_path=DB, id=5)
    updated = ts.update_task(p.id, t.id, db_path=DB, point_value=20, difficulty=3)
    assert (updated.point_value, updated.difficulty) == (20, 3)


def test_list_sorted_case_insensitive():
    p = _profile()
    for n in ["banana", "Apple", "cherry", "apple2"]:
        _task(p.id, name=n)
    assert [t.name for t in ts.list_tasks(p.id, db_path=DB)] == [
        "Apple", "apple2", "banana", "cherry"]


def test_create_unknown_profile():
    with pytest.raises(NotFoundError):
        _task(999)


# --- delete ---------------------------------------------------------------

def test_delete_preserves_transaction():
    p = _profile()
    t = _task(p.id, name="Run", points=5)
    ts.complete_task(p.id, t.id, db_path=DB)
    ts.delete_task(p.id, t.id, db_path=DB)
    row = _db.execute(
        'SELECT task_id, source_name FROM "transaction"', db_path=DB).fetchone()
    assert row == (None, "Run")
    assert ts.list_tasks(p.id, db_path=DB) == []


# --- recurrence -----------------------------------------------------------

def test_rename_then_complete_same_day_blocked():
    p = _profile()
    t = _task(p.id, name="A", recurrence="daily")
    ts.complete_task(p.id, t.id, datetime(2024, 3, 5, 9, 0), db_path=DB)
    ts.update_task(p.id, t.id, db_path=DB, name="B")
    with pytest.raises(RecurrenceLimitError):
        ts.complete_task(p.id, t.id, datetime(2024, 3, 5, 10, 0), db_path=DB)


def test_daily_boundaries():
    p = _profile()
    t = _task(p.id, recurrence="daily", points=10)
    ts.complete_task(p.id, t.id, datetime(2024, 3, 5, 23, 59), db_path=DB)
    with pytest.raises(RecurrenceLimitError) as e:
        ts.complete_task(p.id, t.id, datetime(2024, 3, 5, 23, 59, 30), db_path=DB)
    assert e.value.next_available == datetime(2024, 3, 6, 0, 0)
    ts.complete_task(p.id, t.id, datetime(2024, 3, 6, 0, 0), db_path=DB)
    assert _balance(p.id) == 20


def test_weekly_boundaries():
    p = _profile()
    t = _task(p.id, recurrence="weekly")
    mon = datetime(2024, 3, 4, 23, 59)  # Monday
    assert mon.weekday() == 0
    ts.complete_task(p.id, t.id, mon, db_path=DB)
    with pytest.raises(RecurrenceLimitError) as e:
        ts.complete_task(p.id, t.id, datetime(2024, 3, 5, 0, 1), db_path=DB)
    assert e.value.next_available == datetime(2024, 3, 11, 0, 0)
    ts.complete_task(p.id, t.id, datetime(2024, 3, 11, 0, 0), db_path=DB)


def test_weekly_sunday_blocked_after_monday():
    p = _profile()
    t = _task(p.id, recurrence="weekly")
    ts.complete_task(p.id, t.id, datetime(2024, 3, 4, 8, 0), db_path=DB)
    with pytest.raises(RecurrenceLimitError):
        ts.complete_task(p.id, t.id, datetime(2024, 3, 10, 23, 59), db_path=DB)


def test_year_end():
    p = _profile()
    t = _task(p.id, recurrence="daily")
    ts.complete_task(p.id, t.id, datetime(2023, 12, 31, 23, 59), db_path=DB)
    ts.complete_task(p.id, t.id, datetime(2024, 1, 1, 0, 0), db_path=DB)


def test_non_recurring_repeats_and_accumulates():
    p = _profile()
    t = _task(p.id, points=7)
    now = datetime(2024, 3, 5, 9, 0)
    for _ in range(3):
        last = ts.complete_task(p.id, t.id, now, db_path=DB)
    assert last.balance_after == 21 == _balance(p.id)
    assert last.timestamp == now and last.type == "completion"


def test_same_name_tasks_independent():
    p = _profile()
    a = _task(p.id, name="Same", recurrence="daily")
    b = _task(p.id, name="Same", recurrence="daily")
    now = datetime(2024, 3, 5, 9, 0)
    ts.complete_task(p.id, a.id, now, db_path=DB)
    ts.complete_task(p.id, b.id, now, db_path=DB)
    assert _balance(p.id) == 20


def test_period_bounds():
    now = datetime(2024, 3, 6, 15, 30, 12)
    assert ts._period_bounds("daily", now) == (
        datetime(2024, 3, 6), datetime(2024, 3, 7))
    assert ts._period_bounds("weekly", now) == (
        datetime(2024, 3, 4), datetime(2024, 3, 11))


# --- ownership / not found -----------------------------------------------

def test_ownership_errors_leave_state_unchanged():
    a, b = _profile("A"), _profile("B")
    t = _task(a.id, name="Mine", points=5)
    with pytest.raises(OwnershipError):
        ts.complete_task(b.id, t.id, db_path=DB)
    with pytest.raises(OwnershipError):
        ts.update_task(b.id, t.id, db_path=DB, name="Hacked")
    with pytest.raises(OwnershipError):
        ts.delete_task(b.id, t.id, db_path=DB)
    assert _balance(a.id) == 0 and _balance(b.id) == 0
    assert _txn_count() == 0
    assert ts.list_tasks(a.id, db_path=DB)[0].name == "Mine"


def test_unknown_task_not_found():
    p = _profile()
    for call in (
        lambda: ts.complete_task(p.id, 999, db_path=DB),
        lambda: ts.update_task(p.id, 999, db_path=DB, name="x"),
        lambda: ts.delete_task(p.id, 999, db_path=DB),
    ):
        with pytest.raises(NotFoundError):
            call()


# --- rollback -------------------------------------------------------------

def test_rollback_on_failure_after_insert():
    p = _profile()
    t = _task(p.id, points=5)
    conn = _db.get_connection(DB)
    conn.execute(
        "CREATE TRIGGER boom BEFORE UPDATE ON profile "
        "BEGIN SELECT RAISE(ABORT, 'boom'); END")
    with pytest.raises(_db.DatabaseError):
        ts.complete_task(p.id, t.id, db_path=DB)
    assert not conn.in_transaction
    assert _txn_count() == 0
    assert _balance(p.id) == 0
