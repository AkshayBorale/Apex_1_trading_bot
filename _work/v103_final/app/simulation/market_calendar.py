"""Trusted, explicit market-calendar metadata boundary (offline only).

The simulation engine never invents a trading calendar.  A caller may inject a
calendar that explicitly covers the missing interval; otherwise the engine
classifies the interval conservatively (internal data gap or unknown), never as
a market closure.  A calendar is metadata, not execution authority.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional, Protocol, runtime_checkable

from ..market_data.clock import require_utc


@runtime_checkable
class MarketCalendar(Protocol):
    """Minimal trusted calendar contract.

    ``source`` must name the trusted calendar authority.  ``covers`` must say
    whether the calendar has authoritative metadata for the whole interval.
    ``is_closed`` must return a bool; anything else is treated as unknown.
    """

    source: str

    def covers(self, start: datetime, end: datetime) -> bool: ...

    def is_closed(self, start: datetime, end: datetime) -> bool: ...


def validate_calendar(calendar: Optional[MarketCalendar]) -> Optional[MarketCalendar]:
    """Validate an injected calendar; ``None`` means no trusted metadata."""
    if calendar is None:
        return None
    source = getattr(calendar, "source", None)
    if type(source) is not str or not source or source.strip() != source:
        raise ValueError("market calendar must declare a trusted non-empty source")
    for name in ("covers", "is_closed"):
        if not callable(getattr(calendar, name, None)):
            raise ValueError(f"market calendar must implement {name}()")
    return calendar


def calendar_covers(calendar: MarketCalendar, start: datetime, end: datetime) -> bool:
    start = require_utc(start)
    end = require_utc(end)
    if end <= start:
        raise ValueError("calendar interval must be positive")
    result = calendar.covers(start, end)
    if type(result) is not bool:
        raise ValueError("market calendar covers() must return a bool")
    return result


def calendar_is_closed(calendar: MarketCalendar, start: datetime, end: datetime) -> bool:
    start = require_utc(start)
    end = require_utc(end)
    if end <= start:
        raise ValueError("calendar interval must be positive")
    result = calendar.is_closed(start, end)
    if type(result) is not bool:
        raise ValueError("market calendar is_closed() must return a bool")
    return result


__all__ = [
    "MarketCalendar", "calendar_covers", "calendar_is_closed", "validate_calendar",
]
