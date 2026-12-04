"""Dashboard: balance, tasks, rewards (minimal UI; services own all logic)."""
from __future__ import annotations

import streamlit as st

from rewardcraft.db.db import DatabaseError
from rewardcraft.services import (
    profile_service,
    reward_service,
    task_service,
)
from rewardcraft.services.exceptions import RecurrenceLimitError, ServiceError
from rewardcraft.ui_state import navigate, require_profile, set_flash, show_flash
from rewardcraft.views.messages import describe_error

_ERRORS = (ServiceError, DatabaseError)
_RECURRENCE_OPTIONS = ["One-time / repeatable", "daily", "weekly"]


def _recurrence_label(recurrence: str | None) -> str:
    return recurrence if recurrence in ("daily", "weekly") else "one-time/repeatable"


def _recurrence_value(label: str) -> str | None:
    return label if label in ("daily", "weekly") else None


def _fail(exc: BaseException) -> None:
    """Flash a mapped error, then rerun so lists refresh."""
    kind = "warning" if isinstance(exc, RecurrenceLimitError) else "error"
    set_flash(kind, describe_error(exc))
    st.rerun()


def _toggle(key: str, value: int) -> None:
    """Toggle a per-item session flag (edit / confirm-delete state)."""
    st.session_state[key] = None if st.session_state.get(key) == value else value


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

def _task_edit_form(pid: int, task) -> None:
    with st.form(f"edit_task_form_{task.id}"):
        name = st.text_input("Name", value=task.name, key=f"edit_task_name_{task.id}")
        points = st.number_input(
            "Points", min_value=1, max_value=10000, step=1, value=int(task.point_value),
            key=f"edit_task_points_{task.id}",
        )
        current = task.recurrence if task.recurrence in ("daily", "weekly") else _RECURRENCE_OPTIONS[0]
        rec = st.selectbox(
            "Recurrence", _RECURRENCE_OPTIONS,
            index=_RECURRENCE_OPTIONS.index(current),
            key=f"edit_task_rec_{task.id}",
        )
        saved = st.form_submit_button("Save task")
    if saved:
        try:
            task_service.update_task(
                pid, task.id, name=name, point_value=int(points),
                recurrence=_recurrence_value(rec),
            )
        except _ERRORS as exc:
            st.error(describe_error(exc))
            return
        st.session_state["editing_task_id"] = None
        set_flash("success", f"Updated task {name.strip()}")
        st.rerun()


def _render_tasks(pid: int) -> None:
    st.subheader("Tasks")
    try:
        tasks = task_service.list_tasks(pid)
    except _ERRORS as exc:
        st.error(describe_error(exc))
        tasks = []

    if not tasks:
        st.info("No tasks yet. Add one below to start earning points.")

    for t in tasks:
        c_info, c_done, c_edit, c_del = st.columns([4, 1.4, 1, 1.4])
        with c_info:
            st.write(f"**{t.name}**")
            st.caption(f"{t.point_value} points · {_recurrence_label(t.recurrence)}")
        with c_done:
            if st.button("Complete", key=f"complete_task_{t.id}"):
                try:
                    task_service.complete_task(pid, t.id)
                except _ERRORS as exc:
                    _fail(exc)
                set_flash("success", f"+{t.point_value} points for {t.name}")
                st.rerun()
        with c_edit:
            if st.button("Edit", key=f"edit_task_{t.id}"):
                _toggle("editing_task_id", t.id)
                st.rerun()
        with c_del:
            if st.session_state.get("confirm_delete_task_id") == t.id:
                if st.button("Confirm delete", key=f"confirm_delete_task_{t.id}"):
                    st.session_state["confirm_delete_task_id"] = None
                    try:
                        task_service.delete_task(pid, t.id)
                    except _ERRORS as exc:
                        _fail(exc)
                    set_flash("success", f"Deleted task {t.name}")
                    st.rerun()
            elif st.button("Delete", key=f"delete_task_{t.id}"):
                st.session_state["confirm_delete_task_id"] = t.id
                st.rerun()
        if st.session_state.get("editing_task_id") == t.id:
            _task_edit_form(pid, t)

    with st.form("add_task_form", clear_on_submit=True):
        st.write("**Add a task**")
        name = st.text_input("Task name", key="add_task_name")
        points = st.number_input(
            "Point value", min_value=1, max_value=10000, step=1, value=10,
            key="add_task_points",
        )
        rec = st.selectbox("Recurrence", _RECURRENCE_OPTIONS, key="add_task_rec")
        submitted = st.form_submit_button("Add task")
    if submitted:
        try:
            task_service.create_task(
                pid, name, "", int(points), _recurrence_value(rec), None, None
            )
        except _ERRORS as exc:
            st.error(describe_error(exc))
        else:
            set_flash("success", f"Added task {name.strip()}")
            st.rerun()


# ---------------------------------------------------------------------------
# Rewards
# ---------------------------------------------------------------------------

def _reward_edit_form(pid: int, reward) -> None:
    with st.form(f"edit_reward_form_{reward.id}"):
        name = st.text_input("Name", value=reward.name, key=f"edit_reward_name_{reward.id}")
        cost = st.number_input(
            "Cost", min_value=1, max_value=99999, step=1, value=int(reward.cost),
            key=f"edit_reward_cost_{reward.id}",
        )
        saved = st.form_submit_button("Save reward")
    if saved:
        try:
            reward_service.update_reward(pid, reward.id, name=name, cost=int(cost))
        except _ERRORS as exc:
            st.error(describe_error(exc))
            return
        st.session_state["editing_reward_id"] = None
        set_flash("success", f"Updated reward {name.strip()}")
        st.rerun()


def _redeem_panel(pid: int, reward, balance: int) -> None:
    with st.container(border=True):
        st.write(f"Redeem **{reward.name}**?")
        st.write(f"Cost: {reward.cost} points")
        st.write(f"Current balance: {balance} points")
        # Display-only arithmetic; the service is the authority.
        st.write(f"Balance after: {balance - reward.cost} points")
        if balance < reward.cost:
            st.caption(
                "You may not have enough points yet; the app will tell you if so."
            )
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Confirm redeem", key=f"confirm_redeem_{reward.id}"):
                st.session_state["pending_redeem_id"] = None
                try:
                    reward_service.redeem_reward(pid, reward.id)
                except _ERRORS as exc:
                    _fail(exc)
                set_flash("success", f"Redeemed {reward.name} for {reward.cost} points")
                st.rerun()
        with c2:
            if st.button("Cancel", key=f"cancel_redeem_{reward.id}"):
                st.session_state["pending_redeem_id"] = None
                st.rerun()


def _render_rewards(pid: int, balance: int) -> None:
    st.subheader("Rewards")
    try:
        rewards = reward_service.list_rewards(pid)
    except _ERRORS as exc:
        st.error(describe_error(exc))
        rewards = []

    if not rewards:
        st.info("No rewards yet. Add one below to spend your points on.")

    for r in rewards:
        c_info, c_red, c_edit, c_del = st.columns([4, 1.2, 1, 1.4])
        with c_info:
            st.write(f"**{r.name}**")
            st.caption(f"{r.cost} points")
        with c_red:
            if st.button("Redeem", key=f"redeem_reward_{r.id}"):
                st.session_state["pending_redeem_id"] = r.id
                st.rerun()
        with c_edit:
            if st.button("Edit", key=f"edit_reward_{r.id}"):
                _toggle("editing_reward_id", r.id)
                st.rerun()
        with c_del:
            if st.session_state.get("confirm_delete_reward_id") == r.id:
                if st.button("Confirm delete", key=f"confirm_delete_reward_{r.id}"):
                    st.session_state["confirm_delete_reward_id"] = None
                    try:
                        reward_service.delete_reward(pid, r.id)
                    except _ERRORS as exc:
                        _fail(exc)
                    set_flash("success", f"Deleted reward {r.name}")
                    st.rerun()
            elif st.button("Delete", key=f"delete_reward_{r.id}"):
                st.session_state["confirm_delete_reward_id"] = r.id
                st.rerun()
        if st.session_state.get("pending_redeem_id") == r.id:
            _redeem_panel(pid, r, balance)
        if st.session_state.get("editing_reward_id") == r.id:
            _reward_edit_form(pid, r)

    with st.form("add_reward_form", clear_on_submit=True):
        st.write("**Add a reward**")
        name = st.text_input("Reward name", key="add_reward_name")
        cost = st.number_input(
            "Cost", min_value=1, max_value=99999, step=1, value=50,
            key="add_reward_cost",
        )
        submitted = st.form_submit_button("Add reward")
    if submitted:
        try:
            reward_service.create_reward(pid, name, "", int(cost))
        except _ERRORS as exc:
            st.error(describe_error(exc))
        else:
            set_flash("success", f"Added reward {name.strip()}")
            st.rerun()


def render() -> None:
    pid = require_profile()
    show_flash()
    try:
        profile = profile_service.load_profile(pid)
    except _ERRORS as exc:
        st.error(describe_error(exc))
        return

    st.header(profile.name)
    st.metric("Balance", f"{profile.balance} points")
    _render_tasks(pid)
    st.divider()
    _render_rewards(pid, profile.balance)
    st.divider()
    if st.button("View transaction history", key="view_history"):
        navigate("history")
