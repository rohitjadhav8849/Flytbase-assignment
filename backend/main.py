"""FastAPI application connecting simulation, analysis, alerts, and SQLite."""

import logging
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncGenerator, Callable, Generator

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from backend.alert_engine import SecurityAlert
from backend.analyzer import FrameObservation, analyze_frame
from backend.config import settings
from backend.database import SessionLocal, create_tables, engine
from backend.models import Alert, Drone, Frame, Observation, SecurityEvent, Telemetry
from backend.schemas import (
    FrameProcessRequest,
    FrameProcessResponse,
    HealthResponse,
    HistoricalSearchResponse,
    HistoricalSearchResult,
    PersistedAlertResponse,
    PersistedEventResponse,
    PersistedSessionResponse,
    RootResponse,
    SimulationStartRequest,
    SimulationStartResponse,
    normalize_response_datetime,
)
from backend.session_manager import SimulationSession, SimulationSessionManager
from backend.simulator import SimulatedFrame, generate_scenario

APPLICATION_NAME = "DroneGuard"
APPLICATION_VERSION = "0.5.0"
logger = logging.getLogger(__name__)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _database_timestamp(value: datetime) -> datetime:
    """Convert an aware query timestamp to SQLite's stored UTC-naive form."""
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _validate_time_range(
    start_time: datetime | None, end_time: datetime | None
) -> None:
    """Reject timezone-naive or reversed historical time filters."""
    for label, value in (("start_time", start_time), ("end_time", end_time)):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise HTTPException(
                status_code=422,
                detail=f"{label} must include a timezone, for example +00:00.",
            )
    if start_time is not None and end_time is not None and start_time > end_time:
        raise HTTPException(
            status_code=422, detail="start_time must be earlier than or equal to end_time."
        )


def _timestamps_match(stored: datetime, incoming: datetime) -> bool:
    """Compare database and request timestamps as UTC instants."""
    if stored.tzinfo is None or stored.utcoffset() is None:
        stored = stored.replace(tzinfo=timezone.utc)
    return stored.astimezone(timezone.utc) == incoming.astimezone(timezone.utc)


def _get_or_create_drone(db: Session, drone_id: str) -> Drone:
    """Find a drone record or register it before its first frame."""
    drone = db.get(Drone, drone_id)
    if drone is None:
        drone = Drone(id=drone_id, name=drone_id)
        db.add(drone)
        db.flush()
    return drone


def _get_or_create_frame_and_telemetry(
    db: Session, frame_input: SimulatedFrame, drone: Drone, session_id: str
) -> bool:
    """Persist one frame and its telemetry once, rejecting conflicting re-use."""
    frame = db.get(Frame, frame_input.frame_id)
    frame_was_created = frame is None
    if frame is None:
        frame = Frame(
            id=frame_input.frame_id,
            session_id=session_id,
            drone=drone,
            timestamp=frame_input.timestamp,
            description=frame_input.frame_description,
        )
        db.add(frame)
        db.flush()
    elif (
        frame.drone_id != frame_input.drone_id
        or not _timestamps_match(frame.timestamp, frame_input.timestamp)
        or frame.description != frame_input.frame_description
    ):
        raise HTTPException(
            status_code=409,
            detail=f"Frame ID '{frame_input.frame_id}' already exists with different data.",
        )

    telemetry = db.scalar(
        select(Telemetry).where(Telemetry.frame_id == frame_input.frame_id)
    )
    if telemetry is None:
        db.add(
            Telemetry(
                drone=drone,
                frame=frame,
                timestamp=frame_input.timestamp,
                latitude=frame_input.latitude,
                longitude=frame_input.longitude,
                altitude_m=frame_input.altitude_m,
                drone_status=frame_input.drone_status,
            )
        )
        db.flush()
    elif (
        telemetry.drone_id != frame_input.drone_id
        or not _timestamps_match(telemetry.timestamp, frame_input.timestamp)
        or telemetry.latitude != frame_input.latitude
        or telemetry.longitude != frame_input.longitude
        or telemetry.altitude_m != frame_input.altitude_m
        or telemetry.drone_status != frame_input.drone_status
    ):
        raise HTTPException(
            status_code=409,
            detail=f"Telemetry for frame '{frame_input.frame_id}' conflicts with saved data.",
        )
    return frame_was_created


def _get_or_create_observation(
    db: Session, frame_input: SimulatedFrame, observation: FrameObservation
) -> tuple[Observation, bool]:
    """Persist one analyzer observation per frame and reuse it on a replay."""
    saved_observation = db.scalar(
        select(Observation).where(Observation.frame_id == frame_input.frame_id)
    )
    if saved_observation is not None:
        return saved_observation, False

    saved_observation = Observation(
        frame_id=observation.frame_id,
        timestamp=observation.timestamp,
        object_type=observation.object_type,
        object_description=observation.object_description,
        activity=observation.activity,
        location=observation.location,
        confidence=observation.confidence,
    )
    db.add(saved_observation)
    db.flush()
    return saved_observation, True


def _save_alert_records(
    db: Session, alerts: list[SecurityAlert], session_id: str
) -> None:
    """Persist each alert once, using its stable ID as the event's unique key."""
    for alert in alerts:
        if db.get(Alert, alert.alert_id) is not None:
            continue

        source_frame_ids = set(alert.source_frame_ids)
        source_observations = db.scalars(
            select(Observation).where(Observation.frame_id.in_(source_frame_ids))
        ).all()
        found_frame_ids = {item.frame_id for item in source_observations}
        if found_frame_ids != source_frame_ids:
            missing_frames = sorted(source_frame_ids - found_frame_ids)
            raise HTTPException(
                status_code=409,
                detail=f"Cannot save alert; source observations are missing for {missing_frames}.",
            )

        security_event = db.get(SecurityEvent, alert.security_event_id)
        if security_event is None:
            security_event = SecurityEvent(
                id=alert.security_event_id,
                session_id=session_id,
                tracking_id=alert.tracking_id,
                timestamp=alert.timestamp,
                event_type=alert.alert_type,
                summary=alert.description,
                severity=alert.severity,
                status="open",
                observations=source_observations,
            )
            db.add(security_event)
            db.flush()
        else:
            existing_frame_ids = {
                observation.frame_id for observation in security_event.observations
            }
            if (
                security_event.session_id != session_id
                or security_event.tracking_id != alert.tracking_id
                or existing_frame_ids != source_frame_ids
            ):
                raise HTTPException(
                    status_code=409,
                    detail="The generated alert ID conflicts with a different saved security event.",
                )
        db.add(
            Alert(
                id=alert.alert_id,
                security_event=security_event,
                timestamp=alert.timestamp,
                severity=alert.severity,
                message=alert.description,
                status="new",
            )
        )
    db.flush()


def _process_frame(
    db: Session, frame_input: SimulatedFrame, session: SimulationSession
) -> FrameProcessResponse:
    """Run one frame through persistence, analysis, context, and alert rules."""
    drone = _get_or_create_drone(db, frame_input.drone_id)
    frame_was_created = _get_or_create_frame_and_telemetry(
        db, frame_input, drone, session.session_id
    )
    observation = analyze_frame(frame_input)
    _, observation_was_created = _get_or_create_observation(
        db, frame_input, observation
    )
    if not observation_was_created:
        return FrameProcessResponse(
            session_id=session.session_id,
            frame_created=frame_was_created,
            observation_created=False,
            observation=observation,
            contextual_event=None,
            alerts=[],
        )

    agent_update = session.agent.process_observation(observation)
    alerts = (
        session.alert_engine.evaluate_event(agent_update.contextual_event)
        if agent_update.contextual_event is not None
        else []
    )
    _save_alert_records(db, alerts, session.session_id)
    return FrameProcessResponse(
        session_id=session.session_id,
        frame_created=frame_was_created,
        observation_created=observation_was_created,
        observation=observation,
        contextual_event=agent_update.contextual_event,
        alerts=alerts,
    )


def _event_response(event: SecurityEvent) -> PersistedEventResponse:
    """Convert one database event and its observation links into an API response."""
    observations = event.observations
    return PersistedEventResponse(
        event_id=event.id,
        session_id=event.session_id,
        tracking_id=event.tracking_id,
        event_type=event.event_type,
        severity=event.severity,
        status=event.status,
        timestamp=normalize_response_datetime(event.timestamp),
        summary=event.summary,
        observation_ids=sorted(item.id for item in observations),
        source_frame_ids=sorted({item.frame_id for item in observations}),
        object_types=sorted({item.object_type for item in observations}),
        locations=sorted({item.location for item in observations}),
    )


def _alert_response(alert: Alert) -> PersistedAlertResponse:
    """Convert a saved alert and its linked event into an API response."""
    event = alert.security_event
    return PersistedAlertResponse(
        alert_id=alert.id,
        alert_type=event.event_type,
        severity=alert.severity,
        status=alert.status,
        timestamp=normalize_response_datetime(alert.timestamp),
        message=alert.message,
        security_event_id=event.id,
        source_frame_ids=sorted({item.frame_id for item in event.observations}),
        related_event=_event_response(event),
    )


def _search_result(
    frame: Frame, observation: Observation
) -> HistoricalSearchResult:
    """Build one historical search row from its frame, telemetry, and observation."""
    telemetry = frame.telemetry
    return HistoricalSearchResult(
        frame_id=frame.id,
        session_id=frame.session_id,
        drone_id=frame.drone_id,
        frame_timestamp=normalize_response_datetime(frame.timestamp),
        frame_description=frame.description,
        latitude=telemetry.latitude if telemetry else None,
        longitude=telemetry.longitude if telemetry else None,
        altitude_m=telemetry.altitude_m if telemetry else None,
        drone_status=telemetry.drone_status if telemetry else None,
        observation_id=observation.id,
        object_type=observation.object_type,
        object_description=observation.object_description,
        activity=observation.activity,
        location=observation.location,
        confidence=observation.confidence,
    )


def get_db_session(request: Request) -> Generator[Session, None, None]:
    """Provide one database session per request and always close it afterward."""
    session_factory = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def create_app(
    database_engine: Engine | None = None,
    clock: Callable[[], datetime] | None = None,
    api_key: str | None = None,
) -> FastAPI:
    """Create the application, optionally bound to an isolated test database."""
    app_engine = database_engine if database_engine is not None else engine
    configured_api_key = (
        settings.droneguard_api_key if api_key is None else api_key.strip() or None
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
        create_tables(bind=app_engine)
        yield

    application = FastAPI(
        title=APPLICATION_NAME,
        version=APPLICATION_VERSION,
        description="A text-simulation security analyst prototype. No visual detection is performed.",
        lifespan=lifespan,
    )
    application.state.database_engine = app_engine
    application.state.session_factory = (
        SessionLocal
        if app_engine is engine
        else sessionmaker(bind=app_engine, autoflush=False, expire_on_commit=False)
    )
    application.state.clock = clock or (lambda: datetime.now(timezone.utc))
    application.state.session_manager = SimulationSessionManager()

    def require_api_key(
        supplied_api_key: str | None = Depends(api_key_header),
    ) -> None:
        """Require the configured header outside unauthenticated local development."""
        if configured_api_key is None:
            if settings.environment == "production":
                raise HTTPException(
                    status_code=503,
                    detail="API authentication is not configured.",
                )
            return
        if supplied_api_key is None or not secrets.compare_digest(
            supplied_api_key.encode("utf-8"),
            configured_api_key.encode("utf-8"),
        ):
            raise HTTPException(
                status_code=401,
                detail="A valid API key is required.",
            )

    api_auth = [Depends(require_api_key)]

    @application.exception_handler(SQLAlchemyError)
    async def handle_database_error(
        _: Request, error: SQLAlchemyError
    ) -> JSONResponse:
        """Return a safe service-unavailable response for unhandled database failures."""
        logger.error("Unhandled database error: %s", type(error).__name__)
        return JSONResponse(
            status_code=503,
            content={
                "detail": "The database operation could not be completed because storage is unavailable."
            },
        )

    @application.get("/", response_model=RootResponse)
    def get_application_info() -> RootResponse:
        """Return the application name, version, and status message."""
        return RootResponse(
            application_name=APPLICATION_NAME,
            version=APPLICATION_VERSION,
            message="DroneGuard simulation analyst is ready.",
        )

    @application.get("/health", response_model=HealthResponse)
    def get_health(
        request: Request, db: Session = Depends(get_db_session)
    ) -> HealthResponse:
        """Check that the API and its configured database can respond."""
        try:
            db.execute(select(1))
        except SQLAlchemyError as error:
            logger.exception("Database health check failed")
            raise HTTPException(
                status_code=503, detail="The database health check failed."
            ) from error
        manager: SimulationSessionManager = request.app.state.session_manager
        return HealthResponse(
            status="ok", database="ok", session_id=manager.active_session_id
        )

    @application.get(
        "/api/sessions",
        response_model=list[PersistedSessionResponse],
        dependencies=api_auth,
    )
    def get_sessions(
        request: Request, db: Session = Depends(get_db_session)
    ) -> list[PersistedSessionResponse]:
        """List the active and persisted simulation sessions for timeline selection."""
        manager: SimulationSessionManager = request.app.state.session_manager
        rows = db.execute(
            select(
                Frame.session_id,
                func.count(Frame.id),
                func.min(Frame.timestamp),
                func.max(Frame.timestamp),
            ).group_by(Frame.session_id)
        ).all()
        sessions = {
            row.session_id: {
                "frame_count": row[1],
                "first_frame_at": row[2],
                "last_frame_at": row[3],
            }
            for row in rows
        }
        active_session_id = manager.active_session_id
        sessions.setdefault(
            active_session_id,
            {"frame_count": 0, "first_frame_at": None, "last_frame_at": None},
        )
        return [
            PersistedSessionResponse(
                session_id=session_id,
                frame_count=values["frame_count"],
                first_frame_at=(
                    normalize_response_datetime(values["first_frame_at"])
                    if values["first_frame_at"] is not None
                    else None
                ),
                last_frame_at=(
                    normalize_response_datetime(values["last_frame_at"])
                    if values["last_frame_at"] is not None
                    else None
                ),
                is_active=session_id == active_session_id,
            )
            for session_id, values in sorted(
                sessions.items(),
                key=lambda item: (
                    item[0] == active_session_id,
                    item[1]["last_frame_at"] or datetime.min,
                ),
                reverse=True,
            )
        ]

    @application.get(
        "/api/session",
        response_model=PersistedSessionResponse,
        dependencies=api_auth,
    )
    def get_current_session(
        request: Request, db: Session = Depends(get_db_session)
    ) -> PersistedSessionResponse:
        """Return the active in-memory session and its persisted frame summary."""
        manager: SimulationSessionManager = request.app.state.session_manager
        session_id = manager.active_session_id
        row = db.execute(
            select(
                func.count(Frame.id),
                func.min(Frame.timestamp),
                func.max(Frame.timestamp),
            ).where(Frame.session_id == session_id)
        ).one()
        return PersistedSessionResponse(
            session_id=session_id,
            frame_count=row[0],
            first_frame_at=(
                normalize_response_datetime(row[1]) if row[1] is not None else None
            ),
            last_frame_at=(
                normalize_response_datetime(row[2]) if row[2] is not None else None
            ),
            is_active=True,
        )

    @application.post(
        "/api/simulation/start",
        response_model=SimulationStartResponse,
        status_code=201,
        dependencies=api_auth,
    )
    def start_simulation(
        payload: SimulationStartRequest,
        request: Request,
        db: Session = Depends(get_db_session),
    ) -> SimulationStartResponse:
        """Start a fresh context and process every generated scenario frame."""
        manager: SimulationSessionManager = request.app.state.session_manager
        with manager.lock:
            candidate_session = manager.create_new_session()
            start_timestamp = payload.start_timestamp or request.app.state.clock()
            if start_timestamp.tzinfo is None or start_timestamp.utcoffset() is None:
                raise HTTPException(
                    status_code=500,
                    detail="The simulation clock must return a timezone-aware timestamp.",
                )
            frames = generate_scenario(
                payload.scenario,
                start_timestamp=start_timestamp.astimezone(timezone.utc),
                interval_seconds=payload.interval_seconds,
                drone_id=payload.drone_id,
                frame_id_namespace=candidate_session.session_id,
            )
            try:
                with db.begin():
                    results = [
                        _process_frame(db, frame, candidate_session)
                        for frame in frames
                    ]
            except IntegrityError as error:
                logger.exception("Simulation transaction failed due to a data conflict")
                raise HTTPException(
                    status_code=409,
                    detail="Simulation could not be saved because its records conflict with existing data.",
                ) from error
            except SQLAlchemyError as error:
                logger.exception("Simulation transaction failed")
                raise HTTPException(
                    status_code=500,
                    detail="Simulation could not be saved; no partial database changes were committed.",
                ) from error
            manager.activate_session(candidate_session)

        all_alerts = [alert for result in results for alert in result.alerts]
        return SimulationStartResponse(
            session_id=candidate_session.session_id,
            scenario=payload.scenario,
            frame_count=len(results),
            observation_count=len(results),
            contextual_event_count=sum(
                result.contextual_event is not None for result in results
            ),
            alert_count=len(all_alerts),
            alerts=all_alerts,
            frames=results,
        )

    @application.post(
        "/api/frames/process",
        response_model=FrameProcessResponse,
        dependencies=api_auth,
    )
    def process_one_frame(
        frame: FrameProcessRequest,
        request: Request,
        db: Session = Depends(get_db_session),
    ) -> FrameProcessResponse:
        """Process one submitted simulated frame in the active session."""
        manager: SimulationSessionManager = request.app.state.session_manager
        with manager.lock:
            candidate_session = manager.copy_active_session()
            try:
                with db.begin():
                    result = _process_frame(db, frame, candidate_session)
            except IntegrityError as error:
                logger.exception("Frame transaction failed due to a data conflict")
                raise HTTPException(
                    status_code=409,
                    detail="Frame could not be saved because its records conflict with existing data.",
                ) from error
            except SQLAlchemyError as error:
                logger.exception("Frame transaction failed")
                raise HTTPException(
                    status_code=500,
                    detail="Frame processing failed; no partial database changes were committed.",
                ) from error
            manager.activate_session(candidate_session)
        return result

    @application.get(
        "/api/events",
        response_model=list[PersistedEventResponse],
        dependencies=api_auth,
    )
    def get_events(
        event_type: str | None = None,
        object_type: str | None = None,
        location: str | None = None,
        session_id: str | None = None,
        start_time: datetime | None = Query(default=None),
        end_time: datetime | None = Query(default=None),
        db: Session = Depends(get_db_session),
    ) -> list[PersistedEventResponse]:
        """List saved alert-worthy events with optional source-observation filters."""
        _validate_time_range(start_time, end_time)
        statement = (
            select(SecurityEvent)
            .options(selectinload(SecurityEvent.observations))
            .order_by(SecurityEvent.timestamp.desc())
        )
        if object_type or location:
            statement = statement.join(SecurityEvent.observations)
        if event_type:
            statement = statement.where(SecurityEvent.event_type == event_type)
        if object_type:
            statement = statement.where(
                func.lower(Observation.object_type) == object_type.casefold()
            )
        if location:
            statement = statement.where(
                func.lower(Observation.location) == location.casefold()
            )
        if session_id is not None:
            statement = statement.where(
                SecurityEvent.session_id.is_(None)
                if session_id == "legacy"
                else SecurityEvent.session_id == session_id
            )
        if start_time:
            statement = statement.where(
                SecurityEvent.timestamp >= _database_timestamp(start_time)
            )
        if end_time:
            statement = statement.where(
                SecurityEvent.timestamp <= _database_timestamp(end_time)
            )
        events = db.scalars(statement).unique().all()
        return [_event_response(event) for event in events]

    @application.get(
        "/api/alerts",
        response_model=list[PersistedAlertResponse],
        dependencies=api_auth,
    )
    def get_alerts(
        severity: str | None = None,
        alert_type: str | None = None,
        status: str | None = None,
        session_id: str | None = None,
        start_time: datetime | None = Query(default=None),
        end_time: datetime | None = Query(default=None),
        db: Session = Depends(get_db_session),
    ) -> list[PersistedAlertResponse]:
        """List saved alerts with optional severity, type, status, and time filters."""
        _validate_time_range(start_time, end_time)
        statement = (
            select(Alert)
            .join(Alert.security_event)
            .options(
                selectinload(Alert.security_event).selectinload(
                    SecurityEvent.observations
                )
            )
            .order_by(Alert.timestamp.desc())
        )
        if severity:
            statement = statement.where(func.lower(Alert.severity) == severity.casefold())
        if alert_type:
            statement = statement.where(SecurityEvent.event_type == alert_type)
        if status:
            statement = statement.where(func.lower(Alert.status) == status.casefold())
        if session_id is not None:
            statement = statement.where(
                SecurityEvent.session_id.is_(None)
                if session_id == "legacy"
                else SecurityEvent.session_id == session_id
            )
        if start_time:
            statement = statement.where(Alert.timestamp >= _database_timestamp(start_time))
        if end_time:
            statement = statement.where(Alert.timestamp <= _database_timestamp(end_time))
        alerts = db.scalars(statement).unique().all()
        return [_alert_response(alert) for alert in alerts]

    @application.get(
        "/api/search",
        response_model=HistoricalSearchResponse,
        dependencies=api_auth,
    )
    def search_history(
        object_type: str | None = None,
        object_description: str | None = None,
        location: str | None = None,
        session_id: str | None = None,
        start_time: datetime | None = Query(default=None),
        end_time: datetime | None = Query(default=None),
        db: Session = Depends(get_db_session),
    ) -> HistoricalSearchResponse:
        """Search saved frames and their observations using text and time filters."""
        _validate_time_range(start_time, end_time)
        statement = (
            select(Frame, Observation)
            .join(Frame.observations)
            .options(selectinload(Frame.telemetry))
            .order_by(Frame.timestamp, Frame.id, Observation.id)
        )
        if object_type:
            statement = statement.where(
                func.lower(Observation.object_type) == object_type.casefold()
            )
        if object_description:
            description_filter = f"%{object_description}%"
            statement = statement.where(
                Observation.object_description.ilike(description_filter)
                | Frame.description.ilike(description_filter)
            )
        if location:
            statement = statement.where(
                func.lower(Observation.location).contains(location.casefold())
            )
        if session_id is not None:
            statement = statement.where(
                Frame.session_id.is_(None)
                if session_id == "legacy"
                else Frame.session_id == session_id
            )
        if start_time:
            statement = statement.where(
                Frame.timestamp >= _database_timestamp(start_time)
            )
        if end_time:
            statement = statement.where(
                Frame.timestamp <= _database_timestamp(end_time)
            )

        matches = db.execute(statement).all()
        results = [_search_result(frame, observation) for frame, observation in matches]
        return HistoricalSearchResponse(count=len(results), results=results)

    return application


app = create_app()
