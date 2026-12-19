"""Metric calculations and KPI display helpers."""

from typing import Any


def calculate_metrics(
    search_response: dict[str, Any],
    events: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
) -> dict[str, int]:
    """Calculate overview totals from actual frame, event, and alert API data."""
    observations = search_response.get("results", [])
    frame_ids = {
        row.get("frame_id") for row in observations if row.get("frame_id")
    }
    return {
        "frames": len(frame_ids),
        "observations": len(observations),
        "events": len(events),
        "alerts": len(alerts),
        "people": sum(row.get("object_type") == "person" for row in observations),
        "vehicles": sum(
            row.get("object_type") in {"car", "truck", "vehicle"}
            for row in observations
        ),
    }


def render_metrics(
    st: Any, metrics: dict[str, int] | None, *, available: bool
) -> None:
    """Render six KPI cards, using unavailable markers when API data is missing."""
    labels = [
        ("Frames processed", "frames"),
        ("Observations", "observations"),
        ("Security events", "events"),
        ("Alerts", "alerts"),
        ("People observed", "people"),
        ("Vehicles observed", "vehicles"),
    ]
    for row_start in (0, 3):
        columns = st.columns(3)
        for column, (label, key) in zip(
            columns, labels[row_start : row_start + 3], strict=True
        ):
            value = metrics.get(key, 0) if available and metrics is not None else "—"
            column.metric(label, value)
