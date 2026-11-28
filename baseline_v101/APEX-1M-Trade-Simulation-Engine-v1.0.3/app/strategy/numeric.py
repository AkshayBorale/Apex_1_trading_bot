"""Deterministic Decimal helpers.

The Strategy Engine never uses binary floats for prices, distances, ratios or
scores. Every helper rejects non-finite values and returns ``None`` where a
computation is not defined, so callers must handle absence explicitly.
"""
from __future__ import annotations

from decimal import Decimal, DivisionByZero, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from statistics import median as _statistics_median
from typing import Iterable, List, Optional, Sequence

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")


def dec(value, name: str = "value") -> Decimal:
    """Coerce to Decimal; reject bool, NaN and Infinity."""
    if isinstance(value, bool):
        raise ValueError(f"{name} must be numeric, not bool")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, str):
        result = Decimal(value)
    else:
        raise ValueError(f"{name} must be Decimal, int or numeric string")
    if not result.is_finite():
        raise ValueError(f"{name} must be finite")
    return result


def optional_dec(value, name: str = "value") -> Optional[Decimal]:
    return None if value is None else dec(value, name)


def clamp(value: Decimal, low: Decimal = ZERO, high: Decimal = ONE) -> Decimal:
    if value < low:
        return low
    if value > high:
        return high
    return value


def safe_div(numerator, denominator, default=None) -> Optional[Decimal]:
    """Divide two Decimals; return ``default`` on zero/non-finite input."""
    try:
        num = dec(numerator, "numerator")
        den = dec(denominator, "denominator")
    except ValueError:
        return default
    if den == 0:
        return default
    try:
        result = num / den
    except (DivisionByZero, InvalidOperation):
        return default
    return result if result.is_finite() else default


def mean(values: Sequence[Decimal]) -> Optional[Decimal]:
    if not values:
        return None
    total = sum(values, ZERO)
    return safe_div(total, Decimal(len(values)))


def median(values: Sequence[Decimal]) -> Optional[Decimal]:
    if not values:
        return None
    # statistics.median on Decimal is exact for both odd and even lengths.
    return _statistics_median(values)


def quantize_down(price: Decimal, tick: Decimal) -> Decimal:
    """Snap toward zero/negative infinity on the tick grid (conservative for BUY stops)."""
    if tick <= 0:
        raise ValueError("tick must be positive")
    units = (price / tick).to_integral_value(rounding=ROUND_FLOOR)
    return units * tick


def quantize_up(price: Decimal, tick: Decimal) -> Decimal:
    if tick <= 0:
        raise ValueError("tick must be positive")
    units = (price / tick).to_integral_value(rounding=ROUND_CEILING)
    return units * tick


def quantize_nearest(price: Decimal, tick: Decimal) -> Decimal:
    if tick <= 0:
        raise ValueError("tick must be positive")
    units = (price / tick).to_integral_value(rounding=ROUND_HALF_UP)
    return units * tick


def is_aligned(price: Decimal, tick: Decimal) -> bool:
    if tick <= 0:
        return False
    return (price / tick) % 1 == 0


def as_score(value: Optional[Decimal]) -> Optional[Decimal]:
    """Clamp evidence strength into [0, 1]."""
    if value is None:
        return None
    return clamp(dec(value))


def r_round(value: Optional[Decimal], places: int = 6) -> Optional[Decimal]:
    """Round for reporting only; never used for risk geometry."""
    if value is None:
        return None
    quantum = Decimal(1).scaleb(-places)
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


def strip_nones(values: Iterable[Optional[Decimal]]) -> List[Decimal]:
    return [value for value in values if value is not None]
