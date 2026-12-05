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
    SyntheticApprovalRejectionError,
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
    start: datetime,
    end: datetime,
    metadata_by_symbol: Optional[Mapping[str, SymbolMetadata]] = None,
) -> MarketDataEngine:
    """Build a `MarketDataEngine` and ingest all ticks from `provider`.

    `provider` must expose `.ticks() -> Iterable[MarketTick]`. `clock` must
    be a `ReplayClock`; it advances monotonically to each record's source time
    and is the reference passed to replay ingestion. Candles are completed at
    the final virtual replay time. Deterministic: the same provider/seed and
    initial replay time yield the same engine state.

    The authorized replay window (`start`, `end`) is mandatory: both must be
    timezone-aware datetimes and are normalized to UTC before any tick is
    ingested.  The window is inclusive: ticks with `source_timestamp < start`
    are rejected as `BEFORE_REPLAY_START` and ticks with `source_timestamp >
    end` are rejected as `AFTER_REPLAY_END`.  Rejected ticks are never
    ingested and never advance the replay clock.  Candle completion is capped
    at `end`.

    If `metadata_by_symbol` is supplied, each `SymbolMetadata` is registered
    before ingestion so tick/candle prices validate against it (needed for a
    HEALTHY snapshot).

    This is a convenience loader; the orchestrator itself accepts an already
    built engine so dependencies remain explicit and injectable.
    """
    from ..market_data.clock import ReplayClock

    if not isinstance(clock, ReplayClock):
        raise ValueError("build_market_data_engine requires an explicit ReplayClock")

    # The authorized replay window is mandatory: validate and normalize it
    # before the engine is created and before any tick is ingested.  A missing
    # boundary raises TypeError at call time; a naive or non-datetime value,
    # or a reversed interval, raises ValueError before ingestion begins.
    start = require_utc(start)
    end = require_utc(end)
    if start > end:
        raise ValueError("replay start must not exceed end")

    engine = MarketDataEngine(config, clock=clock)
    if metadata_by_symbol:
        for meta in metadata_by_symbol.values():
            engine.set_metadata(meta)

    ticks = list(provider.ticks())
    accepted_tick_timestamps: list[datetime] = []

    for tick in ticks:
        ts = require_utc(tick.source_timestamp)

        # Reject ticks before the authorized replay start; they never advance
        # the clock and are never ingested.
        if ts < start:
            engine.record_replay_rejection(tick.symbol, "BEFORE_REPLAY_START", ts)
            continue

        # Reject ticks after the authorized replay end; they never advance
        # the clock and are never ingested.
        if ts > end:
            engine.record_replay_rejection(tick.symbol, "AFTER_REPLAY_END", ts)
            continue

        # Ingest each tick at its own source timestamp (event time), not at
        # the shared clock.  The clock and the event timestamp are separate
        # concepts: the clock tracks monotonic replay progression, while the
        # source timestamp is the time of the original market observation.
        ok, _reason = engine.ingest_replay_tick(tick, ts)

        if ok:
            # Advance the monotonic clock only for accepted ticks.  Rejected
            # ticks do not influence replay-time state.
            clock.set(max(clock.now(), ts))
            accepted_tick_timestamps.append(ts)
        # Rejected ticks do not advance the clock; the engine already recorded
        # the rejection with its own provenance and classification.

    # Candle completion at the max accepted tick timestamp.  When the initial
    # clock is ahead of all accepted ticks (e.g., a future-initial clock),
    # completion uses the actual replay data time, not the arbitrary clock
    # value.  When no ticks were accepted, completion uses the clock's current
    # time.  Completion is capped at the authorized replay end when set.
    if accepted_tick_timestamps:
        completion_time = max(accepted_tick_timestamps)
    else:
        completion_time = clock.now()
    completion_time = min(completion_time, end)

    engine.complete_replay_candles(completion_time)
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
        per_symbol: dict = {}  # symbol -> (signal, scan, snapshot)
        preflight_results: dict = {}  # symbol -> explicit terminal result before simulation
        portfolio_signals: list = []
        portfolio_approvals: dict = {}
        portfolio_bars: dict = {}
        portfolio_metadata: dict = {}

        # Evaluate each symbol at its own instant, preserving mapping order.
        # Every early exit is retained as a typed per-symbol outcome; a symbol
        # is never silently dropped or rewritten as a generic data rejection.
        for symbol, evaluation_time in symbol_times.items():
            if symbol not in self.config.symbols:
                exc = MarketDataRejectionError(
                    f"symbol {symbol!r} is not in configured pipeline symbols",
                    stage="DATA_VALIDATED", symbol=symbol, run_id=run_id,
                )
                preflight_results[symbol] = self._failed_result(
                    run_id, symbol, exc.stage, symbol, exc,
                    initial_equity, cost_schedule,
                )
                continue

            try:
                snapshot = self._get_snapshot(engine, symbol, evaluation_time, run_id)
            except MarketDataRejectionError as exc:
                preflight_results[symbol] = self._failed_result(
                    run_id, symbol, exc.stage, symbol, exc,
                    initial_equity, cost_schedule,
                )
                continue

            try:
                scan = self.strategy_engine.evaluate_engine_snapshot(engine, snapshot)
            except Exception as cause:
                exc = StrategyRejectionError(
                    f"strategy evaluation failed: {type(cause).__name__}: {cause}",
                    stage="STRATEGY_EVALUATED", symbol=symbol, run_id=run_id,
                    cause=cause,
                )
                preflight_results[symbol] = self._failed_result(
                    run_id, symbol, exc.stage, symbol, exc,
                    initial_equity, cost_schedule,
                )
                continue

            if scan.no_trade:
                reason = "; ".join(str(item) for item in scan.no_trade_reasons) or "no trade"
                exc = NoTradeDecision(
                    reason, stage="STRATEGY_EVALUATED", symbol=symbol, run_id=run_id,
                )
                preflight_results[symbol] = self._no_trade_result(
                    run_id, symbol, "STRATEGY_EVALUATED", exc,
                    initial_equity, cost_schedule,
                )
                continue

            signal_candidates = tuple(
                c for c in scan.selected
                if getattr(c, "status", None) is CandidateStatus.SELECTED
            )
            if len(signal_candidates) != 1:
                exc = StrategyRejectionError(
                    f"expected exactly one SELECTED candidate, got {len(signal_candidates)}",
                    stage="STRATEGY_EVALUATED", symbol=symbol, run_id=run_id,
                )
                preflight_results[symbol] = self._failed_result(
                    run_id, symbol, exc.stage, symbol, exc,
                    initial_equity, cost_schedule,
                )
                continue

            signal = build_signal(signal_candidates[0])
            bars = forward_quote_bars(engine, signal.symbol, signal.evaluation_time)
            if not bars:
                exc = SimulationRejectionError(
                    "NO_FORWARD_DATA: no completed M1 bars at/after evaluation time",
                    stage="APPROVED_FOR_RESEARCH_SIMULATION",
                    symbol=symbol, run_id=run_id,
                )
                preflight_results[symbol] = self._failed_result(
                    run_id, symbol, exc.stage, symbol, exc,
                    initial_equity, cost_schedule,
                )
                continue

            try:
                meta_map = self._metadata_by_symbol(engine, signal, run_id)
                portfolio_metadata[signal.symbol] = meta_map[signal.symbol]
            except PipelineError as exc:
                preflight_results[symbol] = self._failed_result(
                    run_id, symbol, exc.stage, symbol, exc,
                    initial_equity, cost_schedule,
                )
                continue

            per_symbol[symbol] = (signal, scan, snapshot)
            portfolio_signals.append(signal)
            portfolio_bars[signal.symbol] = bars

        if not portfolio_signals:
            return tuple(preflight_results[symbol] for symbol in symbol_times)

        # The simulator owns the one sequential risk/equity/position ledger.
        # It materializes each explicitly synthetic research approval only after
        # the signal survives the engine's portfolio gates, using the exact
        # entry timestamp and engine-computed equity. No shadow trade resolver
        # or second risk-state implementation is maintained here.
        def issue_research_approval(signal, entry_time, entry_equity):
            approval = self._build_approval(
                signal, entry_equity, run_id, approved_at=entry_time,
            )
            # Only genuine approvals enter the result-construction registry.
            # Invalid factory returns are still passed to the simulator so it can
            # reject them, but cannot masquerade as an approval in audit output.
            if isinstance(approval, RiskApproval):
                portfolio_approvals[signal.signal_id] = approval
            return approval

        # Single shared simulation run: one risk ledger across all symbols.
        sim_result = self.simulation_engine.run(
            signals=tuple(portfolio_signals),
            bars_by_symbol=portfolio_bars,
            metadata_by_symbol=portfolio_metadata,
            approvals={},
            initial_equity=initial_equity,
            cost_schedule=cost_schedule,
            approval_factory=issue_research_approval,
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
                # Return the exact pre-simulation outcome recorded above
                # (NO_TRADE, DATA_REJECTED, STRATEGY_EVALUATED, or
                # SIMULATION_REJECTED) instead of inventing a generic failure.
                results.append(preflight_results[symbol])
                continue
            signal, scan, snapshot = entry
            evaluation_time = symbol_times[symbol]
            trades = tuple(trades_by_signal.get(signal.signal_id, ()))
            rejections = tuple(rejections_by_signal.get(signal.signal_id, ()))
            approval = portfolio_approvals.get(signal.signal_id)

            # Generate report from shared simulation result (common for all symbols).
            reporting_status = "OK"
            report_payload: Optional[dict] = None
            try:
                report_payload = summarize(sim_result, label=REPORTING_LABEL)
            except Exception as exc:
                reporting_status = f"REPORTING_FAILURE: {type(exc).__name__}: {exc}"

            if trades and approval is not None:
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
                rejection_reasons = tuple(
                    f"{getattr(r, 'reason', 'UNKNOWN')}:{getattr(r, 'detail', '')}"
                    for r in rejections
                )
                code = rejections[0].reason if isinstance(rejections[0].reason, RejectionCode) else None
                state = self._simulation_rejection_state(code)
                candidate_ids = tuple(
                    getattr(candidate, "candidate_id", "") for candidate in scan.candidates
                )
                snapshot_identity = (
                    f"{snapshot.symbol}@{snapshot.snapshot_timestamp.isoformat()}"
                )
                approval_id = approval.signal_id if approval is not None else None
                approval_origin = approval.origin.value if approval is not None else None
                result_digest = _digest({
                    "run_id": run_id,
                    "symbol": symbol,
                    "evaluation_time": require_utc(evaluation_time).isoformat(),
                    "snapshot_identity": snapshot_identity,
                    "candidate_ids": candidate_ids,
                    "signal_id": signal.signal_id,
                    "approval_id": approval_id,
                    "approval_origin": approval_origin,
                    "rejection_reasons": rejection_reasons,
                    "simulation_digest": sim_result.digest(),
                })
                results.append(PipelineResult(
                    run_id=run_id, run_mode=self.config.execution_mode.name,
                    symbol=symbol, evaluation_time=evaluation_time, state=state,
                    market_data_status="VALID",
                    snapshot_identity=snapshot_identity,
                    snapshot_quality=getattr(getattr(snapshot, "quality", None), "state", None),
                    strategy_result=scan,
                    candidate_ids=candidate_ids,
                    signal_ids=(signal.signal_id,),
                    approval_ids=(approval.signal_id,) if approval is not None else (),
                    approval_origin=approval_origin,
                    simulation_result=sim_result,
                    trade_outcomes=(),
                    rejection_reasons=rejection_reasons,
                    data_provenance=tuple(getattr(snapshot, "source_provenance", ()) or ()),
                    strategy_version=getattr(signal, "strategy_version", ""),
                    simulation_config_version=getattr(sim_result.config, "config_version", ""),
                    metadata_version=getattr(signal, "metadata_version", None),
                    reporting_status=reporting_status,
                    report=report_payload,
                    result_digest=result_digest,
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
        *,
        approved_at: Optional[datetime] = None,
    ) -> RiskApproval:
        """Issue a labelled synthetic approval at its declared issue instant.

        Single-symbol research uses the signal evaluation instant. Portfolio
        research supplies the actual simulated entry instant so SIM-05 checks
        the exact equity snapshot owned by the sequential simulation ledger.
        """
        issue_time = approved_at or signal.evaluation_time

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
            metadata = self._metadata_by_symbol(
                self.market_data_engine, signal, run_id,
            )[signal.symbol]
            account_currency = metadata.account_currency or metadata.profit_currency
            return build_research_approval(
                signal=signal,
                decision=decision,
                volume=metadata.volume_min,
                equity=equity,
                account_currency=account_currency,
                approved_at=issue_time,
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

    @staticmethod
    def _simulation_rejection_state(code) -> PipelineState:
        """Map a simulator rejection to the pipeline lifecycle state."""
        if code in (
            RejectionCode.POSITION_ALREADY_OPEN,
            RejectionCode.DAILY_TRADE_LIMIT,
            RejectionCode.DAILY_DRAWDOWN_LOCK,
            RejectionCode.LOSS_STREAK_COOLDOWN,
        ):
            return PipelineState.STRATEGY_EVALUATED
        if code in (
            RejectionCode.RISK_APPROVAL_UNAVAILABLE,
            RejectionCode.RISK_APPROVAL_MISMATCH,
            RejectionCode.STALE_RISK_APPROVAL,
            RejectionCode.RISK_APPROVAL_EQUITY_MISMATCH,
            RejectionCode.RISK_EXCEEDS_LIMIT,
            RejectionCode.RISK_REJECTED,
        ):
            return PipelineState.APPROVAL_REJECTED
        return PipelineState.SIMULATION_REJECTED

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

        outcome_state = (
            PipelineState.SIMULATION_COMPLETED if trades
            else self._simulation_rejection_state(
                sim_result.rejections[0].reason if sim_result.rejections
                else None
            )
        )

        return PipelineResult(
            run_id=run_id,
            run_mode=self.config.execution_mode.name,
            symbol=symbol,
            evaluation_time=evaluation_time,
            state=outcome_state,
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
