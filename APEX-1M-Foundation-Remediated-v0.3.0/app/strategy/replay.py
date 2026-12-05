"""Deterministic historical replay integration.

Replay time is always supplied explicitly by the replay system. The engine never
reads the system clock, so identical inputs plus identical configuration and
strategy version produce byte-identical identifiers and decisions.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, List, Optional, Sequence, Tuple

from ..market_data.clock import require_utc
from ..market_data.engine import HistoricalReplay
from ..market_data.models import MarketSnapshot
from .engine import MarketScanResult, StrategyEngine
from .market_adapter import series_from_engine
from .models import MarketSeries, ScanResult


@dataclass(frozen=True)
class ReplayFrame:
    snapshot: MarketSnapshot
    m1: MarketSeries
    m5: MarketSeries

    def __post_init__(self):
        if not isinstance(self.snapshot, MarketSnapshot):
            raise ValueError("ReplayFrame requires a MarketSnapshot")
        if not isinstance(self.m1, MarketSeries) or not isinstance(self.m5, MarketSeries):
            raise ValueError("ReplayFrame requires M1 and M5 series")
        if self.m1.symbol != self.snapshot.symbol or self.m5.symbol != self.snapshot.symbol:
            raise ValueError("ReplayFrame series symbol mismatch")
        if (self.m1.evaluation_time != self.snapshot.snapshot_timestamp
                or self.m5.evaluation_time != self.snapshot.snapshot_timestamp):
            raise ValueError("ReplayFrame series must be evaluated at the snapshot time")


def run_replay(engine: StrategyEngine, frames: Iterable[ReplayFrame],
               select_portfolio: bool = True) -> Tuple[ScanResult, ...]:
    """Single-instrument replay. Frames must be non-decreasing in evaluation time."""
    results: List[ScanResult] = []
    previous: Optional[datetime] = None
    for frame in frames:
        if not isinstance(frame, ReplayFrame):
            raise ValueError("frames must be ReplayFrame values")
        current = frame.snapshot.snapshot_timestamp
        if previous is not None and current < previous:
            raise ValueError("replay frames must be in non-decreasing time order")
        previous = current
        results.append(engine.evaluate_symbol(frame.snapshot, frame.m1, frame.m5,
                                              select_portfolio=select_portfolio))
    return tuple(results)


def run_portfolio_replay(engine: StrategyEngine,
                         frames: Iterable[ReplayFrame]) -> Tuple[MarketScanResult, ...]:
    """Group frames sharing one evaluation instant into a portfolio decision."""
    ordered = list(frames)
    previous: Optional[datetime] = None
    groups: List[List[ReplayFrame]] = []
    for frame in ordered:
        current = frame.snapshot.snapshot_timestamp
        if previous is not None and current < previous:
            raise ValueError("replay frames must be in non-decreasing time order")
        previous = current
        if groups and groups[-1][0].snapshot.snapshot_timestamp == current:
            if any(item.snapshot.symbol == frame.snapshot.symbol for item in groups[-1]):
                raise ValueError("duplicate symbol within one replay instant")
            groups[-1].append(frame)
        else:
            groups.append([frame])
    results = []
    for group in groups:
        items = {frame.snapshot.symbol: (frame.snapshot, frame.m1, frame.m5) for frame in group}
        results.append(engine.evaluate_market(items))
    return tuple(results)


def replay_market_data(market_engine, replay, strategy_engine: StrategyEngine,
                       symbols: Optional[Sequence[str]] = None,
                       step_seconds: int = 60) -> Tuple[ScanResult, ...]:
    """Drive the existing ``HistoricalReplay`` + ``MarketDataEngine`` and scan on
    every newly completed M1 candle. Offline; virtual time only."""
    if type(step_seconds) is not int or step_seconds <= 0:
        raise ValueError("step_seconds must be a positive integer")
    # Basic type guard: reject objects that are not a HistoricalReplay instance
    # before any tick advances.  This guards against accidental misuse and
    # malformed replay objects failing closed.  It is NOT a complete security
    # boundary: arbitrary in-process code execution (subclassing that overrides
    # advance/_process_one, monkey-patching, or object.__new__) can subvert a
    # replay object after construction.  The real authorization is the
    # constructor-enforced, immutable, horizon-filtered record set, which a
    # subclass cannot expand beyond the authorized [start, end] window without
    # executing arbitrary code.  Arbitrary in-process code execution is outside
    # this protection boundary and is documented as such.
    if not isinstance(replay, HistoricalReplay):
        raise ValueError("replay must be a HistoricalReplay instance")
    if replay.start_time is None or replay.end_time is None:
        raise ValueError("replay must define explicit start and end boundaries")
    if replay.replay_clock is None:
        raise ValueError("replay clock is not initialized")
    if getattr(replay, "_failed", False):
        raise ValueError("replay is in terminal failed state; no further advancement permitted")
    universe = tuple(symbols or market_engine.config.symbols)
    last_seen = {}
    results: List[ScanResult] = []
    guard = 0
    max_steps = 10_000_000
    while not replay.progress["complete"]:
        guard += 1
        if guard > max_steps:
            raise RuntimeError("replay step guard exceeded")
        replay.advance(market_engine, step_seconds)
        now = replay.replay_time
        if now is None:
            break
        if require_utc(now) > replay.end_time:
            raise ValueError("replay time exceeds authorized end boundary")
        for symbol in universe:
            m1 = series_from_engine(market_engine, symbol, "M1", now)
            if not m1.candles:
                continue
            latest = m1.last.start_time
            if last_seen.get(symbol) == latest:
                continue
            last_seen[symbol] = latest
            snapshot = market_engine.snapshot_at_replay_time(symbol, now)
            try:
                m5 = series_from_engine(market_engine, symbol, "M5", now)
            except ValueError:
                continue
            results.append(strategy_engine.evaluate_symbol(
                snapshot, m1, m5, select_portfolio=False))
    return tuple(results)


__all__ = ["ReplayFrame", "replay_market_data", "run_portfolio_replay", "run_replay"]
