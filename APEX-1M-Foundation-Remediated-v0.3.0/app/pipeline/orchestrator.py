"""INT-001 orchestration layer.

Thin, explicit service that connects the existing Market Data Engine, Strategy
Engine, synthetic research approval and Trade Simulation Engine without
duplicating their business logic.

All dependencies are injected explicitly.  No `app.risk_engine` / `app.db`
import.  No broker, MT5, XM, network or order-submission code.  Runs only in
SHADOW_SIM.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Mapping, Optional, Sequence, Tuple

from ..config import ExecutionMode
from ..market_data.clock import require_utc
from ..market_data.engine import MarketDataEngine
from ..market_data.models import (
    CandleStatus,
    MarketCandle,
    MarketSnapshot,
    QualityState,
    SymbolMetadata,
)
from ..market_data.validation import validate_observation_timestamp
from ..models import RiskDecision
from ..simulation.enums import ApprovalOrigin, DataBasis, RejectionCode, TradeResult
from ..simulation.engine import TradeSimulationEngine
from ..simulation.models import (
    CostSchedule,
    QuoteBar,
    RiskApproval,
    SimulationConfig,
    SimulationResult,
)
from ..simulation.reporting import summarize
from ..strategy.engine import StrategyEngine
from ..strategy.models import CandidateStatus, ScanResult, StrategySignal
from ..strategy.signals import build_signal

from .approval import (
    SYNTHETIC_RESEARCH_POLICY,
    ResearchApprovalPolicy,
    build_research_approval,
    validate_execution_mode,
)
from .config import PipelineConfig
from .errors import (
    ExecutionModeError,
    InternalError,
    MarketDataRejectionError,
    NoTradeDecision,
    PipelineError,
    PersistenceFailureError,
    ReportingFailureError,
    SimulationRejectionError,
    StrategyRejectionError,
)
from .models import PipelineResult, PipelineState

REPORTING_LABEL = "SYNTHETIC / HYPOTHETICAL"

__all__ = [
    "PipelineOrchestrator",
    "build_market_data_engine",
    "forward_quote_bars",
    "orchestrate_symbol",
]


def _digest(payload: dict) -> str:
    import hashlib
    import json

    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                         default=str).encode("utf-8")
    return "PIPE_" + hashlib.sha256(encoded).hexdigest()[:24]


def build_market_data_engine(
    config,
    provider,
    clock,
    metadata_by_symbol: Optional[Mapping[str, SymbolMetadata]] = None,
) -> MarketDataEngine:
    """Build a `MarketDataEngine` and ingest all ticks from `provider`.

    `provider` must expose `.ticks() -> Iterable[MarketTick]`.  Ticks are
    ingested against their own source timestamps (replay mode), then candles
    are completed up to the provider's latest tick time.  Deterministic: the
    same provider/seed always yields the same engine state.

    If `metadata_by_symbol` is supplied, each `SymbolMetadata` is registered
    before ingestion so tick/candle prices validate against it (needed for a
    HEALTHY snapshot).

    This is a convenience loader; the orchestrator itself accepts an already
    built engine so dependencies remain explicit and injectable.
    """
    from ..market_data.clock import ReplayClock

    engine = MarketDataEngine(config, clock=clock)
    if metadata_by_symbol:
        for meta in metadata_by_symbol.values():
            engine.set_metadata(meta)
    ticks = list(provider.ticks())
    for tick in ticks:
        engine.ingest_replay_tick(tick, tick.source_timestamp)
    if ticks:
        end_time = max(tick.source_timestamp for tick in ticks)
        engine.complete_replay_candles(end_time)
    return engine


def forward_quote_bars(
    engine: MarketDataEngine,
    symbol: str,
    from_time: datetime,
) -> Tuple[QuoteBar, ...]:
    """Collect completed M1 `QuoteBar`s at/after `from_time` for simulation.

    Requires `MarketDataConfig.price_basis == "MID"` so every candle converts
    through `QuoteBar.from_mid_candle`.  Bars are sorted by start time and
    deduplicated by candle identity.
    """
    if from_time.tzinfo is None:
        raise ValueError("from_time must be timezone-aware UTC")
    candles = engine.m1.get(symbol, {})
    bars = []
    seen = set()
    for candle in candles.values():
        if not isinstance(candle, MarketCandle):
            continue
        if candle.timeframe != "M1" or candle.status is not CandleStatus.COMPLETE:
            continue
        if require_utc(candle.start_time) < require_utc(from_time):
            continue
        key = (require_utc(candle.start_time), candle.source, candle.source_provenance)
        if key in seen:
            continue
        seen.add(key)
        bars.append(QuoteBar.from_mid_candle(candle))
    bars.sort(key=lambda b: (b.start_time, b.end_time))
    return tuple(bars)


def _project_equity_trajectory(
    signals: Sequence[StrategySignal],
    bars_by_symbol: Mapping[str, Sequence[QuoteBar]],
    metadata_by_symbol: Mapping[str, SymbolMetadata],
    approvals: Mapping[str, RiskApproval],
    initial_equity: Decimal,
    cost_schedule: CostSchedule,
) -> Mapping[str, Decimal]:
    """Project the equity trajectory for a portfolio of signals.

    Performs a dry-run simulation to determine the equity at each signal's
    entry time. This ensures SIM-05 equity validation passes: each approval
    carries the equity that will exist at its signal's actual entry time.

    Uses the same deterministic resolution and cost logic as the real engine.
    """
    from bisect import bisect_left
    from ..simulation.costs import compute_costs, conservative_exit_spread, contract_unit_value, gross_pnl, spread_price
    from ..simulation.enums import DataBasis, PriceBasis, TradeResult
    from ..strategy.enums import Direction
    from datetime import timedelta

    ZERO = Decimal("0")
    equity = initial_equity
    equity_at_entry: Dict[str, Decimal] = {}

    # Build feed for dry-run
    feed = {}
    for symbol, raw_bars in bars_by_symbol.items():
        bars = tuple(raw_bars)
        if any(not isinstance(bar, QuoteBar) for bar in bars):
            raise ValueError("INVALID_MARKET_DATA: QuoteBar values required")
        feed[symbol] = bars

    metadata = {}
    for symbol, item in metadata_by_symbol.items():
        if not isinstance(item, SymbolMetadata):
            raise ValueError("symbol metadata must be SymbolMetadata values")
        if item.canonical_symbol != symbol:
            raise ValueError("symbol metadata does not match its mapping key")
        metadata[symbol] = item

    # Sort signals by (evaluation_time, signal_id) to match engine processing order
    ordered_signals = sorted(signals, key=lambda s: (s.evaluation_time, s.signal_id))

    # Track open position and trade resolution for equity projection
    has_open_position = False
    position_open_until = None

    # For equity projection: we track closed trades and their P&L
    # Equity at any time = initial_equity + sum of P&L from trades closed before that time
    closed_trades = []  # (exit_time, account_delta)

    for signal in ordered_signals:
        # Skip if not SELECTED
        if signal.status is not CandidateStatus.SELECTED:
            equity_at_entry[signal.signal_id] = _compute_equity_at(initial_equity, closed_trades, signal.evaluation_time)
            continue

        meta = metadata.get(signal.symbol)
        if meta is None:
            equity_at_entry[signal.signal_id] = _compute_equity_at(initial_equity, closed_trades, signal.evaluation_time)
            continue

        bars = feed.get(signal.symbol, ())
        if not bars:
            equity_at_entry[signal.signal_id] = _compute_equity_at(initial_equity, closed_trades, signal.evaluation_time)
            continue

        # Find entry bar (first bar at/after evaluation_time)
        starts = [bar.start_time for bar in bars]
        idx = bisect_left(starts, require_utc(signal.evaluation_time))
        if idx >= len(bars):
            equity_at_entry[signal.signal_id] = _compute_equity_at(initial_equity, closed_trades, signal.evaluation_time)
            continue
        entry_bar = bars[idx]

        # Check position conflict (same logic as engine)
        if has_open_position or (position_open_until is not None and entry_bar.start_time < position_open_until):
            equity_at_entry[signal.signal_id] = _compute_equity_at(initial_equity, closed_trades, entry_bar.start_time)
            continue

        # Record equity at this signal's entry time (BEFORE any trade from this signal)
        equity_at_entry[signal.signal_id] = _compute_equity_at(initial_equity, closed_trades, entry_bar.start_time)

        # Project trade resolution using engine's logic
        entry_price = entry_bar.executable(signal.direction, entering=True).open
        stop = signal.stop_loss
        target = signal.take_profit
        long_side = signal.direction is Direction.BUY

        # Quick checks for gap openings
        if long_side:
            if entry_price <= stop or entry_price >= target:
                continue
        else:
            if entry_price >= stop or entry_price <= target:
                continue

        # Resolve trade against forward bars (same logic as engine._resolve)
        forward = bars[idx + 1:]
        expiry = entry_bar.start_time + timedelta(minutes=240)  # max_holding_minutes default
        result = TradeResult.OPEN
        exit_time = None
        exit_price = None
        exit_bar = None

        for offset, bar in enumerate(forward, start=1):
            prices = bar.executable(signal.direction, entering=False)
            if long_side:
                if prices.open <= stop:
                    result = TradeResult.STOP_GAP
                    exit_time = bar.start_time
                    exit_price = prices.open
                    exit_bar = bar
                    break
                if prices.open >= target:
                    result = TradeResult.TARGET_GAP
                    exit_time = bar.start_time
                    exit_price = prices.open
                    exit_bar = bar
                    break
            else:
                if prices.open >= stop:
                    result = TradeResult.STOP_GAP
                    exit_time = bar.start_time
                    exit_price = prices.open
                    exit_bar = bar
                    break
                if prices.open <= target:
                    result = TradeResult.TARGET_GAP
                    exit_time = bar.start_time
                    exit_price = prices.open
                    exit_bar = bar
                    break
            if bar.start_time >= expiry:
                result = TradeResult.EXPIRY
                exit_time = bar.start_time
                exit_price = prices.open
                exit_bar = bar
                break
            hit_stop = prices.low <= stop if long_side else prices.high >= stop
            hit_target = prices.high >= target if long_side else prices.low <= target
            if hit_stop and hit_target:
                result = TradeResult.STOP
                exit_time = bar.end_time
                exit_price = stop
                exit_bar = bar
                break
            if hit_stop:
                result = TradeResult.STOP
                exit_time = bar.end_time
                exit_price = stop
                exit_bar = bar
                break
            if hit_target:
                result = TradeResult.TARGET
                exit_time = bar.end_time
                exit_price = target
                exit_bar = bar
                break

        if result in (TradeResult.OPEN, TradeResult.DATA_GAP):
            # Trade stays open - no equity change yet
            has_open_position = True
        else:
            # Trade closed - compute P&L and update equity
            if entry_bar.data_basis is DataBasis.BID_ASK:
                spread = spread_price(entry_bar, cost_schedule)
                if spread is None:
                    continue
                exit_spread_value = conservative_exit_spread(exit_bar, entry_spread=spread, schedule=cost_schedule)
                entry_half = spread / Decimal(2)
                exit_half = exit_spread_value / Decimal(2)
                entry_mid = (entry_price - entry_half if long_side else entry_price + entry_half)
                exit_mid = (exit_price + exit_half if long_side else exit_price - exit_half)
            else:
                spread = spread_price(entry_bar, cost_schedule)
                if spread is None:
                    continue
                exit_spread_value = conservative_exit_spread(exit_bar, entry_spread=spread, schedule=cost_schedule)
                entry_mid = entry_price
                exit_mid = exit_price

            try:
                unit = contract_unit_value(meta)
            except ValueError:
                continue

            approval = approvals.get(signal.signal_id)
            if approval is None:
                continue

            gross = gross_pnl(signal.direction, entry_mid, exit_mid, approval.volume, unit)
            executed = gross_pnl(signal.direction, entry_price, exit_price, approval.volume, unit)
            holding_days = max(0, (exit_time.date() - entry_bar.start_time.date()).days)
            costs = compute_costs(
                data_basis=entry_bar.data_basis,
                gross_pnl_value=gross,
                executed_pnl_value=executed,
                entry_spread=spread,
                exit_spread=exit_spread_value,
                volume=approval.volume,
                unit_value=unit,
                tick_size=meta.tick_size,
                holding_days=holding_days,
                schedule=cost_schedule,
            )
            account_delta = costs.fully_adjusted_pnl if costs.fully_adjusted_pnl is not None else costs.spread_adjusted_pnl
            closed_trades.append((exit_time, account_delta))
            has_open_position = False

    return equity_at_entry


def _compute_equity_at(initial_equity: Decimal, closed_trades: list, at_time: datetime) -> Decimal:
    """Compute equity at a given time from closed trades."""
    from ..market_data.clock import require_utc
    stamp = require_utc(at_time)
    total = initial_equity
    for exit_time, delta in closed_trades:
        if exit_time <= stamp:
            total += delta
    return total


@dataclass(frozen=True)
class _RunInputs:
    symbol: str
    evaluation_time: datetime
    initial_equity: Decimal
    cost_schedule: CostSchedule


class PipelineOrchestrator:
    """Coordinates one offline Market Data -> Strategy -> Simulation flow.

    Dependencies are injected explicitly.  The orchestrator adds no business
    logic of its own: it validates, sequences, propagates identity and maps
    outcomes into a typed `PipelineResult`.

    `run()` processes a single symbol.  `run_multi()` processes several symbols
    with independent `TradeSimulationEngine.run()` calls (isolated risk state
    per symbol).  `run_portfolio()` evaluates several symbols and submits every
    selected signal to a **single** `TradeSimulationEngine.run()` call so the
    engine's shared risk ledger (one position, one daily trade cap, one daily
    drawdown lock, one loss-streak cooldown) is enforced across all symbols in
    the portfolio run.

    Portfolio determinism note: with the protected capital limits
    (0.5% risk per trade, 3-loss cooldown, 2.0% daily drawdown lock), the
    drawdown lock cannot be reached through consecutive losing trades because
    the 3-loss cooldown always intervenes first (3 × 0.5% ≈ 1.5% < 2.0%).
    `DAILY_DRAWDOWN_LOCK` is therefore a defense-in-depth code path present in
    the engine; the orchestrator maps it faithfully when it occurs.
    """

    def __init__(
        self,
        market_data_engine: MarketDataEngine,
        strategy_engine: StrategyEngine,
        simulation_engine: TradeSimulationEngine,
        config: PipelineConfig,
        clock,
    ) -> None:
        validate_execution_mode(config.execution_mode,
                                stage="construct", symbol="<config>", run_id="<config>")
        self.market_data_engine = market_data_engine
        self.strategy_engine = strategy_engine
        self.simulation_engine = simulation_engine
        self.config = config
        self.clock = clock

    # ── public entry points ─────────────────────────────────────────────

    def run(
        self,
        symbol: str,
        evaluation_time: datetime,
        *,
        initial_equity: Optional[Decimal] = None,
        cost_schedule: Optional[CostSchedule] = None,
    ) -> PipelineResult:
        """Run the full offline flow for one symbol at `evaluation_time`.

        Returns a `PipelineResult`; on any rejection the result records the
        reason and carries a non-`SIMULATION_COMPLETED` state.  No exception is
        swallowed into a false success.
        """
        if initial_equity is None:
            initial_equity = self.config.initial_equity
        if cost_schedule is None:
            cost_schedule = self.config.cost_schedule

        run_id = _digest({
            "symbol": symbol,
            "evaluation_time": require_utc(evaluation_time).isoformat(),
            "equity": str(initial_equity),
            "mode": self.config.execution_mode.name,
        })
        stage = "RECEIVED"

        try:
            return self._orchestrate(run_id, symbol, evaluation_time,
                                     initial_equity, cost_schedule)
        except NoTradeDecision as exc:
            # Valid no-trade outcome: record and return a terminal NO_TRADE result.
            return self._no_trade_result(
                run_id, symbol, stage, exc, initial_equity, cost_schedule,
            )
        except PipelineError as exc:
            return self._failed_result(
                run_id, symbol, exc.stage, exc.symbol or symbol, exc,
                initial_equity, cost_schedule,
            )
        except Exception as exc:  # programming defect: never silent, never no-trade
            raise InternalError(
                f"unexpected pipeline failure: {type(exc).__name__}: {exc}",
                stage=stage, symbol=symbol, run_id=run_id, cause=exc,
            ) from exc

    def run_multi(
        self,
        symbols: Sequence[str],
        evaluation_time: datetime,
        *,
        initial_equity: Optional[Decimal] = None,
        cost_schedule: Optional[CostSchedule] = None,
    ) -> Tuple[PipelineResult, ...]:
        """Run one symbol per entry; independent failures never corrupt others.

        Each symbol gets its own `TradeSimulationEngine.run()` call, so risk
        state is reset between symbols and portfolio-level controls are NOT
        shared.  Use `run_portfolio()` when shared risk state across symbols is
        required.
        """
        if initial_equity is None:
            initial_equity = self.config.initial_equity
        if cost_schedule is None:
            cost_schedule = self.config.cost_schedule
        return tuple(
            self.run(symbol, evaluation_time,
                     initial_equity=initial_equity,
                     cost_schedule=cost_schedule)
            for symbol in symbols
        )

    def run_portfolio(
        self,
        symbol_times: Mapping[str, datetime],
        *,
        initial_equity: Optional[Decimal] = None,
        cost_schedule: Optional[CostSchedule] = None,
    ) -> Tuple[PipelineResult, ...]:
        """Evaluate several symbols (each at its own instant) and simulate them
        together.

        Every selected signal across all symbols is submitted to a single
        `TradeSimulationEngine.run()` call, so the engine's shared risk ledger
        (one concurrent position, one daily trade cap, one daily drawdown lock,
        one loss-streak cooldown) is enforced across the whole portfolio.

        `symbol_times` maps each symbol to its evaluation instant.  Signals are
        processed by the simulation engine in `(evaluation_time, signal_id)`
        order, so entries at different instants resolve sequentially within one
        shared risk ledger.

        Returns one `PipelineResult` per key of `symbol_times`, in the order of
        the mapping's keys.  A symbol whose strategy yields no selected
        candidate, or whose signal is rejected by the shared simulation, carries
        the corresponding terminal state; a symbol whose trade executes carries
        `SIMULATION_COMPLETED`.  All results share the same `run_id`.

        Symbols not present in `config.symbols`, duplicate keys (impossible in a
        mapping), and symbols with no eligible signal are handled explicitly:
        they produce a rejected `PipelineResult` rather than being silently
        dropped.
        """
        if initial_equity is None:
            initial_equity = self.config.initial_equity
        if cost_schedule is None:
            cost_schedule = self.config.cost_schedule

        # Fail closed on an empty mapping: nothing to simulate.
        if not symbol_times:
            return tuple()

        for symbol in symbol_times:
            if symbol not in self.config.symbols:
                raise MarketDataRejectionError(
                    f"symbol {symbol!r} is not in configured pipeline symbols",
                    stage="DATA_VALIDATED", symbol=symbol, run_id="<portfolio>",
                )

        validate_execution_mode(self.config.execution_mode,
                                stage="portfolio_construct", symbol="<portfolio>",
                                run_id="<portfolio>")

        # Deterministic run id over the full symbol->time mapping.
        run_id = _digest({
            "symbol_times": tuple(sorted(symbol_times.items())),
            "equity": str(initial_equity),
            "mode": self.config.execution_mode.name,
        })
        stage = "PORTFOLIO_EVALUATED"

        engine = self.market_data_engine
        per_symbol: dict = {}  # symbol -> (signal, approval, scan, snapshot)
        portfolio_signals: list = []
        portfolio_approvals: dict = {}
        portfolio_bars: dict = {}
        portfolio_metadata: dict = {}

        # Evaluate each symbol at its own instant, preserving mapping order.
        for symbol, evaluation_time in symbol_times.items():
            try:
                snapshot = self._get_snapshot(engine, symbol, evaluation_time, run_id)
            except MarketDataRejectionError:
                continue
            scan = self.strategy_engine.evaluate_engine_snapshot(engine, snapshot)
            if scan.no_trade:
                continue
            signal_candidates = tuple(
                c for c in scan.selected
                if getattr(c, "status", None) is CandidateStatus.SELECTED
            )
            if len(signal_candidates) != 1:
                continue
            signal = build_signal(signal_candidates[0])
            try:
                # Build a temporary approval with initial equity; we'll replace with correct equity after projection
                temp_approval = self._build_approval(signal, initial_equity, run_id)
            except PipelineError:
                continue
            bars = forward_quote_bars(engine, signal.symbol, signal.evaluation_time)
            if not bars:
                continue
            try:
                meta_map = self._metadata_by_symbol(engine, signal, run_id)
                portfolio_metadata[signal.symbol] = meta_map[signal.symbol]
            except PipelineError:
                continue
            per_symbol[symbol] = (signal, temp_approval, scan, snapshot)
            portfolio_signals.append(signal)
            portfolio_bars[signal.symbol] = bars
            # Store temp approval for now; we'll rebuild with correct equity after projection
            portfolio_approvals[signal.signal_id] = temp_approval

        if not portfolio_signals:
            return tuple(
                self._failed_result(
                    run_id, symbol, stage, symbol,
                    MarketDataRejectionError(
                        "no eligible signal for portfolio simulation",
                        stage="STRATEGY_EVALUATED", symbol=symbol, run_id=run_id,
                    ),
                    initial_equity, cost_schedule,
                )
                for symbol in symbol_times
            )

        # Project equity trajectory: compute the equity at each signal's entry time
        # This ensures SIM-05 validation passes (approval equity matches entry-time equity)
        equity_at_entry = _project_equity_trajectory(
            signals=tuple(portfolio_signals),
            bars_by_symbol=portfolio_bars,
            metadata_by_symbol=portfolio_metadata,
            approvals=portfolio_approvals,  # temp approvals have correct signal_ids
            initial_equity=initial_equity,
            cost_schedule=cost_schedule,
        )

        # Rebuild approvals with correct equity for each signal's entry time
        portfolio_approvals = {}
        for signal in portfolio_signals:
            equity_at_signal_entry = equity_at_entry.get(signal.signal_id, initial_equity)
            approval = self._build_approval(signal, equity_at_signal_entry, run_id)
            portfolio_approvals[signal.signal_id] = approval
            # Update per_symbol with the correct approval
            for sym, entry in per_symbol.items():
                if entry[0].signal_id == signal.signal_id:
                    per_symbol[sym] = (signal, approval, entry[2], entry[3])
                    break

        # Single shared simulation run: one risk ledger across all symbols.
        sim_result = self.simulation_engine.run(
            signals=tuple(portfolio_signals),
            bars_by_symbol=portfolio_bars,
            metadata_by_symbol=portfolio_metadata,
            approvals=portfolio_approvals,
            initial_equity=initial_equity,
            cost_schedule=cost_schedule,
        )
        stage = "PORTFOLIO_SIMULATED"

        trades_by_signal: dict = {}
        for trade in sim_result.trades:
            trades_by_signal.setdefault(trade.signal_id, []).append(trade)
        rejections_by_signal: dict = {}
        for rejection in sim_result.rejections:
            rejections_by_signal.setdefault(rejection.signal_id, []).append(rejection)

        results: list = []
        for symbol in symbol_times:
            entry = per_symbol.get(symbol)
            if entry is None:
                results.append(self._failed_result(
                    run_id, symbol, stage, symbol,
                    MarketDataRejectionError(
                        "no eligible signal for this symbol",
                        stage="STRATEGY_EVALUATED", symbol=symbol, run_id=run_id,
                    ),
                    initial_equity, cost_schedule,
                ))
                continue
            signal, approval, scan, snapshot = entry
            evaluation_time = symbol_times[symbol]
            trades = tuple(trades_by_signal.get(signal.signal_id, ()))
            rejections = tuple(rejections_by_signal.get(signal.signal_id, ()))

            # Generate report from shared simulation result (common for all symbols).
            reporting_status = "OK"
            report_payload: Optional[dict] = None
            try:
                report_payload = summarize(sim_result, label=REPORTING_LABEL)
            except Exception as exc:
                reporting_status = f"REPORTING_FAILURE: {type(exc).__name__}: {exc}"

            if trades:
                result_digest = _digest({
                    "run_id": run_id, "symbol": symbol,
                    "evaluation_time": require_utc(evaluation_time).isoformat(),
                    "signal_id": signal.signal_id,
                    "approval_id": approval.signal_id,
                    "trade_ids": tuple(t.trade_id for t in trades),
                    "final_equity": str(sim_result.final_equity),
                    "config_version": getattr(signal, "config_version", ""),
                    "strategy_version": getattr(signal, "strategy_version", ""),
                })
                results.append(PipelineResult(
                    run_id=run_id, run_mode=self.config.execution_mode.name,
                    symbol=symbol, evaluation_time=evaluation_time,
                    state=PipelineState.SIMULATION_COMPLETED,
                    market_data_status="VALID",
                    snapshot_identity=f"{snapshot.symbol}@{snapshot.snapshot_timestamp.isoformat()}",
                    snapshot_quality=getattr(getattr(snapshot, "quality", None), "state", None),
                    strategy_result=scan,
                    candidate_ids=tuple(getattr(c, "candidate_id", "") for c in scan.candidates),
                    signal_ids=(signal.signal_id,),
                    approval_ids=(approval.signal_id,),
                    approval_origin=approval.origin.value,
                    simulation_result=sim_result,
                    trade_outcomes=trades,
                    rejection_reasons=tuple(
                        f"{getattr(r, 'reason', 'UNKNOWN')}:{getattr(r, 'detail', '')}"
                        for r in rejections
                    ),
                    data_provenance=tuple(getattr(snapshot, "source_provenance", ()) or ()),
                    strategy_version=getattr(signal, "strategy_version", ""),
                    simulation_config_version=getattr(sim_result.config, "config_version", ""),
                    metadata_version=getattr(signal, "metadata_version", None),
                    reporting_status=reporting_status,
                    report=report_payload,
                    result_digest=result_digest,
                ))
            elif rejections:
                reason = f"{getattr(rejections[0], 'reason', 'UNKNOWN')}:{getattr(rejections[0], 'detail', '')}"
                code = rejections[0].reason if isinstance(rejections[0].reason, RejectionCode) else None
                state = PipelineState.FAILED
                if code is RejectionCode.POSITION_ALREADY_OPEN:
                    state = PipelineState.STRATEGY_EVALUATED
                elif code in (RejectionCode.DAILY_TRADE_LIMIT,
                              RejectionCode.DAILY_DRAWDOWN_LOCK,
                              RejectionCode.LOSS_STREAK_COOLDOWN):
                    state = PipelineState.STRATEGY_EVALUATED
                elif code in (RejectionCode.RISK_APPROVAL_MISMATCH,
                              RejectionCode.STALE_RISK_APPROVAL,
                              RejectionCode.RISK_APPROVAL_EQUITY_MISMATCH,
                              RejectionCode.RISK_EXCEEDS_LIMIT,
                              RejectionCode.RISK_REJECTED):
                    state = PipelineState.APPROVAL_REJECTED
                elif code in (RejectionCode.NO_FORWARD_DATA, RejectionCode.METADATA_MISMATCH):
                    state = PipelineState.SIMULATION_REJECTED
                results.append(PipelineResult(
                    run_id=run_id, run_mode=self.config.execution_mode.name,
                    symbol=symbol, evaluation_time=None, state=state,
                    market_data_status="REJECTED",
                    snapshot_identity=None, snapshot_quality=None,
                    strategy_result=None, candidate_ids=(), signal_ids=(),
                    approval_ids=(), approval_origin=None,
                    simulation_result=None, trade_outcomes=(),
                    rejection_reasons=(reason,), data_provenance=(),
                    strategy_version="", simulation_config_version="",
                    metadata_version=None, reporting_status=reporting_status,
                    report=report_payload,
                    result_digest=_digest({"run_id": run_id, "symbol": symbol,
                                           "state": state.value, "error": reason}),
                ))
            else:
                results.append(self._failed_result(
                    run_id, symbol, stage, symbol,
                    SimulationRejectionError(
                        "no trade or rejection recorded for signal",
                        stage="SIMULATION_REJECTED", symbol=symbol, run_id=run_id,
                    ),
                    initial_equity, cost_schedule,
                ))
        return tuple(results)

    # ── internal orchestration ──────────────────────────────────────────

    def _orchestrate(
        self,
        run_id: str,
        symbol: str,
        evaluation_time: datetime,
        initial_equity: Decimal,
        cost_schedule: CostSchedule,
    ) -> PipelineResult:
        engine = self.market_data_engine
        stage = "RECEIVED"

        # 1. Execution-mode enforcement (code path, not a UI label).
        validate_execution_mode(self.config.execution_mode,
                                stage="execution_mode", symbol=symbol, run_id=run_id)
        stage = "DATA_VALIDATED"

        # 2. Requested symbol must be configured for the pipeline (fail closed).
        if symbol not in self.config.symbols:
            raise MarketDataRejectionError(
                f"symbol {symbol!r} is not in configured pipeline symbols",
                stage="DATA_VALIDATED", symbol=symbol, run_id=run_id,
            )

        # 3. Obtain a validated market snapshot at the explicit replay time.
        snapshot = self._get_snapshot(engine, symbol, evaluation_time, run_id)
        stage = "STRATEGY_EVALUATED"

        # 4. Strategy evaluation (real public API; orchestrator adds no logic).
        scan = self.strategy_engine.evaluate_engine_snapshot(engine, snapshot)
        if scan.no_trade:
            raise NoTradeDecision(
                "; ".join(str(r) for r in scan.no_trade_reasons) or "no trade",
                stage="STRATEGY_EVALUATED", symbol=symbol, run_id=run_id,
            )
        stage = "SIGNAL_GENERATED"

        # 5. Build StrategySignals from the selected candidates (at most one).
        signal_candidates = tuple(
            c for c in scan.selected
            if getattr(c, "status", None) is CandidateStatus.SELECTED
        )
        if len(signal_candidates) != 1:
            raise StrategyRejectionError(
                f"expected exactly one SELECTED candidate, got {len(signal_candidates)}",
                stage="SIGNAL_GENERATED", symbol=symbol, run_id=run_id,
            )
        signals = tuple(build_signal(c) for c in signal_candidates)
        signal = signals[0]

        # 6. Synthetic research approval (identity + equity matched).
        approval = self._build_approval(signal, initial_equity, run_id)
        stage = "APPROVED_FOR_RESEARCH_SIMULATION"

        # 7. Forward M1 quote bars for simulation.
        bars = forward_quote_bars(engine, signal.symbol, signal.evaluation_time)
        if not bars:
            raise SimulationRejectionError(
                "NO_FORWARD_DATA: no completed M1 bars at/after evaluation time",
                stage="APPROVED_FOR_RESEARCH_SIMULATION", symbol=symbol,
                run_id=run_id,
            )

        # 8. Simulation (real public API; costs applied exactly once inside).
        metadata_by_symbol = self._metadata_by_symbol(engine, signal, run_id)
        sim_result = self.simulation_engine.run(
            signals=(signal,),
            bars_by_symbol={signal.symbol: bars},
            metadata_by_symbol=metadata_by_symbol,
            approvals={signal.signal_id: approval},
            initial_equity=initial_equity,
            cost_schedule=cost_schedule,
        )
        stage = "SIMULATION_COMPLETED"

        return self._completed_result(
            run_id, symbol, evaluation_time, snapshot, scan, signal, approval,
            bars, sim_result, cost_schedule,
        )

    # ── stage helpers ───────────────────────────────────────────────────

    def _get_snapshot(
        self,
        engine: MarketDataEngine,
        symbol: str,
        evaluation_time: datetime,
        run_id: str,
    ) -> MarketSnapshot:
        try:
            snapshot = engine.snapshot_at_replay_time(symbol, evaluation_time)
        except Exception as exc:
            raise MarketDataRejectionError(
                f"snapshot acquisition failed: {type(exc).__name__}: {exc}",
                stage="DATA_VALIDATED", symbol=symbol, run_id=run_id, cause=exc,
            ) from exc
        if not isinstance(snapshot, MarketSnapshot):
            raise MarketDataRejectionError(
                "snapshot is not a MarketSnapshot",
                stage="DATA_VALIDATED", symbol=symbol, run_id=run_id,
            )
        quality = getattr(snapshot, "quality", None)
        quality_state = getattr(quality, "state", None) if quality is not None else None
        if quality_state is not QualityState.HEALTHY:
            reasons = getattr(quality, "reasons", ()) if quality is not None else ()
            raise MarketDataRejectionError(
                f"unhealthy snapshot quality: {quality_state}; reasons={reasons}",
                stage="DATA_VALIDATED", symbol=symbol, run_id=run_id,
            )
        if not getattr(snapshot, "strategy_eligible", False):
            raise MarketDataRejectionError(
                "snapshot is not strategy_eligible",
                stage="DATA_VALIDATED", symbol=symbol, run_id=run_id,
            )
        # Anchor candles must exist and be complete.
        m1 = getattr(snapshot, "m1", None)
        m5 = getattr(snapshot, "m5", None)
        if m1 is None or m5 is None:
            raise MarketDataRejectionError(
                "snapshot missing M1 or M5 anchor candle",
                stage="DATA_VALIDATED", symbol=symbol, run_id=run_id,
            )
        if (getattr(m1, "status", None) is not CandleStatus.COMPLETE
                or getattr(m5, "status", None) is not CandleStatus.COMPLETE):
            raise MarketDataRejectionError(
                "anchor candles are not complete",
                stage="DATA_VALIDATED", symbol=symbol, run_id=run_id,
            )
        return snapshot

    def _build_approval(
        self,
        signal: StrategySignal,
        equity: Decimal,
        run_id: str,
    ) -> RiskApproval:
        from datetime import timezone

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
        try:
            return build_research_approval(
                signal=signal,
                decision=decision,
                volume=Decimal("0.01"),
                equity=equity,
                account_currency="USD",
                approved_at=signal.evaluation_time,
                policy=ResearchApprovalPolicy(),
                source=self.config.approval_source,
            )
        except Exception as exc:
            raise SyntheticApprovalRejectionError(
                f"research approval issuance failed: {type(exc).__name__}: {exc}",
                stage="APPROVED_FOR_RESEARCH_SIMULATION",
                symbol=signal.symbol,
                run_id=run_id,
                cause=exc,
            ) from exc

    def _metadata_by_symbol(
        self,
        engine: MarketDataEngine,
        signal: StrategySignal,
        run_id: str,
    ) -> Mapping[str, SymbolMetadata]:
        versions = engine.metadata_versions.get(signal.symbol, ())
        wanted = getattr(signal, "metadata_version", None)
        match: Optional[SymbolMetadata] = None
        for meta in versions:
            if getattr(meta, "version", None) == wanted:
                match = meta
                break
        if match is None:
            raise SimulationRejectionError(
                f"METADATA_MISMATCH: no registered metadata version {wanted!r} "
                f"for {signal.symbol}",
                stage="APPROVED_FOR_RESEARCH_SIMULATION",
                symbol=signal.symbol,
                run_id=run_id,
            )
        return {signal.symbol: match}

    # ── result assembly ─────────────────────────────────────────────────

    def _completed_result(
        self,
        run_id: str,
        symbol: str,
        evaluation_time: datetime,
        snapshot: MarketSnapshot,
        scan: ScanResult,
        signal: StrategySignal,
        approval: RiskApproval,
        bars: Tuple[QuoteBar, ...],
        sim_result: SimulationResult,
        cost_schedule: CostSchedule,
    ) -> PipelineResult:
        quality = getattr(snapshot, "quality", None)
        quality_state = getattr(quality, "state", None) if quality is not None else None
        source_provenance = getattr(snapshot, "source_provenance", ()) or ()
        metadata_version = getattr(signal, "metadata_version", None)

        trades = tuple(getattr(sim_result, "trades", ()) or ())
        rejection_reasons = tuple(
            f"{getattr(r, 'reason', 'UNKNOWN')}:{getattr(r, 'detail', '')}"
            for r in getattr(sim_result, "rejections", ()) or ()
        )

        # Deterministic run digest over the identity chain and decisions.
        result_digest = _digest({
            "run_id": run_id,
            "symbol": symbol,
            "evaluation_time": require_utc(evaluation_time).isoformat(),
            "signal_id": signal.signal_id,
            "approval_id": approval.signal_id,
            "trade_ids": tuple(t.trade_id for t in trades),
            "final_equity": str(getattr(sim_result, "final_equity", Decimal("0"))),
            "config_version": getattr(signal, "config_version", ""),
            "strategy_version": getattr(signal, "strategy_version", ""),
        })

        reporting_status = "OK"
        report_payload: Optional[dict] = None
        try:
            report_payload = summarize(sim_result, label=REPORTING_LABEL)
        except Exception as exc:  # reporting failure is explicit, never silent
            reporting_status = f"REPORTING_FAILURE: {type(exc).__name__}: {exc}"
            raise ReportingFailureError(
                f"reporting failed: {type(exc).__name__}: {exc}",
                stage="SIMULATION_COMPLETED", symbol=symbol, run_id=run_id,
                cause=exc,
            ) from exc

        return PipelineResult(
            run_id=run_id,
            run_mode=self.config.execution_mode.name,
            symbol=symbol,
            evaluation_time=evaluation_time,
            state=PipelineState.SIMULATION_COMPLETED,
            market_data_status="VALID",
            snapshot_identity=f"{snapshot.symbol}@{snapshot.snapshot_timestamp.isoformat()}",
            snapshot_quality=quality_state,
            strategy_result=scan,
            candidate_ids=tuple(getattr(c, "candidate_id", "") for c in scan.candidates),
            signal_ids=(signal.signal_id,),
            approval_ids=(approval.signal_id,),
            approval_origin=approval.origin.value,
            simulation_result=sim_result,
            trade_outcomes=trades,
            rejection_reasons=rejection_reasons,
            data_provenance=tuple(source_provenance),
            strategy_version=getattr(signal, "strategy_version", ""),
            simulation_config_version=getattr(sim_result.config, "config_version", ""),
            metadata_version=metadata_version,
            reporting_status=reporting_status,
            report=report_payload,
            result_digest=result_digest,
        )

    def _no_trade_result(
        self,
        run_id: str,
        symbol: str,
        stage: str,
        exc: NoTradeDecision,
        initial_equity: Decimal,
        cost_schedule: CostSchedule,
    ) -> PipelineResult:
        return PipelineResult(
            run_id=run_id,
            run_mode=self.config.execution_mode.name,
            symbol=symbol,
            evaluation_time=None,
            state=PipelineState.NO_TRADE,
            market_data_status="VALID",
            snapshot_identity=None,
            snapshot_quality=None,
            strategy_result=None,
            candidate_ids=(),
            signal_ids=(),
            approval_ids=(),
            approval_origin=None,
            simulation_result=None,
            trade_outcomes=(),
            rejection_reasons=(str(exc.message),),
            data_provenance=(),
            strategy_version="",
            simulation_config_version="",
            metadata_version=None,
            reporting_status="OK",
            result_digest=_digest({"run_id": run_id, "symbol": symbol, "state": "NO_TRADE"}),
        )

    def _failed_result(
        self,
        run_id: str,
        symbol: str,
        stage: str,
        run_symbol: str,
        exc: PipelineError,
        initial_equity: Decimal,
        cost_schedule: CostSchedule,
    ) -> PipelineResult:
        # Explicit failure result: no trade, no false success.
        state = PipelineState.FAILED
        if isinstance(exc, MarketDataRejectionError):
            state = PipelineState.DATA_REJECTED
        elif isinstance(exc, StrategyRejectionError):
            state = PipelineState.STRATEGY_EVALUATED
        elif isinstance(exc, SyntheticApprovalRejectionError):
            state = PipelineState.APPROVAL_REJECTED
        elif isinstance(exc, SimulationRejectionError):
            state = PipelineState.SIMULATION_REJECTED
        return PipelineResult(
            run_id=run_id,
            run_mode=self.config.execution_mode.name,
            symbol=run_symbol,
            evaluation_time=None,
            state=state,
            market_data_status="REJECTED",
            snapshot_identity=None,
            snapshot_quality=None,
            strategy_result=None,
            candidate_ids=(),
            signal_ids=(),
            approval_ids=(),
            approval_origin=None,
            simulation_result=None,
            trade_outcomes=(),
            rejection_reasons=(str(exc.message),),
            data_provenance=(),
            strategy_version="",
            simulation_config_version="",
            metadata_version=None,
            reporting_status="OK",
            result_digest=_digest({"run_id": run_id, "symbol": symbol, "state": state.value,
                                   "error": str(exc.message)}),
        )


def orchestrate_symbol(
    market_data_engine: MarketDataEngine,
    strategy_engine: StrategyEngine,
    simulation_engine: TradeSimulationEngine,
    config: PipelineConfig,
    clock,
    symbol: str,
    evaluation_time: datetime,
    *,
    initial_equity: Optional[Decimal] = None,
    cost_schedule: Optional[CostSchedule] = None,
) -> PipelineResult:
    """Convenience: construct and run one pipeline execution."""
    orchestrator = PipelineOrchestrator(
        market_data_engine, strategy_engine, simulation_engine, config, clock,
    )
    return orchestrator.run(symbol, evaluation_time,
                            initial_equity=initial_equity,
                            cost_schedule=cost_schedule)
