"""Clock authorities used by live ingestion and deterministic replay."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol


class Clock(Protocol):
    """Provides a timezone-aware UTC instant."""

    def now(self) -> datetime: ...


def require_utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone-aware timestamp required")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class SystemClock:
    """Local host clock. Trust is limited to the host and does not authenticate a broker."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class ReplayClock:
    """Explicit mutable virtual clock owned by one replay controller."""

    def __init__(self, initial: datetime):
        self._now = require_utc(initial)

    def now(self) -> datetime:
        return self._now

    def set(self, value: datetime) -> datetime:
        value = require_utc(value)
        if value < self._now:
            raise ValueError("replay clock cannot move backwards")
        self._now = value
        return self._now
