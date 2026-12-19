from datetime import datetime, timedelta, timezone

import pytest

from backend.simulator import Scenario, SimulatedFrame, generate_scenario


@pytest.mark.parametrize("scenario", list(Scenario))
def test_scenario_produces_valid_deterministic_inputs(scenario: Scenario) -> None:
    first_run = generate_scenario(scenario)
    second_run = generate_scenario(scenario)

    assert first_run == second_run
    assert first_run
    assert all(isinstance(frame, SimulatedFrame) for frame in first_run)
    assert all(frame.drone_id == "drone-001" for frame in first_run)
    assert len({frame.frame_id for frame in first_run}) == len(first_run)
    assert all(frame.timestamp.tzinfo == timezone.utc for frame in first_run)
    assert all(-90 <= frame.latitude <= 90 for frame in first_run)
    assert all(-180 <= frame.longitude <= 180 for frame in first_run)
    assert all(frame.altitude_m >= 0 for frame in first_run)
    assert all(frame.frame_description for frame in first_run)
    assert all(frame.drone_status == "active" for frame in first_run)


def test_scenario_uses_requested_start_time_and_interval() -> None:
    start = datetime(2026, 2, 3, 10, 0, tzinfo=timezone.utc)

    frames = generate_scenario(
        Scenario.PERSON_LINGERING_AT_GATE,
        start_timestamp=start,
        interval_seconds=12,
    )

    assert frames[0].timestamp == start
    assert frames[1].timestamp - frames[0].timestamp == timedelta(seconds=12)
    assert frames[-1].timestamp - frames[0].timestamp == timedelta(seconds=36)


def test_scenario_normalizes_utc_and_can_namespace_frame_ids() -> None:
    start = datetime(2026, 2, 3, 12, 0, tzinfo=timezone(timedelta(hours=2)))

    frames = generate_scenario(
        Scenario.NORMAL_ACTIVITY,
        start_timestamp=start,
        frame_id_namespace="run-abc",
    )

    assert frames[0].timestamp == datetime(2026, 2, 3, 10, 0, tzinfo=timezone.utc)
    assert frames[0].frame_id == "normal_activity-run-abc-000"


def test_scenario_rejects_unknown_scenario() -> None:
    with pytest.raises(ValueError, match="Unknown scenario"):
        generate_scenario("not-a-scenario")


@pytest.mark.parametrize("interval_seconds", [0, -1])
def test_scenario_rejects_non_positive_interval(interval_seconds: int) -> None:
    with pytest.raises(ValueError, match="interval_seconds"):
        generate_scenario(Scenario.NORMAL_ACTIVITY, interval_seconds=interval_seconds)


def test_scenario_rejects_naive_start_timestamp() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        generate_scenario(
            Scenario.NORMAL_ACTIVITY,
            start_timestamp=datetime(2025, 1, 1, 12, 0),
        )


def test_person_scenario_shapes_are_distinct() -> None:
    single_appearance = generate_scenario(Scenario.PERSON_NEAR_MAIN_GATE)
    lingering = generate_scenario(Scenario.PERSON_LINGERING_AT_GATE)

    assert len(single_appearance) == 1
    assert len(lingering) > 1
    assert all("main gate" in frame.frame_description.lower() for frame in lingering)


def test_restricted_zone_entry_scenario_describes_person_entering_zone() -> None:
    frames = generate_scenario(Scenario.RESTRICTED_ZONE_ENTRY)

    assert len(frames) >= 1
    assert all(
        "person" in frame.frame_description.lower()
        and "enter" in frame.frame_description.lower()
        and "restricted zone" in frame.frame_description.lower()
        for frame in frames
    )
