"""Deterministic security rules that turn agent context into alerts."""

from datetime import datetime
from typing import Literal
from uuid import NAMESPACE_URL, uuid4, uuid5

from pydantic import BaseModel, ConfigDict

from backend.agent import ContextualEvent

AlertType = Literal[
    "person_loitering", "restricted_zone_entry", "repeated_vehicle_sighting"
]
AlertSeverity = Literal["low", "medium", "high", "critical"]


class SecurityAlert(BaseModel):
    """A rule-based alert prepared for future delivery or persistence."""

    model_config = ConfigDict(frozen=True)

    alert_id: str
    security_event_id: str
    alert_type: AlertType
    severity: AlertSeverity
    tracking_id: str
    object_type: str
    location: str
    timestamp: datetime
    description: str
    source_frame_ids: list[str]


class AlertEngine:
    """Evaluate agent context and prevent duplicate alerts within a session."""

    def __init__(
        self,
        loitering_threshold_seconds: float = 120.0,
        monitored_locations: set[str] | None = None,
        restricted_locations: set[str] | None = None,
        session_id: str | None = None,
    ) -> None:
        """Set rule options and start an empty alert-deduplication session."""
        if loitering_threshold_seconds < 0:
            raise ValueError("loitering_threshold_seconds must not be negative")

        self.loitering_threshold_seconds = loitering_threshold_seconds
        self.monitored_locations = {
            location.strip().casefold()
            for location in (
                monitored_locations if monitored_locations is not None else {"main gate"}
            )
        }
        self.restricted_locations = {
            location.strip().casefold()
            for location in (
                restricted_locations
                if restricted_locations is not None
                else {"restricted zone"}
            )
        }
        self.session_id = session_id or str(uuid4())
        self._sent_alert_keys: set[tuple[str, str, str]] = set()

    def evaluate_event(self, event: ContextualEvent) -> list[SecurityAlert]:
        """Return any new alerts that apply to one agent contextual event."""
        possible_alerts = [
            self._check_person_loitering(event),
            self._check_restricted_zone_entry(event),
            self._check_repeated_vehicle_sighting(event),
        ]
        return [alert for alert in possible_alerts if alert is not None]

    def _check_person_loitering(
        self, event: ContextualEvent
    ) -> SecurityAlert | None:
        """Create a medium alert for a person observed over the loitering threshold."""
        location = event.location.strip().casefold()
        has_multiple_frames = (
            event.sighting_count > 1 and len(set(event.source_frame_ids)) > 1
        )
        if (
            event.object_type != "person"
            or location not in self.monitored_locations
            or not has_multiple_frames
            or event.duration_seconds <= self.loitering_threshold_seconds
        ):
            return None

        description = (
            f"Person presence at {event.location} was observed across "
            f"{event.sighting_count} distinct frames spanning "
            f"{event.duration_seconds:.1f} seconds. This duration is the span "
            "between observations, not proof of uninterrupted presence."
        )
        return self._make_alert(
            event=event,
            alert_type="person_loitering",
            severity="medium",
            description=description,
        )

    def _check_restricted_zone_entry(
        self, event: ContextualEvent
    ) -> SecurityAlert | None:
        """Create a high alert for an allowed object entering or inside a restricted area."""
        location = event.location.strip().casefold()
        allowed_objects = {"person", "car", "truck", "vehicle"}
        activities_inside_zone = {"entering", "present", "standing", "moving"}
        if (
            event.object_type not in allowed_objects
            or location not in self.restricted_locations
            or event.activity not in activities_inside_zone
        ):
            return None

        description = (
            f"A {event.object_type} was observed in {event.location} "
            f"with activity '{event.activity}'."
        )
        return self._make_alert(
            event=event,
            alert_type="restricted_zone_entry",
            severity="high",
            description=description,
        )

    def _check_repeated_vehicle_sighting(
        self, event: ContextualEvent
    ) -> SecurityAlert | None:
        """Create a low alert when the agent reports multiple vehicle sightings."""
        vehicle_types = {"car", "truck", "vehicle"}
        has_multiple_frames = (
            event.sighting_count > 1 and len(set(event.source_frame_ids)) > 1
        )
        if (
            event.event_type != "repeated_vehicle_sighting"
            or event.object_type not in vehicle_types
            or not has_multiple_frames
        ):
            return None

        description = (
            f"A {event.object_type} correlation key was sighted "
            f"{event.sighting_count} times near {event.location}."
        )
        return self._make_alert(
            event=event,
            alert_type="repeated_vehicle_sighting",
            severity="low",
            description=description,
        )

    def _make_alert(
        self,
        event: ContextualEvent,
        alert_type: AlertType,
        severity: AlertSeverity,
        description: str,
    ) -> SecurityAlert | None:
        """Build an alert once per tracking ID, alert type, and engine session."""
        deduplication_key = (self.session_id, event.tracking_id, alert_type)
        if deduplication_key in self._sent_alert_keys:
            return None

        self._sent_alert_keys.add(deduplication_key)
        alert_identity = (
            f"droneguard:{self.session_id}:{event.tracking_id}:{alert_type}:"
            f"{','.join(sorted(set(event.source_frame_ids)))}"
        )
        alert_id = str(uuid5(NAMESPACE_URL, alert_identity))
        return SecurityAlert(
            alert_id=alert_id,
            security_event_id=alert_id,
            alert_type=alert_type,
            severity=severity,
            tracking_id=event.tracking_id,
            object_type=event.object_type,
            location=event.location,
            timestamp=event.last_seen_at,
            description=description,
            source_frame_ids=event.source_frame_ids.copy(),
        )

    def reset(self, session_id: str | None = None) -> None:
        """Clear deduplication memory and begin a fresh session."""
        self._sent_alert_keys.clear()
        self.session_id = session_id or str(uuid4())
