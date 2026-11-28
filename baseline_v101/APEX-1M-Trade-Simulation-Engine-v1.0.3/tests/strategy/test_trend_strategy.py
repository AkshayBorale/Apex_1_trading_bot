"""Trend-continuation strategy: entries, optional evidence and hard rejections."""
from __future__ import annotations

from decimal import Decimal

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.enums import Direction, RejectionReason, StrategyType
from tests.strategy.helpers import profile_for
from tests.strategy.support import trend_context

D = Decimal


def build(factory, factory_kwargs=None, symbol="XAUUSD", **overrides):
    chosen = profile_for(symbol, **overrides)
    ctx = factory(symbol=symbol, profile=chosen, **(factory_kwargs or {}))
    profiles = dict(DEFAULT_PROFILES)
    profiles[symbol] = chosen
    return ctx, StrategyEngine(StrategyConfig(profiles=profiles))


def trace(result, strategy=StrategyType.TREND_CONTINUATION):
    return next(item for item in result.traces if item.strategy is strategy)


def test_bullish_pullback_produces_a_qualified_buy():
    ctx, engine = build(trend_context)
    result = engine.evaluate_context(ctx)
    assert not result.no_trade
    (candidate,) = result.selected
    assert candidate.strategy is StrategyType.TREND_CONTINUATION
    assert candidate.direction is Direction.BUY
    assert candidate.stop_loss < candidate.entry_reference < candidate.take_profit
    assert candidate.risk_distance > 0
    assert candidate.reward_risk_ratio >= Decimal("2")
    assert candidate.net_reward_risk_ratio >= ctx.profile.min_reward_risk
    assert candidate.quality_grade.value in ("A", "B")
    codes = {item.code for item in candidate.evidence}
    assert "PULLBACK_TOUCHED_VALUE_ZONE" in codes
    assert "CONFIRMATION_CANDLE_COMPLETED" in codes


def test_bearish_pullback_produces_a_qualified_sell():
    ctx, engine = build(trend_context, {"direction": "BEARISH"})
    (candidate,) = engine.evaluate_context(ctx).selected
    assert candidate.direction is Direction.SELL
    assert candidate.take_profit < candidate.entry_reference < candidate.stop_loss


def test_structural_stop_sits_beyond_the_pullback_low():
    ctx, engine = build(trend_context)
    (candidate,) = engine.evaluate_context(ctx).selected
    assert candidate.stop_loss < min(c.low for c in ctx.m1.candles[-4:])


def test_missing_pullback_is_rejected_not_silently_skipped():
    ctx, engine = build(trend_context, {"pullback": False})
    result = engine.evaluate_context(ctx)
    assert not result.selected
    item = trace(result)
    assert RejectionReason.PULLBACK_NOT_CONFIRMED in item.rejection_reasons


def test_extended_entry_is_rejected():
    ctx, engine = build(trend_context, max_entry_extension_atr=D("0.10"))
    result = engine.evaluate_context(ctx)
    assert RejectionReason.ENTRY_TOO_EXTENDED in trace(result).rejection_reasons
    assert not any(item.strategy is StrategyType.TREND_CONTINUATION
                   for item in result.selected)


def test_vwap_is_not_a_mandatory_gate():
    ctx, engine = build(trend_context, {"volume": None})
    assert ctx.m1_indicators.vwap is None
    result = engine.evaluate_context(ctx)
    assert result.selected, "a valid trend pullback must not require VWAP"


def test_structurally_meaningless_stop_is_rejected():
    ctx, engine = build(trend_context, min_stop_atr=D("2.9"))
    result = engine.evaluate_context(ctx)
    assert not result.selected
    assert RejectionReason.STOP_INVALID in trace(result).rejection_reasons


def test_insufficient_target_space_is_rejected():
    ctx, engine = build(trend_context, min_reward_risk=D("20"))
    result = engine.evaluate_context(ctx)
    assert not result.selected
    assert RejectionReason.RR_BELOW_MINIMUM in trace(result).rejection_reasons


def test_trend_requires_a_real_ema_separation():
    # A flat EMA structure must not be called a trend even when the last candle
    # is directional.
    ctx, engine = build(trend_context, ema_separation_trend_atr=D("50"))
    result = engine.evaluate_context(ctx)
    assert result.regime.regime.value != "TREND_BULLISH"
    assert not result.selected
