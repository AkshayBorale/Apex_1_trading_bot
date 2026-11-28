"""Bounded, event-aware duplicate and conflict protection.

Two identities matter (STRAT-07 / STRAT-10):

* **Candle candidate identity** ``(symbol, strategy, direction, confirmation
  candle)`` plus an identical-geometry key: reprocessing the same completed
  candle can never emit a second signal.
* **Breakout event identity** ``candidate.breakout_event_id``: one confirmed
  breakout episode yields at most one immediate breakout candidate even when
  price keeps closing beyond the same boundary on later candles.  Retest
  candidates keep their own strategy/confirmation identity and remain
  independently eligible.

Memory is bounded deterministically: retention is expressed in *evaluation*
time (never the system clock) and capacity is a FIFO ceiling.  Breakout event
identities are retained for their own (configurable) lifecycle.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Sequence, Tuple

from ..enums import CandidateStatus, Direction, RejectionReason, StrategyType
from ..models import Candidate

DEFAULT_MAX_ENTRIES = 4096
DEFAULT_MAX_EVENTS = 2048
DEFAULT_RETENTION_MINUTES = 24 * 60
DEFAULT_EVENT_RETENTION_MINUTES = 24 * 60


@dataclass(frozen=True)
class DedupeResult:
    kept: Tuple[Candidate, ...]
    duplicates: Tuple[Candidate, ...]
    conflicts: Tuple[Candidate, ...]

    def __post_init__(self):
        for name in ("kept", "duplicates", "conflicts"):
            object.__setattr__(self, name, tuple(getattr(self, name)))


class Deduplicator:
    """Stateful across evaluations so replaying the same candle is idempotent."""

    def __init__(self, max_entries: int = DEFAULT_MAX_ENTRIES,
                 max_events: int = DEFAULT_MAX_EVENTS,
                 retention_minutes: int = DEFAULT_RETENTION_MINUTES,
                 event_retention_minutes: int = DEFAULT_EVENT_RETENTION_MINUTES):
        for name, value in (("max_entries", max_entries), ("max_events", max_events),
                            ("retention_minutes", retention_minutes),
                            ("event_retention_minutes", event_retention_minutes)):
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        self.max_entries = max_entries
        self.max_events = max_events
        self.retention = timedelta(minutes=retention_minutes)
        self.event_retention = timedelta(minutes=event_retention_minutes)
        self._emitted: "OrderedDict[Tuple, datetime]" = OrderedDict()
        self._geometry: "OrderedDict[Tuple, datetime]" = OrderedDict()
        self._events: "OrderedDict[str, datetime]" = OrderedDict()

    def _geometry_key(self, candidate: Candidate) -> Tuple:
        return (candidate.symbol, candidate.direction.value,
                candidate.confirmation_candle_start,
                candidate.entry_reference, candidate.stop_loss, candidate.take_profit)

    def _prune(self, now: datetime) -> None:
        cutoff = now - self.retention
        for store in (self._emitted, self._geometry):
            for key in [key for key, seen in store.items() if seen < cutoff]:
                del store[key]
        event_cutoff = now - self.event_retention
        for key in [key for key, seen in self._events.items() if seen < event_cutoff]:
            del self._events[key]

    def _evict(self) -> None:
        while len(self._emitted) > self.max_entries:
            self._emitted.popitem(last=False)
        while len(self._geometry) > self.max_entries:
            self._geometry.popitem(last=False)
        while len(self._events) > self.max_events:
            self._events.popitem(last=False)

    def resolve(self, candidates: Sequence[Candidate]) -> DedupeResult:
        batch = tuple(candidates)
        now = None
        for candidate in batch:
            if not isinstance(candidate, Candidate):
                raise ValueError("Deduplicator accepts Candidate values only")
            if candidate.evaluation_time.tzinfo is None:
                raise ValueError("candidate evaluation_time must be timezone-aware")
            if now is None or candidate.evaluation_time > now:
                now = candidate.evaluation_time
        if now is not None:
            self._prune(now)

        kept: List[Candidate] = []
        duplicates: List[Candidate] = []
        conflicts: List[Candidate] = []
        chosen_direction: Dict[Tuple[str, object], Direction] = {}
        for candidate in batch:
            key = candidate.dedupe_key
            geometry = self._geometry_key(candidate)
            event_key = (candidate.breakout_event_id
                         if candidate.strategy is StrategyType.BREAKOUT else None)
            is_duplicate = (key in self._emitted or geometry in self._geometry
                            or (event_key is not None and event_key in self._events))
            if is_duplicate:
                duplicates.append(candidate.with_status(
                    CandidateStatus.REJECTED, (RejectionReason.DUPLICATE_SIGNAL,)))
                continue
            conflict_key = (candidate.symbol, candidate.confirmation_candle_start)
            existing = chosen_direction.get(conflict_key)
            if existing is not None and existing is not candidate.direction:
                conflicts.append(candidate.with_status(
                    CandidateStatus.REJECTED, (RejectionReason.CONFLICTING_SIGNAL,)))
                continue
            self._emitted[key] = candidate.evaluation_time
            self._geometry[geometry] = candidate.evaluation_time
            if event_key is not None:
                self._events[event_key] = candidate.evaluation_time
            chosen_direction[conflict_key] = candidate.direction
            kept.append(candidate)
        self._evict()
        return DedupeResult(tuple(kept), tuple(duplicates), tuple(conflicts))

    def statistics(self) -> Dict[str, int]:
        return {
            "emitted": len(self._emitted),
            "geometry": len(self._geometry),
            "events": len(self._events),
            "max_entries": self.max_entries,
            "max_events": self.max_events,
        }

    def reset(self) -> None:
        self._emitted.clear()
        self._geometry.clear()
        self._events.clear()
