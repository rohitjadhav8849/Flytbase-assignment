"""Remembers information across multiple frames."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from backend.analyzer import Activity, FrameObservation


class ContextualEvent(BaseModel):
    """Context accumulated for a possible future alert decision."""

    event_type: Literal[
        "person_presence", "vehicle_sighting", "repeated_vehicle_sighting"
    ]
    tracking_id: str
    object_type: str
    activity: Activity = "unknown"
    location: str
    first_seen_at: datetime
    last_seen_at: datetime
    duration_seconds: float
    sighting_count: int
    source_frame_ids: list[str]
    summary: str


class AgentUpdate(BaseModel):
    """The result of adding one observation to the agent's memory."""

    model_config = ConfigDict(frozen=True)

    observation: FrameObservation
    tracking_id: str | None
    sighting_count: int
    duration_seconds: float
    contextual_event: ContextualEvent | None


@dataclass
class _ObjectHistory:
    tracking_id: str
    object_type: str
    location: str
    first_seen_at: datetime
    last_seen_at: datetime
    source_frame_ids: list[str] = field(default_factory=list)


class SecurityAgent:
    """Keep per-day object context without claiming real-world identification."""

    def __init__(self) -> None:
        """Start with an empty set of remembered object sightings."""
        self._object_history: dict[str, _ObjectHistory] = {}

    def process_observation(self, observation: FrameObservation) -> AgentUpdate:
        """Remember an observation and return its updated contextual information."""
        if observation.object_id is None:
            return AgentUpdate(
                observation=observation,
                tracking_id=None,
                sighting_count=0,
                duration_seconds=0.0,
                contextual_event=None,
            )

        day = observation.timestamp.date().isoformat()
        tracking_id = f"{day}:{observation.drone_id}:{observation.object_id}"
        history = self._object_history.get(tracking_id)

        if history is None:
            history = _ObjectHistory(
                tracking_id=tracking_id,
                object_type=observation.object_type,
                location=observation.location,
                first_seen_at=observation.timestamp,
                last_seen_at=observation.timestamp,
                source_frame_ids=[observation.frame_id],
            )
            self._object_history[tracking_id] = history
        elif observation.frame_id not in history.source_frame_ids:
            if observation.timestamp < history.first_seen_at:
                history.first_seen_at = observation.timestamp
            if observation.timestamp >= history.last_seen_at:
                history.last_seen_at = observation.timestamp
                history.location = observation.location
            history.source_frame_ids.append(observation.frame_id)

        duration_seconds = (
            history.last_seen_at - history.first_seen_at
        ).total_seconds()
        sighting_count = len(history.source_frame_ids)

        if observation.object_type == "person":
            event_type: Literal[
                "person_presence", "vehicle_sighting", "repeated_vehicle_sighting"
            ] = "person_presence"
            summary = (
                f"Person presence at {history.location} was observed in "
                f"{sighting_count} frame(s) over {duration_seconds:.1f} seconds."
            )
        elif sighting_count > 1:
            event_type = "repeated_vehicle_sighting"
            summary = (
                f"The same {history.object_type} correlation key was seen "
                f"{sighting_count} times over {duration_seconds:.1f} seconds."
            )
        else:
            event_type = "vehicle_sighting"
            summary = (
                f"A {history.object_type} was observed near {history.location}."
            )

        contextual_event = ContextualEvent(
            event_type=event_type,
            tracking_id=tracking_id,
            object_type=history.object_type,
            activity=observation.activity,
            location=history.location,
            first_seen_at=history.first_seen_at,
            last_seen_at=history.last_seen_at,
            duration_seconds=duration_seconds,
            sighting_count=sighting_count,
            source_frame_ids=history.source_frame_ids.copy(),
            summary=summary,
        )
        return AgentUpdate(
            observation=observation,
            tracking_id=tracking_id,
            sighting_count=sighting_count,
            duration_seconds=duration_seconds,
            contextual_event=contextual_event,
        )

    def clear_context(self) -> None:
        """Forget all observations held in this agent instance."""
        self._object_history.clear()
