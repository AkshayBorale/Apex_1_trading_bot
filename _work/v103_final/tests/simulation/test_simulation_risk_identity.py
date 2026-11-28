"""SIM-01 / SIM-05 — approval identity and equity-snapshot binding (v1.0.1)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import ApprovalOrigin, RejectionCode
from app.simulation.models import CostSchedule, RiskApproval
from app.simulation.risk import approval_from_decision
from tests.simulation.support import (
    approval, decision, default_metadata, make_signal, mid_bar,
)
from tests.strategy.support import DEFAULT_END

D = Decimal
START = DEFAULT_END + timedelta(minutes=1)
UTC = timezone.utc
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")


def bars_to_target(symbol="XAUUSD"):
    return (
        mid_bar(symbol, DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
        mid_bar(symbol, START, D("2000"), D("2021"), D("1999"), D("2020")),
    )


def run(signals, approvals, bars=None, equity="10000"):
    return TradeSimulationEngine().run(
        signals, {"XAUUSD": bars or bars_to_target()},
        {"XAUUSD": default_metadata()}, approvals, D(equity), ZERO_COST,
    )


def reason_of(result):
    return result.rejections[0].reason if result.rejections else None


# ── SIM-01: three identities must agree ──────────────────────────────────────
def test_matching_signal_approval_and_intent_produce_one_entry():
    signal = make_signal()
    result = run([signal], {signal.signal_id: approval(signal)})
    assert len(result.trades) == 1
    assert result.trades[0].approval_intent_id == signal.signal_id


def test_correct_outer_id_with_wrong_decision_intent_is_rejected():
    signal = make_signal()
    forged = approval(signal, intent_id="SIG_SOME_OTHER_INTENT")
    result = run([signal], {signal.signal_id: forged})
    assert result.trades == ()
    assert reason_of(result) is RejectionCode.RISK_APPROVAL_MISMATCH
    assert "intent_id" in result.rejections[0].detail


def test_empty_decision_intent_cannot_be_constructed_or_forged():
    signal = make_signal()
    with pytest.raises(ValueError):
        approval(signal, intent_id="")
    forged = approval(signal)
    object.__setattr__(forged.decision, "intent_id", "")
    result = run([signal], {signal.signal_id: forged})
    assert result.trades == ()
    assert reason_of(result) is RejectionCode.RISK_APPROVAL_MISMATCH


def test_different_decision_intent_is_rejected():
    signal = make_signal()
    result = run([signal], {signal.signal_id: approval(signal, intent_id="INTENT_OTHER")})
    assert result.trades == ()
    assert reason_of(result) is RejectionCode.RISK_APPROVAL_MISMATCH


def test_wrong_approval_signal_id_is_rejected():
    signal = make_signal()
    wrong = approval(signal, signal_id="SIG_NOT_THIS_SIGNAL",
                     intent_id=signal.signal_id)
    result = run([signal], {signal.signal_id: wrong})
    assert result.trades == ()
    assert reason_of(result) is RejectionCode.RISK_APPROVAL_MISMATCH


def test_a_decision_reused_for_a_second_signal_is_rejected():
    first = make_signal()
    second = make_signal(evaluation=DEFAULT_END + timedelta(minutes=10),
                         entry=D("2000"), stop=D("1990"), target=D("2020"))
    reused = approval(first)                       # intent names the first signal
    leaked = approval(second, signal_id=second.signal_id,
                      intent_id=first.signal_id)
    result = run([first, second], {first.signal_id: reused,
                                   second.signal_id: leaked},
                 bars=bars_two_targets())
    assert len(result.trades) == 1
    assert result.trades[0].signal_id == first.signal_id
    assert reason_of(result) is RejectionCode.RISK_APPROVAL_MISMATCH


def bars_two_targets():
    return (
        mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
        mid_bar("XAUUSD", START, D("2000"), D("2021"), D("1999"), D("2020")),
        mid_bar("XAUUSD", DEFAULT_END + timedelta(minutes=10), D("2000"), D("2000"),
                D("2000"), D("2000")),
        mid_bar("XAUUSD", DEFAULT_END + timedelta(minutes=11), D("2000"), D("2021"),
                D("1999"), D("2020")),
    )


def test_approval_wrapper_cannot_relabel_a_decision_for_another_signal():
    signal = make_signal()
    with pytest.raises(ValueError):
        approval_from_decision(
            signal, decision(intent_id="SIG_OTHER"), volume=D("0.01"),
            equity=D("10000"), account_currency="USD", source="TEST",
            approved_at=signal.evaluation_time,
            origin=ApprovalOrigin.RESEARCH_SYNTHETIC,
        )


# ── SIM-05: equity snapshot identity ────────────────────────────────────────
def test_exact_equity_snapshot_is_accepted():
    signal = make_signal()
    result = run([signal], {signal.signal_id: approval(signal, equity=D("10000"))})
    assert len(result.trades) == 1


@pytest.mark.parametrize("equity", ["10000.01", "9999.99"])
def test_approval_equity_different_from_simulation_equity_is_rejected(equity):
    signal = make_signal()
    result = run([signal], {signal.signal_id: approval(signal, equity=D(equity))})
    assert result.trades == ()
    assert reason_of(result) is RejectionCode.RISK_APPROVAL_EQUITY_MISMATCH


def test_approval_equity_is_required_to_be_positive_and_finite():
    signal = make_signal()
    with pytest.raises(ValueError):
        approval(signal, equity=D("-1"))
    with pytest.raises(ValueError):
        approval(signal, equity=D("NaN"))


def test_naive_approval_timestamp_is_rejected():
    signal = make_signal()
    with pytest.raises(ValueError):
        RiskApproval(
            signal_id=signal.signal_id, decision=decision(intent_id=signal.signal_id),
            volume=D("0.01"), equity=D("10000"), account_currency="USD",
            source="TEST", approved_at=datetime(2026, 1, 6, 12, 0),
        )


def test_stale_equity_after_a_prior_simulated_trade_is_rejected():
    first = make_signal()
    second = make_signal(evaluation=DEFAULT_END + timedelta(minutes=10),
                         entry=D("2000"), stop=D("1990"), target=D("2020"))
    result = run(
        [first, second],
        {first.signal_id: approval(first, equity=D("10000")),
         second.signal_id: approval(second, equity=D("10000"))},   # first trade closed
        bars=bars_two_targets(),
    )
    assert [item.signal_id for item in result.trades] == [first.signal_id]
    assert reason_of(result) is RejectionCode.RISK_APPROVAL_EQUITY_MISMATCH


def test_equity_change_between_approval_and_entry_is_rejected():
    first = make_signal()
    second = make_signal(evaluation=DEFAULT_END + timedelta(minutes=10),
                         entry=D("2000"), stop=D("1990"), target=D("2020"))
    stale = approval(second, equity=D("10000"),
                     approved_at=DEFAULT_END + timedelta(minutes=1))
    result = run(
        [first, second],
        {first.signal_id: approval(first, equity=D("10000")),
         second.signal_id: stale},
        bars=bars_two_targets(),
    )
    assert [item.signal_id for item in result.trades] == [first.signal_id]
    assert reason_of(result) is RejectionCode.RISK_APPROVAL_EQUITY_MISMATCH


def test_equity_after_a_prior_trade_is_the_only_accepted_snapshot():
    first = make_signal()
    second = make_signal(evaluation=DEFAULT_END + timedelta(minutes=10),
                         entry=D("2000"), stop=D("1990"), target=D("2020"))
    result = run(
        [first, second],
        {first.signal_id: approval(first, equity=D("10000")),
         second.signal_id: approval(second, equity=D("10020"))},
        bars=bars_two_targets(),
    )
    assert [item.signal_id for item in result.trades] == [first.signal_id, second.signal_id]
    assert result.final_equity == D("10040")
