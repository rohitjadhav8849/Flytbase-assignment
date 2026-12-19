"""Bright, HTTP-only Streamlit interface for DroneGuard security operations."""

import sys
from html import escape
from pathlib import Path
from typing import Any

_REPOSITORY_ROOT = str(Path(__file__).resolve().parents[1])
if _REPOSITORY_ROOT not in sys.path:
    sys.path.insert(0, _REPOSITORY_ROOT)

import streamlit as st

from dashboard.api_client import DashboardAPIError, DroneGuardAPIClient
from dashboard.components.ai_analyst import render_ai_analyst
from dashboard.components.alerts import (
    render_alert_center,
    render_latest_incidents,
)
from dashboard.components.events import render_event_timeline
from dashboard.components.metrics import calculate_metrics, render_metrics
from dashboard.components.pipeline import render_compact_pipeline, render_pipeline
from dashboard.components.property_map import render_property_layout
from dashboard.components.search import render_historical_search
from dashboard.components.tracking import render_tracking_explorer
from dashboard.config import get_dashboard_settings
from dashboard.gemini_analyst import GeminiAnalyst

NAVIGATION_PAGES = (
    "Overview",
    "Live Monitor",
    "Activity Timeline",
    "Alerts",
    "Search & History",
    "AI Analyst",
)


def load_dashboard_data(api_client: DroneGuardAPIClient) -> dict[str, Any]:
    """Fetch health and persisted records through the existing HTTP API client."""
    data: dict[str, Any] = {
        "health": None,
        "events": None,
        "alerts": None,
        "history": None,
        "sessions": None,
        "errors": {},
    }
    requests = {
        "health": api_client.get_health,
        "events": api_client.get_events,
        "alerts": api_client.get_alerts,
        "history": api_client.search_history,
        "sessions": api_client.get_sessions,
    }
    for key, request in requests.items():
        try:
            data[key] = request()
        except DashboardAPIError as error:
            data["errors"][key] = str(error)
    return data


def _show_data_errors(st: Any, errors: dict[str, str]) -> None:
    """Show failed API reads so unavailable data is not mistaken for an empty result."""
    for name, message in errors.items():
        st.warning(f"{name.title()} data is unavailable: {message}")


def _get_session_client(
    backend_url: str, api_key: str | None
) -> DroneGuardAPIClient:
    """Reuse the HTTP client and replace it when its URL or credential changes."""
    client_key = "_droneguard_api_client"
    url_key = "_droneguard_api_url"
    existing_client = st.session_state.get(client_key)
    normalized_key = api_key.strip() if api_key and api_key.strip() else None
    if existing_client is not None and (
        st.session_state.get(url_key) != backend_url
        or existing_client._api_key != normalized_key
    ):
        existing_client.close()
        existing_client = None
    if existing_client is None:
        existing_client = DroneGuardAPIClient(backend_url, api_key=normalized_key)
        st.session_state[client_key] = existing_client
        st.session_state[url_key] = backend_url
    return existing_client


def _get_session_analyst(settings: Any) -> GeminiAnalyst:
    """Keep Gemini's tested connection state for the browser session."""
    analyst_key = "_droneguard_gemini_analyst"
    existing = st.session_state.get(analyst_key)
    if (
        isinstance(existing, GeminiAnalyst)
        and existing.api_key == settings.gemini_api_key
        and existing.model == settings.gemini_model
    ):
        return existing
    if isinstance(existing, GeminiAnalyst):
        existing.close()
    analyst = GeminiAnalyst(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
    )
    st.session_state[analyst_key] = analyst
    return analyst


def _render_styles(st: Any) -> None:
    """Apply the dashboard's light, responsive enterprise visual theme."""
    st.markdown(
        """
        <style>
        :root { color-scheme: light; }
        .stApp { background: #f4f7fb; color: #142b45; }
        header[data-testid="stHeader"] {
            background: #f4f7fb !important; color: #142b45 !important;
        }
        [data-testid="stSidebar"], [data-testid="collapsedControl"] { display: none; }
        [data-testid="stAppViewContainer"] > .main .block-container {
            max-width: 1540px; padding: 1.5rem 2.4rem 3rem;
        }
        h1, h2, h3 { color: #122a45; letter-spacing: -0.035em; }
        h1 { font-size: 2rem; }
        h2 { font-size: 1.45rem; }
        p, label, [data-testid="stCaptionContainer"] { color: #58708a; }
        [data-baseweb="select"] > div, [data-baseweb="input"] input,
        [data-testid="stSelectbox"] [role="group"],
        [data-testid="stSelectbox"] [role="combobox"],
        [data-testid="stSelectbox"] [aria-haspopup="listbox"],
        [data-testid="stTextInput"] input, [data-testid="stNumberInput"] input,
        [data-testid="stNumberInputContainer"],
        [data-testid="stNumberInputField"],
        [data-testid="stDateInput"] input, [data-testid="stTimeInput"] input,
        [data-testid="stTextArea"] textarea {
            background: #fff !important; color: #16385c !important;
            border-color: #d7e2ee !important;
        }
        [data-baseweb="popover"], [data-baseweb="menu"],
        [data-testid="stSelectbox"] [role="listbox"],
        [data-testid="stSelectbox"] [role="option"] {
            background: #fff !important; color: #16385c !important;
        }
        [data-testid="stAlertContentInfo"],
        [data-testid="stAlertContentSuccess"],
        [data-testid="stAlertContentWarning"],
        [data-testid="stAlertContentError"] {
            border-radius: 12px; padding: 2px 8px;
        }
        [data-testid="stAlertContentInfo"] {
            background: #eaf3ff !important; border-left: 4px solid #1685d0;
        }
        [data-testid="stAlertContentSuccess"] {
            background: #e4f7ef !important; border-left: 4px solid #14a779;
        }
        [data-testid="stAlertContentWarning"] {
            background: #fff7e8 !important; border-left: 4px solid #f59e0b;
        }
        [data-testid="stAlertContentError"] {
            background: #fff0f1 !important; border-left: 4px solid #e34f65;
        }
        [data-testid="stAlertContentInfo"] p,
        [data-testid="stAlertContentSuccess"] p,
        [data-testid="stAlertContentWarning"] p,
        [data-testid="stAlertContentError"] p {
            color: #35526e !important;
        }
        [data-testid="stNumberInputStepDown"],
        [data-testid="stNumberInputStepUp"] {
            background: #fff !important; color: #375570 !important;
        }
        [data-testid="stMetric"] {
            background: linear-gradient(145deg, #ffffff, #f8fbff);
            border: 1px solid #dfe8f2; border-radius: 16px;
            box-shadow: 0 5px 18px rgba(28, 57, 91, .055);
            padding: 17px 19px; min-height: 105px;
        }
        [data-testid="stMetricLabel"] { color: #627b95; }
        [data-testid="stMetricValue"] { color: #16385c; font-weight: 750; }
        [data-testid="stButton"] button, [data-testid="stFormSubmitButton"] button {
            border-radius: 999px; min-height: 42px; font-weight: 700;
        }
        [data-testid="stBaseButton-secondary"] {
            background: #fff !important; color: #375570 !important;
            border: 1px solid #dce6f0 !important;
        }
        [data-testid="stBaseButton-secondary"]:hover {
            background: #e8f4ff !important; color: #075b9a !important;
            border-color: #69b8ec !important;
        }
        [data-testid="stBaseButton-secondary"] p { color: #375570 !important; }
        [data-testid="stBaseButton-primary"] {
            background: linear-gradient(130deg, #0879ce, #12a9b5) !important;
            color: #fff !important; border: 0 !important;
            box-shadow: 0 5px 13px rgba(8, 121, 206, .19);
        }
        [data-testid="stBaseButton-primaryFormSubmit"] {
            background: linear-gradient(130deg, #0879ce, #12a9b5) !important;
            color: #fff !important; border: 0 !important;
            box-shadow: 0 5px 13px rgba(8, 121, 206, .19);
        }
        [data-testid="stBaseButton-primary"] p { color: #fff !important; }
        [data-testid="stBaseButton-primaryFormSubmit"] p { color: #fff !important; }
        .brand-mark {
            width: 44px; height: 44px; border-radius: 14px;
            display: inline-flex; align-items: center; justify-content: center;
            color: white; font-size: 23px; font-weight: 800;
            background: linear-gradient(140deg, #0879ce, #22c5c6);
            box-shadow: 0 6px 16px rgba(15, 137, 197, .2);
        }
        .brand-title { font-size: 1.42rem; font-weight: 800; color: #143352; }
        .brand-caption { color: #6b8198; font-size: .82rem; margin-top: 2px; }
        .status-pill {
            display: inline-flex; align-items: center; gap: 7px;
            border: 1px solid #dfe8f1; background: #fff; border-radius: 999px;
            padding: 7px 11px; color: #35526e; font-size: .78rem;
            white-space: normal;
        }
        .status-dot { width: 8px; height: 8px; display: inline-block; border-radius: 50%; }
        .status-ok { background: #14a779; }
        .status-warn { background: #f59e0b; }
        .status-error { background: #e34f65; }
        .pipeline-flow {
            display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 12px; padding: 8px 0 12px;
        }
        .pipeline-stage {
            min-width: 0; min-height: 190px;
            border: 1px solid #dbe7f2; border-radius: 18px; padding: 14px;
            background: linear-gradient(155deg, #fff, #f7fbff);
            box-shadow: 0 7px 21px rgba(35, 69, 105, .07);
        }
        .pipeline-stage:nth-of-type(1) { border-top: 4px solid #1685d0; }
        .pipeline-stage:nth-of-type(3) { border-top: 4px solid #15aeb8; }
        .pipeline-stage:nth-of-type(5) { border-top: 4px solid #8b67dc; }
        .pipeline-stage-top { display: flex; justify-content: space-between; align-items: center; }
        .pipeline-number { color: #8095aa; font-size: .78rem; font-weight: 800; }
        .pipeline-icon { font-size: 1.35rem; }
        .pipeline-stage h3 { font-size: 1.02rem; margin: 13px 0 7px; }
        .pipeline-stage p { font-size: .79rem; line-height: 1.45; min-height: 48px; }
        .pipeline-count { color: #34516e; font-size: .78rem; font-weight: 700; margin: 10px 0; }
        .pipeline-status {
            display: inline-block; border-radius: 999px; padding: 4px 9px;
            background: #edf2f7; color: #5b6d7f; font-size: .72rem; font-weight: 750;
        }
        .pipeline-status.completed, .pipeline-status.alert-generated {
            background: #e4f7ef; color: #087c59;
        }
        .pipeline-status.no-alert { background: #eaf3ff; color: #2164a3; }
        .pipeline-status.failed { background: #fff0f1; color: #b52c45; }
        .pipeline-compact {
            display: grid; grid-template-columns: repeat(6, minmax(0, 1fr));
            gap: 8px; margin: 8px 0 18px;
        }
        .pipeline-compact-stage {
            display: flex; min-width: 0; flex-direction: column; gap: 5px;
            background: #fff; border: 1px solid #dfe8f2; border-radius: 12px;
            padding: 10px 12px; color: #244662; font-size: .79rem; font-weight: 750;
        }
        .pipeline-compact-stage small {
            color: #73889d; font-size: .68rem; font-weight: 600;
            overflow-wrap: anywhere;
        }
        .alert-card {
            --alert-color: #2563eb; background: #fff;
            border: 1px solid #e1e9f1; border-left: 5px solid var(--alert-color);
            border-radius: 15px; padding: 18px 20px; margin: 12px 0;
            box-shadow: 0 5px 16px rgba(35, 60, 90, .055);
        }
        .alert-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; color: #6c8196; font-size: .82rem; }
        .severity-pill { background: color-mix(in srgb, var(--alert-color) 12%, white); color: var(--alert-color); border-radius: 999px; padding: 5px 11px; font-weight: 850; }
        .alert-card h3 { margin: 12px 0 5px; font-size: 1.1rem; }
        .alert-object { color: #34536f; font-weight: 700; }
        .alert-card p { color: #3e5872; margin: 10px 0; }
        .alert-evidence { color: #6b8198; font-size: .79rem; margin-top: 5px; }
        .timeline-entry {
            display: flex; gap: 14px; position: relative; padding: 5px 0 18px 4px;
            border-left: 2px solid #d8e5f1; margin-left: 15px;
        }
        .timeline-dot {
            width: 26px; height: 26px; flex: 0 0 26px; margin-left: -14px;
            border-radius: 50%; display: flex; align-items: center; justify-content: center;
            color: #fff; font-size: .9rem; font-weight: 800;
            background: var(--timeline-color); box-shadow: 0 0 0 4px #f4f7fb;
        }
        .timeline-content {
            flex: 1; background: #fff; border: 1px solid #e0e9f2;
            border-radius: 14px; padding: 13px 16px;
        }
        .timeline-topline { display: flex; justify-content: space-between; gap: 10px; color: #193956; }
        .timeline-topline span { color: #71879c; font-size: .78rem; }
        .timeline-summary { color: #3e5872; margin-top: 6px; }
        .timeline-meta { color: #75899d; font-size: .77rem; margin-top: 7px; }
        .incident-preview {
            background: #fff; border: 1px solid #e1e9f1;
            border-left: 4px solid var(--alert-color); border-radius: 13px;
            padding: 12px 14px; margin: 8px 0; color: #375570;
        }
        .incident-preview > * { margin-right: 9px; }
        .incident-preview div { margin-top: 7px; color: #5e748a; }
        .search-result-card {
            background: #fff; border: 1px solid #dfe8f2;
            border-radius: 14px; padding: 14px 17px; margin: 9px 0;
            overflow-wrap: anywhere;
        }
        .search-result-time { color: #6c8196; font-size: .8rem; margin-bottom: 5px; }
        .search-result-frame { color: #43627e; margin-top: 6px; font-size: .83rem; }
        .search-result-description { color: #61778c; font-size: .82rem; margin-top: 6px; }
        .property-zone {
            min-height: 138px; min-width: 0; background: #fff;
            border: 1px solid #dce7f1; border-radius: 16px; padding: 14px;
            box-shadow: 0 4px 14px rgba(35, 60, 90, .045);
            overflow-wrap: anywhere;
        }
        .property-zone-title { color: #193956; font-weight: 800; }
        .property-zone-count { color: #7a8ea2; font-size: .76rem; margin: 4px 0 9px; }
        .property-markers { display: flex; flex-wrap: wrap; gap: 6px; }
        .property-marker { border-radius: 999px; padding: 5px 8px; font-size: .72rem; }
        .property-marker.person { background: #eaf3ff; color: #1d5e9d; }
        .property-marker.vehicle { background: #e4f7f3; color: #087c72; }
        .property-marker.alert { background: #fff0f1; color: #be344b; }
        .property-marker.unknown { background: #eef1f5; color: #617286; }
        .property-empty { color: #9aaaba; font-size: .75rem; }
        .property-map-grid {
            display: grid; grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: 11px; position: relative; margin: 10px 0 15px;
        }
        .property-map-grid .property-zone:nth-child(odd) { border-top: 4px solid #1685d0; }
        .property-map-grid .property-zone:nth-child(even) { border-top: 4px solid #14a99b; }
        .property-markers { display: flex; flex-wrap: wrap; gap: 6px; }
        [data-testid="stDataFrame"] { border: 1px solid #e0e8f1; border-radius: 12px; }
        div[data-testid="stToolbar"] { visibility: hidden; }
        @media (max-width: 850px) {
            [data-testid="stAppViewContainer"] > .main .block-container { padding: 1rem 1rem 2rem; }
            .timeline-topline { flex-direction: column; }
            .pipeline-stage { min-height: 220px; }
            .pipeline-compact { grid-template-columns: repeat(3, minmax(0, 1fr)); }
            .property-map-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }
        @media (max-width: 560px) {
            .pipeline-flow { grid-template-columns: minmax(0, 1fr); }
            .pipeline-compact { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .property-map-grid { grid-template-columns: minmax(0, 1fr); }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _status_pill(label: str, status: str, connected: bool | None) -> str:
    """Build a compact escaped connection-status badge for the top bar."""
    css = "status-ok" if connected is True else "status-error" if connected is False else "status-warn"
    return (
        f'<span class="status-pill"><span class="status-dot {css}"></span>'
        f"<b>{escape(label)}</b> {escape(status)}</span>"
    )


def _render_header(
    health: dict[str, Any] | None,
    analyst: GeminiAnalyst,
) -> None:
    """Show branding, current service states, and a refresh action."""
    brand, api_status, db_status, gemini_status, refresh = st.columns(
        [2.4, 1.25, 1.1, 1.8, 0.65], vertical_alignment="center"
    )
    brand.markdown(
        """
        <div style="display:flex;align-items:center;gap:12px">
          <span class="brand-mark">D</span>
          <div><div class="brand-title">DroneGuard</div>
          <div class="brand-caption">Security intelligence · simulated text analysis</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    api_value = "Connected" if health else "Unavailable"
    api_status.markdown(
        _status_pill("API", api_value, health is not None),
        unsafe_allow_html=True,
    )
    db_value = str(health.get("database", "Unavailable")) if health else "Unavailable"
    db_status.markdown(
        _status_pill("SQLite", db_value.title(), health is not None and db_value == "ok"),
        unsafe_allow_html=True,
    )
    gemini_value = analyst.service_status
    gemini_connected = True if gemini_value == "Connected" else (
        False
        if gemini_value
        in {
            "Authentication failed",
            "Model unavailable",
            "Rate limited",
            "Temporarily unavailable",
            "Provider unavailable",
        }
        else None
    )
    gemini_status.markdown(
        _status_pill("Gemini", gemini_value, gemini_connected),
        unsafe_allow_html=True,
    )
    with refresh:
        if st.button("↻", help="Refresh data from the backend", key="dashboard-refresh"):
            st.rerun()

def _render_navigation() -> str:
    """Render the six top-level destinations as a horizontal button navigation."""
    selected_page = st.session_state.get("dashboard_navigation", NAVIGATION_PAGES[0])
    columns = st.columns(len(NAVIGATION_PAGES))
    for column, page in zip(columns, NAVIGATION_PAGES):
        if column.button(
            page,
            key=f"nav-{page.lower().replace(' ', '-').replace('&', 'and')}",
            type="primary" if selected_page == page else "secondary",
            width="stretch",
        ):
            selected_page = page
            st.session_state["dashboard_navigation"] = page
    return selected_page


def _render_overview(
    data: dict[str, Any],
    latest_simulation: dict[str, Any] | None,
) -> None:
    """Show six actual KPIs, a compact processing path, incidents, and run summary."""
    st.title("Security operations overview")
    complete_data = all(
        data.get(key) is not None for key in ("events", "alerts", "history")
    )
    metrics = (
        calculate_metrics(data["history"], data["events"], data["alerts"])
        if complete_data
        else None
    )
    render_metrics(st, metrics, available=complete_data)

    events = data.get("events") or []
    alerts = data.get("alerts") or []
    st.subheader("Processing path")
    render_compact_pipeline(
        st,
        data.get("history"),
        events,
        alerts,
        data.get("health"),
        data.get("errors"),
    )

    left, right = st.columns([1, 1.2])
    with left:
        st.subheader("Current simulation")
        if latest_simulation:
            session_id = str(latest_simulation.get("session_id", "unknown"))
            st.markdown(
                f"""
                <article class="incident-preview">
                  <strong>{escape(str(latest_simulation.get('scenario', 'Scenario')))}</strong>
                  <div>{latest_simulation.get('frame_count', 0)} frames ·
                    {latest_simulation.get('alert_count', 0)} alerts ·
                    session <code>{escape(session_id[:12])}</code></div>
                </article>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.caption("No simulation has run in this dashboard session.")
    with right:
        st.subheader("Latest security incidents")
        render_latest_incidents(st, alerts, events)


def _render_simulation_control(
    api_client: DroneGuardAPIClient,
    data: dict[str, Any],
) -> None:
    """Run a backend scenario and show its summary, full pipeline, alerts, and map."""
    st.title("Live monitor")
    try:
        scenarios = api_client.get_scenarios()
    except DashboardAPIError as error:
        st.error(str(error))
        return
    if not scenarios:
        st.warning("The backend did not advertise any supported scenarios.")
        return

    with st.form("simulation-control"):
        scenario = st.selectbox("Scenario", scenarios)
        interval_seconds = st.number_input(
            "Seconds between frames",
            min_value=1,
            max_value=3600,
            value=5,
            step=1,
        )
        submitted = st.form_submit_button("Start simulation", type="primary")

    if submitted:
        try:
            with st.spinner("Sending the simulation to the FastAPI backend..."):
                result = api_client.start_simulation(scenario, int(interval_seconds))
            st.session_state["last_simulation_result"] = result
            st.session_state["recent_contextual_events"] = [
                frame["contextual_event"]
                for frame in result.get("frames", [])
                if frame.get("contextual_event") is not None
            ][-50:]
            st.session_state["simulation_notice"] = (
                f"Completed: {result.get('frame_count', 0)} frame(s), "
                f"{result.get('alert_count', 0)} alert(s)."
            )
            st.rerun()
        except DashboardAPIError as error:
            st.error(f"Simulation failed: {error}")
            return

    result = st.session_state.get("last_simulation_result")
    if result:
        st.subheader("Latest completed run")
        st.write(
            f"Scenario **{result.get('scenario', 'unknown')}** · "
            f"Session `{str(result.get('session_id', 'unknown'))[:12]}` · "
            f"{result.get('frame_count', 0)} frames · "
            f"{result.get('observation_count', 0)} observations · "
            f"{result.get('alert_count', 0)} alerts"
        )
        st.subheader("Six-stage processing pipeline")
        render_pipeline(
            st,
            data.get("history"),
            data.get("events") or [],
            data.get("alerts") or [],
            data.get("health"),
            result,
            data.get("errors"),
        )
        st.subheader("Alerts returned for this run")
        render_alert_center(st, result.get("alerts", []), data.get("events") or [])
        run_observations = []
        run_contextual_events = []
        for frame_result in result.get("frames", []):
            observation = frame_result.get("observation")
            if isinstance(observation, dict):
                run_observations.append(
                    {
                        **observation,
                        "frame_timestamp": observation.get(
                            "timestamp", observation.get("frame_timestamp")
                        ),
                    }
                )
            contextual_event = frame_result.get("contextual_event")
            if isinstance(contextual_event, dict):
                run_contextual_events.append(contextual_event)
        st.subheader("Simulated property layout")
        render_property_layout(st, run_observations, result.get("alerts", []))
        render_tracking_explorer(st, run_contextual_events, run_observations)
    else:
        st.info("No simulation has been started in this dashboard session yet.")


def _session_label(
    session: dict[str, Any],
    active_session_id: str | None,
    latest_session_id: str | None,
) -> str:
    """Create a short, readable label for a current or historical session."""
    session_id = session.get("session_id")
    frame_count = session.get("frame_count", 0)
    if session_id is None:
        return f"Historical · unassigned records · {frame_count} frames"
    if session_id == active_session_id:
        label = "Current session"
    elif session_id == latest_session_id:
        label = "Latest run"
    else:
        label = "Historical session"
    return f"{label} · {str(session_id)[:12]} · {frame_count} frames"


def _select_timeline_session(
    st_module: Any,
    sessions: list[dict[str, Any]],
    active_session_id: str | None,
    latest_session_id: str | None,
) -> dict[str, Any] | None:
    """Select the active simulation by default while keeping older sessions available."""
    if not sessions:
        st_module.info("No simulation sessions have been returned by the backend.")
        return None

    session_by_label = {
        _session_label(session, active_session_id, latest_session_id): session
        for session in sessions
    }
    preferred_id = latest_session_id
    if preferred_id is None:
        active_session = next(
            (
                session
                for session in sessions
                if session.get("session_id") == active_session_id
            ),
            None,
        )
        preferred_id = (
            active_session_id
            if active_session and active_session.get("frame_count", 0) > 0
            else next(
                (
                    session.get("session_id")
                    for session in sessions
                    if session.get("session_id") is not None
                    and session.get("frame_count", 0) > 0
                ),
                active_session_id,
            )
        )
    labels = list(session_by_label)
    default_label = next(
        (
            label
            for label, session in session_by_label.items()
            if session.get("session_id") == preferred_id
        ),
        labels[0],
    )
    selected_label = st_module.selectbox(
        "Simulation session",
        labels,
        index=labels.index(default_label),
        key="timeline-session-selection",
    )
    return session_by_label[selected_label]


def _render_activity_timeline(
    api_client: DroneGuardAPIClient,
    data: dict[str, Any],
    latest_simulation: dict[str, Any] | None,
) -> None:
    """Fetch and render one session's ordered API evidence."""
    selected_session = _select_timeline_session(
        st,
        data.get("sessions") or [],
        (data.get("health") or {}).get("session_id"),
        (latest_simulation or {}).get("session_id"),
    )
    if selected_session is None:
        return
    selected_id = selected_session.get("session_id")
    session_filter = selected_id if selected_id is not None else "legacy"
    try:
        history = api_client.search_history(session_id=session_filter)
        events = api_client.get_events(session_id=session_filter)
        alerts = api_client.get_alerts(session_id=session_filter)
    except DashboardAPIError as error:
        st.error(f"Could not load this session's timeline: {error}")
        return

    contextual_events = (
        st.session_state.get("recent_contextual_events", [])
        if latest_simulation
        and latest_simulation.get("session_id") == selected_id
        else []
    )
    render_event_timeline(
        st,
        history.get("results", []),
        contextual_events,
        events,
        alerts,
    )


def run_dashboard(
    api_client: DroneGuardAPIClient | None = None,
    gemini_analyst: GeminiAnalyst | None = None,
) -> None:
    """Build the responsive top-navigation dashboard using HTTP-sourced records."""
    st.set_page_config(
        page_title="DroneGuard | Security Operations",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    _render_styles(st)

    settings = get_dashboard_settings()
    current_client = api_client or _get_session_client(
        settings.backend_url, settings.api_key
    )
    current_analyst = gemini_analyst or _get_session_analyst(settings)
    data = load_dashboard_data(current_client)
    latest_simulation = st.session_state.get("last_simulation_result")
    current_session_id = (data.get("health") or {}).get("session_id")
    if (
        latest_simulation
        and current_session_id
        and latest_simulation.get("session_id") != current_session_id
    ):
        st.session_state["recent_contextual_events"] = []

    _render_header(
        data.get("health"),
        current_analyst,
    )
    selected_page = _render_navigation()
    _show_data_errors(st, data["errors"])
    simulation_notice = st.session_state.pop("simulation_notice", None)
    if simulation_notice:
        st.success(simulation_notice)

    if selected_page == "Overview":
        if (
            latest_simulation
            and latest_simulation.get("session_id") != current_session_id
        ):
            latest_simulation = None
        _render_overview(data, latest_simulation)
    elif selected_page == "Live Monitor":
        _render_simulation_control(current_client, data)
    elif selected_page == "Activity Timeline":
        st.title("Activity timeline")
        _render_activity_timeline(current_client, data, latest_simulation)
    elif selected_page == "Alerts":
        st.title("Security alert center")
        render_alert_center(st, data.get("alerts") or [], data.get("events") or [])
    elif selected_page == "Search & History":
        st.title("Search & history")
        render_historical_search(st, current_client)
    elif selected_page == "AI Analyst":
        st.title("AI Security Analyst")
        st.markdown(
            "**If today's Gemini usage limit is reached, it may be unavailable "
            "until the quota resets. Please wait and try again.**"
        )
        render_ai_analyst(
            st,
            current_client,
            current_analyst,
            data.get("events") or [],
            data.get("alerts") or [],
        )


if __name__ == "__main__":
    run_dashboard()
