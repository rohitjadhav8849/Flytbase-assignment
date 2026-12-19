"""HTTP-only client for the DroneGuard FastAPI endpoints."""

from typing import Any

import httpx


class DashboardAPIError(RuntimeError):
    """A connection, HTTP, or response-shape error returned to the dashboard."""


class DroneGuardAPIClient:
    """Make validated requests to the running backend without importing it."""

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 8.0,
        client: httpx.Client | None = None,
        api_key: str | None = None,
    ) -> None:
        """Store the API address and an optional reusable HTTP client."""
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key.strip() if api_key and api_key.strip() else None
        self._client = client or httpx.Client(timeout=timeout_seconds)

    def close(self) -> None:
        """Release the underlying HTTP client's connections."""
        self._client.close()

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        """Send one request and convert transport or JSON failures to a clear error."""
        try:
            response = self._client.request(
                method,
                f"{self.base_url}{path}",
                params=params,
                json=json_body,
                headers=(
                    {"X-API-Key": self._api_key} if self._api_key is not None else None
                ),
            )
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException as error:
            raise DashboardAPIError(
                "The DroneGuard API request timed out. Check that the backend is responsive."
            ) from error
        except httpx.HTTPStatusError as error:
            raise DashboardAPIError(
                f"The DroneGuard API returned HTTP {error.response.status_code}."
            ) from error
        except httpx.HTTPError as error:
            raise DashboardAPIError(
                "Cannot connect to the DroneGuard API. Check the backend URL and server status."
            ) from error
        except ValueError as error:
            raise DashboardAPIError(
                "The DroneGuard API returned an invalid JSON response."
            ) from error

    def _get_object(
        self, path: str, *, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Request one JSON object and reject an unexpected response shape."""
        payload = self._request_json("GET", path, params=params)
        if not isinstance(payload, dict):
            raise DashboardAPIError(f"The API returned an invalid object for {path}.")
        return payload

    def _get_list(
        self, path: str, *, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """Request a JSON list and reject invalid list entries."""
        payload = self._request_json("GET", path, params=params)
        if not isinstance(payload, list) or not all(
            isinstance(item, dict) for item in payload
        ):
            raise DashboardAPIError(f"The API returned an invalid list for {path}.")
        return payload

    def get_health(self) -> dict[str, Any]:
        """Read backend and database health."""
        payload = self._get_object("/health")
        if not all(
            isinstance(payload.get(field), str)
            for field in ("status", "database", "session_id")
        ):
            raise DashboardAPIError("The API returned an invalid health response.")
        return payload

    def get_sessions(self) -> list[dict[str, Any]]:
        """Read persisted timeline session summaries from the backend."""
        sessions = self._get_list("/api/sessions")
        for session in sessions:
            if (
                session.get("session_id") is not None
                and not isinstance(session.get("session_id"), str)
            ) or not isinstance(session.get("frame_count"), int) or not isinstance(
                session.get("is_active"), bool
            ):
                raise DashboardAPIError("The API returned an invalid session summary.")
        return sessions

    def get_scenarios(self) -> list[str]:
        """Read the accepted scenario enum from FastAPI's generated OpenAPI schema."""
        specification = self._get_object("/openapi.json")
        try:
            scenario_values = specification["components"]["schemas"][
                "SimulationStartRequest"
            ]["properties"]["scenario"]["$ref"].split("/")[-1]
            values = specification["components"]["schemas"][scenario_values]["enum"]
        except (KeyError, AttributeError, IndexError) as error:
            raise DashboardAPIError(
                "The API schema does not expose supported simulation scenarios."
            ) from error
        if not isinstance(values, list) or not all(
            isinstance(value, str) for value in values
        ):
            raise DashboardAPIError("The API returned an invalid scenario list.")
        return values

    def start_simulation(
        self, scenario: str, interval_seconds: int
    ) -> dict[str, Any]:
        """Submit a scenario and return the API's complete simulation summary."""
        payload = self._request_json(
            "POST",
            "/api/simulation/start",
            json_body={
                "scenario": scenario,
                "interval_seconds": interval_seconds,
            },
        )
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("scenario"), str)
            or not isinstance(payload.get("frame_count"), int)
            or not isinstance(payload.get("frames"), list)
            or not isinstance(payload.get("alerts"), list)
        ):
            raise DashboardAPIError("The API returned an invalid simulation result.")
        return payload

    def get_events(self, **filters: Any) -> list[dict[str, Any]]:
        """Read persisted events, optionally filtered by their API query fields."""
        params = {key: value for key, value in filters.items() if value is not None}
        return self._get_list("/api/events", params=params or None)

    def get_alerts(self, **filters: Any) -> list[dict[str, Any]]:
        """Read persisted alerts, optionally filtered by their API query fields."""
        params = {key: value for key, value in filters.items() if value is not None}
        return self._get_list("/api/alerts", params=params or None)

    def search_history(self, **filters: Any) -> dict[str, Any]:
        """Search saved frames and observations through the backend API."""
        params = {key: value for key, value in filters.items() if value is not None}
        payload = self._get_object("/api/search", params=params or None)
        if not isinstance(payload.get("results"), list) or not isinstance(
            payload.get("count"), int
        ) or not all(isinstance(item, dict) for item in payload["results"]):
            raise DashboardAPIError("The API returned an invalid search result.")
        return payload
