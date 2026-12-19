"""Deterministic simulated frame and telemetry inputs for development."""

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_START_TIMESTAMP: Final[datetime] = datetime(
    2025, 1, 1, 12, 0, tzinfo=timezone.utc
)
SIMULATED_DRONE_ID: Final[str] = "drone-001"


class Scenario(str, Enum):
    """Supported repeatable security-monitoring scenarios."""

    BLUE_TRUCK_ENTERING = "blue_truck_entering"
    PERSON_NEAR_MAIN_GATE = "person_near_main_gate"
    PERSON_LINGERING_AT_GATE = "person_lingering_at_gate"
    REPEATED_VEHICLE = "repeated_vehicle"
    RESTRICTED_ZONE_ENTRY = "restricted_zone_entry"
    NORMAL_ACTIVITY = "normal_activity"


class SimulatedFrame(BaseModel):
    """Validated frame description and telemetry emitted by the simulator."""

    model_config = ConfigDict(frozen=True)

    drone_id: str = Field(min_length=1, examples=["drone-001"])
    frame_id: str = Field(min_length=1, examples=["manual-frame-001"])
    timestamp: datetime = Field(examples=["2026-03-01T12:00:00Z"])
    latitude: float = Field(ge=-90, le=90, examples=[37.421999])
    longitude: float = Field(ge=-180, le=180, examples=[-122.084057])
    altitude_m: float = Field(ge=0, examples=[30.0])
    frame_description: str = Field(
        min_length=1,
        examples=["A person enters the restricted zone."],
    )
    drone_status: Literal["active", "idle", "returning"]


_SCENARIO_DESCRIPTIONS: Final[dict[Scenario, tuple[str, ...]]] = {
    Scenario.BLUE_TRUCK_ENTERING: (
        "A blue truck approaches the property entrance from the public road.",
        "A blue truck crosses the main gate and enters the property driveway.",
        "The blue truck continues along the inner driveway toward the warehouse.",
    ),
    Scenario.PERSON_NEAR_MAIN_GATE: (
        "A person stands beside the main gate on the property boundary.",
    ),
    Scenario.PERSON_LINGERING_AT_GATE: (
        "A person remains beside the main gate on the property boundary.",
        "The same person is still standing beside the main gate.",
        "The person continues to remain near the main gate without entering.",
        "The same person remains at the main gate several moments later.",
    ),
    Scenario.REPEATED_VEHICLE: (
        "A red SUV passes the property entrance on the public road.",
        "The same red SUV is seen again passing the property entrance.",
        "The red SUV appears once more near the property entrance.",
        "The same red SUV passes the property entrance again.",
    ),
    Scenario.RESTRICTED_ZONE_ENTRY: (
        "A person enters the restricted zone.",
    ),
    Scenario.NORMAL_ACTIVITY: (
        "Routine monitoring view of the empty property entrance and clear driveway.",
        "A groundskeeper walks along the marked interior path during routine activity.",
        "Birds are visible on the lawn during routine monitoring.",
    ),
}


def generate_scenario(
    scenario: Scenario | str,
    *,
    start_timestamp: datetime = DEFAULT_START_TIMESTAMP,
    interval_seconds: int = 5,
    drone_id: str = SIMULATED_DRONE_ID,
    frame_id_namespace: str | None = None,
) -> list[SimulatedFrame]:
    """Generate a repeatable scenario sequence with optional run-specific frame IDs."""
    try:
        selected_scenario = Scenario(scenario)
    except ValueError as error:
        choices = ", ".join(item.value for item in Scenario)
        raise ValueError(f"Unknown scenario {scenario!r}. Choose one of: {choices}") from error

    if start_timestamp.tzinfo is None or start_timestamp.utcoffset() is None:
        raise ValueError("start_timestamp must be timezone-aware")
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be greater than zero")
    if not drone_id.strip():
        raise ValueError("drone_id must not be empty")

    descriptions = _SCENARIO_DESCRIPTIONS[selected_scenario]
    normalized_start = start_timestamp.astimezone(timezone.utc)
    frame_prefix = selected_scenario.value
    if frame_id_namespace:
        frame_prefix = f"{frame_prefix}-{frame_id_namespace}"

    return [
        SimulatedFrame(
            drone_id=drone_id,
            frame_id=f"{frame_prefix}-{index:03d}",
            timestamp=normalized_start + timedelta(seconds=index * interval_seconds),
            latitude=37.421999 + index * 0.00001,
            longitude=-122.084057 - index * 0.00001,
            altitude_m=30.0,
            frame_description=description,
            drone_status="active",
        )
        for index, description in enumerate(descriptions)
    ]
