import subprocess
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

from dashboard.app import _select_timeline_session


def test_dashboard_entrypoint_imports_from_its_directory() -> None:
    dashboard_dir = Path(__file__).resolve().parents[1] / "dashboard"
    result = subprocess.run(
        [sys.executable, "-c", "import runpy; runpy.run_path('app.py')"],
        cwd=dashboard_dir,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_dashboard_renders_without_gemini_or_backend(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("DRONEGUARD_API_URL", "http://127.0.0.1:1")
    app_path = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"

    result = AppTest.from_file(str(app_path)).run(timeout=20)

    assert not result.exception
    assert any("Unavailable" in item.value for item in result.markdown)


def test_top_navigation_switches_to_activity_timeline(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("DRONEGUARD_API_URL", "http://127.0.0.1:1")
    app_path = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"

    result = AppTest.from_file(str(app_path)).run(timeout=20)
    navigation_labels = {button.label for button in result.button}
    assert {
        "Overview",
        "Live Monitor",
        "Activity Timeline",
        "Alerts",
        "Search & History",
        "AI Analyst",
    }.issubset(navigation_labels)
    next(
        button
        for button in result.button
        if button.label == "Activity Timeline"
    ).click()
    result.run(timeout=20)

    assert not result.exception
    assert result.session_state["dashboard_navigation"] == "Activity Timeline"


def test_timeline_session_selector_defaults_current_and_allows_history() -> None:
    class SessionSelector:
        def __init__(self, choose_last: bool = False) -> None:
            self.choose_last = choose_last
            self.selected_index = None

        def selectbox(self, label, options, *, index, **_kwargs):
            _ = _kwargs
            assert label == "Simulation session"
            self.selected_index = index
            return options[-1] if self.choose_last else options[index]

        def info(self, message):
            return message

    sessions = [
        {"session_id": "current-session", "frame_count": 3, "is_active": True},
        {"session_id": "older-session", "frame_count": 5, "is_active": False},
    ]
    current_ui = SessionSelector()
    current = _select_timeline_session(
        current_ui, sessions, "current-session", None
    )
    historical_ui = SessionSelector(choose_last=True)
    historical = _select_timeline_session(
        historical_ui, sessions, "current-session", None
    )

    assert current["session_id"] == "current-session"
    assert current_ui.selected_index == 0
    assert historical["session_id"] == "older-session"
