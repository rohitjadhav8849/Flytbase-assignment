from backend.agent import SecurityAgent
from backend.analyzer import analyze_frame
from backend.simulator import Scenario, generate_scenario


def test_repeated_vehicle_sightings_share_context() -> None:
    frames = generate_scenario(Scenario.REPEATED_VEHICLE)
    agent = SecurityAgent()

    updates = [
        agent.process_observation(analyze_frame(frame))
        for frame in frames
    ]

    assert len({update.tracking_id for update in updates}) == 1
    assert [update.sighting_count for update in updates] == [1, 2, 3, 4]
    assert updates[-1].contextual_event is not None
    assert updates[-1].contextual_event.event_type == "repeated_vehicle_sighting"
    assert updates[-1].duration_seconds == 15
    assert updates[-1].contextual_event.source_frame_ids == [
        frame.frame_id for frame in frames
    ]


def test_person_presence_duration_uses_first_and_last_sighting() -> None:
    frames = generate_scenario(Scenario.PERSON_LINGERING_AT_GATE)
    agent = SecurityAgent()

    updates = [
        agent.process_observation(analyze_frame(frame))
        for frame in frames
    ]

    assert len({update.tracking_id for update in updates}) == 1
    assert updates[-1].sighting_count == 4
    assert updates[-1].duration_seconds == 15
    assert updates[-1].contextual_event is not None
    assert updates[-1].contextual_event.event_type == "person_presence"


def test_different_vehicle_descriptions_get_different_tracks() -> None:
    blue_truck = generate_scenario(Scenario.BLUE_TRUCK_ENTERING)[1]
    red_suv = generate_scenario(Scenario.REPEATED_VEHICLE)[0]
    agent = SecurityAgent()

    truck_update = agent.process_observation(analyze_frame(blue_truck))
    suv_update = agent.process_observation(analyze_frame(red_suv))

    assert truck_update.tracking_id != suv_update.tracking_id
    assert truck_update.sighting_count == 1
    assert suv_update.sighting_count == 1


def test_unknown_description_does_not_create_a_track() -> None:
    frame = generate_scenario(Scenario.NORMAL_ACTIVITY)[0]
    update = SecurityAgent().process_observation(analyze_frame(frame))

    assert update.tracking_id is None
    assert update.sighting_count == 0
    assert update.contextual_event is None


def test_processing_the_same_frame_twice_does_not_inflate_sighting_count() -> None:
    frame = generate_scenario(Scenario.REPEATED_VEHICLE)[0]
    observation = analyze_frame(frame)
    agent = SecurityAgent()

    first_update = agent.process_observation(observation)
    second_update = agent.process_observation(observation)

    assert second_update.tracking_id == first_update.tracking_id
    assert second_update.sighting_count == 1
    assert second_update.duration_seconds == 0
