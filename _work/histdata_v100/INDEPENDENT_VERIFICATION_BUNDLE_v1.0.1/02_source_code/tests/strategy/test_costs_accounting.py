"""STRAT-04: midpoint half-spread accounting and explicit stress scenarios."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.strategy.costs import (
    BASE_SPREAD_MULTIPLIER,
    STRESS_SPREAD_MULTIPLIERS,
    estimate_cost,
    net_reward_risk,
    required_gross_reward,
)
from app.strategy.evaluation import build_report
from tests.strategy.support import trend_context

D = Decimal


def cost():
    return estimate_cost(trend_context())


def test_base_round_trip_is_one_full_spread():
    estimate = cost()
    assert estimate.spread_price == D("0.20")
    assert estimate.entry_cost == D("0.10")
    assert estimate.exit_cost == D("0.10")
    assert estimate.round_trip_spread == D("0.20")
    assert estimate.total == D("0.20")
    assert estimate.spread_multiplier == BASE_SPREAD_MULTIPLIER


def test_two_times_stress_doubles_both_legs():
    estimate = estimate_cost(trend_context(), Decimal("2"))
    assert estimate.entry_cost == D("0.20")
    assert estimate.exit_cost == D("0.20")
    assert estimate.total == D("0.40")


def test_three_times_stress_triples_both_legs():
    estimate = estimate_cost(trend_context(), Decimal("3"))
    assert estimate.entry_cost == D("0.30")
    assert estimate.exit_cost == D("0.30")
    assert estimate.total == D("0.60")
    assert set(STRESS_SPREAD_MULTIPLIERS) == {D("2"), D("3")}


def test_stress_scenario_is_labelled_as_stress_not_base_cost():
    estimate = estimate_cost(trend_context(), Decimal("2"))
    assert any("stress scenario" in item for item in estimate.limitations)


def test_unavailable_costs_are_not_invented():
    estimate = cost()
    assert estimate.commission is None
    assert estimate.slippage is None
    assert estimate.available is True
    assert any("commission unavailable" in item for item in estimate.limitations)


def test_invalid_multiplier_is_rejected():
    with pytest.raises(ValueError):
        estimate_cost(trend_context(), D("0"))
    with pytest.raises(ValueError):
        estimate_cost(trend_context(), D("-1"))


def test_net_reward_risk_uses_half_spread_on_each_leg():
    estimate = cost()
    assert net_reward_risk(D("3"), D("1"), estimate) == D("2.9") / D("1.1")


def test_required_gross_reward_reaches_the_net_gate():
    estimate = cost()
    required = required_gross_reward(D("1"), estimate, D("2"))
    assert required == D("2") * D("1.1") + D("0.10")
    assert net_reward_risk(required, D("1"), estimate) == D("2")


def test_report_distinguishes_base_cost_from_stress():
    report = build_report([], [], evidence_label="SYNTHETIC")
    model = report["cost_model"]
    assert "one full spread" in model["spread_base"]
    assert "stress" in model["spread_stress"]
    assert model["commission"].startswith("UNAVAILABLE")
    assert "resolved_at" in report["chronology"]
