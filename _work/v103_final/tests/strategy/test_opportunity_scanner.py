"""Scanner independence: one strategy failing must never stop another."""
from __future__ import annotations

from decimal import Decimal

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig, strategies_for_regime
from app.strategy.engine import StrategyEngine
from app.strategy.enums import RejectionReason, StrategyType
from tests.strategy.helpers import profile_for
from tests.strategy.support import breakout_context, range_context, trend_context

D = Decimal


def build(factory, factory_kwargs=None, symbol="XAUUSD", **overrides):
    chosen = profile_for(symbol, **overrides)
    ctx = factory(symbol=symbol, profile=chosen, **(factory_kwargs or {}))
    profiles = dict(DEFAULT_PROFILES)
    profiles[symbol] = chosen
    return ctx, StrategyEngine(StrategyConfig(profiles=profiles))


def test_every_eligible_strategy_is_evaluated_even_when_one_fails():
    ctx, engine = build(retest_fixture())
    result = engine.evaluate_context(ctx)
    eligible = set(strategies_for_regime(result.regime.regime))
    evaluated = {item.strategy for item in result.traces if item.strategy is not None}
    assert evaluated == eligible
    assert result.selected, "a failed retest must not block the confirmed breakout"


def retest_fixture():
    from tests.strategy.support import retest_context
    return retest_context


def test_trend_failure_does_not_prevent_breakout_evaluation():
    # No pullback exists, so trend cannot fire; breakout/retest are still traced.
    ctx, engine = build(trend_context, {"pullback": False})
    result = engine.evaluate_context(ctx)
    strategies = {item.strategy for item in result.traces}
    assert StrategyType.TREND_CONTINUATION in strategies
    assert StrategyType.BREAKOUT in strategies
    assert StrategyType.BREAKOUT_RETEST in strategies
    trend = next(item for item in result.traces if item.strategy is StrategyType.TREND_CONTINUATION)
    assert RejectionReason.PULLBACK_NOT_CONFIRMED in trend.rejection_reasons


def test_missing_rsi_does_not_block_a_range_reversal():
    ctx, engine = build(range_context, rsi_period=10000)
    assert ctx.m5_indicators.rsi is None
    result = engine.evaluate_context(ctx)
    assert result.selected and result.selected[0].strategy is StrategyType.RANGE_REVERSAL


def test_neutral_vwap_does_not_block_a_breakout():
    ctx, engine = build(breakout_context, {"trigger": True}, vwap_policy="ROLLING_BARS",
                        vwap_rolling_bars=1)
    result = engine.evaluate_context(ctx)
    assert result.selected


def test_all_strategies_still_respect_the_shared_hard_filters():
    ctx, engine = build(breakout_context, {"trigger": True, "spread": D("0.95")})
    result = engine.evaluate_context(ctx)
    assert not result.selected
    assert all(item.status.value != "SELECTED" for item in result.candidates)


def test_only_a_and_b_grades_are_qualified():
    ctx, engine = build(breakout_context, {"trigger": True})
    result = engine.evaluate_context(ctx)
    for candidate in result.qualified:
        assert candidate.quality_grade.value in ("A", "B")
    for candidate in result.selected:
        assert candidate.quality_grade.value in ("A", "B")


def test_one_concurrent_position_is_enforced_across_strategies():
    ctx, engine = build(breakout_context, {"trigger": True})
    result = engine.evaluate_context(ctx, select_portfolio=True)
    assert len(result.selected) <= 1
    assert all(item.status.value == "SELECTED" for item in result.selected)
    for item in result.not_selected:
        assert item.status.value == "NOT_SELECTED"


def test_candidate_capability_and_diagnostics_are_preserved():
    ctx, engine = build(breakout_context, {"trigger": True})
    result = engine.evaluate_context(ctx, select_portfolio=False)
    assert result.candidates, "rejected work must still be recorded"
    assert all(item.candidate_id for item in result.candidates)
    assert len({item.candidate_id for item in result.candidates}) == len(result.candidates)


def test_data_quality_gate_stops_every_strategy():
    ctx, engine = build(trend_context, {"degraded": True})
    result = engine.evaluate_context(ctx)
    assert result.no_trade
    assert not result.candidates
    assert "DATA_NOT_ELIGIBLE" in result.notes
