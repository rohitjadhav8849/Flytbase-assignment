"""Chronological visual timeline for observation, context, event, and alert records."""

from datetime import datetime, timezone
from html import escape
from typing import Any

from dashboard.components.time_format import format_timestamp, parse_utc_timestamp

TIMELINE_ORDER = {
    "frame_observation": 0,
    "contextual_event": 1,
    "security_alert": 2,
}
TIMELINE_STYLE = {
    "frame_observation": ("◉", "#2563eb", "Frame observation"),
    "contextual_event": ("↔", "#7c3aed", "Contextual/security event"),
    "security_alert": ("!", "#e11d48", "Alert generated"),
}


def build_timeline_entries(
    observations: list[dict[str, Any]],
    contextual_events: list[dict[str, Any]],
    events: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Combine API records into a stable chronological sequence without inventing steps."""
    tracking_by_frame: dict[str, str] = {}
    for event in contextual_events:
        tracking_id = event.get("tracking_id")
        if isinstance(tracking_id, str):
            for frame_id in event.get("source_frame_ids", []):
                tracking_by_frame[frame_id] = tracking_id

    entries: list[dict[str, Any]] = []
    for row in observations:
        frame_id = str(row.get("frame_id", ""))
        entries.append(
            {
                "key": f"observation:{row.get('observation_id', frame_id)}",
                "kind": "frame_observation",
                "timestamp": row.get("frame_timestamp"),
                "frame_id": frame_id,
                "record_ids": [str(row.get("observation_id", frame_id))],
                "source_frame_ids": [frame_id] if frame_id else [],
                "object_type": row.get("object_type", "unknown"),
                "activity": row.get("activity", "unknown"),
                "location": row.get("location", "unknown"),
                "tracking_id": tracking_by_frame.get(frame_id),
                "severity": None,
                "confidence": row.get("confidence"),
                "summary": row.get("object_description", ""),
                "evidence": row,
                "evidence_records": [row],
                "stage_order": TIMELINE_ORDER["frame_observation"],
            }
        )

    for index, event in enumerate(contextual_events):
        source_frame_ids = list(event.get("source_frame_ids", []))
        entries.append(
            {
                "key": f"context:{event.get('tracking_id', index)}:"
                f"{event.get('last_seen_at', '')}",
                "kind": "contextual_event",
                "timestamp": event.get("last_seen_at"),
                "frame_id": source_frame_ids[-1] if source_frame_ids else "",
                "record_ids": [str(event.get("tracking_id", ""))],
                "source_frame_ids": source_frame_ids,
                "object_type": event.get("object_type", "unknown"),
                "activity": event.get("activity", "unknown"),
                "location": event.get("location", "unknown"),
                "tracking_id": event.get("tracking_id"),
                "severity": None,
                "confidence": None,
                "summary": event.get("summary", ""),
                "evidence": event,
                "evidence_records": [event],
                "stage_order": TIMELINE_ORDER["contextual_event"],
            }
        )

    events_by_id: dict[str, dict[str, Any]] = {}
    for event in events:
        event_id = str(event.get("event_id", ""))
        events_by_id[event_id] = event
        source_frame_ids = list(event.get("source_frame_ids", []))
        entries.append(
            {
                "key": f"context:{event_id}",
                "kind": "contextual_event",
                "timestamp": event.get("timestamp"),
                "frame_id": source_frame_ids[0] if source_frame_ids else "",
                "record_ids": [event_id],
                "source_frame_ids": source_frame_ids,
                "object_type": ", ".join(event.get("object_types", [])) or "unknown",
                "activity": event.get("event_type", "security event"),
                "location": ", ".join(event.get("locations", [])) or "unknown",
                "tracking_id": event.get("tracking_id"),
                "severity": event.get("severity"),
                "confidence": None,
                "summary": event.get("summary", ""),
                "evidence": event,
                "evidence_records": [event],
                "stage_order": TIMELINE_ORDER["contextual_event"],
            }
        )

    for alert in alerts:
        event = events_by_id.get(
            str(alert.get("security_event_id", alert.get("alert_id", ""))),
            alert.get("related_event") or {},
        )
        source_frame_ids = list(
            alert.get("source_frame_ids") or event.get("source_frame_ids", [])
        )
        related_event_id = str(
            alert.get("security_event_id") or event.get("event_id") or ""
        )
        entries.append(
            {
                "key": f"alert:{alert.get('alert_id', '')}",
                "kind": "security_alert",
                "timestamp": alert.get("timestamp"),
                "frame_id": source_frame_ids[0] if source_frame_ids else "",
                "record_ids": [str(alert.get("alert_id", "")), related_event_id],
                "source_frame_ids": source_frame_ids,
                "object_type": alert.get("object_type")
                or ", ".join(event.get("object_types", []))
                or "unknown",
                "activity": alert.get("alert_type", "security alert"),
                "location": alert.get("location")
                or ", ".join(event.get("locations", []))
                or "unknown",
                "tracking_id": alert.get("tracking_id")
                or event.get("tracking_id"),
                "severity": alert.get("severity"),
                "confidence": None,
                "summary": alert.get("message", ""),
                "evidence": {"alert": alert, "related_event": event},
                "evidence_records": [
                    {"alert": alert, "related_event": event}
                ],
                "stage_order": TIMELINE_ORDER["security_alert"],
            }
        )

    grouped_entries: dict[tuple[Any, ...], dict[str, Any]] = {}
    for entry in entries:
        parsed_timestamp = parse_utc_timestamp(entry.get("timestamp"))
        fingerprint = (
            entry["kind"],
            parsed_timestamp.isoformat() if parsed_timestamp else None,
            entry.get("object_type"),
            entry.get("activity"),
            entry.get("location"),
            entry.get("summary"),
            entry.get("severity"),
            tuple(sorted(entry.get("source_frame_ids", []))),
            entry.get("tracking_id"),
        )
        existing = grouped_entries.get(fingerprint)
        if existing is None:
            entry["duplicate_count"] = 1
            grouped_entries[fingerprint] = entry
        else:
            existing["duplicate_count"] += 1
            existing["record_ids"].extend(entry["record_ids"])
            existing["evidence_records"].extend(entry["evidence_records"])

    entries = list(grouped_entries.values())

    def timeline_sort_key(entry: dict[str, Any]) -> tuple[Any, ...]:
        parsed = parse_utc_timestamp(entry.get("timestamp"))
        return (
            parsed is None,
            parsed or datetime.max.replace(tzinfo=timezone.utc),
            entry["stage_order"],
            entry.get("frame_id", ""),
            entry["key"],
        )

    return sorted(entries, key=timeline_sort_key)


def _filter_timeline_entries(st: Any, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Apply object, location, record-kind, and observed-date filters."""
    object_values = sorted(
        {str(entry["object_type"]) for entry in entries if entry.get("object_type")}
    )
    location_values = sorted(
        {str(entry["location"]) for entry in entries if entry.get("location")}
    )
    kind_labels = {
        "frame_observation": "Frame observation",
        "contextual_event": "Contextual/security event",
        "security_alert": "Generated alert",
    }
    kind_values = sorted(
        {kind_labels[entry["kind"]] for entry in entries}
    )
    dates = sorted(
        {
            parsed.date().isoformat()
            for entry in entries
            if (parsed := parse_utc_timestamp(entry.get("timestamp"))) is not None
        }
    )
    columns = st.columns(4)
    selected_object = columns[0].selectbox(
        "Object", ["All objects", *object_values], key="timeline-object-filter"
    )
    selected_location = columns[1].selectbox(
        "Location", ["All locations", *location_values], key="timeline-location-filter"
    )
    selected_kind = columns[2].selectbox(
        "Record type", ["All record types", *kind_values], key="timeline-kind-filter"
    )
    selected_date = columns[3].selectbox(
        "Date (UTC)", ["All dates", *dates], key="timeline-date-filter"
    )
    filtered = entries
    if selected_object != "All objects":
        filtered = [entry for entry in filtered if entry["object_type"] == selected_object]
    if selected_location != "All locations":
        filtered = [entry for entry in filtered if entry["location"] == selected_location]
    if selected_kind != "All record types":
        filtered = [
            entry
            for entry in filtered
            if kind_labels[entry["kind"]] == selected_kind
        ]
    if selected_date != "All dates":
        filtered = [
            entry
            for entry in filtered
            if (parsed := parse_utc_timestamp(entry.get("timestamp"))) is not None
            and parsed.date().isoformat() == selected_date
        ]
    return filtered


def render_event_timeline(
    st: Any,
    observations: list[dict[str, Any]],
    contextual_events: list[dict[str, Any]],
    events: list[dict[str, Any]],
    alerts: list[dict[str, Any]] | None = None,
) -> None:
    """Render a selectable, chronological evidence timeline from backend records."""
    st.subheader("Activity timeline")
    st.caption("Ordered by returned UTC timestamps. Confidence is rule-based, not a model probability.")
    ordered_observations = sorted(
        observations,
        key=lambda row: (
            parse_utc_timestamp(row.get("frame_timestamp")) is None,
            parse_utc_timestamp(row.get("frame_timestamp"))
            or datetime.max.replace(tzinfo=timezone.utc),
            str(row.get("frame_id", "")),
        ),
    )
    all_entries = build_timeline_entries(
        ordered_observations, contextual_events, events, alerts or []
    )
    if not all_entries:
        st.info("No observation or security records have been returned by the backend.")
        return

    entries = _filter_timeline_entries(st, all_entries)
    if not entries:
        st.info("No timeline records match these filters.")
        return

    st.caption(f"{len(entries)} record(s), ordered by their returned UTC timestamps.")
    for entry in entries:
        icon, color, label = TIMELINE_STYLE[entry["kind"]]
        severity = str(entry.get("severity") or "").casefold()
        if severity in {"high", "critical"}:
            color = "#e11d48"
        elif severity == "medium":
            color = "#f97316"
        elif entry.get("kind") == "security_alert" and severity == "low":
            color = "#2563eb"
        raw_tracking_id = entry.get("tracking_id")
        tracking_id = raw_tracking_id if isinstance(raw_tracking_id, str) else ""
        tracking_label = tracking_id[:26] + ("..." if len(tracking_id) > 26 else "")
        tracking = (
            f" · Correlation `{tracking_label}`"
            if tracking_id
            else ""
        )
        st.markdown(
            f"""
            <div class="timeline-entry" style="--timeline-color:{color}">
              <span class="timeline-dot">{escape(icon)}</span>
              <div class="timeline-content">
                <div class="timeline-topline">
                  <strong>{escape(label)}</strong>
                  <span>{escape(format_timestamp(entry.get('timestamp')))}</span>
                </div>
                <div>{escape(str(entry.get('object_type', 'unknown')))} ·
                  {escape(str(entry.get('activity', 'unknown')))} ·
                  {escape(str(entry.get('location', 'unknown')))}</div>
                <div class="timeline-summary">{escape(str(entry.get('summary', '')))}</div>
                <div class="timeline-meta">Frame {escape(str(entry.get('frame_id') or 'not linked'))}{tracking}</div>
                {f'<div class="timeline-meta">{entry["duplicate_count"]} identical persisted row(s) grouped</div>' if entry["duplicate_count"] > 1 else ''}
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    entry_labels = [
        f"{format_timestamp(entry.get('timestamp'))} · "
        f"{TIMELINE_STYLE[entry['kind']][2]} · {entry['key']}"
        for entry in entries
    ]
    selected_index = st.selectbox(
        "Select a timeline record to inspect",
        range(len(entries)),
        format_func=lambda index: entry_labels[index],
        key="timeline-selected-record",
    )
    selected = entries[selected_index]
    source_frame_ids = set(selected.get("source_frame_ids", []))
    selected_observation_index = next(
        (
            index
            for index, row in enumerate(ordered_observations)
            if row.get("frame_id") in source_frame_ids
        ),
        None,
    )
    with st.expander("Evidence and neighboring observations"):
        st.json(selected["evidence_records"])
        if selected["duplicate_count"] > 1:
            st.caption(
                "Grouped rows are still persisted independently. Their record IDs are shown here."
            )
        st.caption("Record IDs: " + ", ".join(selected["record_ids"]))
        if selected_observation_index is not None:
            previous = (
                ordered_observations[selected_observation_index - 1]
                if selected_observation_index > 0
                else None
            )
            following = (
                ordered_observations[selected_observation_index + 1]
                if selected_observation_index + 1 < len(ordered_observations)
                else None
            )
            columns = st.columns(2)
            for column, title, row in (
                (columns[0], "Previous observation", previous),
                (columns[1], "Next observation", following),
            ):
                if row is not None:
                    column.caption(
                        f"{title}: {row.get('frame_id')} · "
                        f"{format_timestamp(row.get('frame_timestamp'))} · "
                        f"{row.get('object_type')} at {row.get('location')}"
                    )
                else:
                    column.caption(f"{title}: none returned")
