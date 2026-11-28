"""Assemble one immutable ``IndicatorSnapshot`` per timeframe per evaluation."""
from __future__ import annotations

from typing import Tuple

from ...market_data.models import MarketCandle
from ..config import SymbolProfile
from ..models import IndicatorSnapshot, MarketSeries
from .adx import adx_value
from .atr import atr_percent, atr_value
from .candle_metrics import build_candle_metrics
from .ema import ema_series, normalized_slope, separation_atr
from .market_structure import build_structure, detect_breakout, detect_range
from .rsi import rsi_value
from .volume import relative_volume
from .vwap import compute_vwap


def build_indicator_snapshot(series: MarketSeries, profile: SymbolProfile) -> IndicatorSnapshot:
    """Compute every indicator from completed candles at ``series.evaluation_time``.

    Boundary structure and breakout state are derived from the series *before*
    the last candle, so the breakout test itself cannot contaminate its own
    reference range.
    """
    candles: Tuple[MarketCandle, ...] = series.candles
    if not candles:
        return IndicatorSnapshot(timeframe=series.timeframe, candle_count=0,
                                 notes=("SERIES_EMPTY",))
    closes = series.closes
    atr = atr_value(candles, profile.atr_period)
    fast_series = ema_series(closes, profile.ema_fast_period)
    slow_series = ema_series(closes, profile.ema_slow_period)
    fast = fast_series[-1] if fast_series else None
    slow = slow_series[-1] if slow_series else None
    fast_slope = normalized_slope(fast_series, atr)
    slow_slope = normalized_slope(slow_series, atr)
    rsi = rsi_value(closes, profile.rsi_period)
    directional = adx_value(candles, profile.adx_period)
    vwap_result = compute_vwap(candles, profile.vwap_policy, profile.vwap_rolling_bars,
                               profile.volume_basis)
    volume = relative_volume(candles, profile.volume_window)
    structure = build_structure(candles, profile.swing_lookback, profile.structure_lookback)

    prior = candles[:-1] if len(candles) > 1 else candles
    range_state = detect_range(
        prior,
        lookback=profile.range_lookback,
        atr=atr,
        tolerance_atr=profile.range_tolerance_atr,
        min_touches=profile.range_min_touches,
        compression_atr=profile.consolidation_max_width_atr,
    )
    breakout = detect_breakout(candles, range_state, atr, profile.breakout_buffer_atr)
    metrics = build_candle_metrics(candles[-1], atr)

    notes = []
    if atr is None:
        notes.append("ATR_UNAVAILABLE")
    if fast is None or slow is None:
        notes.append("EMA_UNAVAILABLE")
    if vwap_result.value is None:
        notes.append("VWAP_UNAVAILABLE:" + vwap_result.note)
    if volume.relative is None:
        notes.append("VOLUME_UNAVAILABLE:" + volume.note)

    return IndicatorSnapshot(
        timeframe=series.timeframe,
        candle_count=len(candles),
        last_close=candles[-1].close,
        ema_fast=fast,
        ema_slow=slow,
        ema_fast_slope=fast_slope,
        ema_slow_slope=slow_slope,
        ema_separation_atr=separation_atr(fast, slow, atr),
        vwap=vwap_result.value,
        vwap_policy=vwap_result.basis,
        atr=atr,
        atr_percent=atr_percent(atr, candles[-1].close),
        rsi=rsi,
        adx=directional.adx,
        di_plus=directional.di_plus,
        di_minus=directional.di_minus,
        relative_volume=volume.relative,
        volume_median=volume.baseline,
        volume_basis=(profile.volume_basis if volume.baseline is not None else "UNAVAILABLE"),
        structure=structure,
        range_state=range_state,
        breakout=breakout,
        last_candle=metrics,
        notes=tuple(notes),
    )
