"""Regression tests for engine-owned sequential portfolio approvals."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from app.pipeline import PipelineOrchestrator
from app.pipeline.models import PipelineState
from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import ApprovalOrigin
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



def test_portfolio_later_approval_uses_reduced_equity_after_prior_loss():
    """A prior losing trade reduces the equity snapshot for the next approval."""
    first_eval = BASE_TIME + timedelta(hours=1)
    symbol_times = {
        "XAUUSD": first_eval,
        "BTCUSD": first_eval + timedelta(minutes=80),
    }
    market_engine, _, _ = make_multi_symbol_trend_engine(
        symbol_times,
        base_prices={symbol: Decimal("2000") for symbol in symbol_times},
        resolutions={"XAUUSD": "loss", "BTCUSD": "win"},
    )
    simulation = CapturingSimulationEngine()
    config = make_multi_symbol_pipeline_config(tuple(symbol_times))
    orchestrator = PipelineOrchestrator(
        market_engine, StrategyEngine(), simulation, config, market_engine.clock,
    )

    results = orchestrator.run_portfolio(symbol_times)

    assert all(result.state is PipelineState.SIMULATION_COMPLETED for result in results)
    trades_by_signal = {
        trade.signal_id: trade
        for trade in results[0].simulation_result.trades
    }
    ordered = sorted(simulation.issued, key=lambda item: item[1])
    first_trade = trades_by_signal[ordered[0][0]]
    assert first_trade.net_pnl < 0
    assert first_trade.exit_time is not None
    assert first_trade.exit_time <= ordered[1][1]
    assert ordered[1][2] == Decimal("10000.00") + first_trade.net_pnl


def test_factory_is_not_called_for_signal_rejected_by_position_gate():
    """Portfolio gates run before synthetic approval materialization."""
    evaluation_time = BASE_TIME + timedelta(hours=1)
    symbol_times = {"XAUUSD": evaluation_time, "BTCUSD": evaluation_time}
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

    assert sum(len(result.trade_outcomes) for result in results) == 1
    assert len(simulation.issued) == 1
    rejected = [result for result in results if result.trade_outcomes == ()]
    assert len(rejected) == 1
    assert any("POSITION_ALREADY_OPEN" in reason
               for reason in rejected[0].rejection_reasons)


def test_invalid_factory_return_is_rejected_without_trade(monkeypatch):
    """A factory returning an invalid object fails closed for each signal."""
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
    monkeypatch.setattr(orchestrator, "_build_approval", lambda *args, **kwargs: object())

    results = orchestrator.run_portfolio(symbol_times)

    assert len(results) == 2
    assert all(result.state is PipelineState.APPROVAL_REJECTED for result in results)
    assert all(result.trade_outcomes == () for result in results)
    assert all(
        any("approval factory did not return a RiskApproval" in reason
            for reason in result.rejection_reasons)
        for result in results
    )



def test_stale_signal_is_rejected_before_approval_factory():
    """An expired signal must not cause a synthetic approval to be issued."""
    from app.simulation.enums import RejectionCode
    from app.simulation.models import Ohlc, QuoteBar
    from .conftest import make_signal, make_symbol_metadata

    evaluation_time = BASE_TIME + timedelta(hours=1)
    signal = make_signal(evaluation_time=evaluation_time, signal_id="SIG_STALE_FACTORY")
    entry_time = evaluation_time + timedelta(minutes=16)
    price = Decimal("100.0000")
    quote = Ohlc(price, price, price, price)
    bars = (
        QuoteBar(
            symbol="XAUUSD",
            start_time=entry_time,
            end_time=entry_time + timedelta(minutes=1),
            mid=quote,
            source="SYNTHETIC",
        ),
    )
    calls = []

    def factory(*args):
        calls.append(args)
        raise AssertionError("factory must not run for an expired signal")

    result = TradeSimulationEngine().run(
        signals=(signal,),
        bars_by_symbol={"XAUUSD": bars},
        metadata_by_symbol={"XAUUSD": make_symbol_metadata("XAUUSD", version="1")},
        approvals={},
        initial_equity=Decimal("10000.00"),
        approval_factory=factory,
    )

    assert calls == []
    assert len(result.trades) == 0
    assert len(result.rejections) == 1
    assert result.rejections[0].reason is RejectionCode.STALE_SIGNAL


def test_factory_cannot_issue_operational_foundation_approval(monkeypatch):
    """The engine accepts factory-issued research approvals only."""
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
    build_research = orchestrator._build_approval

    def forge_operational_origin(*args, **kwargs):
        research = build_research(*args, **kwargs)
        return replace(research, origin=ApprovalOrigin.OPERATIONAL_FOUNDATION)

    monkeypatch.setattr(orchestrator, "_build_approval", forge_operational_origin)

    results = orchestrator.run_portfolio(symbol_times)

    assert len(results) == 2
    assert all(result.state is PipelineState.APPROVAL_REJECTED for result in results)
    assert all(result.trade_outcomes == () for result in results)
    assert all(
        any("approval factory may issue RESEARCH_SYNTHETIC approvals only" in reason
            for reason in result.rejection_reasons)
        for result in results
    )


def test_real_approval_builder_failure_is_classified_in_portfolio_flow(monkeypatch):
    """A builder exception is wrapped as SyntheticApprovalRejectionError, not NameError."""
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
    orchestrator = PipelineOrchestrator(
        market_engine,
        StrategyEngine(),
        TradeSimulationEngine(),
        make_multi_symbol_pipeline_config(tuple(symbol_times)),
        market_engine.clock,
    )

    def fail_builder(*args, **kwargs):
        raise RuntimeError("approval builder exploded")

    monkeypatch.setattr("app.pipeline.orchestrator.build_research_approval", fail_builder)

    results = orchestrator.run_portfolio(symbol_times)

    assert len(results) == 2
    assert all(result.state is PipelineState.APPROVAL_REJECTED for result in results)
    assert all(result.trade_outcomes == () for result in results)
    assert all(
        any(
            "approval factory failed: SyntheticApprovalRejectionError:" in reason
            and "research approval issuance failed: RuntimeError: approval builder exploded" in reason
            for reason in result.rejection_reasons
        )
        for result in results
    )


def test_real_approval_builder_failure_is_classified_in_single_symbol_flow(monkeypatch):
    """Single-symbol flow returns APPROVAL_REJECTED when approval construction fails."""
    evaluation_time = BASE_TIME + timedelta(hours=1)
    symbol_times = {"XAUUSD": evaluation_time}
    market_engine, _, _ = make_multi_symbol_trend_engine(
        symbol_times,
        base_prices={"XAUUSD": Decimal("2000")},
        resolutions={"XAUUSD": "win"},
    )
    orchestrator = PipelineOrchestrator(
        market_engine,
        StrategyEngine(),
        TradeSimulationEngine(),
        make_multi_symbol_pipeline_config(("XAUUSD",)),
        market_engine.clock,
    )

    def fail_builder(*args, **kwargs):
        raise RuntimeError("approval builder exploded")

    monkeypatch.setattr("app.pipeline.orchestrator.build_research_approval", fail_builder)

    result = orchestrator.run("XAUUSD", evaluation_time)

    assert result.state is PipelineState.APPROVAL_REJECTED
    assert result.trade_outcomes == ()
    assert any(
        "research approval issuance failed: RuntimeError: approval builder exploded"
        in reason
        for reason in result.rejection_reasons
    )


def test_invalid_factory_return_none_is_rejected_without_trade(monkeypatch):
    """A factory returning None fails closed for each signal without a crash."""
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
    monkeypatch.setattr(orchestrator, "_build_approval",
                        lambda *args, **kwargs: None)

    results = orchestrator.run_portfolio(symbol_times)

    assert len(results) == 2
    assert all(result.state is PipelineState.APPROVAL_REJECTED for result in results)
    assert all(result.trade_outcomes == () for result in results)


def test_factory_return_non_risk_approval_object_is_rejected(monkeypatch):
    """A factory returning a non-RiskApproval object fails closed without a crash.

    Even an object that happens to expose a signal_id attribute must not be
    registered in portfolio_approvals or reached by result construction.
    """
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

    class NotARiskApproval:
        def __init__(self):
            self.signal_id = "some-id"

    monkeypatch.setattr(
        orchestrator, "_build_approval",
        lambda *args, **kwargs: NotARiskApproval(),
    )

    results = orchestrator.run_portfolio(symbol_times)

    assert len(results) == 2
    assert all(result.state is PipelineState.APPROVAL_REJECTED for result in results)
    assert all(result.trade_outcomes == () for result in results)
    assert all(
        any("approval factory did not return a RiskApproval" in reason
            for reason in result.rejection_reasons)
        for result in results
    )
