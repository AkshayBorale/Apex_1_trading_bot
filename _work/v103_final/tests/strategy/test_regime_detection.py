"""Regime detection across the ten required synthetic market states."""
from __future__ import annotations

from decimal import Decimal

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.enums import Regime
from tests.strategy.helpers import profile_for
from tests.strategy.support import (
    breakout_context,
    range_context,
    trend_context,
    volatility_shock_context,
)


def scan(factory, factory_kwargs=None, symbol="XAUUSD", **overrides):
    chosen = profile_for(symbol, **overrides)
    ctx = factory(symbol=symbol, profile=chosen, **(factory_kwargs or {}))
    profiles = dict(DEFAULT_PROFILES)
    profiles[symbol] = chosen
    engine = StrategyEngine(StrategyConfig(profiles=profiles))
    return engine.evaluate_context(ctx)


def assess(factory, factory_kwargs=None, **overrides):
    return scan(factory, factory_kwargs, **overrides).regime


# 1 & 2 ── trends
def test_strong_bullish_trend():
    result = assess(trend_context, {"direction": "BULLISH"})
    assert result.regime is Regime.TREND_BULLISH
    assert result.confidence >= Decimal("0.8")


def test_strong_bearish_trend():
    result = assess(trend_context, {"direction": "BEARISH"})
    assert result.regime is Regime.TREND_BEARISH
    assert result.confidence >= Decimal("0.8")


# 3 ── range
def test_sideways_market_is_a_range():
    result = assess(range_context)
    assert result.regime is Regime.RANGE
    assert result.range_state is not None and result.range_state.valid


# 4 ── compression
def test_compressed_consolidation_is_a_breakout_setup():
    result = assess(breakout_context, {"trigger": False})
    assert result.regime is Regime.BREAKOUT_SETUP


# 5 & 6 ── confirmed vs false breakout
def test_confirmed_breakout_requires_a_completed_close_beyond_the_boundary():
    result = assess(breakout_context, {"trigger": True})
    assert result.regime is Regime.BREAKOUT_CONFIRMED
    assert result.breakout is not None and result.breakout.state == "CONFIRMED"
    assert result.breakout.direction.value == "BUY"


def test_wick_only_breakout_is_not_confirmed():
    result = assess(breakout_context, {"trigger": False})
    assert result.regime is not Regime.BREAKOUT_CONFIRMED
    assert result.breakout is not None and result.breakout.false_breakout


# 7 ── shock
def test_unconfirmed_volatility_shock_defaults_to_high_volatility():
    result = assess(volatility_shock_context)
    assert result.volatility.classification.value == "ABNORMAL"
    assert result.regime is Regime.HIGH_VOLATILITY
    assert "UNCONFIRMED_SHOCK_DEFAULTS_TO_NO_TRADE" in result.notes


def test_high_volatility_takes_precedence_over_a_trend_reading():
    # A strongly trending fixture with an artificially low shock threshold must
    # still be classified by volatility first.
    result = assess(trend_context, {"direction": "BULLISH"}, atr_high_multiple=Decimal("0.90"))
    assert result.volatility.classification.value == "ABNORMAL"
    assert result.regime is Regime.HIGH_VOLATILITY


def test_high_volatility_regime_produces_no_candidate():
    result = scan(volatility_shock_context)
    assert result.regime.regime is Regime.HIGH_VOLATILITY
    assert result.no_trade and not result.selected


# 8, 9, 10 ── low volatility, transition, unknown
def test_low_volatility_market():
    result = assess(range_context, atr_low_multiple=Decimal("2.0"),
                    range_max_width_atr=Decimal("3"))
    assert result.regime is Regime.LOW_VOLATILITY


def test_ambiguous_market_is_a_transition_with_reduced_confidence():
    result = assess(range_context, range_max_width_atr=Decimal("3"))
    assert result.regime is Regime.TRANSITION
    assert result.confidence < Decimal("0.75")
    assert "AMBIGUOUS_CONTEXT_REDUCED_ELIGIBILITY" in result.notes


def test_insufficient_history_is_unknown():
    result = assess(range_context, min_history_m5=500)
    assert result.regime is Regime.UNKNOWN
    assert result.confidence == 0


def test_unknown_regime_is_never_tradable():
    result = scan(range_context, min_history_m5=500)
    assert result.regime.regime is Regime.UNKNOWN
    assert result.no_trade
    assert not result.selected
    assert result.no_trade_reasons
