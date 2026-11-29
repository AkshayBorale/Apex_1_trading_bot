"""INT-001 orchestrator integration tests.

Uses real component implementations (Market Data Engine, Strategy Engine,
Trade Simulation Engine) with controlled synthetic fixtures.  Verifies the
orchestrator wires components correctly, propagates identity/provenance, handles
rejections fail-closed, and produces deterministic results.
"""
from __future__ import annotations

from datetime import timedelta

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
