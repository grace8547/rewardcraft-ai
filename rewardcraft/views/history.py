"""Transaction history screen."""
from __future__ import annotations

import streamlit as st

from rewardcraft.db.db import DatabaseError
from rewardcraft.services import profile_service, transaction_service
from rewardcraft.services.exceptions import ServiceError
from rewardcraft.ui_state import navigate, require_profile, show_flash
from rewardcraft.views.messages import describe_error

_PAGE_SIZE = 50
_TYPE_LABELS = {"completion": "Task completed", "redemption": "Reward redeemed"}


def render() -> None:
    pid = require_profile()
    show_flash()
    st.header("Transaction history")
    try:
        profile = profile_service.load_profile(pid)
        loaded = max(1, int(st.session_state.get("history_pages_loaded", 1)))
        txns, total = transaction_service.get_transactions(
            pid, page=1, page_size=_PAGE_SIZE * loaded
        )
    except (ServiceError, DatabaseError) as exc:
        st.error(describe_error(exc))
        return

    st.metric("Balance", f"{profile.balance} points")

    if not txns:
        st.info("No transactions yet. Complete a task to earn your first points.")
    else:
        rows = [
            {
                "Date": t.timestamp.strftime("%Y-%m-%d %H:%M"),
                "Type": _TYPE_LABELS.get(t.type, t.type),
                "Name": t.source_name,
                "Points": f"{t.amount:+d}",
                "Balance after": t.balance_after,
            }
            for t in txns
        ]
        st.dataframe(rows, use_container_width=True, hide_index=True)
        if total > len(txns):
            if st.button("Load older transactions", key="load_older"):
                st.session_state["history_pages_loaded"] = loaded + 1
                st.rerun()

    if st.button("Back to dashboard", key="back_to_dashboard"):
        navigate("dashboard")
