"""Breakout setup versus confirmed breakout.

A consolidation is a *setup*. Confirmation requires a completed M1 close beyond
the boundary plus the configured buffer. A wick beyond the boundary that closes
back inside is a false breakout and is recorded as such.
"""
from __future__ import annotations

from ..enums import Direction
from ..config import SymbolProfile
from ..models import BreakoutState, IndicatorSnapshot
from ..numeric import safe_div


def assess_breakout(m5: IndicatorSnapshot, m1: IndicatorSnapshot,
                    profile: SymbolProfile) -> BreakoutState:
    """Evaluate the completed M1 close against the M5 consolidation boundary."""
    boundary = m5.range_state
    atr = m5.atr
    if boundary is None or not boundary.valid or atr is None or atr <= 0:
        return BreakoutState("NONE", None, None, None, bool(boundary and boundary.compressed), False)
    close = m1.last_close
    candle = m1.last_candle
    if close is None or candle is None:
        return BreakoutState("NONE", None, None, None, boundary.compressed, False)
    buffer = atr * profile.breakout_buffer_atr
    if close > boundary.high + buffer:
        return BreakoutState("CONFIRMED", Direction.BUY, boundary.high,
                             safe_div(close - boundary.high, atr), boundary.compressed, False)
    if close < boundary.low - buffer:
        return BreakoutState("CONFIRMED", Direction.SELL, boundary.low,
                             safe_div(boundary.low - close, atr), boundary.compressed, False)
    # Wick-only breach: the completed M1 candle traded beyond the boundary but
    # closed back inside it. This is the definition of a false breakout.
    false_breakout = (
        (close <= boundary.high and _traded_above(m1, boundary.high))
        or (close >= boundary.low and _traded_below(m1, boundary.low))
    )
    if boundary.compressed:
        return BreakoutState("SETUP", None, None, None, True, false_breakout)
    return BreakoutState("NONE", None, None, None, False, false_breakout)


def _traded_above(m1: IndicatorSnapshot, boundary) -> bool:
    """True when the completed M1 candle's high exceeded ``boundary``."""
    candle = m1.last_candle
    return candle is not None and boundary is not None and candle.high > boundary


def _traded_below(m1: IndicatorSnapshot, boundary) -> bool:
    candle = m1.last_candle
    return candle is not None and boundary is not None and candle.low < boundary
