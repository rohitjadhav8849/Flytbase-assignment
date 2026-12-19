"""Manage the in-memory agent and alert engine for the active simulation."""

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4

from backend.agent import SecurityAgent
from backend.alert_engine import AlertEngine


@dataclass
class SimulationSession:
    """The in-memory state belonging to one simulation run."""

    session_id: str
    started_at: datetime
    agent: SecurityAgent
    alert_engine: AlertEngine


class SimulationSessionManager:
    """Keep one active simulation context and safely stage updates to it."""

    def __init__(self) -> None:
        """Create a fresh context and a lock for serialized API updates."""
        self.lock = RLock()
        self._active_session = self.create_new_session()

    def create_new_session(self) -> SimulationSession:
        """Build a clean agent and alert engine without activating them yet."""
        session_id = str(uuid4())
        return SimulationSession(
            session_id=session_id,
            started_at=datetime.now(timezone.utc),
            agent=SecurityAgent(),
            alert_engine=AlertEngine(session_id=session_id),
        )

    def copy_active_session(self) -> SimulationSession:
        """Copy the active context so failed database work can be discarded."""
        return deepcopy(self._active_session)

    def activate_session(self, session: SimulationSession) -> None:
        """Make a successfully processed session the active context."""
        self._active_session = session

    @property
    def active_session_id(self) -> str:
        """Return the ID of the current in-memory session."""
        return self._active_session.session_id
