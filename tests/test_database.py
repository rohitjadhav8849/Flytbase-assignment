from datetime import datetime, timezone

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.database import Base, create_tables
from backend.models import Alert, Drone, Frame, Observation, SecurityEvent, Telemetry


def test_frame_telemetry_association_persists() -> None:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    try:
        create_tables(engine)
        timestamp = datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc)

        with Session(engine) as session:
            drone = Drone(id="drone-test", name="Test Drone")
            frame = Frame(
                id="frame-test",
                drone=drone,
                timestamp=timestamp,
                description="A test frame.",
            )
            telemetry = Telemetry(
                drone=drone,
                frame=frame,
                timestamp=timestamp,
                latitude=37.4,
                longitude=-122.0,
                altitude_m=30.0,
                drone_status="active",
            )
            observation = Observation(
                frame=frame,
                timestamp=timestamp,
                object_type="vehicle",
                object_description="A blue truck at the gate.",
                activity="entering",
                location="main gate",
                confidence=0.9,
            )
            security_event = SecurityEvent(
                timestamp=timestamp,
                event_type="vehicle_entry",
                summary="A vehicle entered through the main gate.",
                severity="medium",
                observations=[observation],
            )
            alert = Alert(
                security_event=security_event,
                severity="medium",
                message="Vehicle entry observed.",
            )
            session.add_all([drone, frame, telemetry, observation, security_event, alert])
            session.commit()

        with Session(engine) as session:
            persisted_frame = session.scalar(
                select(Frame).where(Frame.id == "frame-test")
            )
            assert persisted_frame is not None
            assert persisted_frame.drone.id == "drone-test"
            assert persisted_frame.telemetry is not None
            assert persisted_frame.telemetry.latitude == 37.4
            assert persisted_frame.telemetry.drone_status == "active"
            assert session.scalar(select(Telemetry).where(Telemetry.frame_id == "frame-test"))

            persisted_observation = session.scalar(
                select(Observation).where(Observation.frame_id == "frame-test")
            )
            assert persisted_observation is not None
            assert persisted_observation.security_events[0].event_type == "vehicle_entry"
            persisted_event = session.scalar(select(SecurityEvent))
            assert persisted_event is not None
            assert persisted_event.alerts[0].message == "Vehicle entry observed."

        assert {"security_events", "alerts", "observations"} <= set(Base.metadata.tables)
    finally:
        engine.dispose()


def test_existing_sqlite_schema_gets_only_additive_integrity_columns() -> None:
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE frames (id VARCHAR(100) PRIMARY KEY, "
                    "drone_id VARCHAR(64) NOT NULL, timestamp DATETIME NOT NULL, "
                    "description TEXT NOT NULL, created_at DATETIME NOT NULL)"
                )
            )
            connection.execute(
                text(
                    "CREATE TABLE security_events (id VARCHAR(36) PRIMARY KEY, "
                    "timestamp DATETIME NOT NULL, event_type VARCHAR(80) NOT NULL, "
                    "summary TEXT NOT NULL, severity VARCHAR(30) NOT NULL, "
                    "status VARCHAR(30) NOT NULL, created_at DATETIME NOT NULL)"
                )
            )
            connection.execute(
                text(
                    "CREATE TABLE alerts (id VARCHAR(36) PRIMARY KEY, "
                    "security_event_id VARCHAR(36) NOT NULL, timestamp DATETIME NOT NULL, "
                    "severity VARCHAR(30) NOT NULL, message TEXT NOT NULL, "
                    "status VARCHAR(30) NOT NULL)"
                )
            )

        create_tables(engine)

        frame_columns = {
            column["name"] for column in inspect(engine).get_columns("frames")
        }
        event_columns = {
            column["name"]
            for column in inspect(engine).get_columns("security_events")
        }
        alert_indexes = inspect(engine).get_indexes("alerts")
        assert "session_id" in frame_columns
        assert {"session_id", "tracking_id"} <= event_columns
        assert any(
            index["name"] == "uq_alert_security_event_id" and index["unique"]
            for index in alert_indexes
        )
    finally:
        engine.dispose()
