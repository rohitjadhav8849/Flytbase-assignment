"""Database entities for drone inputs and security findings."""

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    String,
    Table,
    Text,
    Column,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


security_event_observations = Table(
    "security_event_observations",
    Base.metadata,
    Column(
        "security_event_id",
        ForeignKey("security_events.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "observation_id",
        ForeignKey("observations.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class Drone(Base):
    """A monitored drone."""

    __tablename__ = "drones"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    frames: Mapped[list["Frame"]] = relationship(
        back_populates="drone", cascade="all, delete-orphan"
    )
    telemetry: Mapped[list["Telemetry"]] = relationship(
        back_populates="drone", cascade="all, delete-orphan"
    )


class Frame(Base):
    """A simulated or captured frame and its descriptive input."""

    __tablename__ = "frames"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    drone_id: Mapped[str] = mapped_column(
        ForeignKey("drones.id", ondelete="CASCADE"), nullable=False, index=True
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    drone: Mapped["Drone"] = relationship(back_populates="frames")
    telemetry: Mapped["Telemetry | None"] = relationship(
        back_populates="frame", cascade="all, delete-orphan", uselist=False
    )
    observations: Mapped[list["Observation"]] = relationship(
        back_populates="frame", cascade="all, delete-orphan"
    )


class Telemetry(Base):
    """Position and operational state associated with a frame."""

    __tablename__ = "telemetry"
    __table_args__ = (
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_telemetry_latitude"),
        CheckConstraint(
            "longitude >= -180 AND longitude <= 180", name="ck_telemetry_longitude"
        ),
        CheckConstraint("altitude_m >= 0", name="ck_telemetry_altitude"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    drone_id: Mapped[str] = mapped_column(
        ForeignKey("drones.id", ondelete="CASCADE"), nullable=False, index=True
    )
    frame_id: Mapped[str] = mapped_column(
        ForeignKey("frames.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    altitude_m: Mapped[float] = mapped_column(Float, nullable=False)
    drone_status: Mapped[str] = mapped_column(String(40), nullable=False)

    drone: Mapped["Drone"] = relationship(back_populates="telemetry")
    frame: Mapped["Frame"] = relationship(back_populates="telemetry")


class Observation(Base):
    """A structured object/activity finding derived from a frame."""

    __tablename__ = "observations"
    __table_args__ = (
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name="ck_observation_confidence"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    frame_id: Mapped[str] = mapped_column(
        ForeignKey("frames.id", ondelete="CASCADE"), nullable=False, index=True
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    object_type: Mapped[str] = mapped_column(String(80), nullable=False)
    object_description: Mapped[str] = mapped_column(Text, nullable=False)
    activity: Mapped[str] = mapped_column(String(120), nullable=False)
    location: Mapped[str] = mapped_column(String(200), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)

    frame: Mapped["Frame"] = relationship(back_populates="observations")
    security_events: Mapped[list["SecurityEvent"]] = relationship(
        secondary=security_event_observations, back_populates="observations"
    )


class SecurityEvent(Base):
    """A contextual security event that may summarize multiple observations."""

    __tablename__ = "security_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    tracking_id: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="open")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    observations: Mapped[list["Observation"]] = relationship(
        secondary=security_event_observations, back_populates="security_events"
    )
    alerts: Mapped[list["Alert"]] = relationship(
        back_populates="security_event", cascade="all, delete-orphan"
    )


class Alert(Base):
    """A notification raised for a security event."""

    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    security_event_id: Mapped[str] = mapped_column(
        ForeignKey("security_events.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    severity: Mapped[str] = mapped_column(String(30), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="new")

    security_event: Mapped["SecurityEvent"] = relationship(back_populates="alerts")
