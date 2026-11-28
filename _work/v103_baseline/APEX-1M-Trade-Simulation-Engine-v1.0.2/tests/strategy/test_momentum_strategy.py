"""Momentum-continuation strategy: an entry path that does not need a pullback."""
from __future__ import annotations

from decimal import Decimal

from app.strategy.enums import RejectionReason, StrategyType
from tests.strategy.test_trend_strategy import build, trace
from tests.strategy.support import trend_context

D = Decimal


def momentum_candidate(result):
    for candidate in result.candidates:
        if candidate.strategy is StrategyType.MOMENTUM_CONTINUATION:
            return candidate
    return None


def test_strong_continuation_candle_produces_a_momentum_candidate():
    ctx, engine = build(trend_context)
    result = engine.evaluate_context(ctx, select_portfolio=False)
    candidate = momentum_candidate(result)
    assert candidate is not None, "momentum path must evaluate inside an established trend"
    assert candidate.stop_loss < candidate.entry_reference < candidate.take_profit


def test_weak_candle_body_is_low_momentum():
    ctx, engine = build(trend_context, momentum_min_body_ratio=D("0.99"))
    result = engine.evaluate_context(ctx)
    item = trace(result, StrategyType.MOMENTUM_CONTINUATION)
    assert RejectionReason.LOW_MOMENTUM in item.rejection_reasons


def test_excessive_opposing_wick_is_low_momentum():
    ctx, engine = build(trend_context, momentum_max_opposing_wick_ratio=D("0.0"))
    result = engine.evaluate_context(ctx)
    item = trace(result, StrategyType.MOMENTUM_CONTINUATION)
    assert RejectionReason.LOW_MOMENTUM in item.rejection_reasons


def test_chasing_an_extended_candle_is_rejected():
    ctx, engine = build(trend_context, momentum_max_extension_atr=D("0.10"))
    result = engine.evaluate_context(ctx)
    item = trace(result, StrategyType.MOMENTUM_CONTINUATION)
    assert RejectionReason.ENTRY_TOO_EXTENDED in item.rejection_reasons


def test_inadequate_target_space_is_rejected():
    ctx, engine = build(trend_context, min_reward_risk=D("20"))
    result = engine.evaluate_context(ctx)
    item = trace(result, StrategyType.MOMENTUM_CONTINUATION)
    assert RejectionReason.RR_BELOW_MINIMUM in item.rejection_reasons


def test_momentum_is_measured_separately_from_trend_pullback():
    ctx, engine = build(trend_context, {"pullback": False})
    result = engine.evaluate_context(ctx)
    trend = trace(result, StrategyType.TREND_CONTINUATION)
    momentum = trace(result, StrategyType.MOMENTUM_CONTINUATION)
    assert RejectionReason.PULLBACK_NOT_CONFIRMED in trend.rejection_reasons
    assert momentum is not None, "momentum must still be evaluated without a pullback"
