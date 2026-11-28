from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import EventType, RejectionCode, TradeResult
from app.simulation.models import CostSchedule, SimulationConfig
from app.strategy.enums import Direction
from tests.simulation.support import (
    approval, default_metadata, flat_bars, make_signal, mid_bar,
)
from tests.strategy.support import DEFAULT_END

D = Decimal
START = DEFAULT_END + timedelta(minutes=1)
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")


def path(entry_open, first, second=None):
    bars = [mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
            mid_bar("XAUUSD", START, *entry_open)]
    bars.append(mid_bar("XAUUSD", START + timedelta(minutes=1), *first))
    if second is not None:
        bars.append(mid_bar("XAUUSD", START + timedelta(minutes=2), *second))
    return tuple(bars)


def run_long(first, second=None, signal=None, config=None, volume=D("0.02")):
    signal = signal or make_signal(entry=D("2000"), stop=D("1990"), target=D("2020"))
    result = TradeSimulationEngine(config).run(
        [signal], {"XAUUSD": path((D("2000"), D("2001"), D("1999"), D("2000")), first, second)},
        {"XAUUSD": default_metadata()}, {signal.signal_id: approval(signal, volume)},
        D("10000"), ZERO_COST,
    )
    return signal, result


def test_long_target_and_stop():
    _, target = run_long((D("2010"), D("2021"), D("2009"), D("2020")))
    assert target.trades[0].result is TradeResult.TARGET
    assert target.trades[0].exit_price == D("2020")
    assert target.trades[0].spread_adjusted_r == D("2")

    _, stop = run_long((D("1995"), D("1996"), D("1989"), D("1990")))
    assert stop.trades[0].result is TradeResult.STOP
    assert stop.trades[0].exit_price == D("1990")
    assert stop.trades[0].spread_adjusted_r == D("-1")


def test_short_target_and_stop():
    short = make_signal(direction=Direction.SELL, entry=D("2000"), stop=D("2010"),
                        target=D("1980"))
    bars = (
        mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
        mid_bar("XAUUSD", START, D("2000"), D("2001"), D("1999"), D("2000")),
        mid_bar("XAUUSD", START + timedelta(minutes=1), D("1990"), D("1991"), D("1979"), D("1980")),
    )
    result = TradeSimulationEngine().run(
        [short], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {short.signal_id: approval(short, D("0.02"))}, D("10000"), ZERO_COST,
    )
    assert result.trades[0].result is TradeResult.TARGET
    assert result.trades[0].exit_price == D("1980")


def test_same_candle_stop_and_target_is_conservatively_a_stop():
    _, result = run_long((D("2000"), D("2021"), D("1989"), D("2000")))
    trade = result.trades[0]
    assert trade.result is TradeResult.STOP
    assert trade.exit_price == D("1990")
    assert trade.spread_adjusted_r == D("-1")


def test_gap_through_stop_resolves_at_the_open_with_a_worse_than_one_r_loss():
    bars = path((D("2000"), D("2001"), D("1999"), D("2000")),
                (D("1980"), D("1981"), D("1979"), D("1980")))
    signal = make_signal(entry=D("2000"), stop=D("1990"), target=D("2020"))
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, D("0.02"))}, D("10000"), ZERO_COST,
    )
    trade = result.trades[0]
    assert trade.result is TradeResult.STOP_GAP
    assert trade.exit_price == D("1980")
    assert trade.spread_adjusted_pnl == D("-40")


def test_position_expiry_and_unresolved_end_of_data():
    signal = make_signal(entry=D("2000"), stop=D("1990"), target=D("2020"))
    config = SimulationConfig(max_holding_minutes=2)
    expiry_bars = flat_bars("XAUUSD", DEFAULT_END, 4)
    expired = TradeSimulationEngine(config).run(
        [signal], {"XAUUSD": expiry_bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal)}, D("10000"), ZERO_COST,
    )
    assert expired.trades[0].result is TradeResult.EXPIRY

    partial = TradeSimulationEngine().run(
        [signal], {"XAUUSD": flat_bars("XAUUSD", DEFAULT_END, 2)},
        {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal)}, D("10000"), ZERO_COST,
    )
    trade = partial.trades[0]
    assert trade.result is TradeResult.OPEN
    assert trade.exit_time is None and trade.exit_price is None
    assert trade.unrealised_pnl == D("0")
    assert trade.unrealised_r == D("0")
    assert partial.unresolved_trades == (trade,)


def test_no_forward_data_and_stale_signal_are_rejected():
    signal = make_signal(evaluation=DEFAULT_END + timedelta(hours=2))
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": flat_bars("XAUUSD", DEFAULT_END, 2)},
        {"XAUUSD": default_metadata()}, {signal.signal_id: approval(signal)}, D("10000"),
    )
    assert result.rejections[0].reason is RejectionCode.NO_FORWARD_DATA

    stale = make_signal(evaluation=DEFAULT_END - timedelta(hours=1), entry=D("2000"),
                        stop=D("1990"), target=D("2020"))
    result = TradeSimulationEngine().run(
        [stale], {"XAUUSD": flat_bars("XAUUSD", DEFAULT_END, 2)},
        {"XAUUSD": default_metadata()}, {stale.signal_id: approval(stale)}, D("10000"),
    )
    assert result.rejections[0].reason is RejectionCode.STALE_SIGNAL


def test_duplicate_signal_produces_one_trade_and_one_rejection():
    signal = make_signal()
    bars = path((D("2000"), D("2021"), D("1999"), D("2000")),
                (D("2010"), D("2021"), D("2009"), D("2020")))
    result = TradeSimulationEngine().run(
        [signal, signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal)}, D("10000"), ZERO_COST,
    )
    assert len(result.trades) == 1
    assert [item.reason for item in result.rejections] == [RejectionCode.DUPLICATE_SIGNAL]
    exit_events = [item for item in result.events if item.event_type in
                   (EventType.EXIT_STOP, EventType.EXIT_TARGET, EventType.EXIT_EXPIRY)]
    assert len(exit_events) == 1


def test_feed_rejects_duplicate_overlap_and_mixed_bases():
    bar = mid_bar("XAUUSD", START, D("2000"), D("2000"), D("2000"), D("2000"))
    signal = make_signal()
    with pytest.raises(ValueError):
        TradeSimulationEngine().run([signal], {"XAUUSD": (bar, bar)},
                                    {"XAUUSD": default_metadata()}, {}, D("10000"))
    later = mid_bar("XAUUSD", START + timedelta(seconds=30), D("2000"), D("2000"),
                    D("2000"), D("2000"))
    with pytest.raises(ValueError):
        TradeSimulationEngine().run([signal], {"XAUUSD": (bar, later)},
                                    {"XAUUSD": default_metadata()}, {}, D("10000"))


def test_event_timestamps_are_chronological_and_ids_unique():
    signal = make_signal()
    bars = path((D("2000"), D("2021"), D("1999"), D("2000")),
                (D("2010"), D("2021"), D("2009"), D("2020")))
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal)}, D("10000"), ZERO_COST,
    )
    timestamps = [item.timestamp for item in result.events]
    assert timestamps == sorted(timestamps)
    assert len({item.event_id for item in result.events}) == len(result.events)
