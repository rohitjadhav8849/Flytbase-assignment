"""Alert-center filtering and rendering for persisted FastAPI alert records."""

from datetime import datetime, timezone
from html import escape
from typing import Any

from dashboard.components.time_format import format_timestamp, parse_utc_timestamp

SEVERITY_COLORS = {
    "critical": "#be123c",
    "high": "#e11d48",
    "medium": "#f97316",
    "low": "#2563eb",
}


def build_alert_rows(
    alerts: list[dict[str, Any]], events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Join alert records to their persisted security-event evidence."""
    event_by_id = {event.get("event_id"): event for event in events}
    rows: list[dict[str, Any]] = []
    for alert in alerts:
        event = event_by_id.get(
            alert.get("security_event_id") or alert.get("alert_id")
        )
        if event is None and isinstance(alert.get("related_event"), dict):
            event = alert["related_event"]
        if event is None:
            alert_frames = set(alert.get("source_frame_ids", []))
            matching_events = [
                candidate
                for candidate in events
                if candidate.get("event_type") == alert.get("alert_type")
                and set(candidate.get("source_frame_ids", [])) == alert_frames
                and candidate.get("timestamp") == alert.get("timestamp")
                and (
                    not alert.get("tracking_id")
                    or candidate.get("tracking_id") == alert.get("tracking_id")
                )
            ]
            event = matching_events[0] if matching_events else {}
        rows.append(
            {
                "alert_id": alert.get("alert_id", ""),
                "alert_type": alert.get("alert_type", "Unknown"),
                "severity": alert.get("severity", "unknown").upper(),
                "status": alert.get("status", "generated"),
                "object_type": alert.get("object_type")
                or ", ".join(event.get("object_types", []))
                or "Unknown",
                "location": alert.get("location")
                or ", ".join(event.get("locations", []))
                or "Unknown",
                "timestamp": alert.get("timestamp"),
                "description": alert.get("description")
                or alert.get("message", "No description provided."),
                "source_frame_ids": alert.get("source_frame_ids")
                or event.get("source_frame_ids", []),
                "security_event_id": alert.get("security_event_id")
                or event.get("event_id"),
                "related_event": event,
            }
        )
    return rows


def _filter_alert_rows(st: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Filter real alert rows by severity, alert type, and returned UTC date."""
    severities = sorted({row["severity"] for row in rows})
    alert_types = sorted({row["alert_type"] for row in rows})
    dates = sorted(
        {
            parsed.date().isoformat()
            for row in rows
            if (parsed := parse_utc_timestamp(row.get("timestamp"))) is not None
        },
        reverse=True,
    )
    columns = st.columns(3)
    severity = columns[0].selectbox(
        "Severity", ["All severities", *severities], key="alert-severity-filter"
    )
    alert_type = columns[1].selectbox(
        "Incident type", ["All types", *alert_types], key="alert-type-filter"
    )
    selected_date = columns[2].selectbox(
        "Date (UTC)", ["All dates", *dates], key="alert-date-filter"
    )
    filtered = rows
    if severity != "All severities":
        filtered = [row for row in filtered if row["severity"] == severity]
    if alert_type != "All types":
        filtered = [row for row in filtered if row["alert_type"] == alert_type]
    if selected_date != "All dates":
        filtered = [
            row
            for row in filtered
            if (parsed := parse_utc_timestamp(row.get("timestamp"))) is not None
            and parsed.date().isoformat() == selected_date
        ]
    return filtered


def render_alert_center(
    st: Any, alerts: list[dict[str, Any]], events: list[dict[str, Any]]
) -> None:
    """Show filtered, severity-colored alert cards and their source event details."""
    rows = build_alert_rows(alerts, events)
    if not rows:
        st.info("No security alerts have been returned by the backend.")
        return
    rows = _filter_alert_rows(st, rows)
    if not rows:
        st.info("No alerts match these filters.")
        return

    for row in rows:
        severity = row["severity"].casefold()
        color = SEVERITY_COLORS.get(severity, "#64748b")
        frame_ids = ", ".join(row["source_frame_ids"]) or "Not available"
        related_summary = row["related_event"].get("summary", "")
        st.markdown(
            f"""
            <article class="alert-card" style="--alert-color:{color}">
              <div class="alert-heading">
                <span class="severity-pill">{escape(row["severity"])}</span>
                <span>{escape(row["status"].title())}</span>
                <span>{escape(format_timestamp(row["timestamp"]))}</span>
              </div>
              <h3>{escape(row["alert_type"].replace("_", " ").title())}</h3>
              <div class="alert-object">{escape(row["object_type"])} · {escape(row["location"])}</div>
              <p>{escape(row["description"])}</p>
              <div class="alert-evidence">Supporting frames: {escape(frame_ids)}</div>
              <div class="alert-evidence">Related event: {escape(related_summary or row["security_event_id"] or "Not linked")}</div>
            </article>
            """,
            unsafe_allow_html=True,
        )


def render_latest_incidents(
    st: Any,
    alerts: list[dict[str, Any]],
    events: list[dict[str, Any]],
    limit: int = 3,
) -> None:
    """Show a short, newest-first preview without repeating the full alert view."""
    rows = build_alert_rows(alerts, events)
    rows.sort(
        key=lambda row: parse_utc_timestamp(row.get("timestamp"))
        or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    if not rows:
        st.info("No security incidents have been recorded yet.")
        return
    for row in rows[:limit]:
        severity = row["severity"].casefold()
        color = SEVERITY_COLORS.get(severity, "#64748b")
        st.markdown(
            f"""
            <article class="incident-preview" style="--alert-color:{color}">
              <span class="severity-pill">{escape(row["severity"])}</span>
              <strong>{escape(row["alert_type"].replace("_", " ").title())}</strong>
              <span>{escape(format_timestamp(row["timestamp"]))}</span>
              <div>{escape(row["object_type"])} · {escape(row["location"])}</div>
            </article>
            """,
            unsafe_allow_html=True,
        )
