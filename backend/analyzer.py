"""Rule-based interpretation of simulated frame descriptions."""

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.simulator import SimulatedFrame

ObjectType = Literal["person", "car", "truck", "unknown"]
Activity = Literal["entering", "leaving", "standing", "moving", "present", "unknown"]


class FrameObservation(BaseModel):
    """Structured rule-based finding from one simulated frame."""

    model_config = ConfigDict(frozen=True)

    drone_id: str
    frame_id: str
    timestamp: datetime
    latitude: float
    longitude: float
    altitude_m: float
    drone_status: Literal["active", "idle", "returning"]
    object_type: ObjectType
    object_description: str
    activity: Activity
    location: str
    confidence: float = Field(ge=0, le=1)
    object_id: str | None = None


def analyze_frame(frame: SimulatedFrame) -> FrameObservation:
    """Turn a simulated description and its bundled telemetry into one observation."""
    description = frame.frame_description.strip()
    text = description.lower()

    if re.search(r"\btruck\b", text):
        object_type: ObjectType = "truck"
    elif re.search(r"\b(person|man|woman|pedestrian|groundskeeper)\b", text):
        object_type = "person"
    elif re.search(r"\b(car|suv|vehicle|sedan|van)\b", text):
        object_type = "car"
    else:
        object_type = "unknown"

    if re.search(r"\b(without|not)\s+(?:ever\s+)?entering\b", text):
        activity: Activity = "standing"
    elif re.search(r"\b(enter(?:s|ing)?|cross(?:es|ing)?)\b", text):
        activity = "entering"
    elif re.search(r"\b(leav(?:e|es|ing)|left|exit(?:s|ing)?)\b", text):
        activity = "leaving"
    elif re.search(r"\b(stand(?:s|ing)?|remain(?:s|ing)?|stay(?:s|ing)?|wait(?:s|ing)?)\b", text):
        activity = "standing"
    elif re.search(
        r"\b(approach(?:es|ing)?|pass(?:es|ing)?|walk(?:s|ing)?|"
        r"driv(?:e|es|ing)|mov(?:e|es|ing)|continu(?:e|es|ing)|appear(?:s|ing))\b",
        text,
    ):
        activity = "moving"
    elif object_type == "unknown":
        activity = "unknown"
    else:
        activity = "present"

    if "main gate" in text:
        location = "main gate"
    elif "parking area" in text or "parking lot" in text:
        location = "parking area"
    elif "restricted zone" in text:
        location = "restricted zone"
    elif "property entrance" in text or "entrance" in text:
        location = "property entrance"
    elif "driveway" in text:
        location = "driveway"
    elif "property boundary" in text:
        location = "property boundary"
    elif "public road" in text:
        location = "public road"
    elif "warehouse" in text:
        location = "warehouse"
    elif "interior path" in text:
        location = "interior path"
    elif "lawn" in text:
        location = "lawn"
    else:
        location = "unknown"

    object_id: str | None = None
    if object_type == "person":
        location_key = re.sub(r"[^a-z0-9]+", "_", location).strip("_")
        object_id = f"person@{location_key}"
    elif object_type in ("car", "truck"):
        color_match = re.search(
            r"\b(blue|red|black|white|gray|grey|green|yellow|silver)\b", text
        )
        color = color_match.group(1) if color_match else "unmarked"
        vehicle_shape = "suv" if re.search(r"\bsuv\b", text) else object_type
        object_id = f"{object_type}:{color}:{vehicle_shape}"

    return FrameObservation(
        drone_id=frame.drone_id,
        frame_id=frame.frame_id,
        timestamp=frame.timestamp,
        latitude=frame.latitude,
        longitude=frame.longitude,
        altitude_m=frame.altitude_m,
        drone_status=frame.drone_status,
        object_type=object_type,
        object_description=description,
        activity=activity,
        location=location,
        confidence=0.85 if object_type != "unknown" else 0.2,
        object_id=object_id,
    )
