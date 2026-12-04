"""Profile selection screen."""
from __future__ import annotations

import streamlit as st

from rewardcraft.db.db import DatabaseError
from rewardcraft.services import profile_service
from rewardcraft.services.exceptions import ServiceError, ValidationError
from rewardcraft.ui_state import navigate, show_flash
from rewardcraft.views.messages import describe_error

_NAME_HELP = (
    "1 to 32 characters: letters, digits, spaces, hyphens and underscores."
)


def _select(profile_id: int, name: str) -> None:
    st.session_state["active_profile_id"] = profile_id
    st.session_state["active_profile_name"] = name
    st.session_state["pending_redeem_id"] = None
    st.session_state["history_pages_loaded"] = 1
    navigate("dashboard")


def _creation_form() -> None:
    with st.form("create_profile_form"):
        name = st.text_input("Profile name", help=_NAME_HELP, key="new_profile_name")
        submitted = st.form_submit_button("Create profile")
    if not submitted:
        return
    try:
        profile = profile_service.create_profile(name)
    except ValidationError as exc:
        st.error(describe_error(exc))
        return
    except (ServiceError, DatabaseError) as exc:
        st.error(describe_error(exc))
        return
    _select(profile.id, profile.name)


def render() -> None:
    show_flash()
    st.header("Choose a profile")
    try:
        profiles = profile_service.list_profiles()
    except (ServiceError, DatabaseError) as exc:
        st.error(describe_error(exc))
        return

    if not profiles:
        st.info("No profiles yet. Create one to get started.")
        _creation_form()
        return

    for p in profiles:
        col_name, col_btn = st.columns([4, 1])
        with col_name:
            st.write(f"**{p.name}**")
            st.caption(f"Goal: {p.goal_category} · Balance: {p.balance} points")
        with col_btn:
            if st.button("Select", key=f"select_profile_{p.id}"):
                _select(p.id, p.name)

    if st.button("Create My Own Profile", key="show_create_profile"):
        st.session_state["creating_profile"] = True
    if st.session_state.get("creating_profile"):
        _creation_form()
