"""Shared fixtures for INT-001 pipeline tests.

All fixtures use real component implementations (Market Data Engine, Strategy
Engine, Trade Simulation Engine) with controlled synthetic fixtures.  Mocks are
used only for isolated failure injection, never to replace the whole system.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Mapping, Optional

import pytest

from app.config import ExecutionMode
from app.market_data.clock import ReplayClock
from app.market_data.config import MarketDataConfig
from app.market_data.engine import MarketDataEngine
from app.market_data.models import (
    CandleStatus,
    MarketCandle,
    MarketTick,
    QualityState,
    SymbolMetadata,
)
from app.market_data.providers import SyntheticMarketDataProvider
from app.pipeline import PipelineConfig, build_market_data_engine
from app.pipeline.orchestrator import forward_quote_bars
from app.simulation.enums import ApprovalOrigin
from app.simulation.engine import TradeSimulationEngine
from app.simulation.models import CostSchedule, RiskApproval, SimulationConfig
from app.simulation.risk import approval_from_decision
from app.strategy.enums import CandidateStatus, Direction, QualityGrade, Regime, StrategyType
from app.strategy.signals import build_signal
from app.strategy.engine import StrategyEngine
from app.strategy.models import StrategySignal
from app.models import RiskDecision


UTC = timezone.utc
BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)


def make_symbol_metadata(
    symbol: str = "XAUUSD",
    version: str = "1",
    tick_size: Decimal = Decimal("0.0001"),
    digits: int = 4,
) -> SymbolMetadata:
    return SymbolMetadata(
        broker_symbol=symbol,
        canonical_symbol=symbol,
        base_currency="XAU",
        quote_currency="USD",
        profit_currency="USD",
        contract_size=Decimal("100"),
        tick_size=tick_size,
        tick_value=Decimal("1"),
        digits=digits,
        volume_min=Decimal("0.01"),
        volume_max=Decimal("100"),
        volume_step=Decimal("0.01"),
        calculation_mode="DECIMAL",
        trading_status="ACTIVE",
        source="SYNTHETIC",
        effective_timestamp=BASE_TIME,
        version=version,
        account_currency="USD",
    )


def make_market_data_config(symbol: str | tuple[str, ...] = "XAUUSD") -> MarketDataConfig:
    symbols = (symbol,) if isinstance(symbol, str) else tuple(symbol)
    return MarketDataConfig(
        symbols=symbols,
        price_basis="MID",
        tick_stale_seconds=120,
        candle_stale_seconds=900,
        gap_seconds=60,
        clock_skew_seconds=0,
        retention_days=1,
        spread_warning_ticks=Decimal("1"),
        spread_reject_ticks=Decimal("5"),
        duplicate_policy="REJECT",
        require_m5=True,
    )


def make_market_data_engine(
    symbol: str = "XAUUSD",
    count: int = 1200,
    scenario: str = "trending",
    metadata: Optional[SymbolMetadata] = None,
) -> MarketDataEngine:
    """Build an engine with synthetic ticks ingested and candles completed.

    Metadata is registered before ingestion so prices validate and the snapshot
    can be HEALTHY.
    """
    config = make_market_data_config(symbol)
    meta = metadata or make_symbol_metadata(symbol)
    provider = SyntheticMarketDataProvider(
        seed=42, scenario=scenario, symbol=symbol, start=BASE_TIME, count=count
    )
    engine = build_market_data_engine(
        config, provider, ReplayClock(BASE_TIME),
        start=BASE_TIME, end=BASE_TIME + timedelta(seconds=count),
        metadata_by_symbol={symbol: meta},
    )
    return engine


def make_signal(
    symbol: str = "XAUUSD",
    evaluation_time: Optional[datetime] = None,
    entry_price: Decimal = Decimal("100.0000"),
    stop_loss: Decimal = Decimal("99.9000"),
    take_profit: Decimal = Decimal("100.2000"),
    signal_id: str = "SIG_TEST_0001",
    metadata_version: str = "1",
) -> StrategySignal:
    """Construct a valid StrategySignal that satisfies the Simulation contract.

    geometry: stop < entry < target (BUY), reward/risk = 0.20/0.10 = 2.0.
    """
    if evaluation_time is None:
        evaluation_time = BASE_TIME + timedelta(hours=1)
    risk_distance = abs(entry_price - stop_loss)
    reward_distance = abs(take_profit - entry_price)
    return StrategySignal(
        signal_id=signal_id,
        strategy_version="1.0.1",
        config_version="apex-strategy-config-1.0.1",
        scoring_version="quality-score-1.0.0",
        symbol=symbol,
        strategy_type=StrategyType.BREAKOUT,
        direction=Direction.BUY,
        regime=Regime.TREND_BULLISH,
        evaluation_time=evaluation_time,
        source_snapshot_timestamp=evaluation_time,
        source_snapshot_quality="HEALTHY",
        metadata_version=metadata_version,
        entry_reference=entry_price,
        stop_loss=stop_loss,
        take_profit=take_profit,
        risk_distance=risk_distance,
        reward_distance=reward_distance,
        reward_risk_ratio=(reward_distance / risk_distance),
        quality_score=Decimal("0.9"),
        quality_grade=QualityGrade.A,
        status=CandidateStatus.SELECTED,
        candidate_id="CAND_TEST_0001",
    )


def make_approval(
    signal: StrategySignal,
    equity: Decimal = Decimal("10000.00"),
    account_currency: str = "USD",
    origin=ApprovalOrigin.RESEARCH_SYNTHETIC,
    source: str = "SYNTHETIC_RESEARCH_POLICY",
    approved_at: Optional[datetime] = None,
) -> RiskApproval:
    decision = RiskDecision(
        approved=True,
        reason="SYNTHETIC_RESEARCH_POLICY",
        risk_percent=0.5,
        daily_drawn_percent=0.0,
        concurrent_positions=0,
        trades_today=0,
        loss_streak=0,
        should_pause=False,
        foreign_position_blocked=False,
        min_lot_skipped=False,
        spread_guard_failed=False,
        symbol_invalid=False,
        intent_id=signal.signal_id,
    )
    return approval_from_decision(
        signal=signal,
        decision=decision,
        volume=Decimal("0.01"),
        equity=equity,
        account_currency=account_currency,
        source=source,
        approved_at=approved_at or signal.evaluation_time,
        origin=origin,
    )


def make_cost_schedule() -> CostSchedule:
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


def make_pipeline_config(
    symbol: str = "XAUUSD",
    execution_mode=ExecutionMode.SHADOW_SIM,
) -> PipelineConfig:
    return PipelineConfig(
        execution_mode=execution_mode,
        symbols=(symbol,),
        market_data_config=make_market_data_config(symbol),
        initial_equity=Decimal("10000.00"),
        cost_schedule=make_cost_schedule(),
    )


def make_multi_symbol_pipeline_config(
    symbols: tuple[str, ...],
    execution_mode=ExecutionMode.SHADOW_SIM,
) -> PipelineConfig:
    # Use the first symbol's market data config; the engine passed to the
    # orchestrator will carry all symbols' metadata.
    return PipelineConfig(
        execution_mode=execution_mode,
        symbols=symbols,
        market_data_config=make_market_data_config(symbols),
        initial_equity=Decimal("10000.00"),
        cost_schedule=make_cost_schedule(),
    )


def make_strategy_engine_with_symbols(symbols: tuple[str, ...]) -> StrategyEngine:
    """Create a StrategyEngine with profiles for the given symbols.

    Each symbol gets a copy of the XAUUSD (gold) profile with its own symbol name.
    """
    from app.strategy.config import StrategyConfig, SymbolProfile, DEFAULT_PROFILES

    base_profile = DEFAULT_PROFILES["XAUUSD"]
    profiles = dict(DEFAULT_PROFILES)
    for sym in symbols:
        if sym not in profiles:
            # Copy the XAUUSD profile and update the symbol field
            profiles[sym] = SymbolProfile(
                symbol=sym,
                enabled_strategies=base_profile.enabled_strategies,
                ema_fast_period=base_profile.ema_fast_period,
                ema_slow_period=base_profile.ema_slow_period,
                atr_period=base_profile.atr_period,
                rsi_period=base_profile.rsi_period,
                adx_period=base_profile.adx_period,
                vwap_policy=base_profile.vwap_policy,
                vwap_rolling_bars=base_profile.vwap_rolling_bars,
                volume_basis=base_profile.volume_basis,
                volume_window=base_profile.volume_window,
                min_relative_volume=base_profile.min_relative_volume,
                swing_lookback=base_profile.swing_lookback,
                structure_lookback=base_profile.structure_lookback,
                range_lookback=base_profile.range_lookback,
                range_min_width_atr=base_profile.range_min_width_atr,
                range_max_width_atr=base_profile.range_max_width_atr,
                range_min_touches=base_profile.range_min_touches,
                range_tolerance_atr=base_profile.range_tolerance_atr,
                consolidation_max_width_atr=base_profile.consolidation_max_width_atr,
                consolidation_min_age=base_profile.consolidation_min_age,
                breakout_buffer_atr=base_profile.breakout_buffer_atr,
                breakout_min_body_ratio=base_profile.breakout_min_body_ratio,
                breakout_min_close_location=base_profile.breakout_min_close_location,
                breakout_max_opposing_wick_ratio=base_profile.breakout_max_opposing_wick_ratio,
                max_entry_extension_atr=base_profile.max_entry_extension_atr,
                momentum_max_extension_atr=base_profile.momentum_max_extension_atr,
                max_candle_atr_multiple=base_profile.max_candle_atr_multiple,
                max_breakout_candle_atr=base_profile.max_breakout_candle_atr,
                pullback_zone_atr=base_profile.pullback_zone_atr,
                momentum_min_body_ratio=base_profile.momentum_min_body_ratio,
                momentum_min_close_location=base_profile.momentum_min_close_location,
                momentum_max_opposing_wick_ratio=base_profile.momentum_max_opposing_wick_ratio,
                retest_tolerance_atr=base_profile.retest_tolerance_atr,
                retest_lookback=base_profile.retest_lookback,
                stop_buffer_atr=base_profile.stop_buffer_atr,
                min_stop_atr=base_profile.min_stop_atr,
                max_stop_atr=base_profile.max_stop_atr,
                min_reward_risk=base_profile.min_reward_risk,
                target_r_multiple=base_profile.target_r_multiple,
                spread_limit_ticks=base_profile.spread_limit_ticks,
                atr_high_multiple=base_profile.atr_high_multiple,
                atr_low_multiple=base_profile.atr_low_multiple,
                adx_trend_threshold=base_profile.adx_trend_threshold,
                ema_separation_trend_atr=base_profile.ema_separation_trend_atr,
                min_history_m1=base_profile.min_history_m1,
                min_history_m5=base_profile.min_history_m5,
                signal_expiry_minutes=base_profile.signal_expiry_minutes,
                watchlist_setup_expiry_minutes=base_profile.watchlist_setup_expiry_minutes,
                score_a=base_profile.score_a,
            )
    return StrategyEngine(StrategyConfig(profiles=profiles))


def run_simulation_direct(
    signal: StrategySignal,
    engine: MarketDataEngine,
    approval: RiskApproval,
    equity: Decimal = Decimal("10000.00"),
):
    """Run the simulation for a signal using forward bars from the engine.

    Returns the SimulationResult.
    """
    bars = forward_quote_bars(engine, signal.symbol, signal.evaluation_time)
    sim = TradeSimulationEngine(SimulationConfig())
    return sim.run(
        signals=(signal,),
        bars_by_symbol={signal.symbol: bars},
        metadata_by_symbol={signal.symbol: make_symbol_metadata(signal.symbol, version=signal.metadata_version or "1")},
        approvals={signal.signal_id: approval},
        initial_equity=equity,
        cost_schedule=make_cost_schedule(),
    )


def zigzag_trend(start_price: Decimal, count: int, step: Decimal, amplitude: Decimal) -> list[Decimal]:
    """Deterministic zigzag closes trending upward with periodic pullbacks."""
    closes: list[Decimal] = []
    price = Decimal(start_price)
    for index in range(count):
        offset = amplitude if index % 4 in (2, 3) else -amplitude
        closes.append((price + offset).quantize(Decimal("0.01")))
        price += Decimal(step)
    return closes


def interpolate_m1(m5_closes: list[Decimal], bars_per_m5: int = 5, groups: int = 13) -> list[Decimal]:
    """Interpolate M1 closes between the last ``groups`` M5 closes."""
    window = list(m5_closes[-(groups + 1):])
    m1: list[Decimal] = []
    for index in range(1, len(window)):
        previous = window[index - 1]
        target = window[index]
        for step_i in range(1, bars_per_m5 + 1):
            value = previous + (target - previous) * Decimal(step_i) / Decimal(bars_per_m5)
            m1.append(value.quantize(Decimal("0.01")))
    return m1


def candles_from_closes(
    symbol: str,
    timeframe: str,
    closes: list[Decimal],
    end_time: datetime,
    wick: Decimal,
    volume: Decimal,
) -> tuple[MarketCandle, ...]:
    """Build completed candles whose closes track ``closes`` and end at ``end_time``."""
    minutes = 1 if timeframe == "M1" else 5
    start = end_time - timedelta(minutes=len(closes) * minutes)
    output: list[MarketCandle] = []
    previous = closes[0]
    for index, close in enumerate(closes):
        open_ = previous if index == 0 else (previous + close) / Decimal(2)
        high = max(open_, close) + wick
        low = min(open_, close) - wick
        cstart = start + timedelta(minutes=index * minutes)
        output.append(MarketCandle(
            symbol, timeframe,
            open_.quantize(Decimal("0.01")),
            high.quantize(Decimal("0.01")),
            low.quantize(Decimal("0.01")),
            close.quantize(Decimal("0.01")),
            cstart, cstart + timedelta(minutes=minutes),
            "SYNTHETIC", CandleStatus.COMPLETE, volume, "MID", ("SYNTHETIC",),
        ))
        previous = close
    return tuple(output)


def make_trend_market_data_engine(
    symbol: str = "XAUUSD",
    eval_time: Optional[datetime] = None,
    m5_count: int = 80,
    step: Decimal = Decimal("0.12"),
    amplitude: Decimal = Decimal("0.90"),
    wick: Decimal = Decimal("0.70"),
    volume: Decimal = Decimal("100"),
    spread: Decimal = Decimal("0.02"),
) -> tuple[MarketDataEngine, datetime]:
    """Build a deterministic MarketDataEngine whose strategy evaluation yields a
    genuine SELECTED candidate through the real StrategyEngine.

    Generates a zigzag uptrend with a pullback (mirroring the
    ``tests.strategy.support.trend_context`` fixture) with enough completed
    M1/M5 history to satisfy the strategy's minimum-history requirements, plus
    forward M1 bars after ``eval_time`` so the simulation can resolve a trade.
    A tick at ``eval_time`` provides spread and tick freshness for a HEALTHY
    snapshot.
    """
    if eval_time is None:
        eval_time = datetime(2026, 1, 6, 12, 0, tzinfo=timezone.utc)

    base = Decimal("2000")
    m5_closes = zigzag_trend(base, m5_count, step, amplitude)
    m1_closes = interpolate_m1(m5_closes)
    anchor = m5_closes[-6]
    # Pullback shape in the final M1 candles (matches trend_context fixture).
    m1_closes[-4:] = [
        m5_closes[-1],
        anchor + step * Decimal("2"),
        anchor - step * Decimal("2"),
        m5_closes[-1] + step * Decimal("3"),
    ]

    # M1 history closes end at eval_time (snapshot anchor); forward closes
    # start one minute after eval_time so the tick at eval_time lands in an
    # empty M1 bucket (no completed candle there) and forward_quote_bars
    # returns bars at/after eval_time for simulation.
    forward_closes = [m5_closes[-1] + step * Decimal("4") + Decimal("0.05") * i
                      for i in range(20)]
    forward_end = eval_time + timedelta(minutes=1 + len(forward_closes))
    forward_candles = candles_from_closes(symbol, "M1", forward_closes, forward_end, wick, volume)

    m1_history_candles = candles_from_closes(symbol, "M1", m1_closes, eval_time, wick, volume)
    m1_candles = tuple(list(m1_history_candles) + list(forward_candles))
    m5_candles = candles_from_closes(symbol, "M5", m5_closes, eval_time, wick, volume)

    config = make_market_data_config(symbol)
    meta = SymbolMetadata(
        broker_symbol=symbol, canonical_symbol=symbol, base_currency="XAU",
        quote_currency="USD", profit_currency="USD", contract_size=Decimal("100"),
        tick_size=Decimal("0.01"), tick_value=Decimal("1"), digits=2,
        volume_min=Decimal("0.01"), volume_max=Decimal("100"), volume_step=Decimal("0.01"),
        calculation_mode="DECIMAL", trading_status="ACTIVE", source="SYNTHETIC",
        effective_timestamp=eval_time - timedelta(hours=10), version="1", account_currency="USD",
    )
    engine = MarketDataEngine(config, clock=ReplayClock(eval_time))
    engine.set_metadata(meta)
    for c in m1_candles:
        engine.ingest_replay_candle(c, c.end_time)
    for c in m5_candles:
        engine.ingest_replay_candle(c, c.end_time)
    engine.complete_replay_candles(eval_time)

    # Anchor M1 candle is the one ending exactly at eval_time.
    anchor_m1 = m1_candles[len(m1_closes) - 1]
    tick = MarketTick(
        symbol,
        anchor_m1.close,
        anchor_m1.close + spread,
        eval_time,
        "SYNTHETIC",
        None,
    )
    engine.ingest_replay_tick(tick, eval_time)

    return engine, eval_time


def make_trend_signal(eval_time: datetime, signal_id: str = "SIG_TREND_0001") -> StrategySignal:
    """Build a StrategySignal from a real trend-context selection.

    This is a thin convenience mirroring what ``PipelineOrchestrator`` derives
    from ``StrategyEngine.evaluate_engine_snapshot``; tests that need a
    hand-constructed signal for rejection-matrix purposes keep using
    ``make_signal``.
    """
    from app.strategy.enums import CandidateStatus, Direction, QualityGrade, Regime, StrategyType
    entry = Decimal("2010.75")
    stop_loss = Decimal("2008.54")
    take_profit = Decimal("2017.36")
    risk_distance = abs(entry - stop_loss)
    reward_distance = abs(take_profit - entry)
    return StrategySignal(
        signal_id=signal_id,
        strategy_version="1.0.1",
        config_version="apex-strategy-config-1.0.1",
        scoring_version="quality-score-1.0.0",
        symbol="XAUUSD",
        strategy_type=StrategyType.TREND_CONTINUATION,
        direction=Direction.BUY,
        regime=Regime.TREND_BULLISH,
        evaluation_time=eval_time,
        source_snapshot_timestamp=eval_time,
        source_snapshot_quality="HEALTHY",
        metadata_version="1",
        entry_reference=entry,
        stop_loss=stop_loss,
        take_profit=take_profit,
        risk_distance=risk_distance,
        reward_distance=reward_distance,
        reward_risk_ratio=(reward_distance / risk_distance),
        quality_score=Decimal("76.11"),
        quality_grade=QualityGrade.B,
        status=CandidateStatus.SELECTED,
        candidate_id="CAND_TREND_0001",
    )


def make_multi_symbol_trend_engine(
    symbol_times: Mapping[str, datetime],
    *,
    base_prices: Optional[Mapping[str, Decimal]] = None,
    step: Decimal = Decimal("0.12"),
    amplitude: Decimal = Decimal("0.90"),
    wick: Decimal = Decimal("0.70"),
    volume: Decimal = Decimal("100"),
    spread: Decimal = Decimal("0.02"),
    resolutions: Optional[Mapping[str, str]] = None,
    strategy_engine: Optional[StrategyEngine] = None,
) -> tuple[MarketDataEngine, dict[str, datetime], dict[str, StrategySignal]]:
    """Build one shared :class:`MarketDataEngine` with trend data for each
    symbol at its own evaluation instant, plus forward M1 bars after each
    instant so each genuine ``SELECTED`` signal can resolve in simulation.

    Two phases:

    1. Ingest M1/M5 history for every symbol (ending at its evaluation
       instant) so each snapshot is HEALTHY and strategy-eligible.
    2. Run the real :class:`StrategyEngine` per symbol to obtain the genuine
       ``SELECTED`` candidate (and thus its entry/stop/target levels), then
       generate forward bars that resolve each signal per ``resolutions``
       (``"win"`` hits target, ``"loss"`` hits stop, ``"open"`` stays within
       stop/target for under 240 minutes so the trade is left unresolved).

    Returns ``(engine, symbol_times, signals)`` where ``signals`` maps symbol
    to the genuine :class:`StrategySignal` produced by the real strategy
    stage.  All symbols share one engine so ``PipelineOrchestrator.run_portfolio``
    submits every signal to a single shared
    :class:`TradeSimulationEngine.run()` call.
    """
    if not symbol_times:
        raise ValueError("symbol_times must be non-empty")
    if base_prices is None:
        base_prices = {symbol: Decimal("2000") for symbol in symbol_times}
    if resolutions is None:
        resolutions = {symbol: "win" for symbol in symbol_times}

    symbols = tuple(symbol_times)
    config = MarketDataConfig(
        symbols=symbols, price_basis="MID", tick_stale_seconds=120,
        candle_stale_seconds=900, gap_seconds=60, clock_skew_seconds=0,
        retention_days=1, spread_warning_ticks=Decimal("1"),
        spread_reject_ticks=Decimal("5"), duplicate_policy="REJECT",
        require_m5=True,
    )
    engine = MarketDataEngine(config, clock=ReplayClock(min(symbol_times.values())))

    # ── Phase 1: ingest M1/M5 history for every symbol ──────────────────
    for symbol, eval_time in symbol_times.items():
        if symbol == "XAUUSD":
            meta = SymbolMetadata(
                broker_symbol=symbol, canonical_symbol=symbol, base_currency="XAU",
                quote_currency="USD", profit_currency="USD", contract_size=Decimal("100"),
                tick_size=Decimal("0.01"), tick_value=Decimal("1"), digits=2,
                volume_min=Decimal("0.01"), volume_max=Decimal("100"), volume_step=Decimal("0.01"),
                calculation_mode="DECIMAL", trading_status="ACTIVE", source="SYNTHETIC",
                effective_timestamp=eval_time - timedelta(hours=10),
                version="1", account_currency="USD",
            )
        elif symbol == "BTCUSD":
            meta = SymbolMetadata(
                broker_symbol=symbol, canonical_symbol=symbol, base_currency="BTC",
                quote_currency="USD", profit_currency="USD", contract_size=Decimal("1"),
                tick_size=Decimal("0.01"), tick_value=Decimal("1"), digits=2,
                volume_min=Decimal("0.01"), volume_max=Decimal("100"), volume_step=Decimal("0.01"),
                calculation_mode="DECIMAL", trading_status="ACTIVE", source="SYNTHETIC",
                effective_timestamp=eval_time - timedelta(hours=10),
                version="1", account_currency="USD",
            )
        elif symbol == "ETHUSD":
            meta = SymbolMetadata(
                broker_symbol=symbol, canonical_symbol=symbol, base_currency="ETH",
                quote_currency="USD", profit_currency="USD", contract_size=Decimal("1"),
                tick_size=Decimal("0.01"), tick_value=Decimal("1"), digits=2,
                volume_min=Decimal("0.01"), volume_max=Decimal("100"), volume_step=Decimal("0.01"),
                calculation_mode="DECIMAL", trading_status="ACTIVE", source="SYNTHETIC",
                effective_timestamp=eval_time - timedelta(hours=10),
                version="1", account_currency="USD",
            )
        else:
            # Generic fallback for other symbols (e.g., test symbols like SYM_0)
            meta = SymbolMetadata(
                broker_symbol=symbol, canonical_symbol=symbol, base_currency="XAU",
                quote_currency="USD", profit_currency="USD", contract_size=Decimal("100"),
                tick_size=Decimal("0.01"), tick_value=Decimal("1"), digits=2,
                volume_min=Decimal("0.01"), volume_max=Decimal("100"), volume_step=Decimal("0.01"),
                calculation_mode="DECIMAL", trading_status="ACTIVE", source="SYNTHETIC",
                effective_timestamp=eval_time - timedelta(hours=10),
                version="1", account_currency="USD",
            )
        engine.set_metadata(meta)

        base = base_prices[symbol]
        m5_closes = zigzag_trend(base, 80, step, amplitude)
        m1_closes = interpolate_m1(m5_closes)
        anchor = m5_closes[-6]
        m1_closes[-4:] = [
            m5_closes[-1], anchor + step * Decimal("2"), anchor - step * Decimal("2"),
            m5_closes[-1] + step * Decimal("3"),
        ]

        m1_history = candles_from_closes(symbol, "M1", m1_closes, eval_time, wick, volume)
        m5_candles = candles_from_closes(symbol, "M5", m5_closes, eval_time, wick, volume)
        for c in m1_history:
            engine.ingest_replay_candle(c, c.end_time)
        for c in m5_candles:
            engine.ingest_replay_candle(c, c.end_time)
        engine.complete_replay_candles(eval_time)

        tick = MarketTick(
            symbol, m1_history[-1].close, m1_history[-1].close + spread,
            eval_time, "SYNTHETIC", None,
        )
        engine.ingest_replay_tick(tick, eval_time)

    # ── Phase 2: run the real strategy to get each signal's levels ─────
    signals: dict[str, StrategySignal] = {}
    strat_engine = strategy_engine if strategy_engine is not None else StrategyEngine()
    for symbol, eval_time in symbol_times.items():
        snapshot = engine.snapshot_at_replay_time(symbol, eval_time)
        scan = strat_engine.evaluate_engine_snapshot(engine, snapshot)
        selected = tuple(
            c for c in scan.selected if getattr(c, "status", None) is CandidateStatus.SELECTED
        )
        if len(selected) != 1:
            raise AssertionError(
                f"{symbol}: expected exactly one SELECTED candidate, got {len(selected)}"
            )
        signals[symbol] = build_signal(selected[0])

    # ── Phase 3: generate resolution-targeted forward bars per signal ───
    for symbol, signal in signals.items():
        eval_time = symbol_times[symbol]
        entry = signal.entry_reference
        stop = signal.stop_loss
        target = signal.take_profit
        resolution = resolutions.get(symbol, "win")

        forward_closes: list[Decimal] = []
        if resolution == "win":
            # Climb past the target so the trade resolves as a win.
            # Target is ~6.61 away at +0.10/bar = ~66 bars needed. Generate 80 bars for safety.
            forward_closes = [entry + Decimal("0.10") * (i + 1) for i in range(80)]
        elif resolution == "quick_win":
            # Fast climb past target in ~5 bars.
            forward_closes = [entry + Decimal("1.50") * (i + 1) for i in range(15)]
        elif resolution == "loss":
            # Drop past the stop so the trade resolves as a loss.
            forward_closes = [entry - Decimal("0.10") * (i + 1) for i in range(80)]
        elif resolution == "quick_loss":
            # Fast drop past stop in ~3 bars.
            forward_closes = [entry - Decimal("1.00") * (i + 1) for i in range(15)]
        elif resolution == "open":
            # Drift within stop/target for under 240 minutes: trade stays OPEN.
            forward_closes = [entry + Decimal("0.05") * (i % 3 - 1) for i in range(30)]
        else:
            raise ValueError(f"unknown resolution {resolution!r} for {symbol}")

        forward_end = eval_time + timedelta(minutes=1 + len(forward_closes))
        forward_candles = candles_from_closes(
            symbol, "M1", forward_closes, forward_end, wick, volume,
        )
        for c in forward_candles:
            engine.ingest_replay_candle(c, c.end_time)
        engine.complete_replay_candles(eval_time)

    return engine, dict(symbol_times), signals

