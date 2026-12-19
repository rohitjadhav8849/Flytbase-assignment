from contextlib import nullcontext
from unittest.mock import MagicMock, Mock

from dashboard.components.alerts import build_alert_rows, render_alert_center
from dashboard.components.search import display_search_results
from dashboard.components.metrics import calculate_metrics


def test_metrics_are_calculated_from_api_records() -> None:
    metrics = calculate_metrics(
        {
            "results": [
                {"frame_id": "frame-1", "object_type": "person"},
                {"frame_id": "frame-1", "object_type": "truck"},
                {"frame_id": "frame-2", "object_type": "car"},
                {"frame_id": "frame-3", "object_type": "unknown"},
            ]
        },
        [{"event_id": "event-1"}],
        [{"alert_id": "alert-1"}, {"alert_id": "alert-2"}],
    )

    assert metrics == {
        "frames": 3,
        "observations": 4,
        "events": 1,
        "alerts": 2,
        "people": 1,
        "vehicles": 2,
    }


def test_alert_rows_join_alert_data_to_event_object_and_location() -> None:
    rows = build_alert_rows(
        [
            {
                "alert_type": "restricted_zone_entry",
                "severity": "high",
                "timestamp": "2025-01-01T12:00:00Z",
                "message": "A person entered the zone.",
                "security_event_id": "event-1",
                "source_frame_ids": ["frame-1"],
            }
        ],
        [
            {
                "event_id": "event-1",
                "object_types": ["person"],
                "locations": ["restricted zone"],
                "source_frame_ids": ["frame-1"],
            }
        ],
    )

    assert rows[0]["severity"] == "HIGH"
    assert rows[0]["status"] == "generated"
    assert rows[0]["object_type"] == "person"
    assert rows[0]["location"] == "restricted zone"
    assert rows[0]["description"] == "A person entered the zone."


def test_alert_row_uses_its_explicit_related_security_event() -> None:
    event = {
        "event_id": "event-1",
        "event_type": "restricted_zone_entry",
        "summary": "Recorded event summary.",
        "object_types": ["person"],
        "locations": ["restricted zone"],
        "source_frame_ids": ["frame-1"],
    }

    row = build_alert_rows(
        [
            {
                "alert_id": "alert-1",
                "security_event_id": "event-1",
                "alert_type": "restricted_zone_entry",
                "timestamp": "2025-01-01T12:00:00Z",
                "source_frame_ids": ["frame-1"],
            }
        ],
        [event],
    )[0]

    assert row["related_event"] == event
    assert row["security_event_id"] == "event-1"


def test_alert_renderer_highlights_severity() -> None:
    streamlit_mock = Mock()
    streamlit_mock.columns.return_value = [Mock(), Mock(), Mock()]

    def select_first_option(label, options, **kwargs):
        assert label
        assert kwargs
        return options[0]

    for column in streamlit_mock.columns.return_value:
        column.selectbox.side_effect = select_first_option
    render_alert_center(
        streamlit_mock,
        [
            {
                "alert_type": "restricted_zone_entry",
                "severity": "high",
                "timestamp": "2025-01-01T12:00:00Z",
                "description": "Person in restricted zone.",
                "object_type": "person",
                "location": "restricted zone",
                "source_frame_ids": ["frame-1"],
            }
        ],
        [],
    )

    html = streamlit_mock.markdown.call_args.args[0]
    assert "#e11d48" in html
    assert "HIGH" in html
    assert "restricted zone" in html


def test_empty_search_results_show_useful_empty_state() -> None:
    streamlit_mock = Mock()

    display_search_results(
        streamlit_mock,
        {"count": 0, "results": []},
    )

    streamlit_mock.info.assert_called_once_with(
        "No matching frames or observations were found."
    )
    streamlit_mock.dataframe.assert_not_called()


def test_search_results_render_as_compact_cards_with_expandable_telemetry() -> None:
    streamlit_mock = MagicMock()
    streamlit_mock.expander.return_value = nullcontext()
    response = {
        "count": 1,
        "results": [
            {
                "frame_id": "frame-1",
                "drone_id": "drone-1",
                "frame_timestamp": "2025-01-01T12:00:00Z",
                "frame_description": "A person stands by the gate.",
                "latitude": 37.4,
                "longitude": -122.0,
                "altitude_m": 30,
                "drone_status": "active",
                "observation_id": "observation-1",
                "object_type": "person",
                "object_description": "A person stands by the gate.",
                "activity": "standing",
                "location": "main gate",
                "confidence": 0.85,
            }
        ],
    }

    display_search_results(streamlit_mock, response)

    card_html = streamlit_mock.markdown.call_args.args[0]
    details = streamlit_mock.json.call_args.args[0]
    assert "frame-1" in card_html
    assert "person</strong> · standing · main gate" in card_html
    assert details["drone_id"] == "drone-1"
    assert details["latitude"] == 37.4
    assert details["observation_id"] == "observation-1"
    streamlit_mock.dataframe.assert_not_called()
