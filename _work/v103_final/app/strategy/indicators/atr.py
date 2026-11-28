"""Wilder Average True Range over completed candles."""
from __future__ import annotations

from decimal import Decimal
from typing import Optional, Sequence, Tuple

from ...market_data.models import MarketCandle
from ..numeric import ZERO, safe_div


def true_ranges(candles: Sequence[MarketCandle]) -> Tuple[Decimal, ...]:
    """True range per candle; the first candle uses high-low."""
    ranges = []
    previous_close = None
    for candle in candles:
        if previous_close is None:
            ranges.append(candle.high - candle.low)
        else:
            ranges.append(max(
                candle.high - candle.low,
                abs(candle.high - previous_close),
                abs(candle.low - previous_close),
            ))
        previous_close = candle.close
    return tuple(ranges)


def atr_series(candles: Sequence[MarketCandle], period: int) -> Tuple[Optional[Decimal], ...]:
    """Wilder ATR: simple mean seed, then recursive smoothing."""
    if type(period) is not int or period <= 0:
        raise ValueError("ATR period must be a positive integer")
    ranges = true_ranges(candles)
    output = [None] * len(ranges)
    if len(ranges) < period:
        return tuple(output)
    previous = sum(ranges[:period], ZERO) / Decimal(period)
    output[period - 1] = previous
    for index in range(period, len(ranges)):
        previous = (previous * Decimal(period - 1) + ranges[index]) / Decimal(period)
        output[index] = previous
    return tuple(output)


def atr_value(candles: Sequence[MarketCandle], period: int) -> Optional[Decimal]:
    series = atr_series(candles, period)
    return series[-1] if series else None


def atr_percent(atr: Optional[Decimal], price: Optional[Decimal]) -> Optional[Decimal]:
    """ATR as a fraction of price: the only symbol-agnostic volatility measure."""
    if atr is None or price is None or price <= 0:
        return None
    return safe_div(atr, price)
