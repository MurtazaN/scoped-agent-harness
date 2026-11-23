"""The one tool that runs inside the agent rather than over MCP."""

from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def get_current_datetime(today_iso: str, timezone: str | None = None) -> str:
    """The run's fixed "now" as ISO-8601, converted to `timezone` when given; raises ValueError for an unknown zone."""
    now = datetime.fromisoformat(today_iso)
    if not timezone:
        return now.isoformat()
    try:
        return now.astimezone(ZoneInfo(timezone)).isoformat()
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unknown timezone: {timezone}") from exc
