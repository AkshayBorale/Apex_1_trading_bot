"""SIM-04 — entry and exit spreads are accounted for independently (v1.0.1)."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import TradeResult
from app.simulation.models import CostSchedule, Ohlc
from app.strategy.enums import Direction
from tests.simulation.support import approval, bidask_bar, default_metadata, make_signal, mid_bar
from tests.strategy.support import DEFAULT_END

D = Decimal
START = DEFAULT_END + timedelta(minutes=1)
VOLUME = D("0.01")
EQUITY = D("20000")
ZERO = CostSchedule()


def quote(symbol, start, mid_open, mid_high, mid_low, mid_close, spread):
    half = D(str(spread)) / D("2")
    return bidask_bar(
        symbol, start,
        Ohlc(D(str(mid_open)) - half, D(str(mid_high)) - half,
             D(str(mid_low)) - half, D(str(mid_close)) - half),
        Ohlc(D(str(mid_open)) + half, D(str(mid_high)) + half,
             D(str(mid_low)) + half, D(str(mid_close)) + half),
    )


def expected_cost(entry_spread, exit_spread):
    return (D(str(entry_spread)) + D(str(exit_spread))) / D("2") * VOLUME * D("100")


def run_trade(entry_spread, exit_spread, exit_bar, direction=Direction.BUY,
              schedule=None, target="2140", stop="1940"):
    signal = make_signal(direction=direction, entry=D("2000"), stop=D(stop),
                         target=D(target))
    bars = (quote("XAUUSD", DEFAULT_END, 2000, 2000, 2000, 2000, entry_spread),
            quote("XAUUSD", START, *exit_bar, exit_spread))
    return TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, VOLUME, equity=EQUITY)}, EQUITY,
        schedule or ZERO,
    )


TARGET_BAR = (2130, 2145, 2129, 2140)     # bid touches 2140 only if spread <= 10
STOP_BAR = (1990, 1991, 1880, 1885)
SHORT_TARGET_BAR = (1880, 1881, 1865, 1870)


def test_entry_two_exit_ten_charges_the_observed_round_trip():
    trade = run_trade(2, 10, TARGET_BAR).trades[0]
    assert trade.result is TradeResult.TARGET
    assert (trade.entry_price, trade.exit_price) == (D("2001"), D("2140"))
    assert (trade.entry_spread, trade.exit_spread) == (D("2"), D("10"))
    assert trade.spread_cost == expected_cost(2, 10) == D("6")
    assert trade.gross_pnl - trade.spread_adjusted_pnl == trade.spread_cost
    assert trade.spread_adjusted_pnl == D("139")      # (2140 - 2001) * 1


def test_entry_ten_exit_two_charges_the_observed_narrower_exit_spread():
    trade = run_trade(10, 2, TARGET_BAR).trades[0]
    assert (trade.entry_price, trade.exit_price) == (D("2005"), D("2140"))
    assert trade.entry_spread == D("10")
    # SIM-04 v1.0.3: the observed exit spread (2) is not replaced by the entry
    # spread (10).  The net executable P&L is unchanged; the cost decomposition
    # reflects the two independent observations.
    assert trade.exit_spread == D("2")
    assert trade.spread_cost == expected_cost(10, 2) == D("6")
    assert trade.gross_pnl == D("141")
    assert trade.spread_adjusted_pnl == D("135")      # (2140 - 2005) * 1


def test_equal_entry_and_exit_spreads_match_the_single_spread_case():
    trade = run_trade(6, 6, TARGET_BAR).trades[0]
    assert trade.spread_cost == expected_cost(6, 6) == D("6")
    assert trade.spread_adjusted_pnl == D("137")      # (2140 - 2003) * 1


def test_short_trade_with_variable_spreads_preserves_executable_pnl():
    trade = run_trade(2, 10, SHORT_TARGET_BAR, direction=Direction.SELL,
                      stop="2060", target="1870").trades[0]
    assert trade.result is TradeResult.TARGET
    assert (trade.entry_price, trade.exit_price) == (D("1999"), D("1870"))
    assert (trade.entry_spread, trade.exit_spread) == (D("2"), D("10"))
    assert trade.spread_cost == expected_cost(2, 10)
    assert trade.spread_adjusted_pnl == D("129")      # (1999 - 1870) * 1


def test_stop_exit_uses_the_documented_exit_bar_observation():
    trade = run_trade(2, 10, STOP_BAR).trades[0]
    assert trade.result is TradeResult.STOP
    assert trade.exit_price == D("1940")
    assert trade.exit_spread == D("10")
    assert trade.spread_cost == expected_cost(2, 10)
    assert trade.spread_adjusted_pnl == D("-61")      # (1940 - 2001) * 1


def test_target_exit_uses_the_documented_exit_bar_observation():
    trade = run_trade(4, 8, TARGET_BAR).trades[0]
    assert trade.result is TradeResult.TARGET
    assert trade.exit_spread == D("8")
    assert trade.spread_cost == expected_cost(4, 8) == D("6")
    assert trade.gross_pnl - trade.spread_adjusted_pnl == D("6")


@pytest.mark.parametrize("multiplier, factor", [("1", "1"), ("2", "2"), ("3", "3")])
def test_stress_multipliers_scale_only_the_spread_component(multiplier, factor):
    trade = run_trade(2, 10, TARGET_BAR,
                      schedule=CostSchedule(spread_multiplier=D(multiplier))).trades[0]
    assert trade.spread_cost == expected_cost(2, 10) * D(factor)
    assert trade.spread_adjusted_pnl == trade.gross_pnl - trade.spread_cost
    assert trade.gross_pnl == D("145")


def test_mid_only_requires_an_observed_spread_and_stays_approximate():
    signal = make_signal(entry=D("2000"), stop=D("1990"), target=D("2020"))
    bars = (mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
            mid_bar("XAUUSD", START, D("2000"), D("2021"), D("1999"), D("2020")))
    schedule = CostSchedule(mid_spread=D("0.20"), mid_spread_source="OBSERVED_TEST")
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, D("0.02"))}, D("10000"), schedule,
    )
    trade = result.trades[0]
    assert trade.approximate is True
    assert trade.entry_spread == trade.exit_spread == D("0.20")
    assert trade.spread_cost == D("0.40")
