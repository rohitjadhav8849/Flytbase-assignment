"""UTC timestamp parsing and display helpers used by dashboard views."""

from datetime import datetime, timezone
from typing import Any


def parse_utc_timestamp(value: Any) -> datetime | None:
    """Parse an API timestamp and return its UTC instant, or None if malformed."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_timestamp(value: Any) -> str:
    """Show an API timestamp in a readable, explicitly UTC format."""
    parsed = parse_utc_timestamp(value)
    if parsed is None:
        return "Timestamp unavailable"
    return parsed.strftime("%b %d, %Y · %H:%M:%S UTC")
