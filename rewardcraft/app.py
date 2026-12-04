import sys
from pathlib import Path

# Make `from rewardcraft...` work for `streamlit run rewardcraft/app.py`.
_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import importlib  # noqa: E402

import streamlit as st  # noqa: E402

from rewardcraft import config  # noqa: E402  (loads .env)
from rewardcraft import ui_state  # noqa: E402
from rewardcraft.db import db  # noqa: E402
from rewardcraft.services import profile_service  # noqa: E402
from rewardcraft.services.exceptions import NotFoundError  # noqa: E402

st.set_page_config(page_title="RewardCraft AI", layout="centered")


@st.cache_resource
def _bootstrap() -> bool:
    """Create the schema and seed demo data once per server process."""
    db.init_schema()
    profile_service.seed_demo_profiles()
    return True


def _sidebar() -> None:
    with st.sidebar:
        st.title("RewardCraft AI")
        pid = st.session_state.get("active_profile_id")
        if pid is None:
            return
        try:
            profile = profile_service.load_profile(pid)
        except NotFoundError:
            st.session_state["active_profile_id"] = None
            st.session_state["active_profile_name"] = None
            st.session_state["page"] = "profile_select"
            st.rerun()
            return
        st.write(f"**{profile.name}**")
        st.metric("Balance", profile.balance)
        if st.button("Dashboard", use_container_width=True):
            ui_state.navigate("dashboard")
        if st.button("History", use_container_width=True):
            ui_state.navigate("history")
        if st.button("Switch profile", use_container_width=True):
            ui_state.navigate("profile_select")


def _render_page() -> None:
    page = st.session_state.get("page")
    if page not in ui_state.PAGES:
        page = "profile_select"
        st.session_state["page"] = page
    module_name = f"rewardcraft.views.{page}"
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name == module_name:
            st.info("This screen is not implemented yet")
            return
        raise
    module.render()


def main() -> None:
    try:
        _bootstrap()
    except (db.DatabaseError, OSError) as exc:
        st.error(f"Cannot open the database at `{config.DB_PATH}`: {exc}")
        st.stop()
        return
    ui_state.init_session_state()
    _sidebar()
    ui_state.show_flash()
    _render_page()


main()
