"""SQLAlchemy engine, session factory, and schema initialization."""

import importlib
from pathlib import Path
from sqlite3 import Connection as SQLiteConnection

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.config import settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy models."""


def build_engine(database_url: str) -> Engine:
    """Create an engine and prepare SQLite storage when needed."""
    parsed_url = make_url(database_url)

    connect_args: dict[str, object] = {}
    if parsed_url.get_backend_name() == "sqlite":
        connect_args["check_same_thread"] = False
        database_path = parsed_url.database
        if database_path and database_path != ":memory:" and not database_path.startswith("file:"):
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(parsed_url, connect_args=connect_args)

    if parsed_url.get_backend_name() == "sqlite":

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(connection: SQLiteConnection, _: object) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


engine = build_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def create_tables(bind: Engine | None = None) -> None:
    """Create tables and add the small set of additive SQLite migrations."""
    importlib.import_module("backend.models")
    target_engine = bind or engine
    Base.metadata.create_all(bind=target_engine)
    if target_engine.dialect.name != "sqlite":
        return

    column_additions = {
        "frames": (
            ("session_id", "VARCHAR(64)"),
        ),
        "security_events": (
            ("session_id", "VARCHAR(64)"),
            ("tracking_id", "VARCHAR(200)"),
        ),
    }
    with target_engine.begin() as connection:
        table_names = set(inspect(connection).get_table_names())
        for table_name, columns in column_additions.items():
            if table_name not in table_names:
                continue
            existing_columns = {
                column["name"] for column in inspect(connection).get_columns(table_name)
            }
            for column_name, column_type in columns:
                if column_name not in existing_columns:
                    connection.execute(
                        text(
                            f"ALTER TABLE {table_name} "
                            f"ADD COLUMN {column_name} {column_type}"
                        )
                    )

        if "frames" in table_names:
            connection.execute(
                text("CREATE INDEX IF NOT EXISTS ix_frames_session_id ON frames(session_id)")
            )
        if "security_events" in table_names:
            connection.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS "
                    "ix_security_events_session_id ON security_events(session_id)"
                )
            )

        if "alerts" in table_names:
            duplicate_link = connection.execute(
                text(
                    "SELECT security_event_id FROM alerts "
                    "GROUP BY security_event_id HAVING COUNT(*) > 1 LIMIT 1"
                )
            ).first()
            if duplicate_link is not None:
                raise RuntimeError(
                    "Cannot add the alert/event uniqueness safeguard because "
                    "an event already has multiple alerts. Review the existing "
                    "records before applying this migration."
                )
            connection.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS "
                    "uq_alert_security_event_id ON alerts(security_event_id)"
                )
            )
