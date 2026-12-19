"""Schematic property view built only from returned observation and alert records."""

from html import escape
from typing import Any

from dashboard.components.time_format import format_timestamp

PROPERTY_ZONES = (
    "Property entrance",
    "Main gate",
    "Driveway",
    "Parking area",
    "Restricted zone",
)


def _zone_for_location(location: str) -> str:
    """Map a returned location label into one schematic property area."""
    normalized = location.casefold()
    for zone in PROPERTY_ZONES[:-1]:
        if zone.casefold() in normalized:
            return zone
    if normalized in {"property boundary", "public road"}:
        return "Property entrance"
    return "Other observed area"


def _render_zone_markup(
    zone: str,
    observations: list[dict[str, Any]],
    alerts_by_frame: dict[str, list[dict[str, Any]]],
) -> str:
    """Build one schematic site area with separate people, vehicle, and alert markers."""
    markers: list[str] = []
    for observation in observations:
        object_type = str(observation.get("object_type", "unknown")).casefold()
        if object_type == "person":
            marker_class, icon = "person", "🧍"
        elif object_type in {"car", "truck", "vehicle"}:
            marker_class, icon = "vehicle", "🚙"
        else:
            marker_class, icon = "unknown", "◉"
        markers.append(
            f'<span class="property-marker {marker_class}">'
            f'{icon} {escape(object_type.title())}</span>'
        )
        for alert in alerts_by_frame.get(str(observation.get("frame_id", "")), []):
            alert_type = escape(
                str(alert.get("alert_type", "security alert")).replace("_", " ")
            )
            markers.append(
                f'<span class="property-marker alert">🚨 {alert_type}</span>'
            )

    content = "".join(markers) or (
        '<span class="property-empty">No observations</span>'
    )
    return (
        '<div class="property-zone">'
        f'<div class="property-zone-title">{escape(zone)}</div>'
        f'<div class="property-zone-count">{len(observations)} observation(s)</div>'
        f'<div class="property-markers">{content}</div></div>'
    )


def render_property_layout(
    st: Any,
    observations: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
) -> None:
    """Show actual observation markers on a labeled schematic, not a GPS map."""
    alerts_by_frame: dict[str, list[dict[str, Any]]] = {}
    for alert in alerts:
        for frame_id in alert.get("source_frame_ids", []):
            alerts_by_frame.setdefault(frame_id, []).append(alert)

    displayed_zones = list(PROPERTY_ZONES)
    observations_by_zone: dict[str, list[dict[str, Any]]] = {
        zone: [] for zone in displayed_zones
    }
    marker_options: dict[str, dict[str, Any]] = {}
    for observation in observations:
        frame_id = observation.get("frame_id")
        zone = _zone_for_location(str(observation.get("location", "")))
        if zone not in observations_by_zone:
            displayed_zones.append(zone)
            observations_by_zone[zone] = []
        observations_by_zone[zone].append(observation)
        if not frame_id:
            continue
        timestamp = format_timestamp(
            observation.get("frame_timestamp", observation.get("timestamp"))
        )
        marker_options[
            f"Observation · {frame_id} · {timestamp}"
        ] = observation
        for alert in alerts_by_frame.get(frame_id, []):
            marker_options[
                f"Alert · {alert.get('alert_type', 'security alert')} · {frame_id} · "
                f"{format_timestamp(alert.get('timestamp'))}"
            ] = {"alert": alert, "observation": observation}

    st.caption("Schematic only — no GPS coordinates or real map data.")
    st.markdown(
        '<div class="property-map-grid">'
        + "".join(
            _render_zone_markup(zone, observations_by_zone[zone], alerts_by_frame)
            for zone in displayed_zones
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    if marker_options:
        selected_label = st.selectbox(
            "Inspect an observation or alert marker",
            list(marker_options),
            key="property-marker-selection",
        )
        selected = marker_options[selected_label]
        observation = selected.get("observation", selected)
        if "alert" in selected:
            alert = selected["alert"]
            st.warning(
                f"{alert.get('severity', 'unknown').upper()} · "
                f"{alert.get('alert_type', 'security alert')} — "
                f"{alert.get('message', alert.get('description', ''))}"
            )
        st.write(
            f"Frame **{observation.get('frame_id', 'unknown')}** · "
            f"{observation.get('object_type', 'unknown')} · "
            f"{observation.get('activity', 'unknown')} at "
            f"{observation.get('location', 'unknown')} · "
            f"{format_timestamp(observation.get('frame_timestamp', observation.get('timestamp')))}"
        )
    else:
        st.info("No observation markers have been returned by the backend yet.")
