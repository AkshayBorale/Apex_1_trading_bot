from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import CostStatus
from app.simulation.models import CostSchedule, Ohlc
from app.simulation.reporting import summarize
from tests.simulation.support import (
    approval, bidask_bar, default_metadata, make_signal, mid_bar,
)
from tests.strategy.support import DEFAULT_END

D = Decimal
START = DEFAULT_END + timedelta(minutes=1)


def winning_run(schedule, volume=D("0.02")):
    signal = make_signal(entry=D("2000"), stop=D("1990"), target=D("2020"))
    bars = (
        bidask_bar("XAUUSD", DEFAULT_END,
                   Ohlc(D("1999.8"), D("2000"), D("1999.8"), D("1999.8")),
                   Ohlc(D("2000"), D("2000.2"), D("2000"), D("2000"))),
        bidask_bar("XAUUSD", START,
                   Ohlc(D("1999.8"), D("2001"), D("1999.6"), D("1999.9")),
                   Ohlc(D("2000"), D("2001.2"), D("1999.8"), D("2000.1"))),
        bidask_bar("XAUUSD", START + timedelta(minutes=1),
                   Ohlc(D("2015"), D("2021"), D("2014"), D("2020")),
                   Ohlc(D("2015.2"), D("2021.2"), D("2014.2"), D("2020.2"))),
    )
    return TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, volume)}, D("10000"), schedule,
    )


def test_bid_ask_round_trip_costs_exactly_one_observed_spread():
    result = winning_run(CostSchedule(), D("0.02"))
    trade = result.trades[0]
    assert trade.spread_cost == D("0.40")          # 0.20 * 0.02 * 100
    assert trade.gross_pnl - trade.spread_adjusted_pnl == D("0.40")
    assert trade.spread_adjusted_pnl == D("40")


def test_commission_swap_and_slippage_must_all_be_available_for_fully_adjusted():
    partial = CostSchedule(
        commission_per_lot_rt=D("7"), commission_source="TEST_COMMISSION",
        swap_per_lot_per_day=D("0"), swap_source="TEST_SWAP",
        slippage_ticks_per_side=None, slippage_source="UNAVAILABLE",
    )
    result = winning_run(partial)
    trade = result.trades[0]
    assert partial.commission is CostStatus.AVAILABLE
    assert partial.swap is CostStatus.AVAILABLE
    assert partial.slippage is CostStatus.UNAVAILABLE
    assert trade.commission_cost == D("0.14")
    assert trade.slippage_cost is None
    assert trade.fully_adjusted_pnl is None
    assert summarize(result)["fully_adjusted"]["available"] is False


def test_fully_adjusted_tier_when_every_cost_is_supplied():
    complete = CostSchedule(
        commission_per_lot_rt=D("7"), commission_source="TEST_COMMISSION",
        swap_per_lot_per_day=D("0"), swap_source="TEST_SWAP",
        slippage_ticks_per_side=D("1"), slippage_source="TEST_SLIPPAGE",
    )
    result = winning_run(complete)
    trade = result.trades[0]
    assert trade.commission_cost == D("0.14")
    assert trade.swap_cost == D("0")
    assert trade.slippage_cost == D("0.04")         # 2 sides * 1 tick * 0.01 * 100 * .02
    assert trade.fully_adjusted_pnl == D("40") - D("0.18")
    assert summarize(result)["fully_adjusted"]["available"] is True


def test_spread_stress_is_separate_from_the_base_case():
    base = winning_run(CostSchedule())
    stress = winning_run(CostSchedule(spread_multiplier=D("2")))
    assert base.trades[0].spread_cost == D("0.40")
    assert stress.trades[0].spread_cost == D("0.80")
    summary = summarize(base)
    assert summary["cost_sensitivity"]["1"] == "2.0"
    assert summary["cost_sensitivity"]["2"] == "1.98"
    assert summary["cost_sensitivity"]["3"] == "1.96"
    assert stress.trades[0].spread_adjusted_r == D("1.98")


def test_mid_only_charges_the_explicit_spread_and_reports_unavailable_costs():
    signal = make_signal(entry=D("2000"), stop=D("1990"), target=D("2020"))
    bars = (
        mid_bar("XAUUSD", DEFAULT_END, D("2000"), D("2000"), D("2000"), D("2000")),
        mid_bar("XAUUSD", START, D("2000"), D("2001"), D("1999"), D("2000")),
        mid_bar("XAUUSD", START + timedelta(minutes=1), D("2015"), D("2021"), D("2014"), D("2020")),
    )
    schedule = CostSchedule(mid_spread=D("0.20"), mid_spread_source="OBSERVED_TEST")
    result = TradeSimulationEngine().run(
        [signal], {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        {signal.signal_id: approval(signal, D("0.02"))}, D("10000"), schedule,
    )
    trade = result.trades[0]
    assert trade.spread_cost == D("0.40")
    assert trade.approximate is True
    status = summarize(result)["cost_status"]
    assert status["commission"] == "UNAVAILABLE"
    assert status["swap"] == "UNAVAILABLE"
    assert status["slippage"] == "UNAVAILABLE"
