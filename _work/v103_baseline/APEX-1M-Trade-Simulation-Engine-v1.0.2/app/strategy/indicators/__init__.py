"""Deterministic, side-effect-free indicator functions (Decimal only)."""
from .ema import ema_series, ema_value, normalized_slope
from .vwap import VWAPResult, compute_vwap, select_session_candles
from .atr import atr_percent, atr_series, atr_value, true_ranges
from .rsi import rsi_series, rsi_value
from .adx import ADXResult, adx_series, adx_value
from .volume import VolumeStats, relative_volume
from .candle_metrics import build_candle_metrics
from .market_structure import (
    Swing,
    build_structure,
    detect_range,
    detect_breakout,
    find_swings,
    nearest_resistance,
    nearest_support,
)

__all__ = [
    "ADXResult", "Swing", "VWAPResult", "VolumeStats", "adx_series", "adx_value",
    "atr_percent", "atr_series", "atr_value", "build_candle_metrics", "build_structure",
    "compute_vwap", "detect_breakout", "detect_range", "ema_series", "ema_value",
    "find_swings", "nearest_resistance", "nearest_support", "normalized_slope",
    "relative_volume", "rsi_series", "rsi_value", "select_session_candles",
    "true_ranges",
]
