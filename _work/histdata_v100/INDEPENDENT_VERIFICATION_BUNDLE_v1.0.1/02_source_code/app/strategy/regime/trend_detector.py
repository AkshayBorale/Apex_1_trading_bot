"""Trend classification combining EMA, slope, structure, VWAP and ADX.

No single indicator can establish a trend. EMA alignment alone is explicitly
insufficient: the detector requires either supportive price structure or a
supportive EMA slope in the same direction.
"""
from __future__ import annotations

from decimal import Decimal

from ..config import SymbolProfile
from ..models import IndicatorSnapshot, TrendAssessment
from ..numeric import ONE, ZERO, safe_div


def assess_trend(m5: IndicatorSnapshot, profile: SymbolProfile) -> TrendAssessment:
    ema_bullish = (m5.ema_fast is not None and m5.ema_slow is not None
                   and m5.ema_fast > m5.ema_slow)
    ema_bearish = (m5.ema_fast is not None and m5.ema_slow is not None
                   and m5.ema_fast < m5.ema_slow)
    slope_up = m5.ema_fast_slope is not None and m5.ema_fast_slope > 0
    slope_down = m5.ema_fast_slope is not None and m5.ema_fast_slope < 0
    structure_bullish = m5.structure is not None and m5.structure.trend == "BULLISH"
    structure_bearish = m5.structure is not None and m5.structure.trend == "BEARISH"
    vwap_bullish = bool(m5.price_above_vwap) if m5.price_above_vwap is not None else False
    vwap_bearish = (m5.price_above_vwap is False)
    adx_strong = m5.adx is not None and m5.adx >= profile.adx_trend_threshold
    di_bullish = m5.di_plus is not None and m5.di_minus is not None and m5.di_plus > m5.di_minus
    di_bearish = m5.di_plus is not None and m5.di_minus is not None and m5.di_minus > m5.di_plus
    adx_supports = adx_strong and (di_bullish or di_bearish)

    bull_votes = sum(1 for flag in (ema_bullish, slope_up, structure_bullish, vwap_bullish,
                                    adx_strong and di_bullish) if flag)
    bear_votes = sum(1 for flag in (ema_bearish, slope_down, structure_bearish, vwap_bearish,
                                    adx_strong and di_bearish) if flag)
    bull_established = ema_bullish and (structure_bullish or slope_up) and bull_votes >= 2
    bear_established = ema_bearish and (structure_bearish or slope_down) and bear_votes >= 2
    if bull_established and not bear_established:
        direction = "BULLISH"
        strength = safe_div(Decimal(bull_votes), Decimal(5), ZERO)
        slope_supports = slope_up
        structure_supports = structure_bullish
        vwap_supports = vwap_bullish
        di_supports = di_bullish
    elif bear_established and not bull_established:
        direction = "BEARISH"
        strength = safe_div(Decimal(bear_votes), Decimal(5), ZERO)
        slope_supports = slope_down
        structure_supports = structure_bearish
        vwap_supports = vwap_bearish
        di_supports = di_bearish
    else:
        direction = "NONE"
        strength = ZERO
        slope_supports = False
        structure_supports = False
        vwap_supports = False
        di_supports = False
    return TrendAssessment(
        direction=direction,
        strength=min(ONE, strength or ZERO),
        ema_bullish=ema_bullish,
        ema_bearish=ema_bearish,
        slope_supports=slope_supports,
        structure_supports=structure_supports,
        vwap_supports=vwap_supports,
        adx_supports=adx_supports,
    )
