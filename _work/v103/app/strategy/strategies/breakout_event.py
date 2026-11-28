"""Confirmed breakout events and their deterministic identity (STRAT-06/07).

A retest is only valid against a *previously confirmed breakout event*.  An
event exists only when a completed M1 candle passes the immediate breakout
strategy's confirmation rules against the M5 consolidation boundary:

* a completed close beyond the boundary plus the configured buffer;
* the candle closes in the breakout direction;
* minimum body ratio;
* minimum directional close location;
* maximum opposing wick ratio;
* maximum candle extension in M5 ATR.

A wick-only breach (close back inside) or a weak close never creates an event.

Event lifecycle: one event begins at its originating confirmation candle and
continues while price holds beyond the boundary.  A completed close back
through the boundary invalidates it.  A later confirmed break creates a new
event with a new identity; continuation candles beyond the same boundary share
the original identity.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import List, Optional, Sequence, Tuple

from ..config import CONFIG_VERSION, SymbolProfile
from ..enums import Direction
from ..models import BreakoutState, MarketCandle, RangeState, StrategyContext, make_breakout_event_id
from ..numeric import ZERO, safe_div

EVENT_ACTIVE = "ACTIVE"
EVENT_INVALIDATED = "INVALIDATED"


@dataclass(frozen=True)
class BreakoutEvent:
    event_id: str
    symbol: str
    direction: Direction
    boundary: Decimal
    range_high: Decimal
    range_low: Decimal
    breakout_candle_start: datetime
    breakout_index: int
    last_confirmed_index: int
    status: str
    configuration_version: str

    def __post_init__(self):
        if self.status not in (EVENT_ACTIVE, EVENT_INVALIDATED):
            raise ValueError("invalid breakout event status")
        if self.direction not in (Direction.BUY, Direction.SELL):
            raise ValueError("invalid breakout event direction")

    @property
    def active(self) -> bool:
        return self.status == EVENT_ACTIVE


def _metrics(candle: MarketCandle):
    body = abs(candle.close - candle.open)
    total = candle.high - candle.low
    if total <= 0:
        return None
    upper_wick = candle.high - max(candle.open, candle.close)
    lower_wick = min(candle.open, candle.close) - candle.low
    return {
        "body_ratio": safe_div(body, total, ZERO) or ZERO,
        "close_location": safe_div(candle.close - candle.low, total, ZERO) or ZERO,
        "upper_wick_ratio": safe_div(upper_wick, total, ZERO) or ZERO,
        "lower_wick_ratio": safe_div(lower_wick, total, ZERO) or ZERO,
        "total_range": total,
    }


def is_confirmed_breakout_candle(candle: MarketCandle, direction: Direction,
                                 range_state: Optional[RangeState], atr: Optional[Decimal],
                                 profile: SymbolProfile) -> bool:
    """Exact confirmation rule shared by the event lifecycle and the strategy."""
    if range_state is None or not range_state.valid or atr is None or atr <= 0:
        return False
    if range_state.high is None or range_state.low is None:
        return False
    metrics = _metrics(candle)
    if metrics is None:
        return False
    buffer = atr * profile.breakout_buffer_atr
    if metrics["total_range"] > atr * profile.max_breakout_candle_atr:
        return False
    if metrics["body_ratio"] < profile.breakout_min_body_ratio:
        return False
    if direction is Direction.BUY:
        if candle.close <= range_state.high + buffer:
            return False
        if candle.close <= candle.open:
            return False
        if metrics["close_location"] < profile.breakout_min_close_location:
            return False
        if metrics["upper_wick_ratio"] > profile.breakout_max_opposing_wick_ratio:
            return False
        return True
    if candle.close >= range_state.low - buffer:
        return False
    if candle.close >= candle.open:
        return False
    if metrics["close_location"] > Decimal(1) - profile.breakout_min_close_location:
        return False
    if metrics["lower_wick_ratio"] > profile.breakout_max_opposing_wick_ratio:
        return False
    return True


def find_breakout_events(ctx: StrategyContext, profile: SymbolProfile,
                         candles: Optional[Sequence[MarketCandle]] = None,
                         max_lookback: Optional[int] = None) -> Tuple[BreakoutEvent, ...]:
    """Reconstruct the breakout event chain over a completed M1 window."""
    range_state = ctx.m5_indicators.range_state
    atr = ctx.m5_indicators.atr
    if range_state is None or range_state.high is None or range_state.low is None \
            or not range_state.valid or atr is None or atr <= 0:
        return ()
    source = tuple(candles) if candles is not None else ctx.m1.candles
    if not source:
        return ()
    lookback = max_lookback or max(profile.retest_lookback, 120)
    if type(lookback) is not int or lookback <= 0:
        raise ValueError("max_lookback must be a positive integer")
    offset = max(len(source) - lookback, 0)
    window = source[offset:]

    records: List[dict] = []
    active: Optional[dict] = None
    for local_index, candle in enumerate(window):
        global_index = offset + local_index
        if active is not None:
            boundary = active["boundary"]
            failed = ((active["direction"] is Direction.BUY and candle.close < boundary)
                      or (active["direction"] is Direction.SELL and candle.close > boundary))
            if failed:
                active["status"] = EVENT_INVALIDATED
                active = None
        for direction in (Direction.BUY, Direction.SELL):
            if not is_confirmed_breakout_candle(candle, direction, range_state, atr, profile):
                continue
            if active is not None and active["direction"] is direction:
                active["last_confirmed_index"] = global_index
            else:
                if active is not None:
                    active["status"] = EVENT_INVALIDATED
                boundary = range_state.high if direction is Direction.BUY else range_state.low
                record = {
                    "event_id": make_breakout_event_id(
                        ctx.symbol, direction, boundary, candle.start_time),
                    "symbol": ctx.symbol,
                    "direction": direction,
                    "boundary": boundary,
                    "range_high": range_state.high,
                    "range_low": range_state.low,
                    "breakout_candle_start": candle.start_time,
                    "breakout_index": global_index,
                    "last_confirmed_index": global_index,
                    "status": EVENT_ACTIVE,
                    "configuration_version": CONFIG_VERSION,
                }
                records.append(record)
                active = record
            break
    return tuple(BreakoutEvent(**record) for record in records)


def active_breakout_event(ctx: StrategyContext, profile: SymbolProfile
                          ) -> Optional[BreakoutEvent]:
    """Latest event still active at the end of the full supplied M1 history."""
    events = find_breakout_events(ctx, profile)
    for event in reversed(events):
        if event.active:
            return event
    return None


def prior_breakout_event(ctx: StrategyContext, profile: SymbolProfile
                         ) -> Optional[BreakoutEvent]:
    """Latest active event whose confirmation candle precedes the current candle.

    The current (retest) candle is excluded so that the retest can only
    reference a breakout that was already confirmed before it.
    """
    candles = ctx.m1.candles
    if len(candles) < 2:
        return None
    history = candles[:-1]
    events = find_breakout_events(ctx, profile, candles=history,
                                  max_lookback=profile.retest_lookback)
    current_index = len(candles) - 1
    for event in reversed(events):
        if event.active and event.breakout_index < current_index:
            return event
    return None


def breakout_state_from_event(event: Optional[BreakoutEvent]) -> BreakoutState:
    if event is None:
        return BreakoutState("NONE", None, None, None, False, False)
    return BreakoutState("CONFIRMED", event.direction, event.boundary, None, True, False)


__all__ = [
    "BreakoutEvent", "EVENT_ACTIVE", "EVENT_INVALIDATED", "active_breakout_event",
    "breakout_state_from_event", "find_breakout_events", "is_confirmed_breakout_candle",
    "prior_breakout_event",
]
