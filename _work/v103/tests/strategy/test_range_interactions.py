"""STRAT-08: consecutive boundary candles are one visit, not many touches."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.indicators import detect_range
from tests.strategy.support import candle, range_context

D = Decimal
UTC = timezone.utc
START = datetime(2026, 1, 6, 8, 0, tzinfo=UTC)


def m5_candles(highs, lows):
    output = []
    for index, (high, low) in enumerate(zip(highs, lows)):
        mid = (D(str(high)) + D(str(low))) / D("2")
        output.append(candle("XAUUSD", "M5", START + timedelta(minutes=5 * index),
                             mid, D(str(high)), D(str(low)), mid))
    return tuple(output)


def detect(highs, lows, min_touches=1):
    candles = m5_candles(highs, lows)
    return detect_range(candles, lookback=len(candles), atr=D("1"),
                        tolerance_atr=D("0.30"), min_touches=min_touches,
                        compression_atr=D("10"))


def test_consecutive_candles_at_a_boundary_count_as_one_visit():
    state = detect([10, 10, 10, 5, 5, 5, 5, 5, 5, 5],
                   [4, 4, 4, 4, 4, 4, 4, 4, 4, 4])
    assert state.touches_high == 1
    assert state.touches_low == 1


def test_price_leaving_and_returning_counts_as_a_second_visit():
    state = detect([10, 10, 10, 5, 5, 10, 10, 5, 5, 5],
                   [4, 4, 4, 4, 4, 4, 4, 4, 4, 4])
    assert state.touches_high == 2


def test_two_separate_low_tests_are_counted_separately():
    state = detect([10, 10, 10, 10, 10, 10, 10, 10, 10, 10],
                   [4, 4, 4, 8, 8, 4, 4, 8, 8, 8])
    assert state.touches_low == 2


def test_insufficient_distinct_interactions_invalidate_the_range():
    state = detect([10, 10, 10, 5, 5, 5, 5, 5, 5, 5],
                   [4, 4, 4, 4, 4, 5, 5, 5, 5, 5], min_touches=2)
    assert state.touches_high == 1 and state.touches_low == 1
    assert not state.valid


def test_width_and_width_atr_are_unchanged_by_clustering():
    state = detect([10, 10, 10, 5, 5, 10, 10, 5, 5, 5],
                   [4, 4, 4, 4, 4, 4, 4, 4, 4, 4])
    assert state.width == D("6")
    assert state.width_atr == D("6")


def test_detection_is_deterministic():
    first = detect([10, 10, 10, 5, 5, 10, 10, 5, 5, 5],
                   [4, 4, 4, 4, 4, 4, 4, 4, 4, 4])
    second = detect([10, 10, 10, 5, 5, 10, 10, 5, 5, 5],
                    [4, 4, 4, 4, 4, 4, 4, 4, 4, 4])
    assert first == second


def test_range_fixture_still_qualifies_after_clustering():
    ctx = range_context("XAUUSD")
    state = ctx.m5_indicators.range_state
    assert state.valid
    assert state.touches_high >= ctx.profile.range_min_touches
    assert state.touches_low >= ctx.profile.range_min_touches
    engine = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))
    assert engine.evaluate_context(ctx).selected
