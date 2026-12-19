"""Application settings loaded from environment variables and an optional .env file."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    """Configuration values needed by the current application foundation."""

    database_url: str = field(repr=False)
    log_level: str
    gemini_api_key: str | None = field(repr=False)
    environment: str
    droneguard_api_key: str | None = field(repr=False)


def get_settings() -> Settings:
    """Build settings from the current process environment."""
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    environment = os.getenv("DRONEGUARD_ENV", "development").strip().casefold()
    if environment not in {"development", "production"}:
        raise ValueError("DRONEGUARD_ENV must be 'development' or 'production'.")

    api_key = os.getenv("DRONEGUARD_API_KEY", "").strip() or None
    database_url = os.getenv("DATABASE_URL", "sqlite:///./data/droneguard.db").strip()
    if environment == "production":
        if api_key is None or len(api_key) < 32:
            raise ValueError(
                "Production requires a DRONEGUARD_API_KEY of at least 32 characters."
            )
        try:
            parsed_database_url = make_url(database_url)
        except ArgumentError:
            raise ValueError("DATABASE_URL must be a valid SQLAlchemy URL.") from None
        database_path = parsed_database_url.database
        is_absolute_path = bool(
            database_path
            and (
                database_path.startswith(("/", "\\"))
                or re.match(r"^[A-Za-z]:[\\/]", database_path)
            )
        )
        if (
            parsed_database_url.get_backend_name() == "sqlite"
            and not is_absolute_path
        ):
            raise ValueError(
                "Production SQLite DATABASE_URL must use an absolute persistent path."
            )

    return Settings(
        database_url=database_url,
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
        environment=environment,
        droneguard_api_key=api_key,
    )


settings = get_settings()
