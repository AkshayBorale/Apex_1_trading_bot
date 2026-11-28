"""Breakout-retest strategy: held boundary vs failed boundary."""
from __future__ import annotations

from decimal import Decimal

from app.strategy.enums import BreakoutEntryMode, RejectionReason, StrategyType
from tests.strategy.test_trend_strategy import build, trace
from tests.strategy.support import breakout_context, retest_context

D = Decimal


def test_held_retest_produces_a_qualified_candidate():
    ctx, engine = build(retest_context, {"hold": True})
    result = engine.evaluate_context(ctx)
    (candidate,) = result.selected
    assert candidate.strategy is StrategyType.BREAKOUT_RETEST
    assert candidate.entry_mode is BreakoutEntryMode.RETEST
    assert candidate.net_reward_risk_ratio >= ctx.profile.min_reward_risk


def test_retest_statistics_are_not_mixed_with_immediate_breakout():
    ctx, engine = build(retest_context, {"hold": True})
    (candidate,) = engine.evaluate_context(ctx).selected
    assert candidate.entry_mode is not BreakoutEntryMode.IMMEDIATE


def test_failed_retest_is_rejected():
    ctx, engine = build(retest_context, {"hold": False})
    result = engine.evaluate_context(ctx)
    item = trace(result, StrategyType.BREAKOUT_RETEST)
    assert RejectionReason.RETEST_FAILED in item.rejection_reasons
    assert not any(c.strategy is StrategyType.BREAKOUT_RETEST for c in result.selected)


def test_retest_without_a_prior_breakout_is_rejected():
    ctx, engine = build(breakout_context, {"trigger": False})
    result = engine.evaluate_context(ctx)
    assert RejectionReason.RETEST_FAILED in trace(result, StrategyType.BREAKOUT_RETEST).rejection_reasons


def test_retest_requires_a_rejection_candle_not_just_proximity():
    # Price is back at the level, but the confirmation candle closes through it.
    ctx, engine = build(retest_context, {"hold": False})
    result = engine.evaluate_context(ctx)
    assert not result.selected


def test_excessive_spread_rejects_the_retest():
    ctx, engine = build(retest_context, {"hold": True, "spread": D("0.95")})
    result = engine.evaluate_context(ctx)
    assert not result.selected
    assert RejectionReason.SPREAD_TOO_HIGH in trace(result, StrategyType.BREAKOUT_RETEST).rejection_reasons
