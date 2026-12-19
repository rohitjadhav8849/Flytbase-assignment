"""Validated request and response models for the FastAPI application."""

from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.agent import ContextualEvent
from backend.alert_engine import SecurityAlert
from backend.analyzer import FrameObservation
from backend.simulator import (
    SIMULATED_DRONE_ID,
    Scenario,
    SimulatedFrame,
)


class RootResponse(BaseModel):
    application_name: str
    version: str
    message: str


class HealthResponse(BaseModel):
    status: str
    database: str
    session_id: str


class SimulationStartRequest(BaseModel):
    scenario: Scenario
    interval_seconds: int = Field(default=5, gt=0)
    start_timestamp: datetime | None = Field(
        default=None,
        description="Optional timezone-aware UTC start time; defaults to the current UTC time.",
    )
    drone_id: str = Field(default=SIMULATED_DRONE_ID, min_length=1)

    @field_validator("start_timestamp")
    @classmethod
    def normalize_start_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("start_timestamp must include a timezone")
        return value.astimezone(timezone.utc) if value is not None else None

    @field_validator("drone_id")
    @classmethod
    def require_nonempty_drone_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("drone_id must not be empty")
        return value.strip()


class FrameProcessRequest(SimulatedFrame):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "drone_id": "drone-001",
                "frame_id": "manual-frame-001",
                "timestamp": "2026-03-01T12:00:00Z",
                "latitude": 37.421999,
                "longitude": -122.084057,
                "altitude_m": 30,
                "frame_description": "A person enters the restricted zone.",
                "drone_status": "active",
            }
        }
    )

    @field_validator("timestamp")
    @classmethod
    def require_timezone_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        return value.astimezone(timezone.utc)

    @field_validator("drone_id", "frame_id", "frame_description")
    @classmethod
    def require_nonempty_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("frame text fields must not be empty")
        if value.strip().casefold() == "string":
            raise ValueError("Replace the generic OpenAPI 'string' placeholder with a real value.")
        return value.strip()


class FrameProcessResponse(BaseModel):
    session_id: str
    frame_created: bool
    observation_created: bool
    observation: FrameObservation
    contextual_event: ContextualEvent | None
    alerts: list[SecurityAlert]


class SimulationStartResponse(BaseModel):
    session_id: str
    scenario: Scenario
    frame_count: int
    observation_count: int
    contextual_event_count: int
    alert_count: int
    alerts: list[SecurityAlert]
    frames: list[FrameProcessResponse]


class PersistedEventResponse(BaseModel):
    event_id: str
    session_id: str | None
    tracking_id: str | None
    event_type: str
    severity: str
    status: str
    timestamp: datetime
    summary: str
    observation_ids: list[str]
    source_frame_ids: list[str]
    object_types: list[str]
    locations: list[str]


class PersistedAlertResponse(BaseModel):
    alert_id: str
    alert_type: str
    severity: str
    status: str
    timestamp: datetime
    message: str
    security_event_id: str
    source_frame_ids: list[str]
    related_event: PersistedEventResponse


class PersistedSessionResponse(BaseModel):
    session_id: str | None
    frame_count: int
    first_frame_at: datetime | None
    last_frame_at: datetime | None
    is_active: bool


class HistoricalSearchResult(BaseModel):
    frame_id: str
    session_id: str | None
    drone_id: str
    frame_timestamp: datetime
    frame_description: str
    latitude: float | None
    longitude: float | None
    altitude_m: float | None
    drone_status: str | None
    observation_id: str
    object_type: str
    object_description: str
    activity: str
    location: str
    confidence: float


class HistoricalSearchResponse(BaseModel):
    count: int
    results: list[HistoricalSearchResult]


def normalize_response_datetime(value: datetime) -> datetime:
    """Make SQLite's timezone-naive timestamps explicit as UTC in responses."""
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value
