"""Bounded candidate watchlist.

A developing setup is **not** a trade signal. Entries expire deterministically
from the evaluation clock, never from the system clock, and a stale entry can
never generate a new signal once its structure is invalidated.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from ..enums import Direction, QualityGrade, StrategyType, WatchlistState
from ..numeric import ZERO


@dataclass(frozen=True)
class WatchlistEntry:
    key: str
    symbol: str
    strategy: StrategyType
    direction: Direction
    setup_level: Optional[Decimal]
    detected_at: datetime
    expires_at: datetime
    state: WatchlistState
    confirmation_condition: str = ""
    invalidation_condition: str = ""
    quality_score: Decimal = ZERO
    grade: QualityGrade = QualityGrade.C

    def __post_init__(self):
        if not isinstance(self.state, WatchlistState):
            raise ValueError("watchlist state must be a WatchlistState")
        if self.expires_at < self.detected_at:
            raise ValueError("watchlist expiry precedes detection")
        if type(self.quality_score) is not Decimal or not self.quality_score.is_finite():
            raise ValueError("quality_score must be a finite Decimal")

    def is_expired(self, now: datetime) -> bool:
        return now >= self.expires_at


class Watchlist:
    """Capacity-bounded, deterministic. Eviction order: oldest first, then key."""

    def __init__(self, capacity: int = 32):
        if type(capacity) is not int or capacity <= 0:
            raise ValueError("watchlist capacity must be a positive integer")
        self.capacity = capacity
        self._entries: Dict[str, WatchlistEntry] = {}

    def put(self, entry: WatchlistEntry) -> WatchlistEntry:
        if not isinstance(entry, WatchlistEntry):
            raise ValueError("WatchlistEntry required")
        self._entries[entry.key] = entry
        self._enforce_capacity()
        return entry

    def observe(self, key: str, symbol: str, strategy: StrategyType, direction: Direction,
                now: datetime, setup_level: Optional[Decimal] = None,
                expires_in: timedelta = timedelta(minutes=30),
                state: WatchlistState = WatchlistState.OBSERVING,
                confirmation_condition: str = "",
                invalidation_condition: str = "") -> WatchlistEntry:
        entry = WatchlistEntry(
            key=key, symbol=symbol, strategy=strategy, direction=direction,
            setup_level=setup_level, detected_at=now, expires_at=now + expires_in,
            state=state, confirmation_condition=confirmation_condition,
            invalidation_condition=invalidation_condition,
        )
        return self.put(entry)

    def transition(self, key: str, state: WatchlistState) -> Optional[WatchlistEntry]:
        entry = self._entries.get(key)
        if entry is None:
            return None
        updated = replace(entry, state=state)
        self._entries[key] = updated
        return updated

    def expire(self, now: datetime) -> Tuple[WatchlistEntry, ...]:
        expired = []
        for key, entry in list(self._entries.items()):
            if entry.is_expired(now) and entry.state not in (
                    WatchlistState.EXPIRED, WatchlistState.CONFIRMED,
                    WatchlistState.REJECTED, WatchlistState.DUPLICATE):
                expired.append(replace(entry, state=WatchlistState.EXPIRED))
                self._entries[key] = expired[-1]
        return tuple(expired)

    def active(self, now: Optional[datetime] = None) -> Tuple[WatchlistEntry, ...]:
        entries = sorted(self._entries.values(), key=lambda item: (item.detected_at, item.key))
        if now is None:
            return tuple(entries)
        return tuple(entry for entry in entries if not entry.is_expired(now))

    def get(self, key: str) -> Optional[WatchlistEntry]:
        return self._entries.get(key)

    def clear(self) -> None:
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)

    def _enforce_capacity(self) -> None:
        while len(self._entries) > self.capacity:
            oldest = min(self._entries.values(), key=lambda item: (item.detected_at, item.key))
            self._entries.pop(oldest.key, None)
