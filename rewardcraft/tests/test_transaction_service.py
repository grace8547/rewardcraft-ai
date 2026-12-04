"""Unit tests for rewardcraft.services.transaction_service."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from rewardcraft.db import db as _db
from rewardcraft.services import profile_service as ps
from rewardcraft.services import reward_service as rs
from rewardcraft.services import task_service as ts
from rewardcraft.services import transaction_service as txs
from rewardcraft.services.exceptions import NotFoundError, ValidationError

DB = ":memory:"
T0 = datetime(2025, 1, 6, 9, 0, 0)


@pytest.fixture(autouse=True)
def fresh_db():
    _db.close_connection()
    _db.init_schema(DB)
    yield
    _db.close_connection()


def _insert_rows(pid, n):
    """Insert n completion rows directly with a consistent balance chain."""
    bal = 0
    for i in range(n):
        bal += 1
        _db.execute(
            'INSERT INTO "transaction" (profile_id, type, source_name, amount, '
            "balance_after, timestamp, task_id, reward_id) "
            "VALUES (?, 'completion', ?, 1, ?, ?, NULL, NULL)",
            (pid, f"row{i}", bal, T0.isoformat(timespec="seconds")),
            db_path=DB,
        )


def test_empty_profile():
    p = ps.create_profile("Ann", db_path=DB)
    assert txs.get_transactions(p.id, db_path=DB) == ([], 0)


def test_pagination_60_rows():
    p = ps.create_profile("Ann", db_path=DB)
    _insert_rows(p.id, 60)
    page1, total = txs.get_transactions(p.id, 1, 50, db_path=DB)
    assert len(page1) == 50 and total == 60
    page2, total = txs.get_transactions(p.id, 2, 50, db_path=DB)
    assert len(page2) == 10 and total == 60
    page3, total = txs.get_transactions(p.id, 3, 50, db_path=DB)
    assert page3 == [] and total == 60


def test_newest_first_and_balance_chain():
    p = ps.create_profile("Ann", db_path=DB)
    t = ts.create_task(p.id, "Run", "", 30, None, None, None, db_path=DB)
    r = rs.create_reward(p.id, "Cake", "", 20, db_path=DB)
    ts.complete_task(p.id, t.id, now=T0, db_path=DB)
    rs.redeem_reward(p.id, r.id, now=T0 + timedelta(minutes=1), db_path=DB)
    ts.complete_task(p.id, t.id, now=T0 + timedelta(minutes=2), db_path=DB)

    txns, total = txs.get_transactions(p.id, db_path=DB)
    assert total == 3
    assert [x.type for x in txns] == ["completion", "redemption", "completion"]
    assert [x.timestamp for x in txns] == [
        T0 + timedelta(minutes=2), T0 + timedelta(minutes=1), T0,
    ]
    # chain oldest -> newest
    prev = 0
    for x in reversed(txns):
        assert x.balance_after == prev + x.amount
        prev = x.balance_after
    assert prev == ps.load_profile(p.id, db_path=DB).balance == 40


def test_type_sign_and_ids():
    p = ps.create_profile("Ann", db_path=DB)
    t = ts.create_task(p.id, "Run", "", 30, None, None, None, db_path=DB)
    r = rs.create_reward(p.id, "Cake", "", 20, db_path=DB)
    ts.complete_task(p.id, t.id, now=T0, db_path=DB)
    rs.redeem_reward(p.id, r.id, now=T0 + timedelta(minutes=1), db_path=DB)
    red, comp = txs.get_transactions(p.id, db_path=DB)[0]
    assert comp.type == "completion" and comp.amount == 30
    assert comp.task_id == t.id and comp.reward_id is None
    assert red.type == "redemption" and red.amount == -20
    assert red.reward_id == r.id and red.task_id is None


def test_deleted_source_keeps_row_with_null_id():
    p = ps.create_profile("Ann", db_path=DB)
    t = ts.create_task(p.id, "Run", "", 30, None, None, None, db_path=DB)
    r = rs.create_reward(p.id, "Cake", "", 20, db_path=DB)
    ts.complete_task(p.id, t.id, now=T0, db_path=DB)
    rs.redeem_reward(p.id, r.id, now=T0 + timedelta(minutes=1), db_path=DB)
    ts.delete_task(p.id, t.id, db_path=DB)
    rs.delete_reward(p.id, r.id, db_path=DB)
    red, comp = txs.get_transactions(p.id, db_path=DB)[0]
    assert (comp.task_id, comp.source_name) == (None, "Run")
    assert (red.reward_id, red.source_name) == (None, "Cake")


def test_same_second_ordered_by_id():
    p = ps.create_profile("Ann", db_path=DB)
    t = ts.create_task(p.id, "Run", "", 5, None, None, None, db_path=DB)
    for _ in range(3):
        ts.complete_task(p.id, t.id, now=T0, db_path=DB)
    txns, _ = txs.get_transactions(p.id, db_path=DB)
    ids = [x.id for x in txns]
    assert ids == sorted(ids, reverse=True)
    assert [x.balance_after for x in txns] == [15, 10, 5]


def test_profile_isolation():
    a = ps.create_profile("A", db_path=DB)
    b = ps.create_profile("B", db_path=DB)
    ta = ts.create_task(a.id, "ta", "", 5, None, None, None, db_path=DB)
    tb = ts.create_task(b.id, "tb", "", 7, None, None, None, db_path=DB)
    ts.complete_task(a.id, ta.id, now=T0, db_path=DB)
    ts.complete_task(a.id, ta.id, now=T0, db_path=DB)
    ts.complete_task(b.id, tb.id, now=T0, db_path=DB)
    ta_rows, ta_total = txs.get_transactions(a.id, db_path=DB)
    tb_rows, tb_total = txs.get_transactions(b.id, db_path=DB)
    assert ta_total == 2 and {x.profile_id for x in ta_rows} == {a.id}
    assert tb_total == 1 and {x.profile_id for x in tb_rows} == {b.id}


@pytest.mark.parametrize("page,size", [
    (0, 50), (-1, 50), (True, 50), (1.5, 50),
    (1, 0), (1, -1), (1, True), (1, 1.5), (1, 10**6),
])
def test_invalid_paging(page, size):
    p = ps.create_profile("Ann", db_path=DB)
    with pytest.raises(ValidationError):
        txs.get_transactions(p.id, page, size, db_path=DB)


def test_unknown_profile():
    with pytest.raises(NotFoundError):
        txs.get_transactions(999, db_path=DB)
