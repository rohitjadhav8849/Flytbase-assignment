"""Historical search form and compact result cards."""

from datetime import date, datetime, time, timezone
from html import escape
from typing import Any

from dashboard.api_client import DashboardAPIError, DroneGuardAPIClient
from dashboard.components.time_format import format_timestamp


def display_search_results(st: Any, response: dict[str, Any]) -> None:
    """Display compact result cards with technical details kept expandable."""
    results = response.get("results", [])
    if not results:
        st.info("No matching frames or observations were found.")
        return
    st.caption(f"{response.get('count', len(results))} matching observation(s)")
    for row in results:
        timestamp = format_timestamp(row.get("frame_timestamp"))
        object_type = escape(str(row.get("object_type", "unknown")))
        activity = escape(str(row.get("activity", "unknown")))
        location = escape(str(row.get("location", "unknown")))
        frame_id = escape(str(row.get("frame_id", "unknown")))
        description = escape(str(row.get("object_description", "")))
        st.markdown(
            f"""
            <article class="search-result-card">
              <div class="search-result-time">{escape(timestamp)}</div>
              <strong>{object_type}</strong> · {activity} · {location}
              <div class="search-result-frame">Frame <code>{frame_id}</code></div>
              <div class="search-result-description">{description}</div>
            </article>
            """,
            unsafe_allow_html=True,
        )
        with st.expander(f"Technical details · {row.get('frame_id', 'unknown')}"):
            st.json(
                {
                    "drone_id": row.get("drone_id"),
                    "latitude": row.get("latitude"),
                    "longitude": row.get("longitude"),
                    "altitude_m": row.get("altitude_m"),
                    "drone_status": row.get("drone_status"),
                    "observation_id": row.get("observation_id"),
                    "confidence": row.get("confidence"),
                    "confidence_note": "Rule-based score, not model probability.",
                    "frame_description": row.get("frame_description"),
                }
            )


def _utc_iso(day: date, clock: time) -> str:
    """Convert the selected local dashboard date and time to an ISO UTC value."""
    selected = datetime.combine(day, clock).astimezone()
    return selected.astimezone(timezone.utc).isoformat()


def render_historical_search(st: Any, client: DroneGuardAPIClient) -> None:
    """Collect search filters, call the API, and show results or errors."""
    st.subheader("Search stored observations")
    st.caption(
        "Date and time filters use your local timezone and are sent to the API as UTC."
    )
    with st.form("historical-search"):
        object_type = st.selectbox(
            "Object type", ["Any", "person", "car", "truck", "unknown"]
        )
        location = st.text_input("Location")
        object_description = st.text_input("Object description contains")
        use_start = st.checkbox("Set start time")
        start_day = st.date_input("Start date", value=date.today(), key="search-start-date")
        start_clock = st.time_input("Start time", value=time(0, 0), key="search-start-time")
        use_end = st.checkbox("Set end time")
        end_day = st.date_input("End date", value=date.today(), key="search-end-date")
        end_clock = st.time_input("End time", value=time(23, 59), key="search-end-time")
        submitted = st.form_submit_button("Search history")

    if not submitted:
        return

    filters: dict[str, str] = {}
    if object_type != "Any":
        filters["object_type"] = object_type
    if location.strip():
        filters["location"] = location.strip()
    if object_description.strip():
        filters["object_description"] = object_description.strip()
    if use_start:
        filters["start_time"] = _utc_iso(start_day, start_clock)
    if use_end:
        filters["end_time"] = _utc_iso(end_day, end_clock)

    try:
        response = client.search_history(**filters)
    except DashboardAPIError as error:
        st.error(str(error))
        return
    display_search_results(st, response)
