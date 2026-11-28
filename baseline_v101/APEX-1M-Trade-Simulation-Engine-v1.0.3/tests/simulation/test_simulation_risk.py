from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import RejectionCode
from app.simulation.models import CostSchedule, SimulationConfig
from app.strategy.enums import Direction
from tests.simulation.support import (
    approval, default_metadata, flat_bars, make_signal, mid_bar,
)
from tests.strategy.support import DEFAULT_END

D = Decimal
START = DEFAULT_END + timedelta(minutes=1)
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")


def rejection_for(signal, approval_value=None, schedule=ZERO_COST, metadata=None):
    bars = flat_bars("XAUUSD", DEFAULT_END, 3)
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": metadata or default_metadata()},
        {} if approval_value is None else {signal.signal_id: approval_value},
        D("10000"), schedule,
    )
    return result.rejections[0].reason if result.rejections else None


def test_missing_and_rejected_authoritative_decisions_block_trades():
    signal = make_signal()
    assert rejection_for(signal) is RejectionCode.RISK_APPROVAL_UNAVAILABLE
    assert rejection_for(signal, approval(signal, approved=False)) is RejectionCode.RISK_REJECTED


def test_risk_percent_above_protected_limit_is_rejected():
    signal = make_signal()
    assert rejection_for(signal, approval(signal, risk_percent=0.6)) is RejectionCode.RISK_EXCEEDS_LIMIT


def test_stop_based_risk_above_half_percent_is_rejected():
    signal = make_signal()
    assert rejection_for(signal, approval(signal, volume=D("0.06"))) is RejectionCode.RISK_EXCEEDS_LIMIT


def test_minimum_lot_overflow_is_rejected():
    signal = make_signal(entry=D("2000"), stop=D("1000"), target=D("4000"))
    assert rejection_for(signal, approval(signal)) is RejectionCode.MIN_LOT_OVERFLOW


def test_volume_grid_and_bounds_are_enforced():
    signal = make_signal()
    assert rejection_for(signal, approval(signal, volume=D("0.015"))) is RejectionCode.INVALID_VOLUME
    assert rejection_for(signal, approval(signal, volume=D("51"))) is RejectionCode.INVALID_VOLUME


def test_spread_to_stop_guard_uses_twenty_percent_limit():
    signal = make_signal()
    guarded = CostSchedule(mid_spread=D("3"), mid_spread_source="TEST_OBSERVED")
    assert rejection_for(signal, approval(signal), guarded) is RejectionCode.SPREAD_GUARD_FAILED


def test_reward_risk_below_one_to_two_is_rejected():
    signal = make_signal(entry=D("2000"), stop=D("1990"), target=D("2015"))
    assert rejection_for(signal) is RejectionCode.RR_BELOW_MINIMUM


def test_stale_future_and_mismatched_approvals_are_rejected():
    signal = make_signal()
    stale = approval(signal, approved_at=DEFAULT_END - timedelta(minutes=20))
    assert rejection_for(signal, stale) is RejectionCode.STALE_RISK_APPROVAL
    future = approval(signal, approved_at=START + timedelta(minutes=2))
    assert rejection_for(signal, future) is RejectionCode.RISK_APPROVAL_MISMATCH
    wrong_currency = approval(signal, currency="EUR")
    assert rejection_for(signal, wrong_currency) is RejectionCode.RISK_APPROVAL_MISMATCH


def test_mismatched_approval_identity_is_rejected():
    signal = make_signal()
    forged = approval(signal)
    object.__setattr__(forged, "signal_id", "SIG_OTHER")
    assert rejection_for(signal, forged) is RejectionCode.RISK_APPROVAL_MISMATCH


def test_metadata_version_mismatch_and_unknown_symbol_are_rejected():
    signal = make_signal()
    wrong_version = make_signal(metadata_version="999")
    assert rejection_for(wrong_version, approval(wrong_version)) is RejectionCode.METADATA_MISMATCH
    unknown = make_signal(symbol="EURUSD")
    result = TradeSimulationEngine().run(
        [unknown], {"XAUUSD": flat_bars("XAUUSD", DEFAULT_END, 3)},
        {"XAUUSD": default_metadata()}, {}, D("10000"), ZERO_COST,
    )
    assert result.rejections[0].reason is RejectionCode.UNKNOWN_SYMBOL


def test_unsupported_strategy_version_is_rejected():
    base = make_signal()
    signal = base.__class__(**{**base.__dict__, "strategy_version": "1.0.0"})
    assert rejection_for(signal, approval(signal)) is RejectionCode.UNSUPPORTED_VERSION


def test_simulation_config_cannot_weaken_protected_limits():
    with pytest.raises(ValueError):
        SimulationConfig(max_concurrent_positions=2)
    with pytest.raises(ValueError):
        SimulationConfig(risk_fixed_percent=1.0)
    with pytest.raises(ValueError):
        SimulationConfig(max_daily_trades=10)
    with pytest.raises(ValueError):
        SimulationConfig(min_reward_risk=D("1.5"))


def test_bid_ask_spread_guard_uses_the_entry_quote():
    signal = make_signal(direction=Direction.BUY, entry=D("2000"), stop=D("1990"),
                         target=D("2020"))
    entry = mid_bar("XAUUSD", START, D("2000"), D("2001"), D("1999"), D("2000"),
                    spread=D("2.5"))
    bars = (mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000"),
                    spread=D("2.5")), entry)
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal)}, D("10000"),
    )
    assert result.rejections[0].reason is RejectionCode.SPREAD_GUARD_FAILED
