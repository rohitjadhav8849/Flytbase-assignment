"""Optional Gemini text analysis grounded in records fetched from DroneGuard."""

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from dotenv import load_dotenv

from dashboard.config import DEFAULT_GEMINI_MODEL, PROJECT_ROOT

load_dotenv(PROJECT_ROOT / ".env")
logger = logging.getLogger(__name__)

AIStatus = Literal["ok", "disabled", "no_data", "error"]
NO_DATA_MESSAGE = (
    "The available DroneGuard data does not answer this question; "
    "no relevant records were returned."
)
DEFAULT_MODEL = DEFAULT_GEMINI_MODEL
RECORD_FIELDS = {
    "security_event": (
        "event_type",
        "severity",
        "status",
        "timestamp",
        "summary",
        "object_types",
        "locations",
        "source_frame_ids",
    ),
    "security_alert": (
        "alert_type",
        "severity",
        "status",
        "timestamp",
        "message",
        "description",
        "object_type",
        "location",
        "source_frame_ids",
    ),
    "observation": (
        "frame_id",
        "frame_timestamp",
        "object_type",
        "object_description",
        "activity",
        "location",
        "confidence",
    ),
    "supporting_observation": (
        "frame_id",
        "frame_timestamp",
        "object_type",
        "object_description",
        "activity",
        "location",
        "confidence",
    ),
}


@dataclass(frozen=True)
class GeminiResult:
    """A clear success, disabled, no-data, or error result for the UI."""

    status: AIStatus
    text: str = ""
    message: str = ""
    evidence: tuple[dict[str, Any], ...] = field(default_factory=tuple)


def select_relevant_fields(
    record: dict[str, Any], record_type: str
) -> dict[str, Any]:
    """Keep only the small set of fields needed for an analyst task."""
    allowed_fields = RECORD_FIELDS.get(record_type, ())
    return {
        "record_type": record_type,
        **{
            field: record[field]
            for field in allowed_fields
            if field in record and record[field] is not None
        },
    }


def fetch_event_observations(
    api_client: Any, events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Fetch observation descriptions linked to these events' source frame IDs."""
    observations_by_frame_id: dict[str, dict[str, Any]] = {}
    for event in events:
        source_frame_ids = set(event.get("source_frame_ids", []))
        for object_type in event.get("object_types", []):
            locations = event.get("locations", []) or [None]
            for location in locations:
                response = api_client.search_history(
                    object_type=object_type,
                    location=location,
                )
                for observation in response.get("results", []):
                    frame_id = observation.get("frame_id")
                    if frame_id in source_frame_ids:
                        observations_by_frame_id[frame_id] = (
                            select_relevant_fields(observation, "observation")
                        )
    return list(observations_by_frame_id.values())


class GeminiAnalyst:
    """Generate optional summaries without changing deterministic security alerts."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        client_factory: Callable[[str], Any] | None = None,
    ) -> None:
        """Read optional credentials and prepare a lazy SDK client factory."""
        self.api_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY")
        configured_model = model or os.getenv("GEMINI_MODEL", "")
        self.model = configured_model.strip() or DEFAULT_MODEL
        self._client_factory = client_factory
        self._client: Any | None = None
        self._service_status = (
            "Configured" if self.is_configured else "Not configured"
        )

    @property
    def is_configured(self) -> bool:
        """Return whether a non-empty Gemini API key is configured."""
        return bool(self.api_key and self.api_key.strip())

    @property
    def service_status(self) -> str:
        """Return the last known provider state without making a network request."""
        return self._service_status

    def _get_client(self) -> Any:
        """Create the Google Gen AI client only when a request is actually needed."""
        if self._client is None:
            if self._client_factory is not None:
                self._client = self._client_factory(self.api_key or "")
            else:
                from google import genai

                self._client = genai.Client(api_key=self.api_key)
        return self._client

    def _generate(self, task: str, records: list[dict[str, Any]]) -> GeminiResult:
        """Ask Gemini about a bounded set of retrieved records and report failures."""
        if not self.is_configured:
            self._service_status = "Not configured"
            return GeminiResult(
                status="disabled",
                message="Gemini is optional. Configure GEMINI_API_KEY in the local .env file to enable it.",
            )
        if not records:
            return GeminiResult(status="no_data", text=NO_DATA_MESSAGE)

        records = sorted(
            records,
            key=lambda record: str(
                record.get("timestamp", record.get("frame_timestamp", ""))
            ),
            reverse=True,
        )[:50]
        prompt = (
            "You are DroneGuard's security analyst. Use only the supplied JSON "
            "application records. These records are generated by rule-based "
            "analysis of simulated text descriptions, not visual inspection. "
            "Do not claim video verification, identity recognition, continuous "
            "presence, or facts not present in the records. Clearly distinguish "
            "recorded rule-based alerts from your interpretation. If the records "
            "do not answer the request, say that the available data does not "
            "answer it.\n\n"
            f"Task: {task}\n"
            "Retrieved records:\n"
            f"{json.dumps(records, ensure_ascii=True, separators=(',', ':'))}"
        )
        try:
            response = self._get_client().interactions.create(
                model=self.model,
                input=prompt,
                store=False,
            )
            text = getattr(response, "output_text", None)
            if not isinstance(text, str) or not text.strip():
                self._service_status = "Provider unavailable"
                logger.warning("Gemini returned no output text")
                return GeminiResult(
                    status="error",
                    message="Gemini did not return a text response. Please try again.",
                )
            self._service_status = "Connected"
            return GeminiResult(
                status="ok",
                text=text.strip(),
                evidence=tuple(records),
            )
        except Exception as error:
            self._service_status = self._classify_service_error(error)
            message = self._service_error_message(self._service_status, error)
            logger.warning("Gemini request failed: %s", message)
            return GeminiResult(
                status="error",
                message=message,
            )

    @staticmethod
    def _classify_service_error(error: Exception) -> str:
        """Classify a provider failure without exposing its raw message or credentials."""
        message = str(error).casefold()
        code = str(
            getattr(error, "status_code", None)
            or getattr(error, "code", "")
        ).casefold()
        if any(value in code or value in message for value in ("401", "403", "unauthorized", "api key", "authentication")):
            return "Authentication failed"
        if any(value in code or value in message for value in ("404", "model not found", "model unavailable", "unsupported model")):
            return "Model unavailable"
        if any(value in code or value in message for value in ("429", "rate limit", "resource_exhausted", "quota")):
            return "Rate limited"
        error_type = type(error).__name__.casefold()
        if any(
            value in code or value in message or value in error_type
            for value in (
                "500",
                "502",
                "503",
                "504",
                "service_unavailable",
                "service unavailable",
                "high demand",
                "temporarily unavailable",
                "timeout",
                "timed out",
            )
        ):
            return "Temporarily unavailable"
        return "Provider unavailable"

    @staticmethod
    def _service_error_message(status: str, error: Exception | None = None) -> str:
        """Give a safe next step for a classified provider error."""
        if status == "Temporarily unavailable" and error is not None:
            message = str(error).casefold()
            code = str(
                getattr(error, "status_code", None)
                or getattr(error, "code", "")
            ).casefold()
            if "high demand" in message:
                status_code = next(
                    (
                        value
                        for value in ("503", "500", "502", "504")
                        if value in code or value in message
                    ),
                    None,
                )
                reason = (
                    f"HTTP {status_code}/high demand"
                    if status_code
                    else "high demand"
                )
                return (
                    f"Gemini is temporarily unavailable ({reason}). "
                    "Try again later; no fallback model is used."
                )
            if "timeout" in message or "timed out" in message:
                return "The Gemini request timed out. Wait briefly and try again."
            if any(value in code or value in message for value in ("503", "service_unavailable", "service unavailable")):
                return (
                    "Gemini returned HTTP 503 and is temporarily unavailable. "
                    "Try again later; no fallback model is used."
                )
        messages = {
            "Authentication failed": "Gemini rejected the configured credentials. Check the local GEMINI_API_KEY.",
            "Model unavailable": "The configured Gemini model is unavailable to this API key. Choose a verified model in GEMINI_MODEL.",
            "Rate limited": "Gemini is rate limited or the configured quota is exhausted. Try again later.",
            "Temporarily unavailable": "Gemini is temporarily unavailable. Wait briefly and try again.",
            "Provider unavailable": "Gemini could not be reached. Check the provider service and network, then try again.",
        }
        return messages.get(status, "Gemini could not complete the request.")

    def summarize_incidents(
        self, events: list[dict[str, Any]], alerts: list[dict[str, Any]]
    ) -> GeminiResult:
        """Summarize supplied recent persisted events and alerts."""
        records = [
            select_relevant_fields(event, "security_event")
            for event in events
        ] + [
            select_relevant_fields(alert, "security_alert")
            for alert in alerts
        ]
        return self._generate(
            "Write a concise incident summary. Include recorded object types, "
            "locations, timestamps, and alert severities when supplied.",
            records,
        )

    def answer_question(
        self, question: str, relevant_records: list[dict[str, Any]]
    ) -> GeminiResult:
        """Answer a question using only the records retrieved for that question."""
        if not question.strip():
            return GeminiResult(status="error", message="Enter a question first.")
        records = [
            select_relevant_fields(record, record.get("record_type", "observation"))
            for record in relevant_records
        ]
        return self._generate(f"Answer this question: {question.strip()}", records)

    def explain_alert(
        self,
        alert: dict[str, Any],
        supporting_observations: list[dict[str, Any]],
    ) -> GeminiResult:
        """Explain an existing rule alert with its actual API-sourced evidence."""
        records = [
            select_relevant_fields(alert, "security_alert"),
            *[
                select_relevant_fields(observation, "supporting_observation")
                for observation in supporting_observations
            ],
        ]
        return self._generate(
            "Explain why this existing rule-based alert was generated. Refer only "
            "to its recorded reason and the supplied supporting observations. "
            "Do not validate or alter the alert.",
            records,
        )

    def generate_daily_report(
        self, events: list[dict[str, Any]], alerts: list[dict[str, Any]]
    ) -> GeminiResult:
        """Create a concise daily report from the persisted records supplied."""
        records = [
            select_relevant_fields(event, "security_event")
            for event in events
        ] + [
            select_relevant_fields(alert, "security_alert")
            for alert in alerts
        ]
        return self._generate(
            "Write a concise daily security report. Separate confirmed application "
            "records from AI-generated interpretation, and mention when no "
            "incidents were recorded.",
            records,
        )

    def test_connection(self) -> GeminiResult:
        """Make one minimal stateless request using the configured exact model."""
        return self._generate(
            "Reply with the single word OK to confirm this Gemini connection.",
            [{"record_type": "connection_test"}],
        )

    def close(self) -> None:
        """Close the SDK client if one was created."""
        if self._client is not None:
            close = getattr(self._client, "close", None)
            if callable(close):
                close()
            self._client = None


def retrieve_question_records(
    api_client: Any, question: str
) -> list[dict[str, Any]]:
    """Fetch only records matching simple object, place, alert, or date clues."""
    normalized_question = question.casefold()
    object_type: str | None = None
    if "truck" in normalized_question:
        object_type = "truck"
    elif "car" in normalized_question:
        object_type = "car"
    elif any(word in normalized_question for word in ("person", "people", "anyone")):
        object_type = "person"

    location: str | None = None
    if "main gate" in normalized_question:
        location = "main gate"
    elif "restricted zone" in normalized_question:
        location = "restricted zone"

    severity = "high" if "high-severity" in normalized_question or "high severity" in normalized_question else None
    alert_type: str | None = None
    if "restricted-zone" in normalized_question or "restricted zone" in normalized_question:
        alert_type = "restricted_zone_entry"
    elif "repeat" in normalized_question or "repeated" in normalized_question:
        alert_type = "repeated_vehicle_sighting"

    time_filters: dict[str, str] = {}
    if "today" in normalized_question:
        from datetime import datetime, time, timezone

        today = datetime.now(timezone.utc).date()
        time_filters["start_time"] = datetime.combine(
            today, time.min, tzinfo=timezone.utc
        ).isoformat()
        time_filters["end_time"] = datetime.now(timezone.utc).isoformat()

    records: list[dict[str, Any]] = []
    asks_about_alerts = any(
        word in normalized_question for word in ("alert", "incident", "security event")
    )
    asks_about_repeated_sightings = alert_type == "repeated_vehicle_sighting"
    asks_about_vehicles = (
        object_type is None
        and any(word in normalized_question for word in ("vehicle", "vehicles"))
    )
    if not asks_about_alerts and not asks_about_repeated_sightings:
        search_filters: dict[str, Any] = {
            **time_filters,
            **({"location": location} if location else {}),
        }
        if object_type:
            search_filters["object_type"] = object_type
        elif asks_about_vehicles:
            for vehicle_type in ("car", "truck"):
                response = api_client.search_history(
                    **search_filters, object_type=vehicle_type
                )
                records.extend(
                    {"record_type": "observation", **result}
                    for result in response.get("results", [])
                )
        else:
            response = api_client.search_history(**search_filters)
            records.extend(
                {"record_type": "observation", **result}
                for result in response.get("results", [])
            )

    event_object_types = (
        ("car", "truck")
        if asks_about_vehicles
        else ((object_type,) if object_type else (None,))
    )
    events_by_id: dict[str, dict[str, Any]] = {}
    for event_object_type in event_object_types:
        events = api_client.get_events(
            **time_filters,
            **({"event_type": alert_type} if alert_type else {}),
            **({"object_type": event_object_type} if event_object_type else {}),
            **({"location": location} if location else {}),
        )
        events_by_id.update(
            {
                event["event_id"]: event
                for event in events
                if isinstance(event.get("event_id"), str)
            }
        )
    events = list(events_by_id.values())
    alerts = api_client.get_alerts(
        **time_filters,
        **({"severity": severity} if severity else {}),
        **({"alert_type": alert_type} if alert_type else {}),
    )
    records.extend(
        select_relevant_fields(event, "security_event") for event in events
    )
    records.extend(
        select_relevant_fields(alert, "security_alert") for alert in alerts
    )

    if severity:
        records = [
            record
            for record in records
            if record.get("record_type") != "security_event"
            or str(record.get("severity", "")).casefold() == severity
        ]
    if asks_about_repeated_sightings:
        records.extend(fetch_event_observations(api_client, events))
    if object_type or location or asks_about_vehicles:
        matching_event_ids = set(events_by_id)
        records = [
            record
            for record in records
            if record.get("record_type") != "security_alert"
            or record.get("security_event_id") in matching_event_ids
        ]
    return records[-50:]
