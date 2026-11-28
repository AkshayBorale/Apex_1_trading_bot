from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import ApprovalOrigin, TradeResult
from app.simulation.models import CostSchedule
from app.simulation.risk import (
    FoundationRiskGate, OperationalRiskGateForbidden, approval_from_decision,
)
from app.strategy.engine import StrategyEngine
from app.strategy.signals import build_signal
from tests.simulation.support import approval, default_metadata, mid_bar
from tests.strategy.support import DEFAULT_END, breakout_context

D = Decimal
START = DEFAULT_END + timedelta(minutes=1)
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")


def strategy_signal():
    result = StrategyEngine().evaluate_context(breakout_context())
    assert result.selected
    return build_signal(result.selected[0])


def test_strategy_signal_identity_and_provenance_survive_simulation():
    signal = strategy_signal()
    bars = (
        mid_bar("XAUUSD", DEFAULT_END, signal.entry_reference,
                signal.entry_reference + D("0.2"), signal.entry_reference - D("0.2"),
                signal.entry_reference),
        mid_bar("XAUUSD", START, signal.take_profit - D("1"),
                signal.take_profit + D("1"), signal.take_profit - D("2"),
                signal.take_profit),
    )
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, D("0.01"))}, D("10000"), ZERO_COST,
    )
    trade = result.trades[0]
    assert trade.signal_id == signal.signal_id
    assert trade.candidate_id == signal.candidate_id
    assert trade.strategy == signal.strategy_type.value
    assert trade.result is TradeResult.TARGET
    assert trade.approval_origin == "RESEARCH_SYNTHETIC"


def test_operational_gate_cannot_be_reached_from_the_simulation_path():
    # SIM-02: the operational gate reserves the position slot and writes audit
    # rows, so the simulator must never be able to call it.
    with pytest.raises(OperationalRiskGateForbidden):
        FoundationRiskGate(db_path="operational.db", broker_trade_date="2026-01-06")
    with pytest.raises(OperationalRiskGateForbidden):
        FoundationRiskGate()


def test_supported_safe_path_is_an_external_approval_wrapped_without_relabelling():
    signal = strategy_signal()
    decision = approval(signal).decision
    wrapped = approval_from_decision(
        signal, decision, volume=D("0.01"), equity=D("10000"),
        account_currency="USD", source="EXTERNAL_RISK_ENGINE",
        approved_at=signal.evaluation_time,
        origin=ApprovalOrigin.OPERATIONAL_FOUNDATION,
    )
    assert wrapped.decision is decision
    assert wrapped.origin is ApprovalOrigin.OPERATIONAL_FOUNDATION
    with pytest.raises(ValueError):
        approval_from_decision(
            signal, approval(signal, intent_id="SIG_OTHER").decision,
            volume=D("0.01"), equity=D("10000"), account_currency="USD",
            source="EXTERNAL_RISK_ENGINE", approved_at=signal.evaluation_time,
            origin=ApprovalOrigin.RESEARCH_SYNTHETIC,
        )
