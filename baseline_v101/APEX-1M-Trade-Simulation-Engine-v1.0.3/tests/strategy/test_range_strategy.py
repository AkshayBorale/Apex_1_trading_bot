"""Range-reversal strategy: boundary rejection, invalidation and cost checks."""
from __future__ import annotations

from decimal import Decimal

from app.strategy.enums import Direction, RejectionReason, StrategyType
from tests.strategy.test_trend_strategy import build, trace
from tests.strategy.support import range_context

D = Decimal


def test_support_rejection_produces_a_qualified_buy():
    ctx, engine = build(range_context)
    result = engine.evaluate_context(ctx)
    (candidate,) = result.selected
    assert candidate.strategy is StrategyType.RANGE_REVERSAL
    assert candidate.direction is Direction.BUY
    assert candidate.stop_loss < ctx.regime.range_state.low
    assert candidate.take_profit <= ctx.regime.range_state.high
    assert candidate.net_reward_risk_ratio >= ctx.profile.min_reward_risk


def test_resistance_rejection_produces_a_qualified_sell():
    ctx, engine = build(range_context, {"direction": "SELL"})
    (candidate,) = engine.evaluate_context(ctx).selected
    assert candidate.direction is Direction.SELL
    assert candidate.stop_loss > ctx.regime.range_state.high
    assert candidate.take_profit >= ctx.regime.range_state.low


def test_range_reversal_needs_no_bullish_ema_crossover():
    ctx, engine = build(range_context)
    (candidate,) = engine.evaluate_context(ctx).selected
    assert not ctx.m5_indicators.ema_separation_atr or ctx.m5_indicators.ema_separation_atr < Decimal("0.5")
    assert candidate.quality_grade.value in ("A", "B")


def test_too_narrow_range_is_not_tradable():
    ctx, engine = build(range_context, {"half_width": D("0.10")})
    result = engine.evaluate_context(ctx)
    assert result.regime.regime.value != "RANGE"
    assert not result.selected


def test_range_broken_by_a_completed_close_is_invalidated():
    ctx, engine = build(range_context, {"broken": True})
    result = engine.evaluate_context(ctx)
    assert result.regime.regime.value != "RANGE"
    assert not result.selected


def test_excessive_spread_removes_range_eligibility():
    ctx, engine = build(range_context, {"spread": D("0.95")})
    result = engine.evaluate_context(ctx)
    assert not result.selected
    reasons = set(trace(result, StrategyType.RANGE_REVERSAL).rejection_reasons)
    assert reasons & {RejectionReason.SPREAD_TOO_HIGH, RejectionReason.RR_BELOW_MINIMUM,
                      RejectionReason.TARGET_INVALID}


def test_invalid_structural_stop_is_rejected():
    ctx, engine = build(range_context, min_stop_atr=D("2.9"))
    result = engine.evaluate_context(ctx)
    assert not result.selected
    assert RejectionReason.STOP_INVALID in trace(result, StrategyType.RANGE_REVERSAL).rejection_reasons
