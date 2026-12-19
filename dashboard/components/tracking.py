"""Object cards for correlation context returned by the latest simulation."""

from typing import Any

from dashboard.components.time_format import format_timestamp, parse_utc_timestamp


def build_tracking_cards(
    contextual_events: list[dict[str, Any]],
    observations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Group API contextual updates by their heuristic tracking identifier."""
    observations_by_frame = {
        row.get("frame_id"): row for row in observations if row.get("frame_id")
    }
    latest_by_tracking_id: dict[str, dict[str, Any]] = {}
    for event in contextual_events:
        tracking_id = event.get("tracking_id")
        if not isinstance(tracking_id, str) or not tracking_id:
            continue
        previous = latest_by_tracking_id.get(tracking_id)
        current_time = parse_utc_timestamp(event.get("last_seen_at"))
        previous_time = parse_utc_timestamp(
            previous.get("last_seen_at") if previous else None
        )
        if previous is None or (
            current_time is not None
            and (previous_time is None or current_time >= previous_time)
        ):
            latest_by_tracking_id[tracking_id] = event

    cards = []
    for tracking_id, event in latest_by_tracking_id.items():
        frame_ids = list(dict.fromkeys(event.get("source_frame_ids", [])))
        source_observations = [
            observations_by_frame[frame_id]
            for frame_id in frame_ids
            if frame_id in observations_by_frame
        ]
        source_observations.sort(
            key=lambda row: (
                parse_utc_timestamp(
                    row.get("frame_timestamp", row.get("timestamp"))
                )
                is None,
                parse_utc_timestamp(
                    row.get("frame_timestamp", row.get("timestamp"))
                ),
                str(row.get("frame_id", "")),
            )
        )
        chronological_frame_ids = [
            str(row["frame_id"])
            for row in source_observations
            if row.get("frame_id")
        ]
        frame_ids = list(dict.fromkeys(chronological_frame_ids + frame_ids))
        locations = list(
            dict.fromkeys(
                str(row.get("location"))
                for row in source_observations
                if row.get("location")
            )
        )
        cards.append(
            {
                "tracking_id": tracking_id,
                "tracking_id_short": (
                    tracking_id if len(tracking_id) <= 32 else f"{tracking_id[:29]}..."
                ),
                "object_type": event.get("object_type", "unknown"),
                "sighting_count": event.get("sighting_count", len(frame_ids)),
                "first_seen_at": event.get("first_seen_at"),
                "last_seen_at": event.get("last_seen_at"),
                "duration_seconds": event.get("duration_seconds", 0),
                "locations": locations or [event.get("location", "unknown")],
                "frame_ids": frame_ids,
                "event_type": event.get("event_type", "observation"),
                "observations": source_observations,
            }
        )
    return sorted(
        cards,
        key=lambda card: (
            parse_utc_timestamp(card.get("last_seen_at")) is None,
            parse_utc_timestamp(card.get("last_seen_at")),
            card["tracking_id"],
        ),
    )


def render_tracking_explorer(
    st: Any,
    contextual_events: list[dict[str, Any]],
    observations: list[dict[str, Any]],
) -> None:
    """Render one card per tracking ID and its associated observation history."""
    cards = build_tracking_cards(contextual_events, observations)
    st.subheader("Object tracking explorer")
    st.caption(
        "Correlation IDs are heuristic labels from the in-memory agent; they do not "
        "prove that two sightings are the same real-world person or vehicle."
    )
    if not cards:
        st.info("Run a simulation to see contextual object cards.")
        return

    for card in cards:
        with st.container(border=True):
            st.markdown(
                f"### {str(card['object_type']).upper()} · "
                f"{card['sighting_count']} sighting(s)"
            )
            st.caption(f"Correlation ID: `{card['tracking_id_short']}`")
            columns = st.columns(4)
            columns[0].caption(f"First seen · {format_timestamp(card['first_seen_at'])}")
            columns[1].caption(f"Last seen · {format_timestamp(card['last_seen_at'])}")
            columns[2].caption(
                f"Observed span · {float(card['duration_seconds']):.1f} sec"
            )
            columns[3].caption(f"Locations · {', '.join(card['locations'])}")
            if card["observations"]:
                with st.expander("Chronological sightings and technical ID"):
                    st.code(card["tracking_id"], language=None)
                    st.dataframe(
                        [
                            {
                                "Timestamp": format_timestamp(
                                    row.get("frame_timestamp", row.get("timestamp"))
                                ),
                                "Frame": row.get("frame_id"),
                                "Activity": row.get("activity"),
                                "Location": row.get("location"),
                            }
                            for row in card["observations"]
                        ],
                        width="stretch",
                        hide_index=True,
                    )
