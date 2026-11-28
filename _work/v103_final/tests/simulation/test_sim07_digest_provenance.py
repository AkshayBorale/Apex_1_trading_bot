"""SIM-07-F4 regression: the result digest must bind approval provenance.

Independent review of v1.0.3 found that ``SimulationResult.digest()`` omitted
``approval_source``, ``approval_intent_id`` and ``approval_origin``, so two
runs that differed only in approval authority produced the same digest while
the remediation report claimed origin was included.  These tests pin the
corrected contract.  The origin remains a recorded classification label, not
cryptographic proof of who created the approval.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import ApprovalOrigin
from app.simulation.models import CostSchedule, RiskApproval
from app.simulation.reporting import summarize
from tests.simulation.support import decision, default_metadata, make_signal, mid_bar
from tests.strategy.support import DEFAULT_END

D = Decimal
T0 = DEFAULT_END
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")


def _bars():
    return (
        mid_bar("XAUUSD", T0, D("2000"), D("2005"), D("1995"), D("2000")),
        mid_bar("XAUUSD", T0 + timedelta(minutes=1), D("2000"), D("2020"),
                D("1995"), D("2015")),
    )


def _approval(signal, *, origin, source="TEST_RISK_DECISION", intent_id=None):
    return RiskApproval(
        signal_id=signal.signal_id,
        decision=decision(intent_id=intent_id or signal.signal_id),
        volume=D("0.01"),
        equity=D("10000"),
        account_currency="USD",
        source=source,
        approved_at=signal.evaluation_time,
        origin=origin,
    )


def _run(*, origin=ApprovalOrigin.RESEARCH_SYNTHETIC,
         source="TEST_RISK_DECISION", intent_id=None, signal_id=None):
    signal = make_signal(signal_id=signal_id)
    return TradeSimulationEngine().run(
        [signal], {"XAUUSD": _bars()}, {"XAUUSD": default_metadata()},
        {signal.signal_id: _approval(signal, origin=origin, source=source,
                                     intent_id=intent_id)},
        D("10000"), ZERO_COST,
    )


def test_different_origins_with_identical_trades_produce_different_digests():
    operational = _run(origin=ApprovalOrigin.OPERATIONAL_FOUNDATION)
    research = _run(origin=ApprovalOrigin.RESEARCH_SYNTHETIC)

    assert len(operational.trades) == len(research.trades) == 1
    operational_trade = operational.trades[0]
    research_trade = research.trades[0]
    assert operational_trade.trade_id == research_trade.trade_id
    assert operational_trade.signal_id == research_trade.signal_id
    assert operational_trade.entry_time == research_trade.entry_time
    assert operational_trade.entry_price == research_trade.entry_price
    assert operational_trade.exit_time == research_trade.exit_time
    assert operational_trade.exit_price == research_trade.exit_price
    assert operational_trade.net_pnl == research_trade.net_pnl
    assert operational_trade.approval_origin == ApprovalOrigin.OPERATIONAL_FOUNDATION.value
    assert research_trade.approval_origin == ApprovalOrigin.RESEARCH_SYNTHETIC.value
    assert operational.digest() != research.digest()


def test_same_input_and_origin_reproduce_the_same_digest():
    first = _run(origin=ApprovalOrigin.OPERATIONAL_FOUNDATION)
    second = _run(origin=ApprovalOrigin.OPERATIONAL_FOUNDATION)
    assert first.digest() == second.digest()
    assert first.trades == second.trades


def test_changing_approval_source_changes_the_digest():
    base = _run(source="TEST_RISK_DECISION")
    changed = _run(source="ALTERNATE_RISK_POLICY")
    assert base.trades[0].approval_source == "TEST_RISK_DECISION"
    assert changed.trades[0].approval_source == "ALTERNATE_RISK_POLICY"
    assert base.digest() != changed.digest()


def test_changing_approval_intent_identity_changes_the_digest():
    # SIM-01 requires signal_id, approval.signal_id and decision.intent_id to
    # agree, so a valid intent change is applied consistently to all three.
    base = _run()
    changed = _run(signal_id="SIG_ALT_INTENT_000000000")
    assert base.trades[0].approval_intent_id != changed.trades[0].approval_intent_id
    assert base.digest() != changed.digest()


def test_digest_payload_binds_approval_intent_id_directly():
    # Isolate the digest payload from the engine's identity rule: hold every
    # trade field constant except the recorded approval intent id.
    result = _run()
    trade = result.trades[0]
    altered = replace(trade, approval_intent_id="INTENT_ALTERNATE")
    assert altered.approval_intent_id != trade.approval_intent_id
    assert replace(result, trades=(altered,)).digest() != result.digest()


def test_summarize_reports_the_updated_digest():
    operational = _run(origin=ApprovalOrigin.OPERATIONAL_FOUNDATION)
    research = _run(origin=ApprovalOrigin.RESEARCH_SYNTHETIC)
    assert summarize(operational)["result_digest"] == operational.digest()
    assert summarize(research)["result_digest"] == research.digest()
    assert summarize(operational)["result_digest"] != summarize(research)["result_digest"]
