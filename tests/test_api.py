from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.database import build_engine
from backend.main import _save_alert_records, create_app, get_db_session
from backend.alert_engine import SecurityAlert
from backend.models import Alert, Drone, Frame, Observation, SecurityEvent, Telemetry

AUTH_TEST_KEY = "phase8-test-only-api-key"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    """Create an API client backed by a separate temporary SQLite file."""
    database_path = tmp_path / "droneguard-api-test.sqlite"
    database_url = URL.create("sqlite", database=str(database_path)).render_as_string(
        hide_password=False
    )
    test_engine = build_engine(database_url)
    test_app = create_app(
        test_engine,
        clock=lambda: datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc),
        api_key="",
    )
    with TestClient(test_app) as api_client:
        yield api_client
    test_engine.dispose()


@pytest.fixture
def protected_client(tmp_path: Path) -> Iterator[TestClient]:
    """Create an authenticated API client backed by an isolated SQLite file."""
    database_path = tmp_path / "droneguard-protected-api-test.sqlite"
    database_url = URL.create("sqlite", database=str(database_path)).render_as_string(
        hide_password=False
    )
    test_engine = build_engine(database_url)
    test_app = create_app(test_engine, api_key=AUTH_TEST_KEY)
    with TestClient(test_app) as api_client:
        yield api_client
    test_engine.dispose()


def count_records(client: TestClient, model: type[object]) -> int:
    """Count rows in the test application's database."""
    with Session(client.app.state.database_engine) as db:
        return db.scalar(select(func.count()).select_from(model)) or 0


def test_root_and_health_return_application_status(client: TestClient) -> None:
    root_response = client.get("/")
    health_response = client.get("/health")
    docs_response = client.get("/docs")

    assert root_response.status_code == 200
    assert root_response.json()["application_name"] == "DroneGuard"
    assert root_response.json()["version"]
    assert root_response.json()["message"]
    assert health_response.status_code == 200
    assert health_response.json()["status"] == "ok"
    assert health_response.json()["database"] == "ok"
    assert health_response.json()["session_id"]
    assert docs_response.status_code == 200


def test_openapi_advertises_restricted_zone_simulation_scenario(
    client: TestClient,
) -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    schemas = response.json()["components"]["schemas"]
    scenario_schema_name = (
        schemas["SimulationStartRequest"]["properties"]["scenario"]["$ref"].split("/")
        [-1]
    )
    assert "restricted_zone_entry" in schemas[scenario_schema_name]["enum"]
    assert "/api/session" in response.json()["paths"]
    assert "/api/sessions" in response.json()["paths"]
    api_operation = response.json()["paths"]["/api/search"]["get"]
    assert api_operation["security"]
    assert "APIKeyHeader" in schemas or "APIKeyHeader" in response.json()[
        "components"
    ]["securitySchemes"]


def test_missing_api_key_rejects_all_protected_routes(
    protected_client: TestClient,
) -> None:
    frame_payload = {
        "drone_id": "drone-auth-test",
        "frame_id": "frame-auth-test",
        "timestamp": "2025-01-01T12:00:00Z",
        "latitude": 37.4,
        "longitude": -122.0,
        "altitude_m": 25,
        "frame_description": "A person stands near the main gate.",
        "drone_status": "active",
    }
    responses = [
        protected_client.get("/api/sessions"),
        protected_client.get("/api/session"),
        protected_client.get("/api/events"),
        protected_client.get("/api/alerts"),
        protected_client.get("/api/search"),
        protected_client.post(
            "/api/simulation/start", json={"scenario": "normal_activity"}
        ),
        protected_client.post("/api/frames/process", json=frame_payload),
    ]

    assert [response.status_code for response in responses] == [401] * 7
    assert count_records(protected_client, Frame) == 0


def test_invalid_api_key_is_rejected_without_echoing_credential(
    protected_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    wrong_key = "wrong-key-value-that-must-not-be-returned"

    response = protected_client.get(
        "/api/search", headers={"X-API-Key": wrong_key}
    )

    assert response.status_code == 401
    assert wrong_key not in response.text
    assert wrong_key not in caplog.text


def test_valid_api_key_authorizes_all_protected_routes(
    protected_client: TestClient,
) -> None:
    headers = {"X-API-Key": AUTH_TEST_KEY}
    frame_payload = {
        "drone_id": "drone-auth-test",
        "frame_id": "frame-auth-test",
        "timestamp": "2025-01-01T12:00:00Z",
        "latitude": 37.4,
        "longitude": -122.0,
        "altitude_m": 25,
        "frame_description": "A person stands near the main gate.",
        "drone_status": "active",
    }
    responses = [
        protected_client.get("/api/sessions", headers=headers),
        protected_client.get("/api/session", headers=headers),
        protected_client.get("/api/events", headers=headers),
        protected_client.get("/api/alerts", headers=headers),
        protected_client.get("/api/search", headers=headers),
        protected_client.post(
            "/api/simulation/start",
            json={"scenario": "normal_activity"},
            headers=headers,
        ),
        protected_client.post(
            "/api/frames/process", json=frame_payload, headers=headers
        ),
    ]

    assert [response.status_code for response in responses] == [
        200,
        200,
        200,
        200,
        200,
        201,
        200,
    ]


def test_health_and_api_documentation_remain_public_when_auth_is_enabled(
    protected_client: TestClient,
) -> None:
    assert protected_client.get("/").status_code == 200
    assert protected_client.get("/health").status_code == 200
    assert protected_client.get("/docs").status_code == 200
    assert protected_client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize(
    (
        "scenario",
        "expected_frames",
        "expected_alert_type",
        "expected_severity",
    ),
    [
        (
            "blue_truck_entering",
            [
                ("truck", "moving", "property entrance"),
                ("truck", "entering", "main gate"),
                ("truck", "moving", "driveway"),
            ],
            "repeated_vehicle_sighting",
            "low",
        ),
        (
            "person_near_main_gate",
            [("person", "standing", "main gate")],
            None,
            None,
        ),
        (
            "person_lingering_at_gate",
            [("person", "standing", "main gate")] * 4,
            None,
            None,
        ),
        (
            "repeated_vehicle",
            [("car", "moving", "property entrance")] * 4,
            "repeated_vehicle_sighting",
            "low",
        ),
        (
            "normal_activity",
            [
                ("unknown", "unknown", "property entrance"),
                ("person", "moving", "interior path"),
                ("unknown", "unknown", "lawn"),
            ],
            None,
            None,
        ),
        (
            "restricted_zone_entry",
            [("person", "entering", "restricted zone")],
            "restricted_zone_entry",
            "high",
        ),
    ],
)
def test_each_scenario_runs_through_analysis_alerts_and_persistence(
    client: TestClient,
    scenario: str,
    expected_frames: list[tuple[str, str, str]],
    expected_alert_type: str | None,
    expected_severity: str | None,
) -> None:
    response = client.post(
        "/api/simulation/start",
        json={"scenario": scenario},
    )

    assert response.status_code == 201
    result = response.json()
    processed_frames = result["frames"]
    expected_frame_ids = [
        frame["observation"]["frame_id"] for frame in processed_frames
    ]
    assert result["frame_count"] == len(expected_frames)
    assert [
        (
            frame["observation"]["object_type"],
            frame["observation"]["activity"],
            frame["observation"]["location"],
        )
        for frame in processed_frames
    ] == expected_frames
    assert [
        frame["observation"]["timestamp"] for frame in processed_frames
    ] == sorted(frame["observation"]["timestamp"] for frame in processed_frames)
    assert all(
        frame["observation"]["frame_id"] == expected_id
        for frame, expected_id in zip(
            processed_frames, expected_frame_ids, strict=True
        )
    )
    assert result["contextual_event_count"] == sum(
        object_type != "unknown"
        for object_type, _, _ in expected_frames
    )

    history = client.get(
        "/api/search", params={"session_id": result["session_id"]}
    )
    assert history.status_code == 200
    assert history.json()["count"] == len(expected_frames)
    assert {
        row["frame_id"] for row in history.json()["results"]
    } == set(expected_frame_ids)
    assert count_records(client, Frame) == len(expected_frames)
    assert count_records(client, Telemetry) == len(expected_frames)
    assert count_records(client, Observation) == len(expected_frames)

    alerts = client.get(
        "/api/alerts", params={"session_id": result["session_id"]}
    )
    events = client.get(
        "/api/events", params={"session_id": result["session_id"]}
    )
    assert alerts.status_code == 200
    assert events.status_code == 200
    if expected_alert_type is None:
        assert result["alert_count"] == 0
        assert alerts.json() == []
        assert events.json() == []
    else:
        assert result["alert_count"] == 1
        saved_alert = alerts.json()[0]
        assert saved_alert["alert_type"] == expected_alert_type
        assert saved_alert["severity"] == expected_severity
        assert saved_alert["security_event_id"] == saved_alert["related_event"]["event_id"]
        assert set(saved_alert["source_frame_ids"]) <= set(expected_frame_ids)
        assert set(saved_alert["related_event"]["source_frame_ids"]) == set(
            saved_alert["source_frame_ids"]
        )
        assert events.json()[0]["event_id"] == saved_alert["security_event_id"]


def test_loitering_under_threshold_creates_no_alert(client: TestClient) -> None:
    response = client.post(
        "/api/simulation/start",
        json={"scenario": "person_lingering_at_gate", "interval_seconds": 30},
    )

    assert response.status_code == 201
    result = response.json()
    assert result["frames"][-1]["contextual_event"]["duration_seconds"] == 90
    assert result["alert_count"] == 0
    assert result["alerts"] == []


def test_active_session_endpoint_reports_empty_and_persisted_state(
    client: TestClient,
) -> None:
    empty_session = client.get("/api/session")

    assert empty_session.status_code == 200
    assert empty_session.json()["is_active"] is True
    assert empty_session.json()["frame_count"] == 0
    assert empty_session.json()["first_frame_at"] is None

    simulation = client.post(
        "/api/simulation/start", json={"scenario": "restricted_zone_entry"}
    ).json()
    active_session = client.get("/api/session")

    assert active_session.status_code == 200
    assert active_session.json()["session_id"] == simulation["session_id"]
    assert active_session.json()["frame_count"] == 1
    assert active_session.json()["first_frame_at"] == "2025-01-01T12:00:00Z"
    assert active_session.json()["last_frame_at"] == "2025-01-01T12:00:00Z"


def test_empty_event_alert_and_search_endpoints_return_empty_responses(
    client: TestClient,
) -> None:
    assert client.get("/api/events").json() == []
    assert client.get("/api/alerts").json() == []
    assert client.get("/api/search").json() == {"count": 0, "results": []}


def test_unhandled_database_failure_returns_safe_service_unavailable(
    client: TestClient,
) -> None:
    def broken_database_session():
        raise OperationalError(
            "SELECT ... FROM frames",
            {},
            RuntimeError("test database unavailable"),
        )

    client.app.dependency_overrides[get_db_session] = broken_database_session
    response = client.get("/api/search")

    assert response.status_code == 503
    assert "storage is unavailable" in response.json()["detail"]


def test_simulation_saves_frames_telemetry_observations_and_alert_links(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/simulation/start", json={"scenario": "blue_truck_entering"}
    )

    assert response.status_code == 201
    result = response.json()
    assert result["frame_count"] == 3
    assert result["observation_count"] == 3
    assert result["frames"][1]["observation"]["object_type"] == "truck"
    assert result["frames"][1]["observation"]["activity"] == "entering"
    assert result["alert_count"] == 1
    assert result["alerts"][0]["severity"] == "low"
    assert result["alerts"][0]["security_event_id"] == result["alerts"][0]["alert_id"]
    assert count_records(client, Drone) == 1
    assert count_records(client, Frame) == 3
    assert count_records(client, Telemetry) == 3
    assert count_records(client, Observation) == 3
    assert count_records(client, SecurityEvent) == 1
    assert count_records(client, Alert) == 1

    with Session(client.app.state.database_engine) as db:
        saved_frames = db.scalars(select(Frame)).all()
        assert all(frame.telemetry is not None for frame in saved_frames)
        assert all(len(frame.observations) == 1 for frame in saved_frames)
        saved_alert = db.scalar(select(Alert))
        assert saved_alert is not None
        assert saved_alert.security_event_id == result["alerts"][0]["security_event_id"]
        assert saved_alert.security_event.event_type == "repeated_vehicle_sighting"
        assert saved_alert.security_event.tracking_id == result["alerts"][0]["tracking_id"]
        assert saved_alert.security_event.session_id == result["session_id"]
        assert len(saved_alert.security_event.observations) == 2
        assert {
            observation.frame_id
            for observation in saved_alert.security_event.observations
        } == set(result["alerts"][0]["source_frame_ids"])


def test_person_over_threshold_creates_medium_alert(client: TestClient) -> None:
    response = client.post(
        "/api/simulation/start",
        json={
            "scenario": "person_lingering_at_gate",
            "interval_seconds": 130,
        },
    )

    assert response.status_code == 201
    result = response.json()
    assert result["frame_count"] == 4
    assert result["alert_count"] == 1
    assert result["alerts"][0]["alert_type"] == "person_loitering"
    assert result["alerts"][0]["severity"] == "medium"
    assert "not proof of uninterrupted presence" in result["alerts"][0]["description"]


def test_restricted_zone_entry_creates_high_alert(client: TestClient) -> None:
    response = client.post(
        "/api/simulation/start",
        json={"scenario": "restricted_zone_entry"},
    )

    assert response.status_code == 201
    result = response.json()
    assert result["scenario"] == "restricted_zone_entry"
    assert result["frame_count"] == 1
    assert result["observation_count"] == 1
    assert result["alert_count"] == 1
    processed_frame = result["frames"][0]
    assert processed_frame["observation"]["object_type"] == "person"
    assert processed_frame["observation"]["activity"] == "entering"
    assert processed_frame["observation"]["location"] == "restricted zone"
    assert processed_frame["contextual_event"]["event_type"] == "person_presence"
    assert processed_frame["contextual_event"]["activity"] == "entering"
    assert processed_frame["alerts"][0]["alert_type"] == "restricted_zone_entry"
    assert processed_frame["alerts"][0]["severity"] == "high"
    assert processed_frame["alerts"][0]["source_frame_ids"] == [
        processed_frame["observation"]["frame_id"]
    ]
    assert count_records(client, SecurityEvent) == 1
    assert count_records(client, Alert) == 1
    assert count_records(client, Frame) == 1
    assert count_records(client, Observation) == 1
    with Session(client.app.state.database_engine) as db:
        event = db.scalar(select(SecurityEvent))
        assert event is not None
        assert len(event.observations) == 1
        assert event.observations[0].frame_id == processed_frame["observation"]["frame_id"]
        alert = db.scalar(select(Alert))
        assert alert is not None
        assert alert.security_event_id == event.id


def test_repeated_vehicle_scenario_creates_one_low_alert(client: TestClient) -> None:
    response = client.post(
        "/api/simulation/start", json={"scenario": "repeated_vehicle"}
    )

    assert response.status_code == 201
    result = response.json()
    assert result["frame_count"] == 4
    assert result["alert_count"] == 1
    assert result["alerts"][0]["alert_type"] == "repeated_vehicle_sighting"
    assert result["alerts"][0]["severity"] == "low"


def test_saving_the_same_alert_again_does_not_duplicate_its_event(
    client: TestClient,
) -> None:
    simulation = client.post(
        "/api/simulation/start", json={"scenario": "repeated_vehicle"}
    ).json()
    alert = SecurityAlert.model_validate(simulation["alerts"][0])

    with Session(client.app.state.database_engine) as db:
        with db.begin():
            _save_alert_records(db, [alert], simulation["session_id"])

    assert count_records(client, Alert) == 1
    assert count_records(client, SecurityEvent) == 1


def test_default_simulations_use_injected_utc_clock_and_unique_frame_ids(
    client: TestClient,
) -> None:
    start_times = iter(
        [
            datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc),
            datetime(2026, 3, 1, 13, 0, tzinfo=timezone.utc),
        ]
    )
    client.app.state.clock = lambda: next(start_times)

    first = client.post(
        "/api/simulation/start",
        json={"scenario": "normal_activity", "interval_seconds": 5},
    ).json()
    second = client.post(
        "/api/simulation/start",
        json={"scenario": "normal_activity", "interval_seconds": 5},
    ).json()

    first_timestamps = [
        frame["observation"]["timestamp"] for frame in first["frames"]
    ]
    second_timestamps = [
        frame["observation"]["timestamp"] for frame in second["frames"]
    ]
    first_frame_ids = {
        frame["observation"]["frame_id"] for frame in first["frames"]
    }
    second_frame_ids = {
        frame["observation"]["frame_id"] for frame in second["frames"]
    }
    assert first_timestamps[0] == "2026-03-01T12:00:00Z"
    assert second_timestamps[0] == "2026-03-01T13:00:00Z"
    assert [
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        for value in first_timestamps
    ] == [
        datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
        + timedelta(seconds=index * 5)
        for index in range(len(first_timestamps))
    ]
    assert first_frame_ids.isdisjoint(second_frame_ids)


def test_replaying_saved_frames_does_not_create_new_context_or_alerts(
    client: TestClient,
) -> None:
    simulation = client.post(
        "/api/simulation/start", json={"scenario": "repeated_vehicle"}
    ).json()
    starting_alert_count = count_records(client, Alert)

    for frame_result in simulation["frames"]:
        observation = frame_result["observation"]
        replay = client.post(
            "/api/frames/process",
            json={
                "drone_id": observation["drone_id"],
                "frame_id": observation["frame_id"],
                "timestamp": observation["timestamp"],
                "latitude": observation["latitude"],
                "longitude": observation["longitude"],
                "altitude_m": observation["altitude_m"],
                "frame_description": observation["object_description"],
                "drone_status": observation["drone_status"],
            },
        )
        assert replay.status_code == 200
        assert replay.json()["observation_created"] is False
        assert replay.json()["contextual_event"] is None
        assert replay.json()["alerts"] == []

    assert count_records(client, Alert) == starting_alert_count
    assert count_records(client, SecurityEvent) == 1


def test_openapi_placeholder_frame_id_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/frames/process",
        json={
            "drone_id": "string",
            "frame_id": "string",
            "timestamp": "2026-03-01T12:00:00Z",
            "latitude": -90,
            "longitude": -180,
            "altitude_m": 0,
            "frame_description": "string",
            "drone_status": "active",
        },
    )

    assert response.status_code == 422
    assert count_records(client, Drone) == 0
    assert count_records(client, Frame) == 0
    assert count_records(client, Telemetry) == 0
    assert count_records(client, Observation) == 0


def test_frame_processing_is_idempotent_for_same_frame(client: TestClient) -> None:
    frame_payload = {
        "drone_id": "drone-idempotent",
        "frame_id": "person-frame-001",
        "timestamp": "2025-01-03T12:00:00+00:00",
        "latitude": 37.4,
        "longitude": -122.0,
        "altitude_m": 20,
        "frame_description": "A person stands beside the main gate.",
        "drone_status": "active",
    }

    first_response = client.post("/api/frames/process", json=frame_payload)
    second_response = client.post("/api/frames/process", json=frame_payload)

    assert first_response.status_code == 200
    assert first_response.json()["frame_created"] is True
    assert first_response.json()["observation_created"] is True
    assert second_response.status_code == 200
    assert second_response.json()["frame_created"] is False
    assert second_response.json()["observation_created"] is False
    assert count_records(client, Frame) == 1
    assert count_records(client, Telemetry) == 1
    assert count_records(client, Observation) == 1


def test_conflicting_frame_reuse_returns_409_without_partial_writes(
    client: TestClient,
) -> None:
    simulation = client.post(
        "/api/simulation/start", json={"scenario": "blue_truck_entering"}
    ).json()
    existing_frame = simulation["frames"][0]["observation"]
    changed_frame = {
        "drone_id": "different-drone",
        "frame_id": existing_frame["frame_id"],
        "timestamp": existing_frame["timestamp"],
        "latitude": 37.4,
        "longitude": -122.0,
        "altitude_m": 30,
        "frame_description": "A different frame description.",
        "drone_status": "active",
    }

    response = client.post("/api/frames/process", json=changed_frame)

    assert response.status_code == 409
    assert count_records(client, Drone) == 1
    assert count_records(client, Frame) == 3
    assert count_records(client, Telemetry) == 3


def test_search_filters_return_matching_frames_and_observations(
    client: TestClient,
) -> None:
    simulation = client.post(
        "/api/simulation/start", json={"scenario": "blue_truck_entering"}
    ).json()

    response = client.get(
        "/api/search",
        params={
            "object_type": "truck",
            "object_description": "blue truck",
            "location": "main gate",
            "start_time": "2025-01-01T12:00:00+00:00",
            "end_time": "2025-01-01T12:00:10+00:00",
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["count"] == 1
    assert result["results"][0]["frame_id"] == simulation["frames"][1]["observation"]["frame_id"]
    assert result["results"][0]["object_type"] == "truck"
    assert result["results"][0]["location"] == "main gate"
    assert result["results"][0]["latitude"] is not None


def test_event_and_alert_endpoints_filter_saved_records(client: TestClient) -> None:
    simulation = client.post(
        "/api/simulation/start", json={"scenario": "blue_truck_entering"}
    ).json()

    events = client.get(
        "/api/events",
        params={
            "event_type": "repeated_vehicle_sighting",
            "object_type": "truck",
            "location": "main gate",
        },
    )
    alerts = client.get(
        "/api/alerts",
        params={"severity": "low", "alert_type": "repeated_vehicle_sighting"},
    )

    assert events.status_code == 200
    assert len(events.json()) == 1
    assert events.json()[0]["source_frame_ids"] == simulation["alerts"][0]["source_frame_ids"]
    assert alerts.status_code == 200
    assert len(alerts.json()) == 1
    assert alerts.json()[0]["alert_type"] == "repeated_vehicle_sighting"
    assert alerts.json()[0]["security_event_id"] == events.json()[0]["event_id"]
    assert alerts.json()[0]["source_frame_ids"] == events.json()[0]["source_frame_ids"]


def test_sessions_filter_history_events_and_alerts(client: TestClient) -> None:
    first = client.post(
        "/api/simulation/start", json={"scenario": "blue_truck_entering"}
    ).json()
    second = client.post(
        "/api/simulation/start", json={"scenario": "restricted_zone_entry"}
    ).json()

    sessions = client.get("/api/sessions").json()
    first_session = next(
        session for session in sessions if session["session_id"] == first["session_id"]
    )
    second_session = next(
        session for session in sessions if session["session_id"] == second["session_id"]
    )
    first_history = client.get(
        "/api/search", params={"session_id": first["session_id"]}
    ).json()
    second_history = client.get(
        "/api/search", params={"session_id": second["session_id"]}
    ).json()
    first_events = client.get(
        "/api/events", params={"session_id": first["session_id"]}
    ).json()
    second_alerts = client.get(
        "/api/alerts", params={"session_id": second["session_id"]}
    ).json()

    assert first_session["frame_count"] == 3
    assert second_session["frame_count"] == 1
    assert second_session["is_active"] is True
    assert {row["session_id"] for row in first_history["results"]} == {
        first["session_id"]
    }
    assert {row["session_id"] for row in second_history["results"]} == {
        second["session_id"]
    }
    assert len(first_events) == 1
    assert len(second_alerts) == 1
    assert second_alerts[0]["related_event"]["event_id"] == second_alerts[0][
        "security_event_id"
    ]


def test_new_simulation_sessions_persist_distinct_frame_sets(
    client: TestClient,
) -> None:
    first_response = client.post(
        "/api/simulation/start", json={"scenario": "repeated_vehicle"}
    )
    second_response = client.post(
        "/api/simulation/start", json={"scenario": "repeated_vehicle"}
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 201
    assert first_response.json()["session_id"] != second_response.json()["session_id"]
    assert count_records(client, Frame) == 8
    assert count_records(client, Telemetry) == 8
    assert count_records(client, Observation) == 8
    assert count_records(client, Alert) == 2


def test_invalid_scenario_and_invalid_time_range_return_422(
    client: TestClient,
) -> None:
    invalid_scenario = client.post(
        "/api/simulation/start", json={"scenario": "not-a-scenario"}
    )
    invalid_time_range = client.get(
        "/api/search",
        params={
            "start_time": "2025-01-02T00:00:00+00:00",
            "end_time": "2025-01-01T00:00:00+00:00",
        },
    )

    assert invalid_scenario.status_code == 422
    assert invalid_time_range.status_code == 422


def test_invalid_frame_timestamp_returns_422(client: TestClient) -> None:
    response = client.post(
        "/api/frames/process",
        json={
            "drone_id": "drone-invalid",
            "frame_id": "frame-invalid-001",
            "timestamp": "2025-01-01T12:00:00",
            "latitude": 37.4,
            "longitude": -122.0,
            "altitude_m": 20,
            "frame_description": "A person stands beside the main gate.",
            "drone_status": "active",
        },
    )

    assert response.status_code == 422
    assert count_records(client, Frame) == 0


def test_sqlite_survives_restart_and_session_state_starts_fresh(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "droneguard-restart-test.sqlite"
    database_url = URL.create("sqlite", database=str(database_path)).render_as_string(
        hide_password=False
    )
    headers = {"X-API-Key": AUTH_TEST_KEY}
    fixed_clock = lambda: datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc)

    first_engine = build_engine(database_url)
    first_app = create_app(first_engine, clock=fixed_clock, api_key=AUTH_TEST_KEY)
    with TestClient(first_app) as first_client:
        first_run_response = first_client.post(
            "/api/simulation/start",
            json={"scenario": "repeated_vehicle"},
            headers=headers,
        )
        assert first_run_response.status_code == 201
        first_run = first_run_response.json()
        first_alert_id = first_run["alerts"][0]["alert_id"]
    first_engine.dispose()

    second_engine = build_engine(database_url)
    second_app = create_app(second_engine, clock=fixed_clock, api_key=AUTH_TEST_KEY)
    try:
        with TestClient(second_app) as second_client:
            health = second_client.get("/health")
            assert health.status_code == 200
            assert health.json()["session_id"] != first_run["session_id"]

            old_history = second_client.get(
                "/api/search",
                params={"session_id": first_run["session_id"]},
                headers=headers,
            )
            old_alerts = second_client.get(
                "/api/alerts",
                params={"session_id": first_run["session_id"]},
                headers=headers,
            )
            sessions = second_client.get(
                "/api/sessions", headers=headers
            ).json()
            new_active_session = next(
                session for session in sessions if session["is_active"]
            )

            assert old_history.status_code == 200
            assert old_history.json()["count"] == 4
            assert old_alerts.status_code == 200
            assert old_alerts.json()[0]["alert_id"] == first_alert_id
            assert new_active_session["frame_count"] == 0

            second_run_response = second_client.post(
                "/api/simulation/start",
                json={"scenario": "repeated_vehicle"},
                headers=headers,
            )
            second_run = second_run_response.json()

            assert second_run_response.status_code == 201
            assert second_run["session_id"] != first_run["session_id"]
            assert second_run["alert_count"] == 1
            assert second_run["alerts"][0]["alert_id"] != first_alert_id
            assert count_records(second_client, Alert) == 2
    finally:
        second_engine.dispose()
