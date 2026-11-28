"""Wilder Average Directional Index with +DI / -DI.

ADX measures trend *strength*, never direction, and is never an entry gate on
its own.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, Sequence, Tuple

from ...market_data.models import MarketCandle
from ..numeric import ZERO, safe_div


@dataclass(frozen=True)
class ADXResult:
    adx: Optional[Decimal]
    di_plus: Optional[Decimal]
    di_minus: Optional[Decimal]
    bars_used: int

    @property
    def available(self) -> bool:
        return self.adx is not None


def _directional_moves(candles: Sequence[MarketCandle]) -> Tuple[Tuple[Decimal, Decimal, Decimal], ...]:
    rows = []
    for index in range(1, len(candles)):
        current = candles[index]
        previous = candles[index - 1]
        up_move = current.high - previous.high
        down_move = previous.low - current.low
        plus_dm = up_move if up_move > down_move and up_move > 0 else ZERO
        minus_dm = down_move if down_move > up_move and down_move > 0 else ZERO
        true_range = max(
            current.high - current.low,
            abs(current.high - previous.close),
            abs(current.low - previous.close),
        )
        rows.append((true_range, plus_dm, minus_dm))
    return tuple(rows)


def _wilder_smooth(values: Sequence[Decimal], period: int) -> Tuple[Optional[Decimal], ...]:
    output = [None] * len(values)
    if len(values) < period:
        return tuple(output)
    previous = sum(values[:period], ZERO)
    output[period - 1] = previous
    for index in range(period, len(values)):
        previous = previous - (previous / Decimal(period)) + values[index]
        output[index] = previous
    return tuple(output)


def adx_series(candles: Sequence[MarketCandle], period: int) -> Tuple[Optional[Decimal], ...]:
    """Return the ADX series aligned to the input candle index."""
    if type(period) is not int or period <= 0:
        raise ValueError("ADX period must be a positive integer")
    rows = _directional_moves(candles)
    output = [None] * len(candles)
    if len(rows) < period * 2:
        return tuple(output)
    ranges = [row[0] for row in rows]
    plus = [row[1] for row in rows]
    minus = [row[2] for row in rows]
    smoothed_range = _wilder_smooth(ranges, period)
    smoothed_plus = _wilder_smooth(plus, period)
    smoothed_minus = _wilder_smooth(minus, period)
    dx_values = []
    dx_index = []
    for index in range(len(rows)):
        if smoothed_range[index] is None or smoothed_range[index] == 0:
            continue
        di_plus = Decimal(100) * smoothed_plus[index] / smoothed_range[index]
        di_minus = Decimal(100) * smoothed_minus[index] / smoothed_range[index]
        denominator = di_plus + di_minus
        if denominator == 0:
            continue
        dx_values.append(Decimal(100) * abs(di_plus - di_minus) / denominator)
        dx_index.append(index + 1)
    if len(dx_values) < period:
        return tuple(output)
    previous = sum(dx_values[:period], ZERO) / Decimal(period)
    output[dx_index[period - 1]] = previous
    for position in range(period, len(dx_values)):
        previous = (previous * Decimal(period - 1) + dx_values[position]) / Decimal(period)
        output[dx_index[position]] = previous
    return tuple(output)


def adx_value(candles: Sequence[MarketCandle], period: int) -> ADXResult:
    rows = _directional_moves(candles)
    if len(rows) < period * 2:
        return ADXResult(None, None, None, len(rows))
    series = adx_series(candles, period)
    adx = series[-1] if series else None
    smoothed_range = _wilder_smooth([row[0] for row in rows], period)
    smoothed_plus = _wilder_smooth([row[1] for row in rows], period)
    smoothed_minus = _wilder_smooth([row[2] for row in rows], period)
    if smoothed_range[-1] in (None, ZERO):
        return ADXResult(adx, None, None, len(rows))
    di_plus = Decimal(100) * smoothed_plus[-1] / smoothed_range[-1]
    di_minus = Decimal(100) * smoothed_minus[-1] / smoothed_range[-1]
    return ADXResult(adx, di_plus, di_minus, len(rows))
