"""Volume participation measures with explicit missing/zero protection."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, Sequence

from ...market_data.models import MarketCandle
from ..numeric import ZERO, dec, median, safe_div


@dataclass(frozen=True)
class VolumeStats:
    current: Optional[Decimal]
    baseline: Optional[Decimal]
    relative: Optional[Decimal]
    window: int
    note: str = ""


def relative_volume(candles: Sequence[MarketCandle], window: int) -> VolumeStats:
    """Current completed volume divided by the median of the prior ``window``.

    The baseline excludes the current candle, so the measure is causal. Any
    missing volume, insufficient history or zero median returns ``None`` rather
    than an invented value.
    """
    if type(window) is not int or window <= 0:
        raise ValueError("volume window must be a positive integer")
    if len(candles) < window + 1:
        return VolumeStats(None, None, None, window, "insufficient history")
    current = candles[-1].volume
    if current is None:
        return VolumeStats(None, None, None, window, "current volume unavailable")
    history = [candle.volume for candle in candles[-1 - window:-1]]
    if any(value is None for value in history):
        return VolumeStats(dec(current), None, None, window, "baseline volume incomplete")
    baseline = median([dec(value, "volume") for value in history])
    if baseline is None or baseline <= 0:
        return VolumeStats(dec(current), baseline, None, window, "zero baseline volume")
    return VolumeStats(dec(current), baseline, safe_div(dec(current), baseline), window)
