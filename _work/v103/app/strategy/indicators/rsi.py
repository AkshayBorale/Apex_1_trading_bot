"""Wilder Relative Strength Index.

RSI is momentum evidence only. Fixed overbought/oversold levels are never used
as automatic reversal or rejection signals in this engine.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional, Sequence, Tuple

from ..numeric import ZERO, dec


def rsi_series(closes: Sequence[Decimal], period: int) -> Tuple[Optional[Decimal], ...]:
    if type(period) is not int or period <= 0:
        raise ValueError("RSI period must be a positive integer")
    values = [dec(value, "rsi input") for value in closes]
    output = [None] * len(values)
    if len(values) <= period:
        return tuple(output)
    gains = ZERO
    losses = ZERO
    for index in range(1, period + 1):
        change = values[index] - values[index - 1]
        if change > 0:
            gains += change
        else:
            losses += -change
    average_gain = gains / Decimal(period)
    average_loss = losses / Decimal(period)
    output[period] = _rsi(average_gain, average_loss)
    for index in range(period + 1, len(values)):
        change = values[index] - values[index - 1]
        gain = change if change > 0 else ZERO
        loss = -change if change < 0 else ZERO
        average_gain = (average_gain * Decimal(period - 1) + gain) / Decimal(period)
        average_loss = (average_loss * Decimal(period - 1) + loss) / Decimal(period)
        output[index] = _rsi(average_gain, average_loss)
    return tuple(output)


def _rsi(average_gain: Decimal, average_loss: Decimal) -> Decimal:
    if average_loss == 0:
        return Decimal(100) if average_gain > 0 else Decimal(50)
    relative_strength = average_gain / average_loss
    return Decimal(100) - (Decimal(100) / (Decimal(1) + relative_strength))


def rsi_value(closes: Sequence[Decimal], period: int) -> Optional[Decimal]:
    series = rsi_series(closes, period)
    return series[-1] if series else None
