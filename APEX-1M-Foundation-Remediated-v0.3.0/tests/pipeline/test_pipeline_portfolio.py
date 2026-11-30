"""INT-001 portfolio-wide risk state tests (P1).

The Trade Simulation Engine keeps a single shared risk ledger (one concurrent
position, one daily trade cap, one daily drawdown lock, one loss-streak
cooldown) across every signal submitted to a single ``run()`` call.  The
orchestrator's ``run_portfolio()`` submits every selected signal across all
symbols to exactly one such call, so portfolio-level controls are enforced
across symbols.  Protected simulation constants are never weakened and the
Foundation risk code is untouched.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta, timezone
from decimal import Decimal

from app.config import ExecutionMode
from app.market_data.clock import ReplayClock
from app.market_data.config import MarketDataConfig
from app.market_data.models import SymbolMetadata
from app.market_data.providers import SyntheticMarketDataProvider
from app.pipeline import PipelineConfig, PipelineOrchestrator, build_market_data_engine
from app.pipeline.approval import build_research_approval, ResearchApprovalPolicy
from app.pipeline.models import PipelineState
from app.pipeline.orchestrator import forward_quote_bars
from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import ApprovalOrigin, RejectionCode
from app.strategy.engine import StrategyEngine
from app.strategy.signals import build_signal
from app.models import RiskDecision

from .conftest import (
    BASE_TIME,
    make_cost_schedule,
    make_pipeline_config,
    make_symbol_metadata,
    make_trend_market_data_engine,
)

UTC = timezone.utc

# 60 M1 candles = 1 hour of history is enough for the strategy to select.
EVAL_TIME = BASE_TIME + timedelta(minutes=70)


def _single_sim_run(signals, bars_by_symbol, metadata_by_symbol, approvals,
                    equity=Decimal("10000.00")):
    sim = TradeSimulationEngine()
    return sim.run(
        signals=signals,
        bars_by_symbol=bars_by_symbol,
        metadata_by_symbol=metadata_by_symbol,
        approvals=approvals,
        initial_equity=equity,
        cost_schedule=make_cost_schedule(),
    )


def _build_engine_and_signal(symbol: str = "XAUUSD"):
    """Build a trend engine whose real strategy stage selects a BUY signal."""
    engine, eval_time = make_trend_market_data_engine(symbol=symbol, eval_time=EVAL_TIME)
    return engine, eval_time


def _make_approval(signal, equity=Decimal("10000.00")):
    decision = RiskDecision(
        approved=True, reason="SYNTHETIC_RESEARCH_POLICY", risk_percent=0.5,
        daily_drawn_percent=0.0, concurrent_positions=0, trades_today=0,
        loss_streak=0, should_pause=False, foreign_position_blocked=False,
        min_lot_skipped=False, spread_guard_failed=False, symbol_invalid=False,
        intent_id=signal.signal_id,
    )
    return build_research_approval(
        signal, decision, volume=Decimal("0.01"), equity=equity,
        account_currency="USD", approved_at=signal.evaluation_time,
        policy=ResearchApprovalPolicy(),
    )


class TestPortfolioSharedRiskLedger:
    """Multiple signals submitted to one TradeSimulationEngine.run() share one
    risk ledger.  These tests use the engine's supported portfolio input
    contract (Sequence[signals], Mapping[symbol->bars],
    Mapping[symbol->metadata], Mapping[signal_id->approval])."""

    def test_two_simultaneous_signals_open_only_one_position(self):
        """MAX_CONCURRENT_POSITIONS=1 proven across two symbols in one run."""
        engine_x, eval_x = _build_engine_and_signal("XAUUSD")
        engine_b, eval_b = _build_engine_and_signal("BTCUSD")

        scan_x = StrategyEngine().evaluate_engine_snapshot(engine_x,
                                                           engine_x.snapshot_at_replay_time("XAUUSD", eval_x))
        scan_b = StrategyEngine().evaluate_engine_snapshot(engine_b,
                                                           engine_b.snapshot_at_replay_time("BTCUSD", eval_b))

        sig_x = build_signal(next(iter(scan_x.selected)))
        sig_b = build_signal(next(iter(scan_b.selected)))
        approval_x = _make_approval(sig_x)
        approval_b = _make_approval(sig_b)

        bars_x = forward_quote_bars(engine_x, sig_x.symbol, sig_x.evaluation_time)
        bars_b = forward_quote_bars(engine_b, sig_b.symbol, sig_b.evaluation_time)
        meta_x = make_symbol_metadata("XAUUSD", version="1")
        meta_b = make_symbol_metadata("BTCUSD", version="1")

        result = _single_sim_run(
            signals=(sig_x, sig_b),
            bars_by_symbol={"XAUUSD": bars_x, "BTCUSD": bars_b},
            metadata_by_symbol={"XAUUSD": meta_x, "BTCUSD": meta_b},
            approvals={sig_x.signal_id: approval_x, sig_b.signal_id: approval_b},
        )
        # Exactly one position opened across both symbols.
        assert len(result.trades) == 1
        # The other signal rejected as position already open.
        codes = {r.reason for r in result.rejections}
        assert RejectionCode.POSITION_ALREADY_OPEN in codes, codes

    def test_daily_trade_cap_is_shared_across_symbols(self):
        """Six sequentially eligible signals produce five entries and a cap rejection."""
        from .conftest import (
            make_multi_symbol_trend_engine,
            make_multi_symbol_pipeline_config,
            make_strategy_engine_with_symbols,
        )

        symbols = tuple(f"SYM_{index}" for index in range(6))
        first_eval = EVAL_TIME
        # The shared fixture's normal win path reaches target in about 66
        # M1 bars. Space entries 80 minutes apart so each position is closed
        # before the next signal, without forcing an entry-price gap.
        symbol_times = {
            symbol: first_eval + timedelta(minutes=80 * index)
            for index, symbol in enumerate(symbols)
        }
        strategy = make_strategy_engine_with_symbols(symbols)
        engine, _, _ = make_multi_symbol_trend_engine(
            symbol_times,
            resolutions={symbol: "win" for symbol in symbols},
            strategy_engine=strategy,
        )
        config = make_multi_symbol_pipeline_config(symbols)
        orchestrator = PipelineOrchestrator(
            engine, strategy, TradeSimulationEngine(), config, engine.clock,
        )

        snapshot_diagnostics = []
        for symbol, evaluation_time in symbol_times.items():
            try:
                snapshot = engine.snapshot_at_replay_time(symbol, evaluation_time)
                scan = strategy.evaluate_engine_snapshot(engine, snapshot)
                snapshot_diagnostics.append((
                    symbol,
                    getattr(getattr(snapshot, "quality", None), "state", None),
                    getattr(getattr(snapshot, "quality", None), "reasons", ()),
                    snapshot.tick.source_timestamp if snapshot.tick else None,
                    snapshot.m1.end_time if snapshot.m1 else None,
                    snapshot.m5.end_time if snapshot.m5 else None,
                    len(scan.selected),
                    getattr(scan, "no_trade", None),
                ))
            except Exception as exc:
                snapshot_diagnostics.append((symbol, type(exc).__name__, str(exc)))

        results = orchestrator.run_portfolio(symbol_times)
        trades = [trade for result in results for trade in result.trade_outcomes]
        rejection_reasons = [
            reason for result in results for reason in result.rejection_reasons
        ]

        diagnostic = (
            f"trades={len(trades)}; "
            f"results={[(result.symbol, result.state.value, result.rejection_reasons) for result in results]}; "
            f"signals={[(result.symbol, result.signal_ids) for result in results]}; "
            f"snapshots={snapshot_diagnostics}"
        )
        assert len(trades) == 5, diagnostic
        assert sum("DAILY_TRADE_LIMIT" in reason for reason in rejection_reasons) == 1, diagnostic
        assert not any("POSITION_ALREADY_OPEN" in reason for reason in rejection_reasons), diagnostic

    def test_symbol_ordering_does_not_change_risk_outcomes(self):
        """Reversing symbol order yields the same accepted/rejected set."""
        engine_x, eval_x = _build_engine_and_signal("XAUUSD")
        engine_b, eval_b = _build_engine_and_signal("BTCUSD")

        def _build_signal(eng, tm, sym):
            snap = eng.snapshot_at_replay_time(sym, tm)
            scan = StrategyEngine().evaluate_engine_snapshot(eng, snap)
            return build_signal(next(iter(scan.selected)))

        sig_x = _build_signal(engine_x, eval_x, "XAUUSD")
        sig_b = _build_signal(engine_b, eval_b, "BTCUSD")
        ap_x = _make_approval(sig_x)
        ap_b = _make_approval(sig_b)
        bars_x = forward_quote_bars(engine_x, sig_x.symbol, sig_x.evaluation_time)
        bars_b = forward_quote_bars(engine_b, sig_b.symbol, sig_b.evaluation_time)
        meta_x = make_symbol_metadata("XAUUSD", version="1")
        meta_b = make_symbol_metadata("BTCUSD", version="1")

        r_ab = _single_sim_run(
            signals=(sig_x, sig_b),
            bars_by_symbol={"XAUUSD": bars_x, "BTCUSD": bars_b},
            metadata_by_symbol={"XAUUSD": meta_x, "BTCUSD": meta_b},
            approvals={sig_x.signal_id: ap_x, sig_b.signal_id: ap_b},
        )
        r_ba = _single_sim_run(
            signals=(sig_b, sig_x),
            bars_by_symbol={"BTCUSD": bars_b, "XAUUSD": bars_x},
            metadata_by_symbol={"BTCUSD": meta_b, "XAUUSD": meta_x},
            approvals={sig_b.signal_id: ap_b, sig_x.signal_id: ap_x},
        )
        # Same signal accepted, same signal rejected, regardless of order.
        assert len(r_ab.trades) == len(r_ba.trades) == 1
        assert {t.signal_id for t in r_ab.trades} == {t.signal_id for t in r_ba.trades}
        assert len(r_ab.rejections) == len(r_ba.rejections) == 1


class TestRunPortfolio:
    """The orchestrator's run_portfolio() submits all selected signals across
    symbols to a single simulation run (shared risk ledger)."""

    def test_run_portfolio_executes_with_shared_run_id(self):
        engine_x, eval_x = _build_engine_and_signal("XAUUSD")
        engine_b, eval_b = _build_engine_and_signal("BTCUSD")

        # A single engine must carry both symbols for run_portfolio; build one
        # with XAUUSD tick data and register BTCUSD metadata/trend candles.
        config = MarketDataConfig(
            symbols=("XAUUSD", "BTCUSD"), price_basis="MID",
            tick_stale_seconds=120, candle_stale_seconds=900, gap_seconds=60,
            clock_skew_seconds=0, retention_days=1,
            spread_warning_ticks=Decimal("1"), spread_reject_ticks=Decimal("5"),
            duplicate_policy="REJECT", require_m5=True,
        )
        meta_x = SymbolMetadata(
            broker_symbol="XAUUSD", canonical_symbol="XAUUSD", base_currency="XAU",
            quote_currency="USD", profit_currency="USD", contract_size=Decimal("100"),
            tick_size=Decimal("0.01"), tick_value=Decimal("1"), digits=2,
            volume_min=Decimal("0.01"), volume_max=Decimal("100"), volume_step=Decimal("0.01"),
            calculation_mode="DECIMAL", trading_status="ACTIVE", source="SYNTHETIC",
            effective_timestamp=BASE_TIME, version="1", account_currency="USD",
        )
        meta_b = SymbolMetadata(
            broker_symbol="BTCUSD", canonical_symbol="BTCUSD", base_currency="BTC",
            quote_currency="USD", profit_currency="USD", contract_size=Decimal("1"),
            tick_size=Decimal("0.01"), tick_value=Decimal("1"), digits=2,
            volume_min=Decimal("0.01"), volume_max=Decimal("100"), volume_step=Decimal("0.01"),
            calculation_mode="DECIMAL", trading_status="ACTIVE", source="SYNTHETIC",
            effective_timestamp=BASE_TIME, version="1", account_currency="USD",
        )
        provider_x = SyntheticMarketDataProvider(seed=42, scenario="trending",
                                                 symbol="XAUUSD", start=BASE_TIME, count=1200)
        provider_b = SyntheticMarketDataProvider(seed=43, scenario="trending",
                                                 symbol="BTCUSD", start=BASE_TIME, count=1200)
        engine = build_market_data_engine(config, provider_x, ReplayClock(BASE_TIME),
                                          metadata_by_symbol={"XAUUSD": meta_x, "BTCUSD": meta_b})

        # 1200 ticks = 20 min -> insufficient history -> NO_TRADE for both, so
        # run_portfolio returns rejected results without error.
        config_pipe = PipelineConfig(
            execution_mode=ExecutionMode.SHADOW_SIM, symbols=("XAUUSD", "BTCUSD"),
            market_data_config=config, initial_equity=Decimal("10000.00"),
            cost_schedule=make_cost_schedule(),
        )
        orch = PipelineOrchestrator(
            engine, StrategyEngine(), TradeSimulationEngine(),
            config_pipe, engine.clock,
        )
        results = orch.run_portfolio({"XAUUSD": EVAL_TIME, "BTCUSD": EVAL_TIME})
        assert len(results) == 2
        assert all(r.run_id == results[0].run_id for r in results)  # shared run_id
        # Both symbols ineligible (insufficient history) -> no simulation.
        assert all(r.state in (PipelineState.DATA_REJECTED, PipelineState.STRATEGY_EVALUATED)
                   for r in results)
