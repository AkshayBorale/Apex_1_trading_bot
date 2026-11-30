"""INT-001 orchestrator integration tests.

Uses real component implementations (Market Data Engine, Strategy Engine,
Trade Simulation Engine) with controlled synthetic fixtures.  Verifies the
orchestrator wires components correctly, propagates identity/provenance, handles
rejections fail-closed, and produces deterministic results.
"""
from __future__ import annotations

from datetime import timedelta
from dataclasses import replace
from decimal import Decimal

import pytest

from app.config import ExecutionMode
from app.pipeline import PipelineOrchestrator, build_market_data_engine, orchestrate_symbol
from app.pipeline.config import PipelineConfig
from app.pipeline.errors import ExecutionModeError, MarketDataRejectionError
from app.pipeline.models import PipelineState
from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import ApprovalOrigin
from app.simulation.models import SimulationConfig
from app.strategy.engine import StrategyEngine

from .conftest import (
    BASE_TIME,
    make_approval,
    make_market_data_engine,
    make_pipeline_config,
    make_signal,
    make_trend_market_data_engine,
    make_multi_symbol_trend_engine,
    make_multi_symbol_pipeline_config,
    run_simulation_direct,
)

# Default synthetic engine spans BASE_TIME .. BASE_TIME+~20 minutes (1200 ticks
# at one-second intervals).  Evaluate within that window so snapshots are fresh.
EVAL_TIME = BASE_TIME + timedelta(minutes=5)


def make_orchestrator(symbol="XAUUSD", execution_mode=ExecutionMode.SHADOW_SIM):
    engine = make_market_data_engine(symbol)
    config = make_pipeline_config(symbol, execution_mode=execution_mode)
    return PipelineOrchestrator(
        engine, StrategyEngine(), TradeSimulationEngine(SimulationConfig()), config, engine.clock
    ), engine


class TestOrchestratorConstruction:
    def test_accepts_shadow_sim(self):
        orch, _ = make_orchestrator(execution_mode=ExecutionMode.SHADOW_SIM)
        assert orch.config.execution_mode is ExecutionMode.SHADOW_SIM

    def test_config_rejects_non_shadow_sim(self):
        with pytest.raises(ExecutionModeError, match="SHADOW_SIM"):
            make_pipeline_config("XAUUSD", execution_mode=ExecutionMode.LIVE_BLOCKED)

    def test_orchestrator_refuses_live_mode(self):
        engine = make_market_data_engine()
        with pytest.raises(ExecutionModeError):
            config = make_pipeline_config("XAUUSD", execution_mode=ExecutionMode.LIVE_BLOCKED)
            PipelineOrchestrator(
                engine, StrategyEngine(), TradeSimulationEngine(SimulationConfig()), config, engine.clock,
            )


class TestFullWiringSimulated:
    def test_no_trade_does_not_reach_simulation(self):
        orch, _ = make_orchestrator()
        # Synthetic data yields INSUFFICIENT_HISTORY => StrategyEngine NO_TRADE.
        result = orch.run("XAUUSD", EVAL_TIME)
        assert result.state == PipelineState.NO_TRADE
        assert result.simulation_result is None
        assert result.trade_outcomes == ()
        assert len(result.rejection_reasons) >= 1

    def test_constructed_signal_runs_simulation_end_to_end(self):
        engine = make_market_data_engine()
        signal = make_signal(evaluation_time=EVAL_TIME)
        approval = make_approval(signal)
        result = run_simulation_direct(signal, engine, approval)
        assert result is not None
        assert result.signals_received == 1
        assert result.cost_schedule is not None
        assert result.digest() == result.digest()

    def test_identity_chain_preserved(self):
        engine = make_market_data_engine()
        signal = make_signal(evaluation_time=EVAL_TIME)
        approval = make_approval(signal)
        sim_result = run_simulation_direct(signal, engine, approval)
        for trade in sim_result.trades:
            assert trade.signal_id == signal.signal_id
            assert trade.candidate_id == signal.candidate_id
            assert trade.approval_source == "SYNTHETIC_RESEARCH_POLICY"
            assert trade.approval_intent_id == signal.signal_id
            assert trade.approval_origin == ApprovalOrigin.RESEARCH_SYNTHETIC.value
            assert trade.strategy_version == "1.0.1"
            assert trade.config_version == "apex-strategy-config-1.0.1"
            assert trade.metadata_version == "1"
            assert trade.source_snapshot_quality == "HEALTHY"


class TestRejectionHandling:
    def test_portfolio_preserves_valid_no_trade_outcome(self):
        orch, _ = make_orchestrator()
        results = orch.run_portfolio({"XAUUSD": EVAL_TIME})

        assert len(results) == 1
        assert results[0].state == PipelineState.NO_TRADE
        assert results[0].market_data_status == "VALID"
        assert results[0].trade_outcomes == ()
        assert results[0].rejection_reasons

    def test_portfolio_no_trade_symbol_does_not_hide_eligible_sibling(self):
        symbol_times = {"XAUUSD": EVAL_TIME, "BTCUSD": EVAL_TIME}
        engine, _, _ = make_multi_symbol_trend_engine(symbol_times)

        no_trade_engine = make_market_data_engine("BTCUSD", count=1200)
        no_trade_snapshot = no_trade_engine.snapshot_at_replay_time("BTCUSD", EVAL_TIME)
        no_trade_scan = StrategyEngine().evaluate_engine_snapshot(
            no_trade_engine, no_trade_snapshot,
        )
        assert no_trade_scan.no_trade

        class SelectiveStrategyEngine:
            def __init__(self):
                self.delegate = StrategyEngine()

            def evaluate_engine_snapshot(self, market_engine, snapshot):
                if snapshot.symbol == "BTCUSD":
                    return no_trade_scan
                return self.delegate.evaluate_engine_snapshot(market_engine, snapshot)

        orchestrator = PipelineOrchestrator(
            engine, SelectiveStrategyEngine(), TradeSimulationEngine(SimulationConfig()),
            make_multi_symbol_pipeline_config(("XAUUSD", "BTCUSD")), engine.clock,
        )
        results = orchestrator.run_portfolio(symbol_times)
        by_symbol = {result.symbol: result for result in results}

        assert by_symbol["BTCUSD"].state == PipelineState.NO_TRADE
        assert by_symbol["XAUUSD"].state == PipelineState.SIMULATION_COMPLETED
        assert by_symbol["XAUUSD"].trade_outcomes

    def test_portfolio_preserves_market_data_rejection(self, monkeypatch):
        orch, _ = make_orchestrator()

        def reject_snapshot(engine, symbol, evaluation_time, run_id):
            raise MarketDataRejectionError(
                "injected unhealthy snapshot",
                stage="DATA_VALIDATED", symbol=symbol, run_id=run_id,
            )

        monkeypatch.setattr(orch, "_get_snapshot", reject_snapshot)
        results = orch.run_portfolio({"XAUUSD": EVAL_TIME})

        assert len(results) == 1
        assert results[0].state == PipelineState.DATA_REJECTED
        assert "injected unhealthy snapshot" in results[0].rejection_reasons[0]

    def test_invalid_symbol_returns_data_rejected_result(self):
        # run() fails closed by returning a result, never raising into a false
        # success, and never submitting downstream after an upstream failure.
        orch, _ = make_orchestrator()
        result = orch.run("UNKNOWN_SYMBOL", EVAL_TIME)
        assert result.state == PipelineState.DATA_REJECTED
        assert result.simulation_result is None
        assert result.trade_outcomes == ()
        assert len(result.rejection_reasons) >= 1

    def test_orchestrator_can_raise_market_data_rejection(self):
        # The internal stage helper raises; run() surfaces it as a DATA_REJECTED
        # result rather than a false success.
        orch, _ = make_orchestrator()
        result = orch.run("UNKNOWN_SYMBOL", EVAL_TIME)
        assert result.market_data_status == "REJECTED"


class TestDeterminism:
    def test_same_signal_approval_yields_same_digest(self):
        engine = make_market_data_engine()
        signal = make_signal(evaluation_time=EVAL_TIME)
        approval = make_approval(signal)
        r1 = run_simulation_direct(signal, engine, approval)
        r2 = run_simulation_direct(signal, engine, approval)
        assert r1.digest() == r2.digest()

    def test_different_signal_id_yields_different_digest(self):
        engine = make_market_data_engine()
        a = make_signal(evaluation_time=EVAL_TIME, signal_id="SIG_A")
        b = make_signal(evaluation_time=EVAL_TIME, signal_id="SIG_B")
        ra = make_approval(a)
        rb = make_approval(b)
        assert run_simulation_direct(a, engine, ra).digest() != run_simulation_direct(b, engine, rb).digest()


class TestOrchestrateSymbolConvenience:
    def test_convenience_wrapper(self):
        engine = make_market_data_engine()
        signal = make_signal(evaluation_time=EVAL_TIME)
        config = make_pipeline_config()
        result = orchestrate_symbol(
            engine, StrategyEngine(), TradeSimulationEngine(SimulationConfig()),
            config, engine.clock, "XAUUSD", signal.evaluation_time,
        )
        assert result.symbol == "XAUUSD"
        assert result.run_mode == "SHADOW_SIM"
        assert result.state in (PipelineState.NO_TRADE, PipelineState.SIMULATION_COMPLETED)


class TestSimulationRejectionClassification:
    def test_single_symbol_equity_mismatch_is_not_reported_as_completed(self, monkeypatch):
        engine, eval_time = make_trend_market_data_engine()
        config = make_pipeline_config("XAUUSD")
        simulation = TradeSimulationEngine(SimulationConfig())
        orchestrator = PipelineOrchestrator(
            engine, StrategyEngine(), simulation, config, engine.clock,
        )
        original_builder = orchestrator._build_approval

        def issue_mismatched_equity(signal, equity, run_id, approved_at=None):
            approval = original_builder(
                signal, equity, run_id, approved_at=approved_at,
            )
            return replace(approval, equity=equity + Decimal("1"))

        monkeypatch.setattr(orchestrator, "_build_approval", issue_mismatched_equity)
        result = orchestrator.run("XAUUSD", eval_time)

        assert result.state == PipelineState.APPROVAL_REJECTED
        assert result.simulation_result is not None
        assert result.trade_outcomes == ()
        assert any(
            "RISK_APPROVAL_EQUITY_MISMATCH" in reason
            for reason in result.rejection_reasons
        )


class TestPositiveEndToEnd:
    """A genuine SELECTED candidate through the real StrategyEngine, run end to
    end through PipelineOrchestrator.run() with no manually constructed signal
    and no direct run_simulation_direct() substitution."""

    def test_real_selected_signal_runs_full_pipeline(self):
        engine, eval_time = make_trend_market_data_engine()
        config = make_pipeline_config("XAUUSD")
        orchestrator = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(SimulationConfig()),
            config, engine.clock,
        )
        result = orchestrator.run("XAUUSD", eval_time)

        # Pipeline reaches simulation through the real strategy stage.
        assert result.state == PipelineState.SIMULATION_COMPLETED
        assert result.run_mode == "SHADOW_SIM"
        assert result.market_data_status == "VALID"
        assert result.snapshot_identity is not None
        assert result.snapshot_quality is not None

        # The strategy stage produced exactly one signal from the real ScanResult.
        assert len(result.signal_ids) == 1
        assert len(result.candidate_ids) == 1
        assert result.strategy_version == "1.0.1"

        # The pipeline issued a RESEARCH_SYNTHETIC approval (never operational).
        assert len(result.approval_ids) == 1
        assert result.approval_origin == ApprovalOrigin.RESEARCH_SYNTHETIC.value

        # At least one simulated trade reaches a terminal outcome.
        assert len(result.trade_outcomes) >= 1
        for trade in result.trade_outcomes:
            assert trade.signal_id == result.signal_ids[0]
            assert trade.approval_source == "SYNTHETIC_RESEARCH_POLICY"
            assert trade.approval_origin == ApprovalOrigin.RESEARCH_SYNTHETIC.value
            assert trade.strategy_version == "1.0.1"
            assert trade.config_version == "apex-strategy-config-1.0.1"

        # Identity chain: snapshot -> candidate -> signal -> approval -> trade -> report.
        assert result.result_digest is not None
        assert result.result_digest.startswith("PIPE_")
        assert result.report is not None
        assert result.report["label"] == "SYNTHETIC / HYPOTHETICAL"
        # The report's result_digest is the simulation result's own digest;
        # the pipeline's result_digest is over the identity chain. Both exist.
        assert isinstance(result.report["result_digest"], str)
        assert len(result.report["result_digest"]) > 0
        trade_ids_in_report = {t["trade_id"] for t in result.report["trades"]}
        assert trade_ids_in_report == {t.trade_id for t in result.trade_outcomes}
        assert result.reporting_status == "OK"

    def test_unknown_symbol_is_data_rejected(self):
        engine, eval_time = make_trend_market_data_engine()
        config = make_pipeline_config("XAUUSD")
        orchestrator = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(SimulationConfig()),
            config, engine.clock,
        )
        result = orchestrator.run("UNKNOWN_SYMBOL", eval_time)
        assert result.state == PipelineState.DATA_REJECTED
        assert result.simulation_result is None
        assert result.trade_outcomes == ()
        assert len(result.rejection_reasons) >= 1


class TestPortfolioPerSymbolFaultIsolation:
    def test_unconfigured_symbol_is_rejected_without_aborting_eligible_sibling(self):
        symbol_times = {"UNKNOWN_SYMBOL": EVAL_TIME, "XAUUSD": EVAL_TIME}
        engine, _, _ = make_multi_symbol_trend_engine({"XAUUSD": EVAL_TIME})
        orchestrator = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(SimulationConfig()),
            make_multi_symbol_pipeline_config(("XAUUSD",)), engine.clock,
        )

        results = orchestrator.run_portfolio(symbol_times)
        by_symbol = {result.symbol: result for result in results}

        assert tuple(result.symbol for result in results) == tuple(symbol_times)
        assert by_symbol["UNKNOWN_SYMBOL"].state == PipelineState.DATA_REJECTED
        assert "not in configured pipeline symbols" in by_symbol["UNKNOWN_SYMBOL"].rejection_reasons[0]
        assert by_symbol["XAUUSD"].state == PipelineState.SIMULATION_COMPLETED
        assert by_symbol["XAUUSD"].trade_outcomes

    def test_strategy_exception_is_recorded_without_aborting_eligible_sibling(self):
        symbol_times = {"BTCUSD": EVAL_TIME, "XAUUSD": EVAL_TIME}
        engine, _, _ = make_multi_symbol_trend_engine(symbol_times)

        class FaultingStrategyEngine:
            def __init__(self):
                self.delegate = StrategyEngine()

            def evaluate_engine_snapshot(self, market_engine, snapshot):
                if snapshot.symbol == "BTCUSD":
                    raise ValueError("strategy profile unavailable")
                return self.delegate.evaluate_engine_snapshot(market_engine, snapshot)

        orchestrator = PipelineOrchestrator(
            engine, FaultingStrategyEngine(), TradeSimulationEngine(SimulationConfig()),
            make_multi_symbol_pipeline_config(("BTCUSD", "XAUUSD")), engine.clock,
        )

        results = orchestrator.run_portfolio(symbol_times)
        by_symbol = {result.symbol: result for result in results}

        assert tuple(result.symbol for result in results) == tuple(symbol_times)
        assert by_symbol["BTCUSD"].state == PipelineState.STRATEGY_EVALUATED
        assert "strategy evaluation failed: ValueError: strategy profile unavailable" in (
            by_symbol["BTCUSD"].rejection_reasons[0]
        )
        assert by_symbol["XAUUSD"].state == PipelineState.SIMULATION_COMPLETED
        assert by_symbol["XAUUSD"].trade_outcomes
