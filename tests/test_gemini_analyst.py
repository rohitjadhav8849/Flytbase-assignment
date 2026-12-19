from types import SimpleNamespace
from typing import Any

import dashboard.config as dashboard_config
from dashboard.gemini_analyst import (
    GeminiAnalyst,
    fetch_event_observations,
    retrieve_question_records,
    select_relevant_fields,
)


class FakeInteractions:
    """Capture a mocked Gemini request and return a predictable response."""

    def __init__(self, response_text: str = "Mocked grounded summary.") -> None:
        self.response_text = response_text
        self.calls: list[dict[str, Any]] = []

    def create(
        self, *, model: str, input: str, store: bool
    ) -> SimpleNamespace:
        self.calls.append({"model": model, "input": input, "store": store})
        return SimpleNamespace(output_text=self.response_text)


class FakeGeminiClient:
    """Expose the interactions endpoint expected by the official SDK."""

    def __init__(self, response_text: str = "Mocked grounded summary.") -> None:
        self.interactions = FakeInteractions(response_text)


def test_missing_api_key_disables_gemini_without_breaking_service() -> None:
    analyst = GeminiAnalyst(api_key="")

    result = analyst.summarize_incidents([], [])

    assert result.status == "disabled"
    assert "GEMINI_API_KEY" in result.message
    assert analyst.is_configured is False
    assert analyst.service_status == "Not configured"
    assert analyst.test_connection().status == "disabled"


def test_root_dotenv_is_loaded_independent_of_dashboard_working_directory(
    tmp_path, monkeypatch
) -> None:
    project_root = tmp_path / "project"
    working_directory = tmp_path / "other-directory"
    project_root.mkdir()
    working_directory.mkdir()
    (project_root / ".env.example").write_text(
        "GEMINI_API_KEY=example-placeholder\n", encoding="utf-8"
    )
    (project_root / ".env").write_text(
        "GEMINI_API_KEY=local-test-key\nGEMINI_MODEL=gemini-4-hydrogen\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(dashboard_config, "PROJECT_ROOT", project_root)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.chdir(working_directory)

    settings = dashboard_config.get_dashboard_settings()

    assert settings.gemini_api_key == "local-test-key"
    assert settings.gemini_model == "gemini-4-hydrogen"


def test_example_env_is_not_used_as_a_gemini_credential_source(
    tmp_path, monkeypatch
) -> None:
    (tmp_path / ".env.example").write_text(
        "GEMINI_API_KEY=example-placeholder\n", encoding="utf-8"
    )
    monkeypatch.setattr(dashboard_config, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    assert dashboard_config.get_dashboard_settings().gemini_api_key is None


def test_gemini_service_errors_are_returned_without_crashing() -> None:
    def failing_client_factory(_: str) -> FakeGeminiClient:
        raise RuntimeError("mock rate limit")

    analyst = GeminiAnalyst(api_key="mock-key", client_factory=failing_client_factory)

    result = analyst.answer_question(
        "What happened?",
        [{"record_type": "security_event", "event_type": "restricted_zone_entry"}],
    )

    assert result.status == "error"
    assert "rate limited" in result.message


def test_incident_summary_uses_mocked_gemini_response_and_actual_records() -> None:
    client = FakeGeminiClient("A person entered the restricted zone.")
    analyst = GeminiAnalyst(
        api_key="mock-key",
        model="gemini-4-hydrogen",
        client_factory=lambda _: client,
    )

    result = analyst.summarize_incidents(
        [
            {
                "event_type": "restricted_zone_entry",
                "object_types": ["person"],
                "locations": ["restricted zone"],
                "timestamp": "2025-01-01T12:00:00Z",
            }
        ],
        [{"severity": "high", "alert_type": "restricted_zone_entry"}],
    )

    assert result.status == "ok"
    assert result.text == "A person entered the restricted zone."
    assert result.evidence[0]["record_type"] == "security_event"
    assert analyst.service_status == "Connected"
    assert len(client.interactions.calls) == 1
    request = client.interactions.calls[0]
    assert request["model"] == "gemini-4-hydrogen"
    assert request["store"] is False
    assert "restricted_zone_entry" in request["input"]
    assert "not visual inspection" in request["input"]


def test_minimal_connection_test_uses_exact_model_and_stateless_request() -> None:
    client = FakeGeminiClient("OK")
    analyst = GeminiAnalyst(
        api_key="mock-key",
        model="gemini-4-hydrogen",
        client_factory=lambda _: client,
    )

    result = analyst.test_connection()

    assert result.status == "ok"
    assert result.text == "OK"
    assert len(client.interactions.calls) == 1
    assert client.interactions.calls[0]["model"] == "gemini-4-hydrogen"
    assert client.interactions.calls[0]["store"] is False
    assert "Reply with the single word OK" in client.interactions.calls[0]["input"]


def test_gemini_context_omits_unneeded_location_coordinates_and_drone_id() -> None:
    selected = select_relevant_fields(
        {
            "frame_id": "frame-1",
            "frame_timestamp": "2025-01-01T12:00:00Z",
            "object_type": "person",
            "object_description": "A person stands at the gate.",
            "activity": "standing",
            "location": "main gate",
            "confidence": 0.85,
            "drone_id": "private-drone-name",
            "latitude": 37.4,
            "longitude": -122.0,
        },
        "observation",
    )

    assert selected["record_type"] == "observation"
    assert selected["object_description"] == "A person stands at the gate."
    assert "drone_id" not in selected
    assert "latitude" not in selected
    assert "longitude" not in selected


def test_no_relevant_records_get_explicit_no_data_answer_without_model_call() -> None:
    client = FakeGeminiClient()
    analyst = GeminiAnalyst(
        api_key="mock-key",
        client_factory=lambda _: client,
    )

    result = analyst.answer_question("Was anyone at the gate?", [])

    assert result.status == "no_data"
    assert "available DroneGuard data does not answer" in result.text
    assert client.interactions.calls == []


def test_question_retrieval_requests_only_matching_records() -> None:
    class FakeAPIClient:
        def __init__(self) -> None:
            self.search_filters: list[dict[str, str]] = []
            self.event_filters: list[dict[str, str]] = []
            self.alert_filters: list[dict[str, str]] = []

        def search_history(self, **filters):
            self.search_filters.append(filters)
            return {
                "count": 1,
                "results": [{"frame_id": "truck-frame", "object_type": "truck"}],
            }

        def get_events(self, **filters):
            self.event_filters.append(filters)
            return []

        def get_alerts(self, **filters):
            self.alert_filters.append(filters)
            return []

    api_client = FakeAPIClient()
    records = retrieve_question_records(
        api_client,
        "What vehicles were observed near the main gate?",
    )

    assert [filters["object_type"] for filters in api_client.search_filters] == [
        "car",
        "truck",
    ]
    assert all(
        filters["location"] == "main gate"
        for filters in api_client.search_filters
    )
    assert {record["frame_id"] for record in records} == {"truck-frame"}


def test_repeated_sighting_retrieval_includes_only_linked_observations() -> None:
    class FakeAPIClient:
        def search_history(self, **filters):
            assert filters == {
                "object_type": "car",
                "location": "property entrance",
            }
            return {
                "results": [
                    {
                        "frame_id": "source-frame",
                        "frame_timestamp": "2025-01-01T12:00:00Z",
                        "object_type": "car",
                        "object_description": "A red SUV passes the entrance.",
                        "activity": "moving",
                        "location": "property entrance",
                        "confidence": 0.85,
                        "latitude": 37.4,
                    },
                    {
                        "frame_id": "unrelated-frame",
                        "object_type": "car",
                        "object_description": "An unrelated car.",
                    },
                ]
            }

    observations = fetch_event_observations(
        FakeAPIClient(),
        [
            {
                "source_frame_ids": ["source-frame"],
                "object_types": ["car"],
                "locations": ["property entrance"],
            }
        ],
    )

    assert len(observations) == 1
    assert observations[0]["frame_id"] == "source-frame"
    assert observations[0]["object_description"] == "A red SUV passes the entrance."
    assert "latitude" not in observations[0]


def test_dashboard_gemini_features_stay_disabled_when_key_is_missing() -> None:
    analyst = GeminiAnalyst(api_key="")

    assert analyst.is_configured is False
    assert analyst.generate_daily_report([], []).status == "disabled"


def test_hydrogen_is_the_default_model_and_configured_state_is_accurate(
    monkeypatch,
) -> None:
    monkeypatch.setenv("GEMINI_MODEL", "gemini-4-hydrogen")

    analyst = GeminiAnalyst(api_key="mock-key")

    assert analyst.model == "gemini-4-hydrogen"
    assert analyst.service_status == "Configured"


def test_question_alert_explanation_and_daily_report_use_the_configured_model() -> None:
    client = FakeGeminiClient("Grounded mock interpretation.")
    analyst = GeminiAnalyst(
        api_key="secret-test-credential",
        model="gemini-4-hydrogen",
        client_factory=lambda _: client,
    )

    question_result = analyst.answer_question(
        "Was anyone detected at the gate?",
        [
            {
                "record_type": "observation",
                "frame_id": "gate-frame",
                "object_type": "person",
                "location": "main gate",
            }
        ],
    )
    explanation_result = analyst.explain_alert(
        {
            "alert_type": "restricted_zone_entry",
            "severity": "high",
            "message": "A person entered the restricted zone.",
        },
        [
            {
                "frame_id": "restricted-frame",
                "object_type": "person",
                "activity": "entering",
                "location": "restricted zone",
            }
        ],
    )
    report_result = analyst.generate_daily_report(
        [{"event_type": "restricted_zone_entry", "timestamp": "2025-01-01T12:00:00Z"}],
        [{"alert_type": "restricted_zone_entry", "severity": "high"}],
    )

    assert [result.status for result in (
        question_result,
        explanation_result,
        report_result,
    )] == ["ok", "ok", "ok"]
    assert len(client.interactions.calls) == 3
    assert all(
        call["model"] == "gemini-4-hydrogen" and call["store"] is False
        for call in client.interactions.calls
    )
    assert "Was anyone detected at the gate?" in client.interactions.calls[0]["input"]
    assert "existing rule-based alert" in client.interactions.calls[1]["input"]
    assert "daily security report" in client.interactions.calls[2]["input"]


def test_unavailable_hydrogen_model_is_reported_without_fallback() -> None:
    class ModelUnavailableError(RuntimeError):
        status_code = 404

    class FailingInteractions:
        def create(self, **kwargs):
            assert kwargs["store"] is False
            raise ModelUnavailableError("model not found")

    class FailingClient:
        interactions = FailingInteractions()

    analyst = GeminiAnalyst(
        api_key="mock-key",
        model="gemini-4-hydrogen",
        client_factory=lambda _: FailingClient(),
    )
    result = analyst.answer_question(
        "What happened?",
        [{"record_type": "security_event", "event_type": "restricted_zone_entry"}],
    )

    assert result.status == "error"
    assert analyst.model == "gemini-4-hydrogen"
    assert analyst.service_status == "Model unavailable"
    assert "verified model" in result.message


def test_provider_overload_is_reported_as_retryable_without_fallback(caplog) -> None:
    class ServiceUnavailableError(RuntimeError):
        status_code = 503

    class BusyInteractions:
        def create(self, **kwargs):
            assert kwargs["store"] is False
            raise ServiceUnavailableError("service_unavailable: high demand")

    class BusyClient:
        interactions = BusyInteractions()

    analyst = GeminiAnalyst(
        api_key="secret-test-credential",
        model="gemini-4-hydrogen",
        client_factory=lambda _: BusyClient(),
    )

    result = analyst.test_connection()

    assert result.status == "error"
    assert analyst.service_status == "Temporarily unavailable"
    assert "HTTP 503/high demand" in result.message
    assert "secret-test-credential" not in result.message
    assert "secret-test-credential" not in caplog.text
    assert analyst.model == "gemini-4-hydrogen"


def test_provider_failure_states_are_safe_and_actionable(caplog) -> None:
    class ProviderError(RuntimeError):
        def __init__(self, status_code: int | None, message: str) -> None:
            super().__init__(message)
            self.status_code = status_code

    cases = (
        (401, "unauthorized", "Authentication failed", "rejected"),
        (404, "model not found", "Model unavailable", "unavailable"),
        (429, "resource_exhausted", "Rate limited", "rate limited"),
        (503, "service_unavailable", "Temporarily unavailable", "HTTP 503"),
        (None, "request timed out", "Temporarily unavailable", "timed out"),
        (None, "network disconnected", "Provider unavailable", "could not be reached"),
    )

    for status_code, error_text, expected_status, message_text in cases:
        def failing_client_factory(_: str) -> FakeGeminiClient:
            raise ProviderError(status_code, error_text)

        analyst = GeminiAnalyst(
            api_key="secret-test-credential",
            client_factory=failing_client_factory,
        )

        result = analyst.test_connection()

        assert result.status == "error"
        assert analyst.service_status == expected_status
        assert message_text.casefold() in result.message.casefold()
        assert "secret-test-credential" not in result.message

    assert "secret-test-credential" not in caplog.text
