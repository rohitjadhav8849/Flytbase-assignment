from datetime import datetime, timedelta, timezone

import pytest

from backend.agent import ContextualEvent, SecurityAgent
from backend.alert_engine import AlertEngine, SecurityAlert
from backend.analyzer import analyze_frame
from backend.simulator import Scenario, generate_scenario

BASE_TIME = datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc)


def make_contextual_event(
    *,
    event_type: str = "person_presence",
    tracking_id: str = "track-person-1",
    object_type: str = "person",
    activity: str = "standing",
    location: str = "main gate",
    duration_seconds: float = 0.0,
    sighting_count: int = 1,
) -> ContextualEvent:
    """Build a predictable agent event for alert-rule tests."""
    frame_ids = [f"frame-{index + 1}" for index in range(sighting_count)]
    return ContextualEvent(
        event_type=event_type,
        tracking_id=tracking_id,
        object_type=object_type,
        activity=activity,
        location=location,
        first_seen_at=BASE_TIME,
        last_seen_at=BASE_TIME + timedelta(seconds=duration_seconds),
        duration_seconds=duration_seconds,
        sighting_count=sighting_count,
        source_frame_ids=frame_ids,
        summary="Test contextual event.",
    )


def test_person_below_loitering_threshold_does_not_alert() -> None:
    engine = AlertEngine(session_id="test-session")
    event = make_contextual_event(duration_seconds=119, sighting_count=2)

    assert engine.evaluate_event(event) == []


def test_single_person_observation_never_triggers_loitering() -> None:
    engine = AlertEngine(session_id="test-session")
    event = make_contextual_event(duration_seconds=180, sighting_count=1)

    assert engine.evaluate_event(event) == []


def test_person_over_loitering_threshold_gets_medium_alert() -> None:
    engine = AlertEngine(session_id="test-session")
    event = make_contextual_event(duration_seconds=121, sighting_count=2)

    alerts = engine.evaluate_event(event)

    assert len(alerts) == 1
    assert_alert_fields(
        alerts[0],
        alert_type="person_loitering",
        severity="medium",
        tracking_id=event.tracking_id,
        object_type="person",
        location="main gate",
        source_frame_ids=["frame-1", "frame-2"],
    )
    assert "not proof of uninterrupted presence" in alerts[0].description


@pytest.mark.parametrize(
    ("object_type", "activity"),
    [("person", "entering"), ("truck", "present")],
)
def test_restricted_zone_entry_gets_high_alert(
    object_type: str, activity: str
) -> None:
    engine = AlertEngine(session_id="test-session")
    event = make_contextual_event(
        object_type=object_type,
        activity=activity,
        location="restricted zone",
    )

    alerts = engine.evaluate_event(event)

    assert len(alerts) == 1
    assert alerts[0].alert_type == "restricted_zone_entry"
    assert alerts[0].severity == "high"
    assert alerts[0].location == "restricted zone"


def test_agent_activity_reaches_restricted_zone_rule() -> None:
    frame = generate_scenario(Scenario.PERSON_NEAR_MAIN_GATE)[0].model_copy(
        update={"frame_description": "A person enters the restricted zone."}
    )
    agent_event = SecurityAgent().process_observation(analyze_frame(frame))
    engine = AlertEngine(session_id="test-session")

    assert agent_event.contextual_event is not None
    assert agent_event.contextual_event.activity == "entering"
    alerts = engine.evaluate_event(agent_event.contextual_event)

    assert len(alerts) == 1
    assert alerts[0].alert_type == "restricted_zone_entry"


def test_restricted_zone_scenario_flows_from_simulator_through_alert_engine() -> None:
    frame = generate_scenario(Scenario.RESTRICTED_ZONE_ENTRY)[0]
    observation = analyze_frame(frame)
    agent_update = SecurityAgent().process_observation(observation)
    engine = AlertEngine(session_id="restricted-zone-scenario")

    assert observation.object_type == "person"
    assert observation.activity == "entering"
    assert observation.location == "restricted zone"
    assert agent_update.contextual_event is not None
    assert agent_update.contextual_event.object_type == "person"
    assert agent_update.contextual_event.activity == "entering"
    assert agent_update.contextual_event.location == "restricted zone"

    alerts = engine.evaluate_event(agent_update.contextual_event)

    assert len(alerts) == 1
    assert alerts[0].alert_type == "restricted_zone_entry"
    assert alerts[0].severity == "high"
    assert alerts[0].tracking_id == agent_update.contextual_event.tracking_id


def test_leaving_restricted_zone_does_not_trigger_entry_alert() -> None:
    engine = AlertEngine(session_id="test-session")
    event = make_contextual_event(
        activity="leaving",
        location="restricted zone",
    )

    assert engine.evaluate_event(event) == []


def test_repeated_vehicle_gets_low_alert() -> None:
    engine = AlertEngine(session_id="test-session")
    event = make_contextual_event(
        event_type="repeated_vehicle_sighting",
        tracking_id="track-blue-truck",
        object_type="truck",
        activity="moving",
        location="driveway",
        duration_seconds=15,
        sighting_count=3,
    )

    alerts = engine.evaluate_event(event)

    assert len(alerts) == 1
    assert alerts[0].alert_type == "repeated_vehicle_sighting"
    assert alerts[0].severity == "low"
    assert alerts[0].tracking_id == "track-blue-truck"


def test_duplicate_event_does_not_create_duplicate_alert() -> None:
    engine = AlertEngine(session_id="test-session")
    event = make_contextual_event(duration_seconds=121, sighting_count=2)

    first_alerts = engine.evaluate_event(event)
    second_alerts = engine.evaluate_event(event)

    assert len(first_alerts) == 1
    assert second_alerts == []


def test_different_tracking_ids_get_independent_alerts() -> None:
    engine = AlertEngine(session_id="test-session")
    first_event = make_contextual_event(
        tracking_id="person-at-main-gate-1",
        duration_seconds=121,
        sighting_count=2,
    )
    second_event = make_contextual_event(
        tracking_id="person-at-main-gate-2",
        duration_seconds=121,
        sighting_count=2,
    )

    first_alerts = engine.evaluate_event(first_event)
    second_alerts = engine.evaluate_event(second_event)

    assert len(first_alerts) == 1
    assert len(second_alerts) == 1
    assert first_alerts[0].tracking_id != second_alerts[0].tracking_id


def test_unknown_object_does_not_generate_alerts() -> None:
    engine = AlertEngine(session_id="test-session")
    event = make_contextual_event(
        event_type="repeated_vehicle_sighting",
        object_type="unknown",
        activity="entering",
        location="restricted zone",
        duration_seconds=180,
        sighting_count=3,
    )

    assert engine.evaluate_event(event) == []


def test_reset_allows_same_event_to_alert_again_in_a_fresh_session() -> None:
    engine = AlertEngine(session_id="first-session")
    event = make_contextual_event(
        activity="entering",
        location="restricted zone",
    )

    first_alerts = engine.evaluate_event(event)
    engine.reset(session_id="second-session")
    second_alerts = engine.evaluate_event(event)

    assert len(first_alerts) == 1
    assert len(second_alerts) == 1
    assert first_alerts[0].alert_id != second_alerts[0].alert_id
    assert second_alerts[0].security_event_id == second_alerts[0].alert_id


def test_custom_threshold_and_monitored_location_are_used() -> None:
    engine = AlertEngine(
        loitering_threshold_seconds=30,
        monitored_locations={"side gate"},
        session_id="test-session",
    )
    event = make_contextual_event(
        location="Side Gate",
        duration_seconds=31,
        sighting_count=2,
    )

    alerts = engine.evaluate_event(event)

    assert len(alerts) == 1
    assert alerts[0].alert_type == "person_loitering"


def test_alert_has_unique_id_and_no_detection_confidence() -> None:
    engine = AlertEngine(session_id="test-session")
    event = make_contextual_event(duration_seconds=121, sighting_count=2)

    alerts = engine.evaluate_event(event)

    assert len(alerts) == 1
    assert SecurityAlert.model_validate(alerts[0]).alert_id
    assert "confidence" not in SecurityAlert.model_fields


def assert_alert_fields(
    alert: SecurityAlert,
    *,
    alert_type: str,
    severity: str,
    tracking_id: str,
    object_type: str,
    location: str,
    source_frame_ids: list[str],
) -> None:
    """Check that an alert contains the expected important fields."""
    assert alert.alert_type == alert_type
    assert alert.severity == severity
    assert alert.tracking_id == tracking_id
    assert alert.object_type == object_type
    assert alert.location == location
    assert alert.timestamp == BASE_TIME + timedelta(seconds=121)
    assert alert.source_frame_ids == source_frame_ids
