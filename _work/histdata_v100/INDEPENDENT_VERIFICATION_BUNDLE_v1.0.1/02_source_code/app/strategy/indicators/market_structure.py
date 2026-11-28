"""Causal market structure: confirmed swings, support/resistance, ranges, breakouts."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, Sequence, Tuple

from ...market_data.models import MarketCandle
from ..models import BreakoutState, RangeState, StructureAssessment
from ..enums import Direction
from ..numeric import ZERO, safe_div


@dataclass(frozen=True)
class Swing:
    """A swing point with its causal confirmation index.

    ``confirm_index`` is the first candle index at which the pattern could be
    known. Swings are only exposed to strategies when
    ``confirm_index <= last_index``, which prevents look-ahead swing detection.
    """

    kind: str
    index: int
    confirm_index: int
    price: Decimal

    def __post_init__(self):
        if self.kind not in ("HIGH", "LOW"):
            raise ValueError("swing kind must be HIGH or LOW")
        if self.index < 0 or self.confirm_index < self.index:
            raise ValueError("invalid swing indices")
        if type(self.price) is not Decimal or not self.price.is_finite():
            raise ValueError("swing price must be a finite Decimal")


def find_swings(candles: Sequence[MarketCandle], lookback: int) -> Tuple[Swing, ...]:
    """Fractal swings requiring ``lookback`` bars on each side (inclusive confirm)."""
    if type(lookback) is not int or lookback <= 0:
        raise ValueError("swing lookback must be a positive integer")
    swings = []
    last = len(candles) - 1
    for index in range(lookback, len(candles) - lookback):
        left = range(index - lookback, index)
        right = range(index + 1, index + lookback + 1)
        if all(candles[index].high > candles[position].high for position in left) and \
                all(candles[index].high > candles[position].high for position in right):
            swings.append(Swing("HIGH", index, index + lookback, candles[index].high))
        if all(candles[index].low < candles[position].low for position in left) and \
                all(candles[index].low < candles[position].low for position in right):
            swings.append(Swing("LOW", index, index + lookback, candles[index].low))
    return tuple(swing for swing in swings if swing.confirm_index <= last)


def nearest_resistance(swings: Sequence[Swing], price: Decimal) -> Optional[Decimal]:
    candidates = [swing.price for swing in swings if swing.kind == "HIGH" and swing.price > price]
    return min(candidates) if candidates else None


def nearest_support(swings: Sequence[Swing], price: Decimal) -> Optional[Decimal]:
    candidates = [swing.price for swing in swings if swing.kind == "LOW" and swing.price < price]
    return max(candidates) if candidates else None


def build_structure(candles: Sequence[MarketCandle], swing_window: int,
                    fallback_window: int) -> StructureAssessment:
    """Classify higher-high/higher-low versus lower-high/lower-low structure."""
    if not candles:
        return StructureAssessment("NONE", False, False, False, False, (), (), None, None, False)
    swings = find_swings(candles, swing_window)
    highs = [swing for swing in swings if swing.kind == "HIGH"]
    lows = [swing for swing in swings if swing.kind == "LOW"]
    higher_highs = len(highs) >= 2 and highs[-1].price > highs[-2].price
    lower_highs = len(highs) >= 2 and highs[-1].price < highs[-2].price
    higher_lows = len(lows) >= 2 and lows[-1].price > lows[-2].price
    lower_lows = len(lows) >= 2 and lows[-1].price < lows[-2].price
    confirmed = len(highs) >= 2 and len(lows) >= 2
    if higher_highs and higher_lows:
        trend = "BULLISH"
    elif lower_highs and lower_lows:
        trend = "BEARISH"
    elif confirmed:
        trend = "MIXED"
    else:
        trend = "NONE"
    close = candles[-1].close
    resistance = nearest_resistance(highs, close)
    support = nearest_support(lows, close)
    window = candles[-fallback_window:] if fallback_window > 0 else candles
    if resistance is None and window:
        resistance = max(candle.high for candle in window)
    if support is None and window:
        support = min(candle.low for candle in window)
    return StructureAssessment(
        trend=trend,
        higher_highs=higher_highs,
        higher_lows=higher_lows,
        lower_highs=lower_highs,
        lower_lows=lower_lows,
        swing_highs=tuple(swing.price for swing in highs),
        swing_lows=tuple(swing.price for swing in lows),
        resistance=resistance,
        support=support,
        confirmed=confirmed,
    )


def _boundary_visits(candles: Sequence[MarketCandle], boundary: Decimal,
                     tolerance: Decimal, side: str) -> Tuple[int, Optional[int]]:
    """Count *distinct visits* to one boundary, not consecutive candles.

    A visit begins when price enters the ATR tolerance zone and only ends when
    it leaves the zone.  Consecutive candles hovering at the boundary are one
    interaction; leaving and later returning is a second.  Without clustering
    a single cluster of candles would inflate range quality.
    """
    visits = 0
    first: Optional[int] = None
    inside = False
    for index, candle in enumerate(candles):
        near = (candle.high >= boundary - tolerance if side == "HIGH"
                else candle.low <= boundary + tolerance)
        if near:
            if not inside:
                visits += 1
                inside = True
                if first is None:
                    first = index
        else:
            inside = False
    return visits, first


def detect_range(candles: Sequence[MarketCandle], lookback: int, atr: Optional[Decimal],
                 tolerance_atr: Decimal, min_touches: int,
                 compression_atr: Decimal) -> RangeState:
    """Distinct boundary interactions, width and age over a causal window.

    Both boundaries must be visited at least ``min_touches`` times within
    ``tolerance_atr * ATR`` for the range to be considered valid.  A visit is a
    cluster of consecutive candles at the boundary, not one interaction per
    candle (STRAT-08).
    """
    if not candles:
        return RangeState(False, None, None, None, None, 0, 0, 0, False)
    window = candles[-lookback:] if lookback > 0 else candles
    high = max(candle.high for candle in window)
    low = min(candle.low for candle in window)
    width = high - low
    width_atr = None if atr in (None, ZERO) else safe_div(width, atr)
    if atr is None or atr <= 0:
        return RangeState(False, high, low, width, None, 0, 0, 0, False)
    tolerance = atr * tolerance_atr
    touches_high, first_high = _boundary_visits(window, high, tolerance, "HIGH")
    touches_low, first_low = _boundary_visits(window, low, tolerance, "LOW")
    age_bars = 0
    if first_high is not None and first_low is not None:
        age_bars = len(window) - 1 - max(first_high, first_low)
    valid = (width > 0 and touches_high >= min_touches and touches_low >= min_touches
             and width_atr is not None)
    compressed = bool(width_atr is not None and width_atr <= compression_atr)
    return RangeState(valid, high, low, width, width_atr, touches_high, touches_low,
                      max(0, age_bars), compressed)


def detect_breakout(candles: Sequence[MarketCandle], range_state: RangeState,
                    atr: Optional[Decimal], buffer_atr: Decimal) -> BreakoutState:
    """Confirm a breakout only on a completed close beyond boundary + buffer."""
    if not candles or atr is None or atr <= 0 or range_state.high is None or range_state.low is None:
        return BreakoutState("NONE", None, None, None, False, False)
    candle = candles[-1]
    buffer = atr * buffer_atr
    upper = range_state.high + buffer
    lower = range_state.low - buffer
    false_breakout = (
        (candle.high > range_state.high and candle.close <= range_state.high)
        or (candle.low < range_state.low and candle.close >= range_state.low)
    )
    if candle.close > upper:
        return BreakoutState("CONFIRMED", Direction.BUY, range_state.high,
                             safe_div(candle.close - range_state.high, atr),
                             range_state.compressed, false_breakout)
    if candle.close < lower:
        return BreakoutState("CONFIRMED", Direction.SELL, range_state.low,
                             safe_div(range_state.low - candle.close, atr),
                             range_state.compressed, false_breakout)
    if range_state.valid and range_state.compressed:
        return BreakoutState("SETUP", None, None, None, True, false_breakout)
    return BreakoutState("NONE", None, None, None, range_state.compressed, false_breakout)
