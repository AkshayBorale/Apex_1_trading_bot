"""Dedicated regression tests for SIM-06 and SIM-07.

SIM-06: Missing M1 interval must produce DATA_GAP, not a false TP/SL outcome.
SIM-07: Missing/null/invalid approval origin must be rejected.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

# Alias for convenience in test assertions
D = Decimal

import pytest

from app.simulation.enums import ApprovalOrigin, EventType, TradeResult
from app.simulation.engine import TradeSimulationEngine
from app.simulation.models import MissingApprovalOrigin, RiskApproval
from app.strategy.enums import StrategyType
from tests.simulation.support import (
    approval,
    bidask_bar,
    decision,
    default_metadata,
    mid_bar,
    make_signal,
)


def _gap_bars(t0: datetime) -> tuple:
    """Two bars with the T+1 M1 interval missing (T+0 then T+2)."""
    from app.simulation.models import Ohlc
    # Use equal bid/ask to avoid spread affecting RR calculation
    bid = Ohlc(D("2000"), D("2010"), D("1990"), D("2005"))
    ask = Ohlc(D("2000"), D("2010"), D("1990"), D("2005"))
    bar1 = bidask_bar("XAUUSD", t0, bid, ask)
    bar2 = bidask_bar("XAUUSD", t0 + timedelta(minutes=2), bid, ask)
    return (bar1, bar2)


# ──────────────────────────────────────────────────────────────────
# SIM-06: Missing M1 interval detection
# ──────────────────────────────────────────────────────────────────

def test_sim06_missing_m1_interval_returns_data_gap():
    """SIM-06: Forward data with a missing M1 interval must yield DATA_GAP."""
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)
    gap_t2 = _gap_bars(t0)
    # Use wider stop/target for proper RR >= 2.0 (risk=20, reward=40 -> RR=2.0)
    signal = make_signal(entry=D("2000"), stop=D("1980"), target=D("2040"),
                         evaluation=t0)

    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": gap_t2}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, approved_at=t0)}, D("10000"),
    )

    assert len(result.trades) == 1, f"Expected 1 trade, got {len(result.trades)}"
    trade = result.trades[0]
    assert trade.result is TradeResult.DATA_GAP, (
        f"Expected DATA_GAP for missing M1 interval, got {trade.result}"
    )
    assert not trade.result.resolved, "DATA_GAP should be unresolved"


def test_sim06_missing_m1_no_false_tp_sl():
    """SIM-06: A missing M1 interval must NOT produce TARGET or STOP."""
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)
    gap_t2 = _gap_bars(t0)
    signal = make_signal(entry=D("2000"), stop=D("1980"), target=D("2040"),
                         evaluation=t0)

    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": gap_t2}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, approved_at=t0)}, D("10000"),
    )

    assert len(result.trades) == 1, f"Expected 1 trade, got {len(result.trades)}"
    assert TradeResult.TARGET not in (trade.result for trade in result.trades), (
        "Missing M1 interval must not produce TARGET"
    )
    assert TradeResult.STOP not in (trade.result for trade in result.trades), (
        "Missing M1 interval must not produce STOP"
    )
    assert result.trades[0].result is TradeResult.DATA_GAP


def test_sim06_data_gap_unresolved_not_in_resolved_metrics():
    """SIM-06: DATA_GAP trades must be excluded from resolved metrics.

    A trade with DATA_GAP result must count as unresolved — it should not
    contribute to realised equity, spread_adjusted_r, or any metric that
    depends on a closed trade.
    """
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)
    gap_t2 = _gap_bars(t0)
    signal = make_signal(entry=D("2000"), stop=D("1980"), target=D("2040"),
                         evaluation=t0)

    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": gap_t2}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, approved_at=t0)}, D("10000"),
    )

    trade = result.trades[0]
    assert trade.result is TradeResult.DATA_GAP

    # Unresolved trades should NOT have a spread_adjusted_r (or it should be None/0)
    assert trade.spread_adjusted_r is None or trade.spread_adjusted_r == D("0"), (
        f"DATA_GAP trade should not have PnL, got spread_adjusted_r={trade.spread_adjusted_r}"
    )

    # SIM-06 v1.0.3: an unresolved data gap must not fabricate an exit.
    assert trade.exit_time is None
    assert trade.exit_price is None
    assert trade.last_price == D("2005")          # last valid pre-gap close
    assert trade.gap is not None
    assert trade.gap.classification.value == "INTERNAL_DATA_GAP"


def test_sim06_position_remains_open_during_data_gap():
    """SIM-06: One-position restriction stays active while unresolved in DATA_GAP.

    A second signal arriving while a DATA_GAP trade is unresolved must be
    rejected with POSITION_ALREADY_OPEN — the unresolved position still blocks
    new entries.
    """
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)
    gap_t2 = _gap_bars(t0)
    signal = make_signal(entry=D("2000"), stop=D("1980"), target=D("2040"),
                         evaluation=t0, signal_id="SIG_A", strategy=StrategyType.TREND_CONTINUATION)
    signal_b = make_signal(entry=D("2000"), stop=D("1980"), target=D("2040"),
                           evaluation=t0 + timedelta(minutes=1),
                           signal_id="SIG_B", strategy=StrategyType.TREND_CONTINUATION)

    result = TradeSimulationEngine().run(
        [signal, signal_b], {"XAUUSD": gap_t2}, {"XAUUSD": default_metadata()},
        {
            signal.signal_id: approval(signal, approved_at=t0),
            signal_b.signal_id: approval(signal_b, approved_at=t0),
        }, D("10000"),
    )

    assert len(result.trades) == 1
    assert result.trades[0].result is TradeResult.DATA_GAP
    assert len(result.rejections) == 1
    assert result.rejections[0].reason == "POSITION_ALREADY_OPEN"

# ──────────────────────────────────────────────────────────────────
# SIM-07: Explicit approval origin requirement
# ──────────────────────────────────────────────────────────────────

def test_sim07_missing_origin_rejected():
    """SIM-07: RiskApproval constructed without origin must be rejected."""
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)

    with pytest.raises(MissingApprovalOrigin) as excinfo:
        _ = RiskApproval(
            signal_id="sig1",
            decision=decision(),
            origin=None,
            volume=D("0.01"),
            equity=D("10000"),
            account_currency="USD",
            source="TEST",
            approved_at=t0,
        )

    err_msg = str(excinfo.value).lower()
    assert "origin" in err_msg, (
        f"Expected MissingApprovalOrigin error mentioning origin, got: {excinfo.value}"
    )


def test_sim07_null_origin_construct_rejected():
    """SIM-07: RiskApproval with origin=None (default) must raise."""
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)

    with pytest.raises(MissingApprovalOrigin):
        _ = RiskApproval(
            signal_id="sig1",
            decision=decision(),
            volume=D("0.01"),
            equity=D("10000"),
            account_currency="USD",
            source="TEST",
            approved_at=t0,
        )


def test_sim07_invalid_origin_type_rejected():
    """SIM-07: RiskApproval with a non-ApprovalOrigin origin must raise."""
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)

    with pytest.raises(ValueError):
        _ = RiskApproval(
            signal_id="sig1",
            decision=decision(),
            origin="NOT_AN_ORIGIN",  # type: ignore[arg-type]
            volume=D("0.01"),
            equity=D("10000"),
            account_currency="USD",
            source="TEST",
            approved_at=t0,
        )


def test_sim07_valid_origin_preserved_through_simulation():
    """SIM-07: A valid explicit origin (RESEARCH_SYNTHETIC) must survive simulation."""
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)

    approval_obj = RiskApproval(
        signal_id="sig1",
        decision=decision(intent_id="sig1"),
        origin=ApprovalOrigin.RESEARCH_SYNTHETIC,
        volume=D("0.01"),
        equity=D("10000"),
        account_currency="USD",
        source="TEST_RISK_DECISION",
        approved_at=t0,
    )

    assert approval_obj.origin == ApprovalOrigin.RESEARCH_SYNTHETIC

    # Run a trade with this approval — origin should be recorded in the simulation
    from app.simulation.models import Ohlc
    # Use equal bid/ask to avoid spread affecting RR calculation
    bid = Ohlc(D("2000"), D("2010"), D("1990"), D("2005"))
    ask = Ohlc(D("2000"), D("2010"), D("1990"), D("2005"))
    bars = (bidask_bar("XAUUSD", t0, bid, ask),)
    signal = make_signal(entry=D("2000"), stop=D("1980"), target=D("2040"),
                         evaluation=t0, signal_id="sig1")

    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval_obj}, D("10000"),
    )

    assert not result.rejections, f"Signal rejected: {result.rejections}"
    trade = result.trades[0]
    # Trade should complete successfully with a valid result (TARGET, STOP, etc.)
    # It should NOT be DATA_GAP — that would indicate the origin check broke something
    assert trade.result is not TradeResult.DATA_GAP, (
        f"Valid origin should not produce DATA_GAP; trade result was {trade.result}"
    )
    assert trade.approval_origin == ApprovalOrigin.RESEARCH_SYNTHETIC.value


def test_sim07_operational_foundational_origin_accepted():
    """SIM-07: OPERATIONAL_FOUNDATION origin (when explicitly specified) must be accepted."""
    t0 = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)

    approval_obj = RiskApproval(
        signal_id="sig1",
        decision=decision(),
        origin=ApprovalOrigin.OPERATIONAL_FOUNDATION,
        volume=D("0.01"),
        equity=D("10000"),
        account_currency="USD",
        source="TEST",
        approved_at=t0,
    )

    assert approval_obj.origin == ApprovalOrigin.OPERATIONAL_FOUNDATION
    assert approval_obj.origin is not None