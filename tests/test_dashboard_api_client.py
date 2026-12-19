import json

import httpx
import pytest

from dashboard.api_client import DashboardAPIError, DroneGuardAPIClient


def build_client(handler) -> DroneGuardAPIClient:
    """Create an API client backed by a deterministic HTTP transport."""
    transport = httpx.MockTransport(handler)
    return DroneGuardAPIClient(
        "http://droneguard.test",
        client=httpx.Client(transport=transport),
    )


def test_scenario_list_is_read_from_backend_openapi_schema() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/openapi.json"
        return httpx.Response(
            200,
            json={
                "components": {
                    "schemas": {
                        "SimulationStartRequest": {
                            "properties": {
                                "scenario": {
                                    "$ref": "#/components/schemas/Scenario"
                                }
                            }
                        },
                        "Scenario": {
                            "enum": ["blue_truck_entering", "restricted_zone_entry"]
                        },
                    }
                }
            },
        )

    client = build_client(handler)
    try:
        assert client.get_scenarios() == [
            "blue_truck_entering",
            "restricted_zone_entry",
        ]
    finally:
        client.close()


def test_session_summaries_are_validated_from_the_api() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/sessions"
        return httpx.Response(
            200,
            json=[
                {
                    "session_id": "session-1",
                    "frame_count": 3,
                    "first_frame_at": "2026-03-01T12:00:00Z",
                    "last_frame_at": "2026-03-01T12:00:10Z",
                    "is_active": True,
                }
            ],
        )

    client = build_client(handler)
    try:
        assert client.get_sessions()[0]["session_id"] == "session-1"
    finally:
        client.close()


def test_simulation_request_posts_selected_scenario_and_interval() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/simulation/start"
        assert json.loads(request.content) == {
            "scenario": "restricted_zone_entry",
            "interval_seconds": 9,
        }
        return httpx.Response(
            201,
            json={
                "scenario": "restricted_zone_entry",
                "frame_count": 1,
                "frames": [{}],
                "alerts": [],
            },
        )

    client = build_client(handler)
    try:
        result = client.start_simulation("restricted_zone_entry", 9)
        assert result["frame_count"] == 1
    finally:
        client.close()


def test_backend_connection_failure_becomes_clear_dashboard_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = build_client(handler)
    try:
        with pytest.raises(DashboardAPIError, match="Cannot connect"):
            client.get_health()
    finally:
        client.close()


def test_invalid_api_response_shape_is_rejected() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"not": "a list"})

    client = build_client(handler)
    try:
        with pytest.raises(DashboardAPIError, match="invalid list"):
            client.get_alerts()
    finally:
        client.close()


def test_timeout_becomes_clear_dashboard_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    client = build_client(handler)
    try:
        with pytest.raises(DashboardAPIError, match="timed out"):
            client.get_health()
    finally:
        client.close()


def test_configured_api_key_is_sent_in_header_not_url() -> None:
    api_key = "test-only-dashboard-api-key"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-API-Key"] == api_key
        assert api_key not in str(request.url)
        return httpx.Response(
            200,
            json={"status": "ok", "database": "ok", "session_id": "session-1"},
        )

    transport = httpx.MockTransport(handler)
    client = DroneGuardAPIClient(
        "https://droneguard.test",
        client=httpx.Client(transport=transport),
        api_key=api_key,
    )
    try:
        assert client.get_health()["status"] == "ok"
    finally:
        client.close()
