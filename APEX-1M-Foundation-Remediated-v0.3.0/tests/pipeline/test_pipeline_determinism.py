"""INT-001 determinism tests (T22).

Same inputs must produce identical snapshot/candidate/signal/approval/trade
IDs, P&L, cost components and report content.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from app.simulation.engine import TradeSimulationEngine
from app.simulation.models import SimulationConfig

from .conftest import (
    BASE_TIME,
    make_approval,
    make_cost_schedule,
    make_market_data_engine,
    make_signal,
    make_symbol_metadata,
    run_simulation_direct,
    forward_quote_bars,
)


def _run_once(signal_id="A"):
    engine = make_market_data_engine(count=1200, scenario="trending")
    signal = make_signal(
        evaluation_time=BASE_TIME + timedelta(minutes=30),
        signal_id=f"SIG_DET_{signal_id}",
    )
    approval = make_approval(signal)
    return run_simulation_direct(signal, engine, approval)


class TestDeterminism:
    def test_identical_inputs_produce_identical_result(self):
        r1 = _run_once("A")
        r2 = _run_once("A")
        assert r1.digest() == r2.digest()
        assert r1.final_equity == r2.final_equity
        assert r1.signals_received == r2.signals_received
        assert len(r1.trades) == len(r2.trades)

    def test_trade_decisions_identical(self):
        r1 = _run_once("A")
        r2 = _run_once("A")
        for t1, t2 in zip(r1.trades, r2.trades):
            assert t1.trade_id == t2.trade_id
            assert t1.entry_price == t2.entry_price
            assert t1.exit_price == t2.exit_price
            assert t1.gross_pnl == t2.gross_pnl
            assert t1.spread_cost == t2.spread_cost
            assert t1.net_pnl == t2.net_pnl
            assert t1.result == t2.result

    def test_rejection_codes_identical(self):
        r1 = _run_once("A")
        r2 = _run_once("A")
        assert tuple(r.reason for r in r1.rejections) == tuple(r.reason for r in r2.rejections)

    def test_different_signal_id_different_digest(self):
        r1 = _run_once("A")
        r2 = _run_once("B")
        assert r1.digest() != r2.digest()

    def test_engine_is_reentrant(self):
        sim = TradeSimulationEngine(SimulationConfig())
        engine = make_market_data_engine(count=1200, scenario="trending")
        signal = make_signal(evaluation_time=BASE_TIME + timedelta(minutes=30))
        approval = make_approval(signal)
        bars = forward_quote_bars(engine, signal.symbol, signal.evaluation_time)
        meta = make_symbol_metadata(signal.symbol, version="1")
        r1 = sim.run(
            signals=(signal,),
            bars_by_symbol={signal.symbol: bars},
            metadata_by_symbol={signal.symbol: meta},
            approvals={signal.signal_id: approval},
            initial_equity=Decimal("10000.00"),
            cost_schedule=make_cost_schedule(),
        )
        r2 = sim.run(
            signals=(signal,),
            bars_by_symbol={signal.symbol: bars},
            metadata_by_symbol={signal.symbol: meta},
            approvals={signal.signal_id: approval},
            initial_equity=Decimal("10000.00"),
            cost_schedule=make_cost_schedule(),
        )
        assert r1.digest() == r2.digest()
