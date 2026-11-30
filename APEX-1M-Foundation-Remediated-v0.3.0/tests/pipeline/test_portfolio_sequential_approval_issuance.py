"""Regression tests for engine-owned sequential portfolio approvals."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from app.pipeline import PipelineOrchestrator
from app.pipeline.models import PipelineState
from app.simulation.engine import TradeSimulationEngine
from app.strategy.engine import StrategyEngine

from .conftest import (
    BASE_TIME,
    make_multi_symbol_pipeline_config,
    make_multi_symbol_trend_engine,
)


class CapturingSimulationEngine(TradeSimulationEngine):
    """Observe the approval factory without changing engine decisions."""

    def __init__(self):
        super().__init__()
        self.issued = []

    def run(self, *args, **kwargs):
        factory = kwargs.get("approval_factory")
        if factory is not None:
            def capture(signal, entry_time, entry_equity):
                approval = factory(signal, entry_time, entry_equity)
                self.issued.append(
                    (signal.signal_id, entry_time, entry_equity, approval)
                )
                return approval

            kwargs["approval_factory"] = capture
        return super().run(*args, **kwargs)


def test_portfolio_approvals_are_issued_by_engine_at_actual_entry_equity():
    """Later approval snapshots use the realised equity from earlier trades."""
    first_eval = BASE_TIME + timedelta(hours=1)
    symbol_times = {
        "XAUUSD": first_eval,
        "BTCUSD": first_eval + timedelta(minutes=80),
    }
    market_engine, _, _ = make_multi_symbol_trend_engine(
        symbol_times,
        base_prices={symbol: Decimal("2000") for symbol in symbol_times},
        resolutions={symbol: "win" for symbol in symbol_times},
    )
    simulation = CapturingSimulationEngine()
    config = make_multi_symbol_pipeline_config(tuple(symbol_times))
    orchestrator = PipelineOrchestrator(
        market_engine, StrategyEngine(), simulation, config, market_engine.clock,
    )

    results = orchestrator.run_portfolio(symbol_times)

    assert all(result.state is PipelineState.SIMULATION_COMPLETED for result in results)
    assert len(simulation.issued) == 2

    issued_by_signal = {signal_id: (entry_time, equity, approval)
                        for signal_id, entry_time, equity, approval in simulation.issued}
    sim_result = results[0].simulation_result
    trades_by_signal = {trade.signal_id: trade for trade in sim_result.trades}
    assert set(issued_by_signal) == set(trades_by_signal)

    for signal_id, trade in trades_by_signal.items():
        entry_time, entry_equity, approval = issued_by_signal[signal_id]
        assert approval.approved_at == entry_time == trade.entry_time
        assert approval.equity == entry_equity

    ordered = sorted(simulation.issued, key=lambda item: item[1])
    first_trade = trades_by_signal[ordered[0][0]]
    second_issue_equity = ordered[1][2]
    assert first_trade.exit_time is not None
    assert first_trade.exit_time <= ordered[1][1]
    assert second_issue_equity == Decimal("10000.00") + first_trade.net_pnl


def test_portfolio_approval_factory_failure_rejects_signal_without_aborting_run(monkeypatch):
    """A synthetic approval failure is visible and isolated to its signal."""
    first_eval = BASE_TIME + timedelta(hours=1)
    symbol_times = {
        "XAUUSD": first_eval,
        "BTCUSD": first_eval + timedelta(minutes=80),
    }
    market_engine, _, _ = make_multi_symbol_trend_engine(
        symbol_times,
        base_prices={symbol: Decimal("2000") for symbol in symbol_times},
        resolutions={symbol: "win" for symbol in symbol_times},
    )
    simulation = TradeSimulationEngine()
    config = make_multi_symbol_pipeline_config(tuple(symbol_times))
    orchestrator = PipelineOrchestrator(
        market_engine, StrategyEngine(), simulation, config, market_engine.clock,
    )

    def fail_approval(*args, **kwargs):
        raise RuntimeError("synthetic approval construction failed")

    monkeypatch.setattr(orchestrator, "_build_approval", fail_approval)
    results = orchestrator.run_portfolio(symbol_times)

    assert len(results) == 2
    assert all(result.state is PipelineState.APPROVAL_REJECTED for result in results)
    assert all(result.trade_outcomes == () for result in results)
    assert all(
        any("approval factory failed: RuntimeError: synthetic approval construction failed"
            in reason for reason in result.rejection_reasons)
        for result in results
    )
