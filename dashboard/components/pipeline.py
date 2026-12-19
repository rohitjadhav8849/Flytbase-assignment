"""Actual-result status and rendering for the DroneGuard processing pipeline."""

from html import escape
from textwrap import dedent
from typing import Any


PIPELINE_STAGES = (
    ("Drone input", "🚁"),
    ("Frame analyzer", "🔎"),
    ("Contextual agent", "🧠"),
    ("Security rules", "🛡️"),
    ("SQLite storage", "🗄️"),
    ("Operations output", "📡"),
)


def build_pipeline_stages(
    history: dict[str, Any] | None,
    events: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
    health: dict[str, Any] | None,
    latest_simulation: dict[str, Any] | None,
    errors: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Describe each pipeline stage using counts and outcomes from API responses."""
    observations = (history or {}).get("results", [])
    frame_count = len(
        {row.get("frame_id") for row in observations if row.get("frame_id")}
    )
    observation_count = len(observations)
    frame_results = (latest_simulation or {}).get("frames", [])
    run_frame_count = len(frame_results)
    run_observation_count = sum(
        isinstance(frame, dict) and isinstance(frame.get("observation"), dict)
        for frame in frame_results
    )
    contextual_count = sum(
        frame.get("contextual_event") is not None
        for frame in frame_results
        if isinstance(frame, dict)
    )
    has_run_result = latest_simulation is not None
    backend_failed = health is None
    error_keys = set(errors or {})
    agent_count = (
        int(latest_simulation.get("contextual_event_count", contextual_count))
        if has_run_result
        else len(events)
    )

    waiting = "Failed" if backend_failed else "Waiting"
    input_status = (
        "Completed"
        if has_run_result and run_frame_count
        else "Failed"
        if backend_failed or "history" in error_keys
        else "Completed"
        if frame_count
        else waiting
    )
    analysis_status = (
        "Completed"
        if has_run_result and run_observation_count == run_frame_count
        else "Failed"
        if backend_failed or "history" in error_keys
        else "Completed"
        if observation_count
        else waiting
    )
    agent_status = (
        "Completed"
        if (has_run_result and run_frame_count)
        or (not has_run_result and (frame_count or events))
        else "Failed"
        if backend_failed or "history" in error_keys
        else waiting
    )
    if has_run_result:
        run_alert_count = int(latest_simulation.get("alert_count", 0))
        rule_status = "Alert generated" if run_alert_count else "No alert"
        output_status = rule_status
    elif backend_failed or error_keys.intersection({"events", "alerts"}):
        rule_status = "Failed"
        output_status = "Failed"
    elif alerts:
        rule_status = "Alert generated"
        output_status = "Alert generated"
    elif events:
        rule_status = "Completed"
        output_status = "Completed"
    else:
        rule_status = waiting
        output_status = waiting
    storage_status = (
        "Completed"
        if has_run_result and run_frame_count == run_observation_count
        else "Failed"
        if backend_failed or error_keys.intersection({"history", "events", "alerts"})
        else "Completed"
        if frame_count or events or alerts
        else waiting
    )
    stage_frame_count = run_frame_count if has_run_result else frame_count
    stage_observation_count = (
        run_observation_count if has_run_result else observation_count
    )
    stage_event_count = (
        int(latest_simulation.get("alert_count", 0))
        if has_run_result
        else len(events)
    )
    stage_alert_count = (
        int(latest_simulation.get("alert_count", 0))
        if has_run_result
        else len(alerts)
    )

    counts = (
        f"{stage_frame_count} frame(s)",
        f"{stage_observation_count} observation(s)",
        (
            f"{agent_count} contextual update(s)"
            if has_run_result
            else f"{agent_count} persisted security event(s)"
        ),
        f"{stage_alert_count} alert(s)",
        f"{stage_frame_count} frame(s) · {stage_event_count} event(s) · {stage_alert_count} alert(s)",
        f"{stage_event_count} event(s) · {stage_alert_count} alert(s)",
    )
    statuses = (
        input_status,
        analysis_status,
        agent_status,
        rule_status,
        storage_status,
        output_status,
    )
    descriptions = (
        "Simulated frame descriptions, timestamps and drone telemetry.",
        "Rule-based object, activity and location extraction from text.",
        "In-session correlation and observation-span context.",
        "Loitering, restricted-zone and repeated-vehicle rule outcomes.",
        "Records returned from the backend's persisted API data.",
        "Alerts, timeline, searchable history and optional AI analysis.",
    )
    return [
        {
            "number": index,
            "name": name,
            "icon": icon,
            "status": statuses[index - 1],
            "count": counts[index - 1],
            "description": descriptions[index - 1],
        }
        for index, (name, icon) in enumerate(PIPELINE_STAGES, start=1)
    ]


def render_pipeline(
    st: Any,
    history: dict[str, Any] | None,
    events: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
    health: dict[str, Any] | None,
    latest_simulation: dict[str, Any] | None,
    errors: dict[str, str] | None = None,
) -> None:
    """Render a connected, responsive pipeline using verified API outcomes."""
    stages = build_pipeline_stages(
        history, events, alerts, health, latest_simulation, errors
    )
    cards = []
    for stage in stages:
        status_class = stage["status"].lower().replace(" ", "-")
        cards.append(
            dedent(
                f"""\
                <article class="pipeline-stage">
                  <div class="pipeline-stage-top">
                    <span class="pipeline-number">0{stage["number"]}</span>
                    <span class="pipeline-icon">{escape(stage["icon"])}</span>
                  </div>
                  <h3>{escape(stage["name"])}</h3>
                  <p>{escape(stage["description"])}</p>
                  <div class="pipeline-count">{escape(stage["count"])}</div>
                  <span class="pipeline-status {escape(status_class)}">{escape(stage["status"])}</span>
                </article>"""
            )
        )
    st.markdown(
        '<div class="pipeline-flow">\n'
        + "\n".join(cards)
        + "\n</div>",
        unsafe_allow_html=True,
    )


def render_compact_pipeline(
    st: Any,
    history: dict[str, Any] | None,
    events: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
    health: dict[str, Any] | None,
    errors: dict[str, str] | None = None,
) -> None:
    """Render a concise overview strip; detailed stage cards stay on Live Monitor."""
    stages = build_pipeline_stages(
        history, events, alerts, health, latest_simulation=None, errors=errors
    )
    compact_items = []
    for stage in stages:
        title = escape(f'{stage["number"]:02d} · {stage["name"]}')
        result = escape(f'{stage["count"]} · {stage["status"]}')
        compact_items.append(
            '<div class="pipeline-compact-stage">'
            f"<span>{title}</span><small>{result}</small></div>"
        )
    items = "".join(compact_items)
    st.markdown(
        f'<div class="pipeline-compact">{items}</div>',
        unsafe_allow_html=True,
    )
