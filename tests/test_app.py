"""Automated Streamlit AppTest suite for app/streamlit_app.py."""

from __future__ import annotations

import pytest
pytestmark = pytest.mark.requires_full_data

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"


def test_app_renders_cleanly_and_loads_92_counties() -> None:
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    at.run()
    assert not at.exception, f"App raised exception on load: {at.exception}"

    assert any("Who Will Care for Aging Hoosiers?" in t.value for t in at.title)
    assert len(at.metric) >= 4
    assert any(m.value == "92" for m in at.metric)

    county_sb = at.selectbox(key="county_dropdown")
    assert len(county_sb.options) == 92


def test_app_switches_metric_and_county_cleanly() -> None:
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    at.run()
    assert not at.exception

    at.selectbox(key="map_metric_select").select("Projected 80+ Growth (2025–2040)").run()
    assert not at.exception

    at.selectbox(key="county_dropdown").select("Putnam County").run()
    assert not at.exception
    assert at.session_state["selected_county"] == "Putnam County"


def test_app_chat_runs_hybrid_query_end_to_end() -> None:
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    at.run()
    assert not at.exception

    at.button(key="starter_0").click().run()
    assert not at.exception

    msgs = at.session_state["messages"]
    assert len(msgs) == 2
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"
    assert msgs[1]["route"] == "hybrid"
    assert msgs[1]["sql"] is not None
    assert len(msgs[1]["citations"]) >= 2
