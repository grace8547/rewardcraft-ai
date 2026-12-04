"""
Task 3.2 / 3.3 — Property-based tests for profile_service.

Uses Hypothesis to verify universally-quantified properties about
create_profile name validation.

**Validates: Requirements 1.1, 1.4, 1.5, 1.6**
"""
from __future__ import annotations

import re
import itertools

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rewardcraft.db import db as _db
from rewardcraft.services import profile_service
from rewardcraft.services.exceptions import ValidationError


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def fresh_db():
    """Clean in-memory schema for every test function."""
    _db.close_connection()
    _db.init_schema(":memory:")
    yield
    _db.close_connection()


# ---------------------------------------------------------------------------
# Counter for generating unique names across Hypothesis examples
# ---------------------------------------------------------------------------

_counter = itertools.count(1)


def _unique_name(base: str) -> str:
    """Append a numeric suffix so each Hypothesis example uses a unique name."""
    suffix = str(next(_counter))
    # Trim base so total length stays within 32 chars.
    max_base = 32 - len(suffix) - 1  # 1 for the separator "_"
    if max_base <= 0:
        return suffix[:32]
    trimmed = base[:max_base]
    return f"{trimmed}_{suffix}"


# ---------------------------------------------------------------------------
# Property 1: Invalid names always raise ValidationError and insert nothing
# ---------------------------------------------------------------------------

_invalid_name_strategy = st.one_of(
    # Empty string
    st.just(""),
    # Longer than 32 chars (all ASCII printable to avoid multi-byte surprises)
    st.text(
        alphabet=st.characters(min_codepoint=32, max_codepoint=126),
        min_size=33,
    ),
    # 1–32 chars but contains at least one disallowed character
    st.text().filter(
        lambda s: s and len(s) <= 32 and not re.fullmatch(r"[A-Za-z0-9 _-]+", s)
    ),
)


@given(invalid_name=_invalid_name_strategy)
@settings(max_examples=100)
def test_invalid_name_raises_validation_error(invalid_name: str):
    """
    **Validates: Requirements 1.1, 1.5, 1.6**

    For every string that is empty, longer than 32 chars, or contains
    characters outside [A-Za-z0-9 _-], create_profile must raise
    ValidationError and must not insert any row.
    """
    conn = _db.get_connection(":memory:")
    before = conn.execute("SELECT COUNT(*) FROM profile").fetchone()[0]

    with pytest.raises(ValidationError) as exc_info:
        profile_service.create_profile(invalid_name, ":memory:")

    assert exc_info.value.field == "name"

    after = conn.execute("SELECT COUNT(*) FROM profile").fetchone()[0]
    assert after == before, (
        f"Row count changed from {before} to {after} after ValidationError "
        f"for name={invalid_name!r}"
    )


# ---------------------------------------------------------------------------
# Property 2: Valid unique names always produce a Profile with balance == 0
# ---------------------------------------------------------------------------

@given(base_name=st.from_regex(r"[A-Za-z0-9 _-]{1,20}", fullmatch=True))
@settings(max_examples=100)
def test_valid_name_produces_zero_balance_profile(base_name: str):
    """
    **Validates: Requirements 1.4**

    For any valid name, create_profile returns a Profile whose balance is 0.
    A unique suffix is appended to avoid duplicate-name collisions across
    the 100 Hypothesis examples run in a single test invocation.
    """
    unique = _unique_name(base_name)
    p = profile_service.create_profile(unique, ":memory:")
    assert p.balance == 0, (
        f"Expected balance=0 for newly created profile '{unique}', got {p.balance}"
    )
    assert p.name == unique
