"""Volatility classification from completed M5 candles.

Absolute ATR is never compared across instruments: every comparison is an
ATR-percentage ratio against that instrument's own recent baseline.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional, Sequence

from ...market_data.models import MarketCandle
from ..config import SymbolProfile
from ..enums import VolatilityClass
from ..indicators.atr import atr_percent, atr_series
from ..indicators.candle_metrics import build_candle_metrics
from ..models import VolatilityAssessment
from ..numeric import ONE, median, safe_div

ELEVATED_RATIO = Decimal("1.30")


def assess_volatility(candles: Sequence[MarketCandle], profile: SymbolProfile) -> VolatilityAssessment:
    if not candles:
        return VolatilityAssessment(VolatilityClass.NORMAL, None, None, None, None, False)
    atr_series_values = atr_series(candles, profile.atr_period)
    percentages = []
    for index, value in enumerate(atr_series_values):
        if value is None:
            continue
        percentages.append(atr_percent(value, candles[index].close))
    percentages = [value for value in percentages if value is not None and value > 0]
    current_atr = atr_series_values[-1] if atr_series_values else None
    current_percent = percentages[-1] if percentages else None
    baseline = median(percentages[-max(profile.atr_period * 4, 30):]) if percentages else None
    ratio = safe_div(current_percent, baseline) if current_percent and baseline else None
    if current_atr is None or ratio is None:
        return VolatilityAssessment(VolatilityClass.NORMAL, current_atr, current_percent,
                                    baseline, ratio, False)
    if ratio >= profile.atr_high_multiple:
        classification = VolatilityClass.ABNORMAL
    elif ratio >= ELEVATED_RATIO:
        classification = VolatilityClass.ELEVATED
    elif ratio <= profile.atr_low_multiple:
        classification = VolatilityClass.LOW
    else:
        classification = VolatilityClass.NORMAL
    metrics = build_candle_metrics(candles[-1], current_atr)
    confirmed = (
        classification is VolatilityClass.ABNORMAL
        and metrics.atr_multiple is not None
        and metrics.atr_multiple >= profile.atr_high_multiple
        and metrics.body_ratio >= Decimal("0.55")
    )
    return VolatilityAssessment(classification, current_atr, current_percent, baseline,
                                ratio, confirmed)


def volatility_score(assessment: VolatilityAssessment) -> Optional[Decimal]:
    """Suitability of current volatility for a scalp-style structural entry."""
    if assessment.ratio is None:
        return None
    if assessment.classification is VolatilityClass.ABNORMAL:
        return Decimal("0.10") if assessment.shock_confirmed else Decimal("0")
    if assessment.classification is VolatilityClass.LOW:
        return Decimal("0.35")
    if assessment.classification is VolatilityClass.ELEVATED:
        return Decimal("0.70")
    return ONE
