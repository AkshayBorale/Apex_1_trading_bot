"""Shared timestamp and candle-boundary validation."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from .clock import require_utc


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    code: Optional[str] = None


def validate_observation_timestamp(source_timestamp, reference_time, clock_skew_seconds):
    """Validate source time without changing it; returns a stable rejection code."""
    try:
        source = require_utc(source_timestamp)
        reference = require_utc(reference_time)
    except (TypeError, ValueError):
        return ValidationResult(False, "INVALID_TIMESTAMP")
    if type(clock_skew_seconds) is not int or clock_skew_seconds < 0:
        return ValidationResult(False, "INVALID_CLOCK_SKEW")
    if source > reference + timedelta(seconds=clock_skew_seconds):
        return ValidationResult(False, "FUTURE_TIMESTAMP")
    return ValidationResult(True)


def validate_candle_interval(start_time, end_time, timeframe):
    """Require aligned UTC M1/M5 intervals; never round or rewrite timestamps."""
    try:
        start = require_utc(start_time)
        end = require_utc(end_time)
    except (TypeError, ValueError):
        return ValidationResult(False, "INVALID_TIMESTAMP")
    minutes = {"M1": 1, "M5": 5}.get(timeframe)
    if minutes is None:
        return ValidationResult(False, "INVALID_TIMEFRAME")
    if start.second != 0 or start.microsecond != 0:
        return ValidationResult(False, "MISALIGNED_CANDLE_START")
    if minutes == 5 and start.minute % 5:
        return ValidationResult(False, "MISALIGNED_CANDLE_START")
    if end != start + timedelta(minutes=minutes):
        return ValidationResult(False, "INVALID_CANDLE_INTERVAL")
    return ValidationResult(True)


def canonical_timestamp(value):
    """Canonical aware UTC timestamp with microsecond precision and Z suffix."""
    return require_utc(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def parse_canonical_timestamp(value):
    if not isinstance(value, str):
        raise ValueError("timestamp string required")
    parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timezone-aware timestamp required")
    return parsed.astimezone(timezone.utc)
