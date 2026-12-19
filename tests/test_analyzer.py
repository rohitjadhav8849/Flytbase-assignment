from backend.analyzer import analyze_frame
from backend.simulator import Scenario, generate_scenario


def test_blue_truck_is_identified_as_entering() -> None:
    frame = generate_scenario(Scenario.BLUE_TRUCK_ENTERING)[1]

    observation = analyze_frame(frame)

    assert observation.object_type == "truck"
    assert observation.activity == "entering"
    assert observation.location == "main gate"
    assert observation.object_id == "truck:blue:truck"
    assert observation.frame_id == frame.frame_id
    assert observation.timestamp == frame.timestamp
    assert observation.latitude == frame.latitude
    assert observation.drone_status == frame.drone_status
    assert observation.confidence > 0.5


def test_person_is_identified_near_main_gate() -> None:
    frame = generate_scenario(Scenario.PERSON_NEAR_MAIN_GATE)[0]

    observation = analyze_frame(frame)

    assert observation.object_type == "person"
    assert observation.activity == "standing"
    assert observation.location == "main gate"
    assert observation.object_id == "person@main_gate"


def test_unknown_description_is_handled_without_inventing_an_object() -> None:
    frame = generate_scenario(Scenario.NORMAL_ACTIVITY)[0]

    observation = analyze_frame(frame)

    assert observation.object_type == "unknown"
    assert observation.activity == "unknown"
    assert observation.object_id is None
    assert observation.confidence == 0.2


def test_person_without_entering_is_classified_as_standing() -> None:
    frame = generate_scenario(Scenario.PERSON_LINGERING_AT_GATE)[2]

    assert analyze_frame(frame).activity == "standing"


def test_leaving_activity_and_parking_location_are_extracted() -> None:
    frame = generate_scenario(Scenario.PERSON_NEAR_MAIN_GATE)[0].model_copy(
        update={"frame_description": "A person is leaving the parking area."}
    )

    observation = analyze_frame(frame)

    assert observation.activity == "leaving"
    assert observation.location == "parking area"


def test_restricted_zone_scenario_extracts_person_entering() -> None:
    frame = generate_scenario(Scenario.RESTRICTED_ZONE_ENTRY)[0]

    observation = analyze_frame(frame)

    assert observation.object_type == "person"
    assert observation.activity == "entering"
    assert observation.location == "restricted zone"
