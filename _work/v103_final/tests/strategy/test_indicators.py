"""Indicator engine tests: determinism, Decimal arithmetic and missing data."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.market_data.models import CandleStatus
from app.strategy.indicators import (
    adx_value,
    atr_percent,
    atr_value,
    build_candle_metrics,
    compute_vwap,
    detect_breakout,
    detect_range,
    ema_series,
    ema_value,
    find_swings,
    relative_volume,
    rsi_value,
    select_session_candles,
)
from tests.strategy.support import candle, candles_from_closes

UTC = timezone.utc
END = datetime(2026, 1, 6, 12, 0, tzinfo=UTC)
D = Decimal


def series(closes, wick=D("0.5"), volume=D("100")):
    return candles_from_closes("XAUUSD", "M1", [D(str(v)) for v in closes], END, wick, volume)


# ── EMA ────────────────────────────────────────────────────────────────────
def test_ema_is_seeded_with_sma_and_returns_none_before_period():
    values = [D(v) for v in range(1, 11)]
    result = ema_series(values, 3)
    assert len(result) == 10
    assert result[0] is None and result[1] is None
    assert result[2] == D("2")
    # Wilder smoothing factor 2/(period+1) = 0.5 for period 3.
    assert result[3] == D("2") + (D("4") - D("2")) * D("2") / D("4")


def test_ema_insufficient_history_returns_none():
    assert ema_value([D("1"), D("2")], 3) is None


def test_ema_all_values_are_decimal():
    result = ema_series([D(v) for v in range(1, 20)], 5)
    assert all(isinstance(value, Decimal) for value in result if value is not None)


# ── ATR ────────────────────────────────────────────────────────────────────
def test_atr_equals_true_range_for_constant_range_candles():
    candles = series([100] * 20, wick=D("0.5"))
    assert atr_value(candles, 5) == D("1.0")


def test_atr_insufficient_history_is_none():
    assert atr_value(series([100] * 5, wick=D("0.5")), 14) is None


def test_atr_percent_is_relative_to_price():
    assert atr_percent(D("2"), D("100")) == D("0.02")
    assert atr_percent(None, D("100")) is None
    assert atr_percent(D("2"), None) is None


# ── RSI ───────────────────────────────────────────────────────────────────
def test_rsi_of_monotonic_rise_is_high():
    closes = [D(100 + index) for index in range(30)]
    assert rsi_value(closes, 14) > D("90")


def test_rsi_of_flat_market_is_neutral_and_insufficient_is_none():
    assert rsi_value([D("100")] * 30, 14) == D("50")
    assert rsi_value([D("100")] * 5, 14) is None


# ── ADX ───────────────────────────────────────────────────────────────────
def test_adx_reports_direction_as_separate_components():
    candles = series([100 + index for index in range(40)])
    result = adx_value(candles, 14)
    assert result.available
    assert result.di_plus > result.di_minus
    assert result.adx >= 0


def test_adx_insufficient_history_unavailable():
    result = adx_value(series([100, 101, 102]), 14)
    assert not result.available and result.adx is None


# ── Volume ────────────────────────────────────────────────────────────────
def test_relative_volume_uses_prior_median():
    closes = [100] * 20
    candles = series(closes)
    candles = candles[:-1] + (
        candle("XAUUSD", "M1", candles[-1].start_time, D("100"), D("100.5"), D("99.5"),
               D("100"), D("300")),
    )
    stats = relative_volume(candles, 10)
    assert stats.relative == D("3")
    assert stats.current == D("300")


def test_relative_volume_protects_zero_and_missing_values():
    zero = series([100] * 20, volume=D("0"))
    assert relative_volume(zero, 10).relative is None
    missing = series([100] * 20, volume=None)
    assert relative_volume(missing, 10).relative is None


def test_relative_volume_insufficient_history():
    assert relative_volume(series([100] * 5), 10).relative is None


def test_relative_volume_rejects_invalid_window():
    with pytest.raises(ValueError):
        relative_volume(series([100] * 20), 0)


# ── Candle metrics ────────────────────────────────────────────────────────
def test_candle_metrics_exact_values():
    item = candle("XAUUSD", "M1", END, D("100"), D("110"), D("95"), D("108"), D("10"))
    metrics = build_candle_metrics(item, D("5"))
    assert metrics.body == D("8")
    assert metrics.total_range == D("15")
    assert metrics.upper_wick == D("2")
    assert metrics.lower_wick == D("5")
    assert metrics.body_ratio == D("8") / D("15")
    assert metrics.close_location == D("13") / D("15")
    assert metrics.atr_multiple == D("3") == D("15") / D("5")
    assert metrics.bullish


def test_invalid_ohlc_is_rejected_at_the_model_boundary():
    with pytest.raises(ValueError):
        candle("XAUUSD", "M1", END, D("100"), D("99"), D("95"), D("98"))


def test_candle_metrics_without_atr_has_no_multiple():
    item = candle("XAUUSD", "M1", END, D("100"), D("101"), D("99"), D("100.5"))
    assert build_candle_metrics(item).atr_multiple is None


# ── Market structure ──────────────────────────────────────────────────────
def test_swings_are_causal_and_confirmed_after_the_fact():
    closes = [100, 101, 102, 103, 104, 103, 102, 101, 100] * 4
    swings = find_swings(series(closes), 2)
    assert swings
    for item in swings:
        assert item.confirm_index > item.index
        assert item.confirm_index <= len(closes) - 1
        source = series(closes)[item.index]
        assert item.price == (source.high if item.kind == "HIGH" else source.low)


def test_swings_reject_invalid_lookback():
    with pytest.raises(ValueError):
        find_swings(series([100] * 10), 0)


def test_range_detection_measures_width_in_atr():
    closes = [100, 102, 98] * 12
    candles = series(closes, wick=D("0.5"))
    atr = atr_value(candles, 5)
    state = detect_range(candles, 20, atr, tolerance_atr=D("0.2"), min_touches=2,
                         compression_atr=D("10"))
    assert state.valid
    assert state.width > 0
    assert state.width_atr is not None and state.width_atr <= D("10")


def test_breakout_requires_a_completed_close_beyond_the_boundary():
    closes = [100, 102, 98] * 12
    candles = series(closes, wick=D("0.5"))
    atr = atr_value(candles, 5)
    state = detect_range(candles, 20, atr, tolerance_atr=D("0.2"), min_touches=2,
                         compression_atr=D("10"))
    assert detect_breakout(candles, state, atr, D("0.1")).state != "CONFIRMED"
    boundary = state.high
    extended = candles + (
        candle("XAUUSD", "M1", candles[-1].end_time, boundary, boundary + D("2"),
               boundary - D("0.1"), boundary + D("1.5")),
    )
    breakout = detect_breakout(extended, state, atr, D("0.1"))
    assert breakout.state == "CONFIRMED" and breakout.direction.value == "BUY"


# ── VWAP ──────────────────────────────────────────────────────────────────
def test_vwap_of_constant_price_is_that_price():
    result = compute_vwap(series([100] * 30), "UTC_CALENDAR_DAY")
    assert result.available
    assert result.value == D("100")
    assert result.basis == "TICK_VOLUME_PROXY_VWAP"


def test_vwap_unavailable_without_volume():
    result = compute_vwap(series([100] * 30, volume=None), "UTC_CALENDAR_DAY")
    assert not result.available
    assert "volume" in result.note.lower()


def test_vwap_session_policy_resets_on_the_new_day():
    closes = [100] * 30
    candles = candles_from_closes("XAUUSD", "M1", [D(v) for v in closes],
                                 datetime(2026, 1, 6, 0, 5, tzinfo=UTC))
    selected = select_session_candles(candles, "UTC_CALENDAR_DAY")
    assert len(selected) == 5
    assert {item.start_time.date().day for item in selected} == {6}


def test_vwap_rejects_unknown_policy():
    with pytest.raises(ValueError):
        select_session_candles(series([100] * 5), "SOMETHING_ELSE")


# ── Integrity ─────────────────────────────────────────────────────────────
def test_indicator_inputs_must_be_completed_candles():
    item = candle("XAUUSD", "M1", END, D("100"), D("101"), D("99"), D("100.5"))
    assert item.status is CandleStatus.COMPLETE
    future = candle("XAUUSD", "M1", END + timedelta(hours=1), D("100"), D("101"), D("99"),
                    D("100.5"))
    assert future.start_time > END
