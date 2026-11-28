"""STRAT-06 / STRAT-07: breakout events, invalidation and retest validation."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.enums import Direction, RejectionReason, StrategyType
from app.strategy.market_adapter import build_context
from app.strategy.models import MarketSeries
from app.strategy.strategies.breakout_event import (
    EVENT_ACTIVE,
    EVENT_INVALIDATED,
    active_breakout_event,
    find_breakout_events,
    prior_breakout_event,
)
from tests.strategy.helpers import profile_for
from tests.strategy.support import (
    breakout_context,
    candle,
    make_snapshot,
    retest_context,
)
from tests.strategy.test_trend_strategy import trace

D = Decimal
TICK = D("0.01")


def q(value):
    return Decimal(value).quantize(TICK)


def bar(symbol, start, open_, high, low, close):
    open_, close = q(open_), q(close)
    high, low = q(high), q(low)
    return candle(symbol, "M1", start, open_, max(high, open_, close),
                  min(low, open_, close), close)


def context_with_m1(ctx, candles, end_time):
    snapshot = make_snapshot(ctx.symbol, end_time, candles[-1], ctx.m5.last,
                             spread=ctx.spread_price, meta=ctx.snapshot.metadata)
    return build_context(
        snapshot,
        MarketSeries(ctx.symbol, "M1", tuple(candles), end_time),
        MarketSeries(ctx.symbol, "M5", ctx.m5.candles, end_time),
        ctx.profile,
        require_eligible=True,
    )


# ── Event creation ────────────────────────────────────────────────────────
def test_confirmed_breakout_creates_one_active_event():
    ctx = breakout_context("XAUUSD", trigger=True)
    events = find_breakout_events(ctx, ctx.profile)
    assert len(events) == 1
    event = events[0]
    assert event.status == EVENT_ACTIVE and event.direction is Direction.BUY
    assert event.event_id.startswith("BEV_")
    assert event.breakout_candle_start == ctx.m1.last.start_time
    assert active_breakout_event(ctx, ctx.profile).event_id == event.event_id


def test_event_identity_is_stable_for_identical_inputs():
    ctx = breakout_context("XAUUSD", trigger=True)
    first = find_breakout_events(ctx, ctx.profile)
    second = find_breakout_events(ctx, ctx.profile)
    assert [item.event_id for item in first] == [item.event_id for item in second]


def test_wick_only_breach_never_creates_an_event():
    ctx = breakout_context("XAUUSD", trigger=False)
    assert find_breakout_events(ctx, ctx.profile) == ()
    assert active_breakout_event(ctx, ctx.profile) is None


def test_weak_close_beyond_the_boundary_never_creates_an_event():
    ctx = breakout_context("XAUUSD", trigger=True)
    state = ctx.m5_indicators.range_state
    atr = ctx.m5_indicators.atr
    buffer = atr * ctx.profile.breakout_buffer_atr
    close = state.high + buffer + D("0.05")
    open_ = close - atr * D("0.20")
    weak = bar(ctx.symbol, ctx.m1.last.start_time, open_, close + atr * D("0.40"),
               open_ - atr * D("0.10"), close)
    assert find_breakout_events(
        replace_context(ctx, ctx.m1.candles[:-1] + (weak,)), ctx.profile) == ()


def replace_context(ctx, candles):
    return context_with_m1(ctx, candles, ctx.evaluation_time)


def test_weak_breakout_is_rejected_by_the_strategy_with_false_breakout():
    ctx = breakout_context("XAUUSD", trigger=True)
    state = ctx.m5_indicators.range_state
    atr = ctx.m5_indicators.atr
    close = state.high + atr * ctx.profile.breakout_buffer_atr + D("0.05")
    open_ = close - atr * D("0.20")
    weak = bar(ctx.symbol, ctx.m1.last.start_time, open_, close + atr * D("0.40"),
               open_ - atr * D("0.10"), close)
    forged = context_with_m1(ctx, ctx.m1.candles[:-1] + (weak,), ctx.evaluation_time)
    engine = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))
    result = engine.evaluate_context(forged)
    assert RejectionReason.FALSE_BREAKOUT in trace(
        result, StrategyType.BREAKOUT).rejection_reasons


# ── Lifecycle ─────────────────────────────────────────────────────────────
def invalidation_candle(ctx):
    state = ctx.m5_indicators.range_state
    atr = ctx.m5_indicators.atr
    boundary = state.high
    start = ctx.m1.last.end_time
    return bar(ctx.symbol, start, boundary + atr * D("0.20"),
               boundary + atr * D("0.30"), boundary - atr * D("0.60"),
               boundary - atr * D("0.50"))


def new_breakout_candle(ctx, start):
    state = ctx.m5_indicators.range_state
    atr = ctx.m5_indicators.atr
    boundary = state.high
    open_ = boundary - atr * D("0.10")
    close = boundary + atr * D("1.90")
    return bar(ctx.symbol, start, open_, close + atr * D("0.30"),
               open_ - atr * D("0.30"), close)


def test_failed_boundary_invalidates_the_event():
    ctx = breakout_context("XAUUSD", trigger=True)
    broken = invalidation_candle(ctx)
    forged = context_with_m1(ctx, ctx.m1.candles + (broken,), broken.end_time)
    events = find_breakout_events(forged, forged.profile)
    assert len(events) == 1 and events[0].status == EVENT_INVALIDATED
    assert active_breakout_event(forged, forged.profile) is None


def test_new_breakout_after_invalidation_creates_a_new_event():
    ctx = breakout_context("XAUUSD", trigger=True)
    broken = invalidation_candle(ctx)
    rebuilt = new_breakout_candle(ctx, broken.end_time)
    forged = context_with_m1(ctx, ctx.m1.candles + (broken, rebuilt), rebuilt.end_time)
    events = find_breakout_events(forged, forged.profile)
    assert [item.status for item in events] == [EVENT_INVALIDATED, EVENT_ACTIVE]
    assert events[0].event_id != events[1].event_id


def test_expired_breakout_cannot_validate_a_retest():
    profile = profile_for("XAUUSD", retest_lookback=2)
    profiles = dict(DEFAULT_PROFILES)
    profiles["XAUUSD"] = profile
    ctx = retest_context("XAUUSD", hold=True, profile=profile)
    engine = StrategyEngine(StrategyConfig(profiles=profiles))
    result = engine.evaluate_context(ctx)
    assert RejectionReason.RETEST_FAILED in trace(
        result, StrategyType.BREAKOUT_RETEST).rejection_reasons
    assert not any(item.strategy is StrategyType.BREAKOUT_RETEST for item in result.selected)


def test_retest_without_an_event_is_rejected():
    ctx = breakout_context("XAUUSD", trigger=False)
    engine = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))
    result = engine.evaluate_context(ctx)
    assert RejectionReason.RETEST_FAILED in trace(
        result, StrategyType.BREAKOUT_RETEST).rejection_reasons


def test_failed_boundary_retest_is_rejected():
    ctx = retest_context("XAUUSD", hold=False)
    engine = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))
    result = engine.evaluate_context(ctx)
    assert RejectionReason.RETEST_FAILED in trace(
        result, StrategyType.BREAKOUT_RETEST).rejection_reasons
    assert not any(item.strategy is StrategyType.BREAKOUT_RETEST for item in result.selected)


def test_prior_breakout_event_requires_an_earlier_confirmation_candle():
    ctx = breakout_context("XAUUSD", trigger=True)
    # The current candle is the breakout itself, so no *prior* event exists.
    assert prior_breakout_event(ctx, ctx.profile) is None
    retest = retest_context("XAUUSD", hold=True)
    event = prior_breakout_event(retest, retest.profile)
    assert event is not None and event.breakout_index < len(retest.m1.candles) - 1
