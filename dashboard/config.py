"""Environment-backed settings for the dashboard and optional Gemini analyst."""

from dataclasses import dataclass, field
import ipaddress
import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class DashboardSettings:
    """Public backend URL and server-only Gemini configuration."""

    backend_url: str = field(repr=False)
    api_key: str | None = field(repr=False)
    environment: str
    gemini_api_key: str | None = field(repr=False)
    gemini_model: str


def get_dashboard_settings() -> DashboardSettings:
    """Read dashboard configuration without exposing secrets in the UI."""
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    environment = os.getenv("DRONEGUARD_ENV", "development").strip().casefold()
    if environment not in {"development", "production"}:
        raise ValueError("DRONEGUARD_ENV must be 'development' or 'production'.")

    backend_url = (
        os.getenv("DRONEGUARD_API_URL", "http://127.0.0.1:8000").strip().rstrip("/")
    )
    api_key = os.getenv("DRONEGUARD_API_KEY", "").strip() or None
    if environment == "production":
        try:
            parsed_url = urlsplit(backend_url)
            hostname = parsed_url.hostname
            embedded_credentials = (
                parsed_url.username is not None or parsed_url.password is not None
            )
        except ValueError:
            raise ValueError(
                "Production DRONEGUARD_API_URL must be a valid HTTPS URL."
            ) from None

        normalized_host = hostname.casefold().rstrip(".") if hostname else ""
        is_local_host = normalized_host in {"localhost"} or normalized_host.endswith(
            ".localhost"
        )
        if normalized_host:
            try:
                address = ipaddress.ip_address(normalized_host)
                is_local_host = is_local_host or address.is_loopback or address.is_unspecified
            except ValueError:
                pass

        if api_key is None or len(api_key) < 32:
            raise ValueError(
                "Production requires a DRONEGUARD_API_KEY of at least 32 characters."
            )
        if (
            parsed_url.scheme != "https"
            or not normalized_host
            or is_local_host
            or embedded_credentials
        ):
            raise ValueError(
                "Production DRONEGUARD_API_URL must be a non-local HTTPS URL without embedded credentials."
            )

    return DashboardSettings(
        backend_url=backend_url,
        api_key=api_key,
        environment=environment,
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip() or None,
        gemini_model=os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL,
    )
