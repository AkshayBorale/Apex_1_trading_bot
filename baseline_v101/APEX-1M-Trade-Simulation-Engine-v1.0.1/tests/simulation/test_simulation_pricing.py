from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import PriceBasis, TradeResult
from app.strategy.enums import Direction
from app.simulation.models import CostSchedule, Ohlc
from tests.simulation.support import (
    SOURCE, approval, bidask_bar, default_metadata, make_signal, mid_bar,
)
from tests.strategy.support import DEFAULT_END

D = Decimal
START = DEFAULT_END + timedelta(minutes=1)


def test_long_entry_uses_ask_and_exit_uses_bid():
    signal = make_signal(entry=D("2000"), stop=D("1990"), target=D("2020"),
                         evaluation=DEFAULT_END)
    entry = bidask_bar("XAUUSD", START, Ohlc(D("1999.8"), D("2000"), D("1999.6"), D("1999.9")),
                       Ohlc(D("2000"), D("2000.2"), D("1999.8"), D("2000.1")))
    target = bidask_bar("XAUUSD", START + timedelta(minutes=1),
                        Ohlc(D("2015"), D("2021"), D("2014"), D("2020")),
                        Ohlc(D("2015.2"), D("2021.2"), D("2014.2"), D("2020.2")))
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": (entry, target)}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, D("0.01"))}, D("10000"),
    )
    trade = result.trades[0]
    assert trade.entry_price == D("2000")
    assert trade.exit_price == D("2020")
    assert trade.result is TradeResult.TARGET
    assert result.events[1].price_basis is PriceBasis.ASK


def test_short_entry_uses_bid_and_exit_uses_ask():
    signal = make_signal(direction=Direction.SELL,
                         entry=D("2000"), stop=D("2010"), target=D("1980"),
                         evaluation=DEFAULT_END)
    entry = bidask_bar("XAUUSD", START, Ohlc(D("2000"), D("2000.2"), D("1999.8"), D("2000")),
                       Ohlc(D("2000.2"), D("2000.4"), D("2000"), D("2000.2")))
    target = bidask_bar("XAUUSD", START + timedelta(minutes=1),
                        Ohlc(D("1985"), D("1985.2"), D("1979"), D("1980")),
                        Ohlc(D("1985.2"), D("1985.4"), D("1979.2"), D("1980.2")))
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": (entry, target)}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, D("0.01"))}, D("10000"),
    )
    trade = result.trades[0]
    assert trade.entry_price == D("2000")
    assert trade.exit_price == D("1980")
    assert trade.result is TradeResult.TARGET


def test_mid_only_is_labelled_approximate_and_charged_spread():
    signal = make_signal(entry=D("2000"), stop=D("1990"), target=D("2020"))
    bars = (
        mid_bar("XAUUSD", START, D("2000"), D("2000"), D("2000"), D("2000")),
        mid_bar("XAUUSD", START + timedelta(minutes=1), D("2000"), D("2021"),
                D("1999"), D("2020")),
    )
    schedule = CostSchedule(mid_spread=D("0.20"), mid_spread_source="OBSERVED_TEST")
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, D("0.02"))}, D("10000"), schedule,
    )
    trade = result.trades[0]
    assert trade.approximate is True
    assert trade.data_basis.value == "MID_ONLY"
    assert trade.gross_pnl == D("40")
    assert trade.spread_cost == D("0.40")      # 0.20 * 0.02 * 100
    assert trade.spread_adjusted_pnl == D("39.60")


def test_mid_only_without_explicit_spread_rejects_the_trade():
    signal = make_signal()
    bars = (mid_bar("XAUUSD", START, D("2000"), D("2000"), D("2000"), D("2000")),)
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal)}, D("10000"),
    )
    assert result.trades == ()
    assert result.rejections[0].reason.value == "SPREAD_UNAVAILABLE"


def test_invalid_quote_bar_is_rejected_at_construction():
    with pytest.raises(ValueError):
        Ohlc(D("2000"), D("1999"), D("1998"), D("2000"))
    with pytest.raises(ValueError):
        mid_bar("XAUUSD", START, D("2000"), D("2000"), D("2000"), D("2000"),
                spread=D("-0.2"))


def test_partial_quote_and_naive_timestamps_are_rejected():
    from app.simulation.models import QuoteBar
    from datetime import datetime

    with pytest.raises(ValueError, match="BID\\+ASK or MID"):
        QuoteBar("XAUUSD", START, START + timedelta(minutes=1),
                 bid=Ohlc(D("2000"), D("2001"), D("1999"), D("2000")), source=SOURCE)
    with pytest.raises(ValueError, match="timezone-aware|UTC"):
        QuoteBar("XAUUSD", datetime(2026, 1, 6, 12, 0),
                 datetime(2026, 1, 6, 12, 1),
                 mid=Ohlc(D("2000"), D("2001"), D("1999"), D("2000")), source=SOURCE)


def test_single_entry_and_exit_event_per_trade():
    signal = make_signal(entry=D("2000"), stop=D("1990"), target=D("2020"))
    bars = (mid_bar("XAUUSD", START, D("2000"), D("2000"), D("2000"), D("2000")),
            mid_bar("XAUUSD", START + timedelta(minutes=1), D("2000"), D("2021"),
                    D("1999"), D("2020")))
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal)}, D("10000"),
        CostSchedule(mid_spread=D("0"), mid_spread_source="TEST"),
    )
    entries = [item for item in result.events if item.event_type.value == "ENTRY"]
    exits = [item for item in result.events if item.event_type.value.startswith("EXIT_")]
    assert len(entries) == 1 and len(exits) == 1
