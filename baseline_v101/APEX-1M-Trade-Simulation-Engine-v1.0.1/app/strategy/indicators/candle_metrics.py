"""Candle shape metrics used by strategy-specific candle evidence."""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from ...market_data.models import MarketCandle
from ..models import CandleMetrics
from ..numeric import ZERO, safe_div


def build_candle_metrics(candle: MarketCandle, atr: Optional[Decimal] = None) -> CandleMetrics:
    """Body, wicks, close location and ATR-normalised range for one candle."""
    total_range = candle.high - candle.low
    body = abs(candle.close - candle.open)
    upper_wick = candle.high - max(candle.open, candle.close)
    lower_wick = min(candle.open, candle.close) - candle.low
    body_ratio = safe_div(body, total_range, ZERO)
    close_location = safe_div(candle.close - candle.low, total_range, ZERO)
    atr_multiple = None
    if atr is not None and atr > 0:
        atr_multiple = total_range / atr
    return CandleMetrics(
        body=body,
        total_range=total_range,
        upper_wick=upper_wick,
        lower_wick=lower_wick,
        body_ratio=body_ratio,
        close_location=close_location,
        atr_multiple=atr_multiple,
        bullish=candle.close > candle.open,
        high=candle.high,
        low=candle.low,
    )
