from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from app.simulation.engine import TradeSimulationEngine
from app.simulation.models import CostSchedule
from app.simulation.reporting import summarize
from tests.simulation.support import approval, default_metadata, make_signal, mid_bar
from tests.strategy.support import DEFAULT_END

D = Decimal
START = DEFAULT_END + timedelta(minutes=1)
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")


def scenario():
    signals = [
        make_signal(evaluation=DEFAULT_END, entry=D("2000"), stop=D("1990"),
                    target=D("2020")),
        make_signal(evaluation=DEFAULT_END + timedelta(minutes=10),
                    entry=D("2000"), stop=D("1990"), target=D("2020")),
    ]
    bars = (
        mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
        mid_bar("XAUUSD", START, D("2000"), D("2001"), D("1999"), D("2000")),
        mid_bar("XAUUSD", START + timedelta(minutes=1), D("2010"), D("2021"),
                D("2009"), D("2020")),
        mid_bar("XAUUSD", START + timedelta(minutes=9), D("2000"), D("2000"),
                D("2000"), D("2000")),
        mid_bar("XAUUSD", START + timedelta(minutes=10), D("2000"), D("2001"),
                D("1999"), D("2000")),
        mid_bar("XAUUSD", START + timedelta(minutes=11), D("1990"), D("1991"),
                D("1989"), D("1990")),
    )
    approvals = {
        signals[0].signal_id: approval(signals[0], equity=D("10000")),
        signals[1].signal_id: approval(signals[1], equity=D("10020")),
    }
    return signals, {"XAUUSD": bars}, {"XAUUSD": default_metadata()}, approvals


def run(signals, bars, metadata, approvals):
    return TradeSimulationEngine().run(signals, bars, metadata, approvals,
                                       D("10000"), ZERO_COST)


def test_repeated_runs_are_identical_even_when_signal_order_is_reversed():
    signals, bars, metadata, approvals = scenario()
    first = run(signals, bars, metadata, approvals)
    second = run(tuple(reversed(signals)), bars, metadata, approvals)
    assert first.digest() == second.digest()
    assert first.trades == second.trades
    assert first.events == second.events
    assert first.rejections == second.rejections
    assert summarize(first) == summarize(second)


def test_restart_with_a_new_engine_is_identical():
    signals, bars, metadata, approvals = scenario()
    first = run(signals, bars, metadata, approvals)
    restarted = TradeSimulationEngine().run(
        signals, bars, metadata, approvals, D("10000"), ZERO_COST)
    assert first.digest() == restarted.digest()


def test_event_and_trade_identities_are_stable_and_unique():
    signals, bars, metadata, approvals = scenario()
    result = run(signals, bars, metadata, approvals)
    assert len({item.event_id for item in result.events}) == len(result.events)
    assert len({item.trade_id for item in result.trades}) == len(result.trades)
    rerun = run(signals, bars, metadata, approvals)
    assert [item.event_id for item in result.events] == [item.event_id for item in rerun.events]
    assert [item.trade_id for item in result.trades] == [item.trade_id for item in rerun.trades]


def test_duplicate_signal_cannot_create_a_second_trade():
    signals, bars, metadata, approvals = scenario()
    duplicated = [signals[0], signals[0]]
    result = run(duplicated, bars, metadata, approvals)
    assert len(result.trades) == 1
    assert result.rejections[0].reason.value == "DUPLICATE_SIGNAL"
