"""Global hard filters: data, spread, volatility, structure, net reward/risk."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from app.strategy.config import CAPITAL_PROTECTION, DEFAULT_PROFILES, StrategyConfig
from app.strategy.costs import CostEstimate, net_reward_risk, required_gross_reward
from app.strategy.engine import StrategyEngine
from app.strategy.enums import Direction, RejectionReason
from app.strategy.filters import apply_global_filters, check_spread, evaluate_reward_risk
from app.strategy.filters.structural_filter import check_structure
from app.strategy.filters.volatility_filter import check_volatility
from tests.strategy.helpers import profile_for
from tests.strategy.support import range_context, trend_context, volatility_shock_context

D = Decimal


def build(factory, factory_kwargs=None, symbol="XAUUSD", **overrides):
    chosen = profile_for(symbol, **overrides)
    ctx = factory(symbol=symbol, profile=chosen, **(factory_kwargs or {}))
    profiles = dict(DEFAULT_PROFILES)
    profiles[symbol] = chosen
    return ctx, chosen, StrategyEngine(StrategyConfig(profiles=profiles))


# ── Spread: the protected 20% stop-distance rule ──────────────────────────
def test_spread_stop_ratio_is_capped_at_the_protected_twenty_percent():
    ctx, profile, _ = build(trend_context)
    spread = ctx.spread_price
    assert spread == D("0.20")
    assert CAPITAL_PROTECTION["spread_sl_guard_ratio"] == 0.20
    assert check_spread(ctx, profile, spread * 5).passed
    failure = check_spread(ctx, profile, spread * 4)
    assert not failure.passed
    assert RejectionReason.SPREAD_TOO_HIGH in failure.reasons


def test_spread_filter_rejects_a_non_positive_stop():
    ctx, profile, _ = build(trend_context)
    outcome = check_spread(ctx, profile, D("0"))
    assert not outcome.passed and RejectionReason.STOP_INVALID in outcome.reasons


def test_spread_filter_does_not_use_atr_as_a_substitute():
    # The guard is spread/stop, never spread/ATR: a huge ATR must not relax it.
    ctx, profile, _ = build(trend_context)
    assert check_spread(ctx, profile, D("1.05")).passed
    assert not check_spread(ctx, profile, D("0.95")).passed


# ── Net-aware reward/risk ─────────────────────────────────────────────────
def cost_estimate():
    return CostEstimate(D("0.20"), D("0.10"), D("0.10"), None, None, True,
                        "SPREAD_ONLY_PROVISIONAL")


def test_net_reward_risk_charges_entry_and_exit_costs():
    cost = cost_estimate()
    assert net_reward_risk(D("3.0"), D("1.0"), cost) == D("2.9") / D("1.1")


def test_required_gross_reward_makes_the_net_gate_reachable():
    cost = cost_estimate()
    required = required_gross_reward(D("1.0"), cost, D("2"))
    assert required == D("2") * D("1.1") + D("0.10")
    assert net_reward_risk(required, D("1.0"), cost) == pytest.approx(D("2"))


def test_net_gate_rejects_a_gross_compliant_setup():
    # A 3:1 gross proposal is compliant on its face, but the corrected
    # midpoint cost model (half spread in, half out) makes net R:R 2.636, so a
    # 2.7 minimum must reject it. This is the net gate, not a scoring decision.
    ctx, profile, engine = build(range_context)
    candidate = engine.evaluate_context(ctx, select_portfolio=False).candidates[0]
    candidate = replace(candidate, entry_reference=D("100"), stop_loss=D("99"),
                        take_profit=D("103"), risk_distance=D("1"),
                        reward_distance=D("3"), reward_risk_ratio=D("3"))
    tight = replace(profile, min_reward_risk=D("2.7"))
    outcome, net, cost = evaluate_reward_risk(ctx, candidate, tight)
    assert not outcome.passed
    assert RejectionReason.RR_BELOW_MINIMUM in outcome.reasons
    assert net == D("2.9") / D("1.1")
    assert cost.entry_cost == D("0.10") and cost.exit_cost == D("0.10")


def test_invalid_cost_geometry_returns_none():
    cost = cost_estimate()
    assert net_reward_risk(D("0.05"), D("1.0"), cost) is None
    assert net_reward_risk(D("3"), D("0"), cost) is None


# ── Structure ─────────────────────────────────────────────────────────────
def test_buy_geometry_requires_stop_below_entry_and_target_above():
    ctx, profile, engine = build(trend_context)
    (candidate,) = engine.evaluate_context(ctx).selected
    assert check_structure(ctx, candidate, profile).passed
    broken = replace(candidate, stop_loss=candidate.entry_reference + D("1"))
    assert not check_structure(ctx, broken, profile).passed


def test_sell_geometry_is_mirrored():
    ctx, profile, engine = build(trend_context, {"direction": "BEARISH"})
    (candidate,) = engine.evaluate_context(ctx).selected
    assert candidate.direction is Direction.SELL
    assert check_structure(ctx, candidate, profile).passed


# ── Volatility ────────────────────────────────────────────────────────────
def test_unconfirmed_shock_is_rejected_by_the_volatility_filter():
    ctx, profile, _ = build(volatility_shock_context)
    outcome = check_volatility(ctx, profile, D("1"))
    assert not outcome.passed
    assert RejectionReason.HIGH_VOLATILITY in outcome.reasons


def test_unavailable_atr_is_rejected():
    ctx, profile, _ = build(range_context, atr_period=5000)
    assert ctx.m5_indicators.atr is None
    outcome = check_volatility(ctx, profile, D("1"))
    assert not outcome.passed


# ── Integration ───────────────────────────────────────────────────────────
def test_global_layer_runs_every_filter_on_a_valid_candidate():
    ctx, profile, engine = build(trend_context)
    candidate = engine.evaluate_context(ctx, select_portfolio=False).candidates[0]
    validation = apply_global_filters(ctx, candidate, profile, engine.config)
    codes = {item.code for item in validation.evidence}
    assert {"SPREAD_TO_STOP_RATIO", "ATR_VALID", "ENTRY_CANDLE_NOT_OVERSIZED"} <= codes
    assert validation.passed


def test_degraded_data_is_rejected_before_any_strategy():
    ctx, profile, engine = build(trend_context, {"degraded": True})
    result = engine.evaluate_context(ctx)
    assert result.no_trade and result.no_trade_reasons
    assert all("DATA" in reason.value or "MARKET" in reason.value
               for reason in result.no_trade_reasons)
