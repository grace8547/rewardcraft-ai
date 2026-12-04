"""Tests for timestamp normalization and DST-day recurrence boundaries."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from rewardcraft.db import db as _db
from rewardcraft.services import profile_service as ps
from rewardcraft.services import reward_service as rs
from rewardcraft.services import task_service as ts
from rewardcraft.services import transaction_service as txs
from rewardcraft.services.exceptions import RecurrenceLimitError
from rewardcraft.services.timeutil import format_ts, normalize_now, parse_ts

DB = ":memory:"

# A mid-June noon: away from any DST transition in US/EU zones.
NAIVE_LOCAL = datetime(2025, 6, 15, 12, 0, 0)


@pytest.fixture(autouse=True)
def fresh_db():
    _db.close_connection()
    _db.init_schema(DB)
    yield
    _db.close_connection()


# --- timeutil -------------------------------------------------------------

def test_aware_utc_converted_to_local_naive():
    aware = NAIVE_LOCAL.astimezone()
    result = normalize_now(aware.astimezone(timezone.utc))
    assert result.tzinfo is None
    assert result == NAIVE_LOCAL


def test_aware_non_utc_converted_to_local_naive():
    aware = NAIVE_LOCAL.astimezone()
    other = aware.astimezone(timezone(timedelta(hours=5, minutes=30)))
    result = normalize_now(other)
    assert result.tzinfo is None
    assert result == NAIVE_LOCAL


def test_naive_unchanged_and_none_gives_naive():
    assert normalize_now(NAIVE_LOCAL) is NAIVE_LOCAL
    assert normalize_now(None).tzinfo is None


def test_format_ts_and_parse_ts():
    aware = NAIVE_LOCAL.astimezone().astimezone(timezone.utc)
    assert format_ts(aware) == "2025-06-15T12:00:00"
    parsed = parse_ts(aware.isoformat(timespec="seconds"))
    assert parsed.tzinfo is None
    assert parsed == NAIVE_LOCAL


def _setup(recurrence="daily"):
    p = ps.create_profile("Ann", db_path=DB)
    t = ts.create_task(p.id, "T", "", 10, recurrence, None, None, db_path=DB)
    return p, t


def _stored_timestamps(pid):
    return [
        r[0]
        for r in _db.execute(
            'SELECT timestamp FROM "transaction" WHERE profile_id = ? ORDER BY id',
            (pid,),
            db_path=DB,
        ).fetchall()
    ]


def test_completion_with_aware_now_stores_naive_local_string():
    p, t = _setup(None)
    aware = NAIVE_LOCAL.astimezone().astimezone(timezone.utc)
    txn = ts.complete_task(p.id, t.id, now=aware, db_path=DB)
    assert _stored_timestamps(p.id) == ["2025-06-15T12:00:00"]
    assert txn.timestamp == NAIVE_LOCAL


def test_redemption_with_aware_now_stores_naive_local_string():
    p = ps.create_profile("Ann", db_path=DB)
    _db.execute("UPDATE profile SET balance = 50 WHERE id = ?", (p.id,), db_path=DB)
    r = rs.create_reward(p.id, "R", "", 10, db_path=DB)
    aware = NAIVE_LOCAL.astimezone().astimezone(timezone(timedelta(hours=-8)))
    txn = rs.redeem_reward(p.id, r.id, now=aware, db_path=DB)
    assert _stored_timestamps(p.id) == ["2025-06-15T12:00:00"]
    assert txn.timestamp == NAIVE_LOCAL
    page, _ = txs.get_transactions(p.id, db_path=DB)
    assert page[0].timestamp == NAIVE_LOCAL


# --- DST days -------------------------------------------------------------

# (label, DST Sunday date, Monday of the same week)
DST_DAYS = [
    ("us_spring", datetime(2025, 3, 9), datetime(2025, 3, 3)),
    ("us_fall", datetime(2025, 11, 2), datetime(2025, 10, 27)),
    ("eu_spring", datetime(2025, 3, 30), datetime(2025, 3, 24)),
    ("eu_fall", datetime(2025, 10, 26), datetime(2025, 10, 20)),
]


@pytest.mark.parametrize("label,day,monday", DST_DAYS, ids=[d[0] for d in DST_DAYS])
def test_daily_boundaries_on_dst_day(label, day, monday):
    p, t = _setup("daily")
    ts.complete_task(p.id, t.id, now=day.replace(hour=0, minute=30), db_path=DB)
    with pytest.raises(RecurrenceLimitError) as exc:
        ts.complete_task(p.id, t.id, now=day.replace(hour=23, minute=30), db_path=DB)
    assert exc.value.next_available == day + timedelta(days=1)
    ts.complete_task(p.id, t.id, now=day + timedelta(days=1), db_path=DB)


@pytest.mark.parametrize("label,day,monday", DST_DAYS, ids=[d[0] for d in DST_DAYS])
def test_nonexistent_and_repeated_wall_times(label, day, monday):
    p, t = _setup("daily")
    # 02:30 does not exist on spring-forward day; 01:30 occurs twice on
    # fall-back day. Both are accepted as plain wall-clock strings.
    ts.complete_task(p.id, t.id, now=day.replace(hour=2, minute=30), db_path=DB)
    with pytest.raises(RecurrenceLimitError):
        ts.complete_task(p.id, t.id, now=day.replace(hour=15), db_path=DB)


@pytest.mark.parametrize("label,day,monday", DST_DAYS, ids=[d[0] for d in DST_DAYS])
def test_repeated_fall_back_hour_blocked_as_same_day(label, day, monday):
    p, t = _setup("daily")
    first = day.replace(hour=1, minute=30)
    second = first.replace(fold=1)  # same wall-clock string, second occurrence
    ts.complete_task(p.id, t.id, now=first, db_path=DB)
    with pytest.raises(RecurrenceLimitError):
        ts.complete_task(p.id, t.id, now=second, db_path=DB)
    assert len(_stored_timestamps(p.id)) == 1


@pytest.mark.parametrize("label,day,monday", DST_DAYS, ids=[d[0] for d in DST_DAYS])
def test_weekly_boundaries_across_dst_sunday(label, day, monday):
    p, t = _setup("weekly")
    ts.complete_task(p.id, t.id, now=monday.replace(hour=9), db_path=DB)
    next_monday = monday + timedelta(days=7)
    with pytest.raises(RecurrenceLimitError) as exc:
        ts.complete_task(p.id, t.id, now=day.replace(hour=12), db_path=DB)
    assert exc.value.next_available == next_monday
    ts.complete_task(p.id, t.id, now=next_monday, db_path=DB)
