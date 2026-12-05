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
    """Monotonic virtual clock; a HistoricalReplay-owned clock has one writer."""

    __slots__ = ("_now", "_owner")

    def __init__(self, initial: datetime, *, owner=None):
        object.__setattr__(self, "_owner", owner)
        object.__setattr__(self, "_now", require_utc(initial))

    def __setattr__(self, name, value):
        owner = getattr(self, "_owner", None)
        if name == "_owner" and hasattr(self, "_owner"):
            raise AttributeError("replay clock ownership is immutable")
        if name == "_now" and owner is not None:
            raise AttributeError("owned replay clock can only be advanced by its HistoricalReplay owner")
        object.__setattr__(self, name, value)

    def __delattr__(self, name):
        if name == "_owner" or (name == "_now" and getattr(self, "_owner", None) is not None):
            raise AttributeError("owned replay clock state is immutable")
        object.__delattr__(self, name)

    def now(self) -> datetime:
        return self._now

    def set(self, value: datetime) -> datetime:
        if self._owner is not None:
            raise AttributeError("owned replay clock can only be advanced by its HistoricalReplay owner")
        value = require_utc(value)
        if value < self._now:
            raise ValueError("replay clock cannot move backwards")
        self._now = value
        return self._now
