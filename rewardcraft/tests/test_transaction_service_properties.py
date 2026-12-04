"""Property tests for rewardcraft.services.transaction_service."""
from __future__ import annotations

from hypothesis import given, settings, strategies as st

from rewardcraft.db import db as _db
from rewardcraft.services import profile_service as ps
from rewardcraft.services import transaction_service as txs

DB = ":memory:"


@settings(max_examples=100, deadline=None)
@given(n=st.integers(0, 130), page_size=st.integers(1, 60))
def test_property_16_pagination_partitions_history(n, page_size):
    """Property 16: pages partition history, newest first.

    **Validates: Requirements 9.1, 9.4**
    """
    _db.close_connection()
    _db.init_schema(DB)
    try:
        p = ps.create_profile("Ann", db_path=DB)
        for i in range(n):
            _db.execute(
                'INSERT INTO "transaction" (profile_id, type, source_name, '
                "amount, balance_after, timestamp, task_id, reward_id) "
                "VALUES (?, 'completion', ?, 1, ?, '2025-01-06T09:00:00', NULL, NULL)",
                (p.id, f"r{i}", i + 1),
                db_path=DB,
            )
        expected = [r[0] for r in _db.execute(
            'SELECT id FROM "transaction" WHERE profile_id = ? ORDER BY id DESC',
            (p.id,), db_path=DB).fetchall()]

        collected: list[int] = []
        page = 1
        while True:
            rows, total = txs.get_transactions(p.id, page, page_size, db_path=DB)
            assert total == n
            if not rows:
                break
            collected.extend(r.id for r in rows)
            if len(collected) < n:
                assert len(rows) == page_size
            page += 1
        assert collected == expected
        assert len(set(collected)) == len(collected)
    finally:
        _db.close_connection()
