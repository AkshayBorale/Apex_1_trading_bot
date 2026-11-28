"""STRAT-11: explicit UTC calendar-day reset and true 24-hour rolling VWAP."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.strategy.config import DEFAULT_PROFILES, VWAP_POLICY_STATUS
from app.strategy.indicators import compute_vwap, select_session_candles
from tests.strategy.support import candle, candles_from_closes

D = Decimal
UTC = timezone.utc


def test_utc_calendar_day_resets_at_utc_midnight():
    end = datetime(2026, 1, 6, 0, 5, tzinfo=UTC)
    candles = candles_from_closes("XAUUSD", "M1", [100] * 10, end)
    selected = select_session_candles(candles, "UTC_CALENDAR_DAY")
    assert len(selected) == 5
    assert {item.start_time.date().day for item in selected} == {6}
    assert all(item.start_time.hour == 0 for item in selected)


def test_policy_is_explicitly_a_calendar_day_not_a_venue_session():
    assert "UTC calendar-day" in VWAP_POLICY_STATUS
    assert DEFAULT_PROFILES["XAUUSD"].vwap_policy == "UTC_CALENDAR_DAY"


def test_crypto_profiles_use_a_rolling_24h_window():
    assert DEFAULT_PROFILES["BTCUSD"].vwap_policy == "ROLLING_24H"
    assert DEFAULT_PROFILES["ETHUSD"].vwap_policy == "ROLLING_24H"


def test_rolling_24h_uses_elapsed_time_not_a_bar_count():
    end = datetime(2026, 1, 6, 12, 0, tzinfo=UTC)
    candles = candles_from_closes("BTCUSD", "M5", [100] * 320, end)
    selected = select_session_candles(candles, "ROLLING_24H")
    assert len(selected) == 288
    assert selected[0].end_time > candles[-1].end_time - timedelta(hours=24)
    assert selected[-1] is candles[-1]


def test_rolling_window_handles_different_candle_durations():
    end = datetime(2026, 1, 6, 12, 0, tzinfo=UTC)
    m1 = candles_from_closes("BTCUSD", "M1", [100] * 300, end)
    m5 = candles_from_closes("BTCUSD", "M5", [100] * 60, end)
    selected_m1 = select_session_candles(m1, "ROLLING_24H")
    selected_m5 = select_session_candles(m5, "ROLLING_24H")
    assert len(selected_m1) == 300 and len(selected_m5) == 60
    assert selected_m1[0].start_time == selected_m5[0].start_time


def test_rolling_window_tolerates_missing_candles_without_fabricating_any():
    end = datetime(2026, 1, 6, 12, 0, tzinfo=UTC)
    first = [candle("BTCUSD", "M1", end - timedelta(hours=4) + timedelta(minutes=i),
                    D("100"), D("100.5"), D("99.5"), D("100")) for i in range(10)]
    second = [candle("BTCUSD", "M1", end - timedelta(minutes=10) + timedelta(minutes=i),
                     D("100"), D("100.5"), D("99.5"), D("100")) for i in range(10)]
    selected = select_session_candles(tuple(first + second), "ROLLING_24H")
    assert len(selected) == 20
    assert set(selected).issubset(set(first + second))


def test_rolling_bars_remains_an_explicit_fallback():
    end = datetime(2026, 1, 6, 12, 0, tzinfo=UTC)
    candles = candles_from_closes("BTCUSD", "M1", [100] * 30, end)
    assert len(select_session_candles(candles, "ROLLING_BARS", rolling_bars=7)) == 7


def test_zero_and_missing_volume_remain_unavailable():
    end = datetime(2026, 1, 6, 12, 0, tzinfo=UTC)
    zero = candles_from_closes("BTCUSD", "M1", [100] * 30, end, volume=D("0"))
    missing = candles_from_closes("BTCUSD", "M1", [100] * 30, end, volume=None)
    assert not compute_vwap(zero, "ROLLING_24H").available
    assert not compute_vwap(missing, "ROLLING_24H").available


def test_tick_volume_proxy_label_is_preserved():
    end = datetime(2026, 1, 6, 12, 0, tzinfo=UTC)
    candles = candles_from_closes("XAUUSD", "M1", [100] * 30, end)
    result = compute_vwap(candles, "UTC_CALENDAR_DAY")
    assert result.value == D("100")
    assert result.basis == "TICK_VOLUME_PROXY_VWAP"
