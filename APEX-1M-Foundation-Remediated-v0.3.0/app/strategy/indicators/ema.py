"""EMA20 / EMA50 with causal slope and ATR-normalised separation."""
from __future__ import annotations

from decimal import Decimal
from typing import Optional, Sequence, Tuple

from ..numeric import ZERO, dec, safe_div


def ema_series(values: Sequence[Decimal], period: int) -> Tuple[Optional[Decimal], ...]:
    """Classic EMA seeded by the simple mean of the first ``period`` values.

    Returns ``None`` for indices with insufficient history. Only past values are
    ever read, so the series is causal by construction.
    """
    if type(period) is not int or period <= 0:
        raise ValueError("EMA period must be a positive integer")
    clean = [dec(value, "ema input") for value in values]
    output = [None] * len(clean)
    if len(clean) < period:
        return tuple(output)
    seed = sum(clean[:period], ZERO) / Decimal(period)
    output[period - 1] = seed
    multiplier = Decimal(2) / Decimal(period + 1)
    previous = seed
    for index in range(period, len(clean)):
        previous = (clean[index] - previous) * multiplier + previous
        output[index] = previous
    return tuple(output)


def ema_value(values: Sequence[Decimal], period: int) -> Optional[Decimal]:
    series = ema_series(values, period)
    return series[-1] if series else None


def normalized_slope(series: Sequence[Optional[Decimal]], atr: Optional[Decimal],
                     bars: int = 3) -> Optional[Decimal]:
    """Change over ``bars`` divided by ATR (dimensionless trend strength).

    ``None`` when the EMA, ATR or required history is unavailable.
    """
    if type(bars) is not int or bars <= 0:
        raise ValueError("slope bars must be a positive integer")
    if atr is None or atr <= 0 or len(series) <= bars:
        return None
    current = series[-1]
    previous = series[-1 - bars]
    if current is None or previous is None:
        return None
    return safe_div(current - previous, atr)


def separation_atr(fast: Optional[Decimal], slow: Optional[Decimal],
                   atr: Optional[Decimal]) -> Optional[Decimal]:
    if fast is None or slow is None or atr is None or atr <= 0:
        return None
    return abs(fast - slow) / atr
