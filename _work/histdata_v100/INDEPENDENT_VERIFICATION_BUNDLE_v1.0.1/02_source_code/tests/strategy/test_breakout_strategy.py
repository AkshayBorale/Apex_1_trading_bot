"""Breakout strategy: confirmation, false breakouts, extension, duplicates."""
from __future__ import annotations

from decimal import Decimal

from app.strategy.enums import Direction, RejectionReason, StrategyType
from tests.strategy.test_trend_strategy import build, trace
from tests.strategy.support import breakout_context

D = Decimal


def test_confirmed_bullish_breakout_produces_a_qualified_candidate():
    ctx, engine = build(breakout_context, {"trigger": True})
    result = engine.evaluate_context(ctx)
    (candidate,) = result.selected
    assert candidate.strategy is StrategyType.BREAKOUT
    assert candidate.direction is Direction.BUY
    assert candidate.net_reward_risk_ratio >= ctx.profile.min_reward_risk
    assert candidate.stop_loss < candidate.entry_reference


def test_confirmed_bearish_breakout_produces_a_qualified_candidate():
    ctx, engine = build(breakout_context, {"trigger": True, "direction": "SELL"})
    (candidate,) = engine.evaluate_context(ctx).selected
    assert candidate.direction is Direction.SELL
    assert candidate.take_profit < candidate.entry_reference < candidate.stop_loss


def test_breakout_does_not_require_a_pullback_or_rsi_recovery():
    ctx, engine = build(breakout_context, {"trigger": True})
    (candidate,) = engine.evaluate_context(ctx).selected
    codes = {item.code for item in candidate.evidence}
    assert "BREAKOUT_CANDLE_NOT_OVERSIZED" in codes
    assert not any("PULLBACK" in code for code in codes)


def test_wick_only_breakout_is_a_false_breakout():
    ctx, engine = build(breakout_context, {"trigger": False})
    result = engine.evaluate_context(ctx)
    assert RejectionReason.FALSE_BREAKOUT in trace(result, StrategyType.BREAKOUT).rejection_reasons
    assert not result.selected


def test_oversized_breakout_candle_is_not_chased():
    ctx, engine = build(breakout_context, {"trigger": True}, max_breakout_candle_atr=D("0.5"))
    result = engine.evaluate_context(ctx)
    assert RejectionReason.ENTRY_TOO_EXTENDED in trace(result, StrategyType.BREAKOUT).rejection_reasons


def test_insufficient_reward_is_rejected():
    ctx, engine = build(breakout_context, {"trigger": True}, min_reward_risk=D("20"))
    result = engine.evaluate_context(ctx)
    assert RejectionReason.RR_BELOW_MINIMUM in trace(result, StrategyType.BREAKOUT).rejection_reasons


def test_reprocessing_the_same_candle_cannot_emit_a_second_signal():
    ctx, engine = build(breakout_context, {"trigger": True})
    first = engine.evaluate_context(ctx)
    second = engine.evaluate_context(ctx)
    assert first.selected and not second.selected
    duplicates = [item for item in second.rejected + second.not_selected
                  if RejectionReason.DUPLICATE_SIGNAL in item.rejection_reasons]
    assert duplicates
    assert all("DUPLICATE_SIGNAL" not in item for item in (second.notes,))
