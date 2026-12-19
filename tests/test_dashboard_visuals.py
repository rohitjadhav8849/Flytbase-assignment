from contextlib import nullcontext
from unittest.mock import Mock

from dashboard.components.events import build_timeline_entries, render_event_timeline
from dashboard.components.pipeline import build_pipeline_stages, render_pipeline
from dashboard.components.property_map import render_property_layout
from dashboard.components.time_format import format_timestamp
from dashboard.components.tracking import (
    build_tracking_cards,
    render_tracking_explorer,
)


def observation(frame_id: str, timestamp: str) -> dict:
    return {
        "observation_id": f"observation-{frame_id}",
        "frame_id": frame_id,
        "frame_timestamp": timestamp,
        "object_type": "truck",
        "object_description": f"Blue truck observed in {frame_id}.",
        "activity": "moving",
        "location": "driveway",
        "confidence": 0.85,
    }


def test_pipeline_status_uses_current_run_outcome_not_old_alerts() -> None:
    stages = build_pipeline_stages(
        {"results": [observation("frame-1", "2026-03-01T12:00:00Z")]},
        [{"event_id": "old-event"}],
        [{"alert_id": "old-alert"}],
        {"status": "ok"},
        {"frames": [{"contextual_event": None}], "alert_count": 0},
    )

    assert [stage["name"] for stage in stages] == [
        "Drone input",
        "Frame analyzer",
        "Contextual agent",
        "Security rules",
        "SQLite storage",
        "Operations output",
    ]
    assert stages[3]["status"] == "No alert"
    assert stages[5]["status"] == "No alert"
    assert stages[2]["count"] == "0 contextual update(s)"


def test_overview_pipeline_uses_persisted_security_events_for_agent_stage() -> None:
    stages = build_pipeline_stages(
        {"results": [observation("frame-1", "2026-03-01T12:00:00Z")]},
        [{"event_id": "event-1"}, {"event_id": "event-2"}],
        [],
        {"status": "ok"},
        None,
    )

    assert stages[2]["status"] == "Completed"
    assert stages[2]["count"] == "2 persisted security event(s)"


def test_pipeline_marks_a_failed_history_request_as_failed() -> None:
    stages = build_pipeline_stages(
        None, [], [], {"status": "ok"}, None, {"history": "API timeout"}
    )

    assert stages[0]["status"] == "Failed"
    assert stages[1]["status"] == "Failed"
    assert stages[4]["status"] == "Failed"


def test_pipeline_renderer_shows_actual_stages_and_statuses() -> None:
    streamlit_mock = Mock()

    render_pipeline(
        streamlit_mock,
        {"results": [observation("frame-1", "2026-03-01T12:00:00Z")]},
        [],
        [],
        {"status": "ok"},
        None,
    )

    rendered = streamlit_mock.markdown.call_args.args[0]
    assert "Frame analyzer" in rendered
    assert "Completed" in rendered
    assert "1 frame(s)" in rendered
    assert rendered.count('<article class="pipeline-stage">') == 6
    assert "&lt;article" not in rendered


def test_timeline_orders_by_utc_and_keeps_equal_time_record_types() -> None:
    entries = build_timeline_entries(
        [
            observation("frame-2", "2026-03-01T12:00:05Z"),
            observation("frame-1", "2026-03-01T12:00:00Z"),
        ],
        [
            {
                "event_type": "repeated_vehicle_sighting",
                "tracking_id": "truck:blue",
                "last_seen_at": "2026-03-01T12:00:05Z",
                "source_frame_ids": ["frame-1", "frame-2"],
                "object_type": "truck",
                "activity": "moving",
                "location": "driveway",
                "summary": "Repeated vehicle sighting.",
            }
        ],
        [
            {
                "event_id": "event-1",
                "event_type": "repeated_vehicle_sighting",
                "timestamp": "2026-03-01T12:00:05Z",
                "source_frame_ids": ["frame-1", "frame-2"],
                "object_types": ["truck"],
                "locations": ["driveway"],
                "summary": "Repeated vehicle sighting.",
            }
        ],
        [
            {
                "alert_id": "alert-1",
                "alert_type": "repeated_vehicle_sighting",
                "timestamp": "2026-03-01T12:00:05Z",
                "source_frame_ids": ["frame-1", "frame-2"],
                "security_event_id": "event-1",
                "message": "A vehicle appeared repeatedly.",
            }
        ],
    )

    assert [entry["kind"] for entry in entries] == [
        "frame_observation",
        "frame_observation",
        "contextual_event",
        "contextual_event",
        "security_alert",
    ]
    assert entries[0]["frame_id"] == "frame-1"
    assert entries[1]["frame_id"] == "frame-2"


class TimelineColumn:
    def selectbox(self, label, options, **kwargs):
        assert label
        assert kwargs
        return options[0]

    def caption(self, value):
        return value


class TimelineUI:
    def __init__(self) -> None:
        self.evidence = []
        self.markdown_rows = []
        self.column = TimelineColumn()

    def subheader(self, value):
        return value

    def caption(self, value):
        return value

    def info(self, value):
        return value

    def columns(self, count):
        return [self.column for _ in range(count)]

    def selectbox(self, label, options, **kwargs):
        assert kwargs
        if label == "Select a timeline record to inspect":
            return 1
        return options[0]

    def markdown(self, value, **kwargs):
        assert kwargs
        self.markdown_rows.append(value)

    def expander(self, label):
        assert label
        return nullcontext()

    def json(self, value):
        self.evidence.append(value)


def test_timeline_selection_shows_the_selected_frame_evidence() -> None:
    ui = TimelineUI()
    observations = [
        observation("frame-1", "2026-03-01T12:00:00Z"),
        observation("frame-2", "2026-03-01T12:00:05Z"),
    ]

    render_event_timeline(ui, observations, [], [], [])

    assert ui.evidence[0][0]["frame_id"] == "frame-2"
    assert any("frame-2" in row for row in ui.markdown_rows)
    assert all("Correlation `None`" not in row for row in ui.markdown_rows)


def test_identical_legacy_events_are_grouped_without_discarding_record_ids() -> None:
    repeated = {
        "event_type": "repeated_vehicle_sighting",
        "timestamp": "2025-01-01T12:00:05Z",
        "source_frame_ids": ["frame-1", "frame-2"],
        "object_types": ["truck"],
        "locations": ["main gate"],
        "summary": "A truck was seen repeatedly.",
    }

    entries = build_timeline_entries(
        [],
        [],
        [
            {"event_id": "old-event-1", **repeated},
            {"event_id": "old-event-2", **repeated},
            {
                "event_id": "independent-event",
                **{**repeated, "tracking_id": "truck:other"},
            },
        ],
        [],
    )

    assert len(entries) == 2
    grouped = next(entry for entry in entries if entry["duplicate_count"] == 2)
    independent = next(entry for entry in entries if entry["duplicate_count"] == 1)
    assert set(grouped["record_ids"]) == {"old-event-1", "old-event-2"}
    assert len(grouped["evidence_records"]) == 2
    assert independent["record_ids"] == ["independent-event"]


def test_tracking_cards_show_agent_ids_sighting_counts_and_sources() -> None:
    cards = build_tracking_cards(
        [
            {
                "event_type": "repeated_vehicle_sighting",
                "tracking_id": "truck:blue",
                "object_type": "truck",
                "sighting_count": 2,
                "first_seen_at": "2026-03-01T12:00:00Z",
                "last_seen_at": "2026-03-01T12:00:05Z",
                "duration_seconds": 5,
                "source_frame_ids": ["frame-1", "frame-2"],
                "location": "driveway",
            }
        ],
        [
            observation("frame-1", "2026-03-01T12:00:00Z"),
            observation("frame-2", "2026-03-01T12:00:05Z"),
        ],
    )

    assert len(cards) == 1
    assert cards[0]["tracking_id"] == "truck:blue"
    assert cards[0]["sighting_count"] == 2
    assert cards[0]["frame_ids"] == ["frame-1", "frame-2"]
    assert cards[0]["locations"] == ["driveway"]


def test_long_tracking_id_is_short_in_card_and_copyable_in_details() -> None:
    tracking_id = "2026-03-01:drone-001:truck:blue:very-long-identifier"
    event = {
        "event_type": "repeated_vehicle_sighting",
        "tracking_id": tracking_id,
        "object_type": "truck",
        "sighting_count": 1,
        "first_seen_at": "2026-03-01T12:00:00Z",
        "last_seen_at": "2026-03-01T12:00:00Z",
        "duration_seconds": 0,
        "source_frame_ids": ["frame-1"],
    }
    cards = build_tracking_cards([event], [observation("frame-1", "2026-03-01T12:00:00Z")])

    assert cards[0]["tracking_id"] == tracking_id
    assert len(cards[0]["tracking_id_short"]) <= 32

    ui = TrackingUI()
    render_tracking_explorer(ui, [event], [observation("frame-1", "2026-03-01T12:00:00Z")])
    assert tracking_id in ui.code_values
    assert any(cards[0]["tracking_id_short"] in caption for caption in ui.captions)


def test_utc_timestamp_is_displayed_in_human_readable_utc() -> None:
    assert format_timestamp("2026-03-01T14:00:05+02:00") == (
        "Mar 01, 2026 · 12:00:05 UTC"
    )


def test_property_layout_labels_schematic_and_uses_actual_frame_evidence() -> None:
    ui = Mock()
    ui.selectbox.return_value = "Observation · frame-1 · Mar 01, 2026 · 12:00:00 UTC"
    observation = {
        "frame_id": "frame-1",
        "frame_timestamp": "2026-03-01T12:00:00Z",
        "object_type": "person",
        "activity": "standing",
        "location": "main gate",
    }

    render_property_layout(ui, [observation], [])

    markup = next(
        call.args[0]
        for call in ui.markdown.call_args_list
        if "property-map-grid" in call.args[0]
    )
    assert any(
        "Schematic only" in call.args[0] for call in ui.caption.call_args_list
    )
    assert "Main gate" in markup
    assert "Person" in markup
    assert "frame-1" in ui.write.call_args.args[0]
    assert "Mar 01, 2026" in ui.write.call_args.args[0]


class TrackingColumn:
    def caption(self, value):
        return value


class TrackingUI:
    def __init__(self) -> None:
        self.code_values = []
        self.captions = []

    def subheader(self, value):
        return value

    def caption(self, value):
        self.captions.append(value)
        return value

    def info(self, value):
        return value

    def container(self, **_kwargs):
        _ = _kwargs
        return nullcontext()

    def markdown(self, value, **_kwargs):
        _ = _kwargs
        return value

    def columns(self, count):
        return [TrackingColumn() for _ in range(count)]

    def expander(self, _label):
        _ = _label
        return nullcontext()

    def code(self, value, **_kwargs):
        _ = _kwargs
        self.code_values.append(value)

    def dataframe(self, value, **_kwargs):
        _ = _kwargs
        return value
