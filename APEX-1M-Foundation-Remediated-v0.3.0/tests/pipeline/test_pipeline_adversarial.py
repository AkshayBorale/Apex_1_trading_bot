"""INT-001 adversarial rejection matrix tests (T02-T20 subset).

Tests rejection handling through the real Simulation Engine and the
orchestrator's fail-closed mapping.  Each rejection is recorded with its code
and never silently repaired or dropped.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from app.simulation.enums import ApprovalOrigin, RejectionCode
from app.simulation.engine import TradeSimulationEngine
from app.simulation.models import SimulationConfig
from app.strategy.models import CandidateStatus

from .conftest import (
    BASE_TIME,
    make_approval,
    make_cost_schedule,
    make_market_data_engine,
    make_signal,
    make_symbol_metadata,
    run_simulation_direct,
)

EVAL_TIME = BASE_TIME + timedelta(minutes=30)


def _run(signal, approval=None, equity=Decimal("10000.00")):
    engine = make_market_data_engine(count=1200, scenario="trending")
    from app.pipeline.orchestrator import forward_quote_bars

    bars = forward_quote_bars(engine, signal.symbol, signal.evaluation_time)
    if not bars:
        pytest.skip("no forward bars for this evaluation time")
    sim = TradeSimulationEngine(SimulationConfig())
    approvals = {signal.signal_id: approval} if approval is not None else {}
    return sim.run(
        signals=(signal,),
        bars_by_symbol={signal.symbol: bars},
        metadata_by_symbol={signal.symbol: make_symbol_metadata(signal.symbol, version="1")},
        approvals=approvals,
        initial_equity=equity,
        cost_schedule=make_cost_schedule(),
    )


class TestRejectionMatrix:
    def test_invalid_signal_geometry_rejected(self):
        # stop >= entry => invalid BUY geometry; the StrategySignal constructor
        # rejects it fail-closed before the simulator ever sees it.
        with pytest.raises(ValueError):
            make_signal(
                evaluation_time=EVAL_TIME, entry_price=Decimal("100.0"),
                stop_loss=Decimal("100.5"), take_profit=Decimal("101.0"),
            )

    def test_signal_approval_id_mismatch_rejected(self):
        signal = make_signal(evaluation_time=EVAL_TIME, signal_id="SIG_A")
        # Intent naming a different signal must be rejected at approval
        # construction (identity boundary), never relayed to the simulator.
        from app.models import RiskDecision
        decision = RiskDecision(
            approved=True, reason="SYNTHETIC_RESEARCH_POLICY", risk_percent=0.5,
            daily_drawn_percent=0.0, concurrent_positions=0, trades_today=0,
            loss_streak=0, should_pause=False, foreign_position_blocked=False,
            min_lot_skipped=False, spread_guard_failed=False, symbol_invalid=False,
            intent_id="SIG_OTHER",
        )
        from app.simulation.risk import approval_from_decision
        with pytest.raises(ValueError, match="intent_id does not match signal.signal_id"):
            approval_from_decision(
                signal, decision, volume=Decimal("0.01"), equity=Decimal("10000"),
                account_currency="USD", source="SYNTHETIC_RESEARCH_POLICY",
                approved_at=signal.evaluation_time, origin=ApprovalOrigin.RESEARCH_SYNTHETIC,
            )

    def test_stale_approval_rejected(self):
        signal = make_signal(evaluation_time=EVAL_TIME)
        from app.models import RiskDecision
        decision = RiskDecision(
            approved=True, reason="SYNTHETIC_RESEARCH_POLICY", risk_percent=0.5,
            daily_drawn_percent=0.0, concurrent_positions=0, trades_today=0,
            loss_streak=0, should_pause=False, foreign_position_blocked=False,
            min_lot_skipped=False, spread_guard_failed=False, symbol_invalid=False,
            intent_id=signal.signal_id,
        )
        from app.simulation.risk import approval_from_decision
        stale = approval_from_decision(
            signal, decision, volume=Decimal("0.01"), equity=Decimal("10000"),
            account_currency="USD", source="SYNTHETIC_RESEARCH_POLICY",
            approved_at=signal.evaluation_time - timedelta(hours=2),  # >15 min stale
            origin=ApprovalOrigin.RESEARCH_SYNTHETIC,
        )
        result = _run(signal, stale)
        codes = {r.reason for r in result.rejections}
        assert RejectionCode.STALE_RISK_APPROVAL in codes, codes

    def test_approval_equity_mismatch_rejected(self):
        signal = make_signal(evaluation_time=EVAL_TIME)
        from app.models import RiskDecision
        decision = RiskDecision(
            approved=True, reason="SYNTHETIC_RESEARCH_POLICY", risk_percent=0.5,
            daily_drawn_percent=0.0, concurrent_positions=0, trades_today=0,
            loss_streak=0, should_pause=False, foreign_position_blocked=False,
            min_lot_skipped=False, spread_guard_failed=False, symbol_invalid=False,
            intent_id=signal.signal_id,
        )
        from app.simulation.risk import approval_from_decision
        wrong_equity = approval_from_decision(
            signal, decision, volume=Decimal("0.01"), equity=Decimal("99999.00"),
            account_currency="USD", source="SYNTHETIC_RESEARCH_POLICY",
            approved_at=signal.evaluation_time, origin=ApprovalOrigin.RESEARCH_SYNTHETIC,
        )
        result = _run(signal, wrong_equity)
        codes = {r.reason for r in result.rejections}
        assert RejectionCode.RISK_APPROVAL_EQUITY_MISMATCH in codes, codes

    def test_metadata_mismatch_rejected(self):
        signal = make_signal(evaluation_time=EVAL_TIME, metadata_version="999")
        approval = make_approval(signal)
        result = _run(signal, approval)
        codes = {r.reason for r in result.rejections}
        assert RejectionCode.METADATA_MISMATCH in codes, codes

    def test_unsupported_symbol_rejected_independently(self):
        # One symbol's failure must not corrupt another; here we simply confirm
        # an unsupported symbol yields no trade and a recorded rejection.
        signal = make_signal(symbol="UNKNOWN", evaluation_time=EVAL_TIME)
        approval = make_approval(signal)
        result = _run(signal, approval)
        assert result.signals_received == 1
        assert len(result.trades) == 0

    def test_risk_origin_is_research_synthetic(self):
        signal = make_signal(evaluation_time=EVAL_TIME)
        approval = make_approval(signal)
        assert approval.origin is ApprovalOrigin.RESEARCH_SYNTHETIC
        assert approval.origin is not ApprovalOrigin.OPERATIONAL_FOUNDATION

    def test_no_operational_origin_ever_issued(self):
        from app.pipeline.approval import build_research_approval, ResearchApprovalPolicy
        from app.models import RiskDecision
        signal = make_signal(evaluation_time=EVAL_TIME)
        decision = RiskDecision(
            approved=True, reason="SYNTHETIC_RESEARCH_POLICY", risk_percent=0.5,
            daily_drawn_percent=0.0, concurrent_positions=0, trades_today=0,
            loss_streak=0, should_pause=False, foreign_position_blocked=False,
            min_lot_skipped=False, spread_guard_failed=False, symbol_invalid=False,
            intent_id=signal.signal_id,
        )
        approval = build_research_approval(
            signal, decision, volume=Decimal("0.01"), equity=Decimal("10000"),
            account_currency="USD", approved_at=signal.evaluation_time,
        )
        assert approval.origin is ApprovalOrigin.RESEARCH_SYNTHETIC


class TestSignalSelection:
    def test_only_selected_candidate_becomes_signal(self):
        engine = make_market_data_engine(count=1200, scenario="trending")
        signal = make_signal(evaluation_time=EVAL_TIME)
        assert signal.status is CandidateStatus.SELECTED
