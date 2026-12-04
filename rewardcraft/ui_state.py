"""RewardCraft AI — Streamlit session-state helpers (no business logic)."""
from __future__ import annotations

import streamlit as st

from rewardcraft.services import profile_service
from rewardcraft.services.exceptions import NotFoundError

PAGES = ("profile_select", "dashboard", "history")

_DEFAULTS = {
    "page": "profile_select",
    "active_profile_id": None,
    "active_profile_name": None,
    "pending_redeem_id": None,
    "history_pages_loaded": 1,
    "flash": None,
}


def init_session_state() -> None:
    """Set defaults for every session-state key that is not yet present."""
    for key, value in _DEFAULTS.items():
        if key not in st.session_state:
            st.session_state[key] = value


def navigate(page: str) -> None:
    """Switch to *page* and rerun the script."""
    st.session_state["page"] = page
    st.rerun()


def set_flash(kind: str, text: str) -> None:
    """Store a one-shot message; *kind* is 'success', 'error' or 'warning'."""
    st.session_state["flash"] = (kind, text)


def show_flash() -> None:
    """Render and clear the pending flash message, if any."""
    flash = st.session_state.get("flash")
    if not flash:
        return
    st.session_state["flash"] = None
    kind, text = flash
    if kind == "success":
        st.success(text)
    elif kind == "warning":
        st.warning(text)
    else:
        st.error(text)


def require_profile() -> int:
    """Return the active profile id, or go back to profile_select.

    Calls ``st.rerun()`` (which does not return) when no valid profile is
    active.
    """
    pid = st.session_state.get("active_profile_id")
    if pid is not None:
        try:
            profile_service.load_profile(pid)
            return pid
        except NotFoundError:
            st.session_state["active_profile_id"] = None
            st.session_state["active_profile_name"] = None
    navigate("profile_select")
    raise RuntimeError("unreachable: navigate() reruns the script")
