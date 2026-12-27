"""Time conversion utilities following KAIROS Risk Signal time conventions.

Conventions:
- ``datetime`` represents the actual timestamp formatted as ``YYYY-MM-DD HH:MM:SS``.
- ``time_step`` is the whole number of hours elapsed since ``start_time``.
- Always pass ``start_time`` explicitly when computing ``time_step``.
- All simulation durations are expressed in hours.
- No timezone conversion is applied.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Union

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"

TimestampLike = Union[str, datetime]


def parse_timestamp(value: TimestampLike) -> datetime:
    """Parse a naive timestamp string (``YYYY-MM-DD HH:MM:SS``) or ``datetime``.

    Raises:
        ValueError: If timezone-aware or invalid format.
    """
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            raise ValueError(
                "Timestamps must be timezone-naive per KAIROS data contract."
            )
        return value.replace(microsecond=0)

    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Timestamp string must not be empty.")
        try:
            return datetime.strptime(cleaned, TIMESTAMP_FORMAT)
        except ValueError:
            # Support ISO-like strings without timezone (e.g. '2015-11-01T06:00:00')
            parsed = datetime.fromisoformat(cleaned)
            if parsed.tzinfo is not None:
                raise ValueError(
                    "Timestamps must be timezone-naive per KAIROS data contract."
                )
            return parsed.replace(microsecond=0)

    raise ValueError(f"Unsupported timestamp type: {type(value).__name__}")


def format_timestamp(value: TimestampLike) -> str:
    """Format a timestamp into canonical ``YYYY-MM-DD HH:MM:SS`` string."""
    dt = parse_timestamp(value)
    return dt.strftime(TIMESTAMP_FORMAT)


def compute_time_step(
    at_time: TimestampLike,
    start_time: TimestampLike,
    *,
    require_whole_hours: bool = False,
) -> int:
    """Compute whole-hour ``time_step`` relative to ``start_time``.

    Args:
        at_time: Target timestamp.
        start_time: Simulation reference start timestamp (always required).
        require_whole_hours: When True, raise ``ValueError`` if offset is not an
            exact integer number of hours (matching ``risk_signal.predict``).

    Returns:
        Non-negative integer number of whole hours elapsed since ``start_time``.
    """
    at_dt = parse_timestamp(at_time)
    start_dt = parse_timestamp(start_time)
    delta_seconds = (at_dt - start_dt).total_seconds()
    if delta_seconds < 0:
        raise ValueError(
            f"at_time ({format_timestamp(at_dt)}) must not precede "
            f"start_time ({format_timestamp(start_dt)})."
        )
    if require_whole_hours and delta_seconds % 3600 != 0:
        raise ValueError(
            f"Offset between {format_timestamp(at_dt)} and "
            f"{format_timestamp(start_dt)} must be a whole number of hours."
        )
    return int(delta_seconds // 3600)


def add_hours(base_time: TimestampLike, hours: float) -> datetime:
    """Return a naive ``datetime`` shifted forward by ``hours``."""
    if hours < 0:
        raise ValueError(f"hours must be >= 0, got {hours}.")
    base_dt = parse_timestamp(base_time)
    return base_dt + timedelta(hours=float(hours))


def hours_between(start: TimestampLike, end: TimestampLike) -> float:
    """Return elapsed hours (``end - start``)."""
    start_dt = parse_timestamp(start)
    end_dt = parse_timestamp(end)
    return (end_dt - start_dt).total_seconds() / 3600.0
