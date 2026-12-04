"""Streamlit AppTest smoke tests for the profile, dashboard and history views.

Each test runs the real app against a throwaway SQLite file. ``config.DB_PATH``
is read by ``db.get_connection`` at call time, so it is patched together with
the ``DB_PATH`` environment variable; cached bootstrap state and the
thread-local connection are reset around every test.

AppTest limitation: the app script runs in its own thread, so the test thread
checks the database through the services (its own connection to the same file)
instead of reaching into the app's connection.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from rewardcraft import config
from rewardcraft.db import db
from rewardcraft.services import profile_service, reward_service, task_service

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def at(tmp_path, monkeypatch):
    path = str(tmp_path / "ui_test.db")
    monkeypatch.setenv("DB_PATH", path)
    monkeypatch.setattr(config, "DB_PATH", path)
    st.cache_resource.clear()
    db.close_connection()
    app = AppTest.from_file(APP, default_timeout=30)
    app.run()
    yield app
    st.cache_resource.clear()
    db.close_connection()


def _create_profile(app: AppTest, name: str = "Test User") -> AppTest:
    app.text_input(key="new_profile_name").set_value(name)
    # The only form submit button on a fresh DB is "Create profile".
    _click_label(app, "Create profile")
    return app


def _click_label(app: AppTest, label: str) -> None:
    matches = [b for b in app.button if b.label == label]
    assert matches, f"no button labelled {label!r}"
    matches[0].click().run()


def _dashboard(app: AppTest, name: str = "Test User") -> AppTest:
    """Open the dashboard for a brand new profile."""
    # Seeded DB: reveal the creation form first.
    app.button(key="show_create_profile").click().run()
    return _create_profile(app, name)


def _pid(app: AppTest) -> int:
    return app.session_state["active_profile_id"]


def _balance(app: AppTest) -> int:
    values = [m.value for m in app.metric if str(m.value).endswith("points")]
    assert values, "dashboard balance metric not found"
    return int(str(values[0]).split()[0])


def _add_task(app: AppTest, name: str, points: int, recurrence: str = "One-time / repeatable"):
    app.text_input(key="add_task_name").set_value(name)
    app.number_input(key="add_task_points").set_value(points)
    app.selectbox(key="add_task_rec").set_value(recurrence)
    _click_label(app, "Add task")


def _add_reward(app: AppTest, name: str, cost: int):
    app.text_input(key="add_reward_name").set_value(name)
    app.number_input(key="add_reward_cost").set_value(cost)
    _click_label(app, "Add reward")


def _task_id(app: AppTest, name: str) -> int:
    return next(t.id for t in task_service.list_tasks(_pid(app)) if t.name == name)


def _reward_id(app: AppTest, name: str) -> int:
    return next(r.id for r in reward_service.list_rewards(_pid(app)) if r.name == name)


def _texts(elements) -> str:
    return " | ".join(str(e.value) for e in elements)


def test_first_run_shows_demo_profiles(at):
    assert not at.exception
    page = _texts(at.markdown)
    assert "Alex the Athlete" in page
    assert "Sam the Learner" in page
    assert at.session_state["page"] == "profile_select"


def test_create_profile_reaches_dashboard_with_zero_balance(at):
    _dashboard(at)
    assert not at.exception
    assert at.session_state["page"] == "dashboard"
    assert at.session_state["active_profile_name"] == "Test User"
    assert _balance(at) == 0


def test_invalid_profile_name_shows_error_and_stays(at):
    at.button(key="show_create_profile").click().run()
    _create_profile(at, "bad/name!")
    assert at.session_state["page"] == "profile_select"
    assert at.error, "expected an inline validation error"
    assert "name" in _texts(at.error).lower()


def test_complete_task_raises_balance_and_history_row(at):
    _dashboard(at)
    _add_task(at, "Read", 25)
    at.button(key=f"complete_task_{_task_id(at, 'Read')}").click().run()
    assert not at.exception
    assert _balance(at) == 25
    assert profile_service.load_profile(_pid(at)).balance == 25
    assert "+25 points for Read" in _texts(at.success)

    at.button(key="view_history").click().run()
    assert at.session_state["page"] == "history"
    df = at.dataframe[0].value
    assert len(df) == 1
    row = df.iloc[0]
    assert row["Type"] == "Task completed"
    assert row["Name"] == "Read"
    assert row["Points"] == "+25"
    assert row["Balance after"] == 25


def test_daily_task_twice_warns_and_pays_once(at):
    _dashboard(at)
    _add_task(at, "Stretch", 10, recurrence="daily")
    key = f"complete_task_{_task_id(at, 'Stretch')}"
    at.button(key=key).click().run()
    assert _balance(at) == 10
    at.button(key=key).click().run()
    assert any("Already done" in w.value for w in at.warning)
    assert _balance(at) == 10
    assert profile_service.load_profile(_pid(at)).balance == 10


def test_redeem_insufficient_points_shows_shortfall(at):
    _dashboard(at)
    _add_reward(at, "Movie", 50)
    rid = _reward_id(at, "Movie")
    at.button(key=f"redeem_reward_{rid}").click().run()
    assert at.session_state["pending_redeem_id"] == rid
    at.button(key=f"confirm_redeem_{rid}").click().run()
    assert any("You need 50 more points" in e.value for e in at.error)
    assert _balance(at) == 0
    assert at.session_state["pending_redeem_id"] is None


def test_redeem_requires_confirm_and_reduces_balance(at):
    _dashboard(at)
    _add_task(at, "Work", 100)
    at.button(key=f"complete_task_{_task_id(at, 'Work')}").click().run()
    _add_reward(at, "Snack", 40)
    rid = _reward_id(at, "Snack")

    at.button(key=f"redeem_reward_{rid}").click().run()
    # Clicking Redeem alone does not spend anything.
    assert _balance(at) == 100
    assert profile_service.load_profile(_pid(at)).balance == 100
    panel = _texts(at.markdown)
    assert "Balance after: 60 points" in panel

    at.button(key=f"confirm_redeem_{rid}").click().run()
    assert _balance(at) == 60
    assert profile_service.load_profile(_pid(at)).balance == 60
    assert "Redeemed Snack for 40 points" in _texts(at.success)


def test_cancel_redeem_changes_nothing(at):
    _dashboard(at)
    _add_task(at, "Work", 100)
    at.button(key=f"complete_task_{_task_id(at, 'Work')}").click().run()
    _add_reward(at, "Snack", 40)
    rid = _reward_id(at, "Snack")
    at.button(key=f"redeem_reward_{rid}").click().run()
    at.button(key=f"cancel_redeem_{rid}").click().run()
    assert at.session_state["pending_redeem_id"] is None
    assert _balance(at) == 100
    assert profile_service.load_profile(_pid(at)).balance == 100
    assert not [b for b in at.button if b.label == "Confirm redeem"]


def test_history_newest_first(at):
    _dashboard(at)
    _add_task(at, "First", 5)
    _add_task(at, "Second", 7)
    at.button(key=f"complete_task_{_task_id(at, 'First')}").click().run()
    at.button(key=f"complete_task_{_task_id(at, 'Second')}").click().run()
    at.button(key="view_history").click().run()
    df = at.dataframe[0].value
    assert list(df["Name"]) == ["Second", "First"]
    assert list(df["Balance after"]) == [12, 5]


def test_no_pages_folder_and_no_sidebar_page_links():
    app_dir = Path(__file__).resolve().parent.parent
    assert (app_dir / "app.py").is_file()
    assert not (app_dir / "pages").exists()
    assert (app_dir / "views").is_dir()
