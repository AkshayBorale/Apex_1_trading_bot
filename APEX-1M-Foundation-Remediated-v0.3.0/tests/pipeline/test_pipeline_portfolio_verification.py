"""INT-001 portfolio-level verification tests (Round 2).

These tests use real multi-symbol MarketDataEngines and
PipelineOrchestrator.run_portfolio() to verify shared risk ledger controls.

Protected constants (from SimulationConfig):
- MAX_CONCURRENT_POSITIONS = 1
- MAX_DAILY_TRADES = 5
- DAILY_DRAWDOWN_LIMIT_PCT = 2.0
- LOSS_STREAK_BREAKER = 3
- LOSS_STREAK_COOLDOWN_BARS = 30 (minutes)
- risk_fixed_percent = 0.5 (per trade)

Mathematical constraint: 3 consecutive losses × 0.5% = 1.5% < 2.0% drawdown limit.
Therefore DAILY_DRAWDOWN_LOCK cannot be reached via consecutive losses before
LOSS_STREAK_COOLDOWN intervenes. DAILY_DRAWDOWN_LOCK remains a defense-in-depth
code path present in the engine; the orchestrator maps it faithfully when it
occurs via non-consecutive or larger-loss scenarios.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta, timezone
from decimal import Decimal
from typing import Mapping

import pytest

from app.config import ExecutionMode
from app.pipeline import PipelineConfig, PipelineOrchestrator
from app.pipeline.models import PipelineState
from app.pipeline.orchestrator import forward_quote_bars
from app.simulation.enums import ApprovalOrigin, RejectionCode, TradeResult
from app.simulation.engine import TradeSimulationEngine
from app.strategy.engine import StrategyEngine
from app.models import RiskDecision

from .conftest import (
    BASE_TIME,
    make_cost_schedule,
    make_multi_symbol_pipeline_config,
    make_symbol_metadata,
    make_multi_symbol_trend_engine,
)

UTC = timezone.utc

# Quick-win: forward bars that hit target in ~5 bars (+1.5/bar, target ~6.6 away)
# Quick-loss: forward bars that hit stop in ~3 bars (-1.0/bar, stop ~2.2 away)


def _make_approval(signal, equity=Decimal("10000.00")):
    decision = RiskDecision(
        approved=True, reason="SYNTHETIC_RESEARCH_POLICY", risk_percent=0.5,
        daily_drawn_percent=0.0, concurrent_positions=0, trades_today=0,
        loss_streak=0, should_pause=False, foreign_position_blocked=False,
        min_lot_skipped=False, spread_guard_failed=False, symbol_invalid=False,
        intent_id=signal.signal_id,
    )
    from app.pipeline.approval import build_research_approval, ResearchApprovalPolicy
    return build_research_approval(
        signal, decision, volume=Decimal("0.01"), equity=equity,
        account_currency="USD", approved_at=signal.evaluation_time,
        policy=ResearchApprovalPolicy(),
    )


class TestRunPortfolioReal:
    """Real integration through PipelineOrchestrator.run_portfolio()."""

    def test_two_simultaneous_signals_open_only_one_position(self):
        """MAX_CONCURRENT_POSITIONS=1: two signals at same instant, one wins."""
        eval_time = BASE_TIME + timedelta(minutes=70)
        symbol_times = {"XAUUSD": eval_time, "BTCUSD": eval_time}
        engine, st, signals = make_multi_symbol_trend_engine(
            symbol_times,
            resolutions={"XAUUSD": "win", "BTCUSD": "win"},
        )

        config = make_multi_symbol_pipeline_config(("XAUUSD", "BTCUSD"))
        orch = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(), config, engine.clock,
        )
        results = orch.run_portfolio(symbol_times)

        # Same run_id for both
        assert results[0].run_id == results[1].run_id
        # Exactly one position opened
        trade_count = sum(len(r.trade_outcomes) for r in results)
        assert trade_count == 1, f"expected 1 trade, got {trade_count}"
        # The other rejected with POSITION_ALREADY_OPEN
        rejected = [r for r in results if r.state != PipelineState.SIMULATION_COMPLETED]
        assert len(rejected) == 1
        assert any("POSITION_ALREADY_OPEN" in rr for rr in rejected[0].rejection_reasons)
        rejected_result = rejected[0]
        rejected_signal = signals[rejected_result.symbol]
        # A simulation rejection must retain the already-established data,
        # candidate and signal identity chain; it must not erase provenance.
        assert rejected_result.evaluation_time == eval_time
        assert rejected_result.snapshot_identity is not None
        assert rejected_result.snapshot_quality is not None
        assert rejected_result.candidate_ids == (rejected_signal.candidate_id,)
        assert rejected_result.signal_ids == (rejected_signal.signal_id,)
        # POSITION_ALREADY_OPEN is checked before synthetic approval issuance.
        assert rejected_result.approval_ids == ()
        assert rejected_result.approval_origin is None
        assert rejected_result.simulation_result is not None
        assert rejected_result.data_provenance
        assert rejected_result.result_digest

    def test_deterministic_ordering_identical_timestamps(self):
        """Same evaluation_time -> signals ordered deterministically by signal_id.

        The executed signal should be the one with the lower signal_id.
        """
        eval_time = BASE_TIME + timedelta(minutes=100)
        symbol_times = {"XAUUSD": eval_time, "BTCUSD": eval_time}
        engine, st, signals = make_multi_symbol_trend_engine(
            symbol_times, resolutions={"XAUUSD": "win", "BTCUSD": "win"},
        )

        config = make_multi_symbol_pipeline_config(("XAUUSD", "BTCUSD"))
        orch = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(), config, engine.clock,
        )
        results = orch.run_portfolio(symbol_times)

        # Same run_id
        assert results[0].run_id == results[1].run_id
        # Only one trade (MAX_CONCURRENT_POSITIONS=1)
        trade_count = sum(len(r.trade_outcomes) for r in results)
        assert trade_count == 1

        # The executed signal should be the one with lower signal_id
        exec_result = [r for r in results if r.state == PipelineState.SIMULATION_COMPLETED][0]
        rej_result = [r for r in results if r.state != PipelineState.SIMULATION_COMPLETED][0]
        exec_sig = signals[exec_result.symbol].signal_id
        rej_sig = signals[rej_result.symbol].signal_id
        assert exec_sig < rej_sig, "lower signal_id should be executed first"

    def test_reversed_input_order_same_risk_decisions(self):
        """Reversing symbol_times order doesn't change risk outcomes."""
        eval_time = BASE_TIME + timedelta(minutes=110)
        times_ab = {"XAUUSD": eval_time, "BTCUSD": eval_time}
        times_ba = {"BTCUSD": eval_time, "XAUUSD": eval_time}

        engine1, _, signals1 = make_multi_symbol_trend_engine(
            times_ab, resolutions={"XAUUSD": "win", "BTCUSD": "win"},
        )
        engine2, _, signals2 = make_multi_symbol_trend_engine(
            times_ba, resolutions={"BTCUSD": "win", "XAUUSD": "win"},
        )

        config = make_multi_symbol_pipeline_config(("XAUUSD", "BTCUSD"))
        orch1 = PipelineOrchestrator(
            engine1, StrategyEngine(), TradeSimulationEngine(), config, engine1.clock,
        )
        orch2 = PipelineOrchestrator(
            engine2, StrategyEngine(), TradeSimulationEngine(), config, engine2.clock,
        )

        r1 = orch1.run_portfolio(times_ab)
        r2 = orch2.run_portfolio(times_ba)

        # Same run_id sets (order of results follows input mapping order)
        # But the actual risk decisions (which signal executes) should be identical
        exec1 = {signals1[sym].signal_id for sym, r in zip(times_ab, r1) if r.state == PipelineState.SIMULATION_COMPLETED}
        exec2 = {signals2[sym].signal_id for sym, r in zip(times_ba, r2) if r.state == PipelineState.SIMULATION_COMPLETED}
        assert exec1 == exec2

    def test_unconfigured_symbol_fails_closed(self):
        """An unconfigured symbol is rejected without suppressing valid siblings."""
        eval_time = BASE_TIME + timedelta(minutes=120)
        symbol_times = {"XAUUSD": eval_time, "UNKNOWN": eval_time}
        engine, _, _ = make_multi_symbol_trend_engine(
            {"XAUUSD": eval_time},  # only XAUUSD in engine
            resolutions={"XAUUSD": "win"},
        )

        config = make_multi_symbol_pipeline_config(("XAUUSD",))  # UNKNOWN not configured
        orch = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(), config, engine.clock,
        )

        results = orch.run_portfolio(symbol_times)

        assert tuple(result.symbol for result in results) == tuple(symbol_times)
        by_symbol = {result.symbol: result for result in results}
        assert by_symbol["UNKNOWN"].state == PipelineState.DATA_REJECTED
        assert "not in configured pipeline symbols" in (
            by_symbol["UNKNOWN"].rejection_reasons[0]
        )
        assert by_symbol["UNKNOWN"].trade_outcomes == ()
        assert by_symbol["XAUUSD"].state == PipelineState.SIMULATION_COMPLETED
        assert by_symbol["XAUUSD"].trade_outcomes

    def test_report_reflects_shared_simulation(self):
        """Portfolio results share run_id and report from shared simulation."""
        eval_time = BASE_TIME + timedelta(minutes=130)
        symbol_times = {"XAUUSD": eval_time, "BTCUSD": eval_time}
        engine, _, _ = make_multi_symbol_trend_engine(
            symbol_times, resolutions={"XAUUSD": "win", "BTCUSD": "win"},
        )

        config = make_multi_symbol_pipeline_config(("XAUUSD", "BTCUSD"))
        orch = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(), config, engine.clock,
        )
        results = orch.run_portfolio(symbol_times)

        # Both have same run_id
        assert results[0].run_id == results[1].run_id

        # Both have report from the shared simulation
        for r in results:
            assert r.report is not None
            assert r.report["label"] == "SYNTHETIC / HYPOTHETICAL"
            # Both report objects should be from the same simulate run
            # (same result_digest in report)
            assert "result_digest" in r.report


class TestPortfolioConstraintsDocumentation:
    """Tests documenting known constraints of the portfolio simulation.

    SIM-05 requires approval equity to match the simulator's equity at both
    issuance and entry. Portfolio research approvals are now materialized by
    the shared engine at entry time from its own sequential equity ledger.
    """

    def test_sequential_trades_use_engine_owned_approval_issuance(self):
        """Sequential portfolio trades use the engine's real equity state.

        Previously, independently projected equity could diverge from engine
        state when a trade was rejected or an engine-only risk gate intervened.
        The engine now issues each synthetic approval only after its own gates
        pass, using the exact entry timestamp and equity snapshot.
        """
        base = BASE_TIME + timedelta(hours=1)
        symbol_times = {
            "XAUUSD": base,
            "BTCUSD": base + timedelta(minutes=80),  # Allow time for first trade to close (~66 min)
        }
        engine, _, _ = make_multi_symbol_trend_engine(
            symbol_times,
            base_prices={s: Decimal("2000") for s in symbol_times},
            resolutions={s: "win" for s in symbol_times},
        )

        config = make_multi_symbol_pipeline_config(("XAUUSD", "BTCUSD"))
        orch = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(), config, engine.clock,
        )
        results = orch.run_portfolio(symbol_times)

        # Both signals should now execute (no equity mismatch rejection)
        trade_count = sum(len(r.trade_outcomes) for r in results)
        assert trade_count == 2, f"expected 2 trades, got {trade_count}"

        # No equity mismatch rejections
        rejected = [r for r in results if r.state != PipelineState.SIMULATION_COMPLETED]
        assert len(rejected) == 0, f"unexpected rejections: {rejected}"

    def test_drawdown_lock_defense_in_depth(self):
        """A stop gap beyond the risk budget trips the 2% daily equity lock."""
        from app.simulation.models import Ohlc, QuoteBar
        from .conftest import make_approval, make_signal

        first_time = BASE_TIME + timedelta(hours=1)
        second_time = first_time + timedelta(minutes=2)
        first_signal = make_signal(
            evaluation_time=first_time,
            entry_price=Decimal("1000.0"),
            stop_loss=Decimal("999.9"),
            take_profit=Decimal("1000.2"),
            signal_id="SIG_DRAWDOWN_GAP_1",
        )
        second_signal = make_signal(
            evaluation_time=second_time,
            entry_price=Decimal("1000.0"),
            stop_loss=Decimal("999.9"),
            take_profit=Decimal("1000.2"),
            signal_id="SIG_DRAWDOWN_GAP_2",
        )

        def bar(start_time, price):
            quote = Ohlc(price, price, price, price)
            return QuoteBar(
                symbol="XAUUSD",
                start_time=start_time,
                end_time=start_time + timedelta(minutes=1),
                mid=quote,
                source="SYNTHETIC",
            )

        # The first position is sized within its stop-risk budget, but the
        # market gaps far through the stop. The realised loss exceeds 2% of
        # starting equity, so the later same-day signal must hit the lock.
        bars = (
            bar(first_time, Decimal("1000.0")),
            bar(first_time + timedelta(minutes=1), Decimal("790.0")),
            bar(second_time, Decimal("790.0")),
        )
        simulation = TradeSimulationEngine()
        result = simulation.run(
            signals=(first_signal, second_signal),
            bars_by_symbol={"XAUUSD": bars},
            metadata_by_symbol={"XAUUSD": make_symbol_metadata("XAUUSD", version="1")},
            approvals={},
            initial_equity=Decimal("10000.00"),
            cost_schedule=make_cost_schedule(),
            approval_factory=lambda signal, entry_time, equity: make_approval(
                signal, equity=equity, approved_at=entry_time,
            ),
        )

        assert len(result.trades) == 1
        assert result.trades[0].result is TradeResult.STOP_GAP
        assert result.final_equity < Decimal("9800.00")
        assert len(result.rejections) == 1
        assert result.rejections[0].reason is RejectionCode.DAILY_DRAWDOWN_LOCK
