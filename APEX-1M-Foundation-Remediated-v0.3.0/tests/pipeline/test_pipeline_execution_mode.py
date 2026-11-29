"""INT-001 execution-mode enforcement tests (T27, T28).

The pipeline must run only in SHADOW_SIM. LIVE or any unsupported mode is
refused explicitly in the code path; no fallback to another mode.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.config import ExecutionMode
from app.market_data.config import MarketDataConfig
from app.pipeline import PipelineConfig, PipelineOrchestrator, build_market_data_engine
from app.pipeline.errors import ExecutionModeError
from app.simulation.engine import TradeSimulationEngine
from app.simulation.models import CostSchedule, SimulationConfig
from app.strategy.engine import StrategyEngine

from .conftest import make_market_data_engine, make_pipeline_config


def _make_cost_schedule() -> CostSchedule:
    return CostSchedule(
        mid_spread=Decimal("0.0002"),
        mid_spread_source="OBSERVED_TICK",
        commission_per_lot_rt=None,
        commission_source="UNAVAILABLE",
        swap_per_lot_per_day=None,
        swap_source="UNAVAILABLE",
        slippage_ticks_per_side=None,
        slippage_source="UNAVAILABLE",
        spread_multiplier=Decimal("1"),
    )


class TestExecutionMode:
    def test_shadow_sim_allowed(self):
        engine = make_market_data_engine()
        config = make_pipeline_config("XAUUSD", execution_mode=ExecutionMode.SHADOW_SIM)
        orch = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(SimulationConfig()), config, engine.clock,
        )
        assert orch.config.execution_mode is ExecutionMode.SHADOW_SIM

    def test_config_rejects_non_shadow_sim(self):
        md_config = MarketDataConfig(
            symbols=("XAUUSD",),
            price_basis="MID",
            tick_stale_seconds=60,
            candle_stale_seconds=300,
            gap_seconds=60,
            clock_skew_seconds=0,
            retention_days=1,
            spread_warning_ticks=Decimal("1"),
            spread_reject_ticks=Decimal("5"),
            duplicate_policy="REJECT",
            require_m5=True,
        )
        with pytest.raises(ExecutionModeError, match="SHADOW_SIM"):
            PipelineConfig(
                execution_mode=ExecutionMode.LIVE_BLOCKED,
                symbols=("XAUUSD",),
                market_data_config=md_config,
                initial_equity=Decimal("10000"),
                cost_schedule=_make_cost_schedule(),
            )

    def test_orchestrator_refuses_live_mode(self):
        engine = make_market_data_engine()
        with pytest.raises(ExecutionModeError):
            config = make_pipeline_config("XAUUSD", execution_mode=ExecutionMode.LIVE_BLOCKED)
            PipelineOrchestrator(
                engine, StrategyEngine(), TradeSimulationEngine(SimulationConfig()), config, engine.clock,
            )

    def test_no_fallback_to_another_mode(self):
        """Refusal raises; it never silently retries in a different mode."""
        engine = make_market_data_engine()
        with pytest.raises(ExecutionModeError):
            config = make_pipeline_config("XAUUSD", execution_mode=ExecutionMode.LIVE_BLOCKED)
            PipelineOrchestrator(
                engine, StrategyEngine(), TradeSimulationEngine(SimulationConfig()), config, engine.clock,
            )
