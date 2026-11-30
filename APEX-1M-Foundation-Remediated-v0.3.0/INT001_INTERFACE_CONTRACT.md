# INT-001 Interface Contract

**Work Order:** INT-001  
**Branch:** `feature/int001-shadow-pipeline`  
**Baseline SHA:** `344ee02` (from `feature/market-data-engine-v1.0.0`)  
**Phase:** 1 — Interface contract (INT-001 §15)

This document records the exact input/output contracts of every component the orchestration layer consumes, the conversions the orchestrator performs, and the identity/error propagation rules. No component API is altered for convenience; mismatches are resolved in the orchestration layer.

---

## 1. Component Input/Output Contracts

### 1.1 Market Data Engine — snapshot acquisition

**Callable:** `MarketDataEngine.snapshot_at_replay_time(symbol, replay_time)`  
**Module:** `app.market_data.engine`  
**Input:** `symbol: str` (exact, case-sensitive, from configured set), `replay_time: datetime` (aware UTC)  
**Output:** `MarketSnapshot` (immutable)

Critical fields consumed downstream:
- `symbol`, `timeframe`
- `snapshot_timestamp` (UTC) → becomes evaluation time
- `quality: DataQuality` with `state: QualityState` (must be `HEALTHY`) and `reasons`
- `strategy_eligible: bool`
- `spread: SpreadMetrics`
- `metadata_version: str`
- `observation_metadata_version: str`
- `source_provenance: tuple[str, ...]`
- `m1: MarketCandle`, `m5: MarketCandle` (the anchor candles)

**Rejection conditions (downstream orchestrator must reject before Strategy):**
- `quality.state != QualityState.HEALTHY`
- `strategy_eligible is False`
- missing M1 or M5 candle
- M1/M5 `status != CandleStatus.COMPLETE`
- `snapshot_timestamp` not UTC or future-dated relative to replay bounds
- metadata version mismatch with the registered `SymbolMetadata`
- spread unhealthy / unavailable

**Callable:** `HistoricalReplay(engine, start, end, symbols=None)` → `advance()`, `step()`, `progress()`  
**Module:** `app.market_data.engine`  
Replay uses explicit virtual time; no wall clock. Bounds inclusive; strict source order by default.

### 1.2 Strategy Engine — signal generation

**Callable:** `StrategyEngine.evaluate_symbol(snapshot, m1_series, m5_series)`  
**Module:** `app.strategy.engine`  
**Input:**
- `snapshot: MarketSnapshot` (must be `strategy_eligible`, quality HEALTHY)
- `m1_series: MarketSeries` — completed M1 candles for the symbol, anchored to `snapshot.m1` (every identity field equal)
- `m5_series: MarketSeries` — completed M5 candles, anchored to `snapshot.m5`

**Output:** `ScanResult` containing:
- `candidates: tuple[Candidate, ...]`
- `signals: tuple[StrategySignal, ...]` (at most one SELECTED per portfolio instant)
- `no_trade` results with `RejectionReason`

`StrategySignal` critical fields:
- `signal_id` (SHA-256 digest)
- `symbol`, `direction` (`Direction.BUY`/`SELL`)
- `evaluation_time` (== `snapshot.snapshot_timestamp`, UTC)
- `source_snapshot_timestamp`, `source_snapshot_quality` (must be `HEALTHY`)
- `entry_price`, `stop_loss`, `take_profit` (Decimal; `stop < entry < target` BUY / `target < entry < stop` SELL)
- `metadata_version`, `config_version` (`apex-strategy-config-1.0.1`), `strategy_version` (`1.0.1`)
- `regime`, `grade` (A/B for SELECTED), `status` (`SELECTED`)
- `decision_trace`

**Contract rules:**
- Caller-supplied indicators/regime/profile/metadata are **ignored** — canonical construction only (`STRATEGY_API_INTEGRATION.md` §2)
- `validate_signal(signal, ...)` reports `METADATA_VERSION_MISMATCH`, non-UTC timestamps, symbol/profile mismatch, missing identity
- No-trade is a valid result; never converted to a signal

### 1.3 Synthetic Research Approval — approval issuance

**Callable:** `RiskApproval(...)` constructor (frozen, validated)  
**Module:** `app.simulation.models`  
**Input (orchestrator supplies):**
- `signal_id: str` — must equal `signal.signal_id`
- `decision: RiskDecision` — already issued; `decision.intent_id` must equal `signal.signal_id`; `decision.approved is True`; `0 < decision.risk_percent <= 0.5`
- `volume: Decimal` (positive)
- `equity: Decimal` — simulator-basis equity the issuer saw; must equal `initial_equity + realised P&L of trades closed at or before approved_at`, and equal equity at entry
- `account_currency: str`
- `source: str` — identifies the policy (e.g. `SYNTHETIC_RESEARCH_POLICY`)
- `approved_at: datetime` (UTC) — `<= entry bar start`, age ≤ 15 minutes
- `origin: ApprovalOrigin` — **must be `ApprovalOrigin.RESEARCH_SYNTHETIC`** for INT-001; `OPERATIONAL_FOUNDATION` forbidden unless independently authorized Foundation decision exists (out of scope)

**Enforced by Simulation:**
- `signal.signal_id == approval.signal_id == decision.intent_id` else `RISK_APPROVAL_MISMATCH`
- intent not already spent on an entry else `RISK_APPROVAL_MISMATCH`
- `decision.approved is True` else `RISK_REJECTED`
- approval age ≤ 15 min else `STALE_RISK_APPROVAL`
- `0 < risk_percent <= 0.5` else `RISK_EXCEEDS_LIMIT`
- `approval.equity == equity at entry` else `RISK_APPROVAL_EQUITY_MISMATCH`
- `approval.account_currency == symbol account currency` else `RISK_APPROVAL_MISMATCH`

### 1.4 Trade Simulation Engine — simulation execution

**Callable:** `TradeSimulationEngine(SimulationConfig()).run(signals, bars_by_symbol, metadata_by_symbol, approvals, initial_equity=, cost_schedule=)`  
**Module:** `app.simulation.engine`  
**Input:**
- `signals: Sequence[StrategySignal]` — only `status == SELECTED`, grade A/B, `strategy_version == "1.0.1"`, `config_version == "apex-strategy-config-1.0.1"`, `metadata_version` matches supplied `SymbolMetadata.version`
- `bars_by_symbol: Mapping[str, Sequence[QuoteBar]]` — completed M1 bars (`QuoteBar.from_mid_candle`), one price basis per symbol, sorted/unique/non-overlapping, UTC, exactly 60s
- `metadata_by_symbol: Mapping[str, SymbolMetadata]` — validated broker metadata; nothing invented
- `approvals: Mapping[signal_id, RiskApproval]`
- `initial_equity: Decimal`
- `cost_schedule: CostSchedule` — observed spread; commission/swap/slippage `None` = UNAVAILABLE (never zero)

**Output:** `SimulationResult` (immutable)
- `signals_received`, `trades: tuple[SimulatedTrade, ...]`, `rejections: tuple[SignalRejection, ...]`, `events: tuple[SimulationEvent, ...]`
- `initial_equity`, `final_equity`, `config`, `cost_schedule`
- `.digest()` — stable SHA-256 over trades/rejections/events

`SimulatedTrade` carries `approval_source`, `approval_intent_id`, `approval_origin`, `strategy_version`, `config_version`, `metadata_version`, `source_snapshot_quality` for traceability.

**Rejection codes:** see `RejectionCode` (INVALID_SIGNAL, DUPLICATE_SIGNAL, UNSUPPORTED_VERSION, STALE_SIGNAL, UNKNOWN_SYMBOL, METADATA_MISMATCH, NO_FORWARD_DATA, INVALID_MARKET_DATA, RISK_APPROVAL_*, RISK_REJECTED, RISK_EXCEEDS_LIMIT, MIN_LOT_OVERFLOW, INVALID_VOLUME, METADATA_INCOMPLETE, SPREAD_UNAVAILABLE, SPREAD_GUARD_FAILED, RR_BELOW_MINIMUM, POSITION_ALREADY_OPEN, DAILY_TRADE_LIMIT, DAILY_DRAWDOWN_LOCK, LOSS_STREAK_COOLDOWN, SIGNAL_EXPIRED).

**Forbidden:** `FoundationRiskGate` (disabled, raises `OperationalRiskGateForbidden`); simulator never imports `app.risk_engine` or `app.db`.

### 1.5 Simulation Reporting

**Callable:** `simulation.reporting.summarize(result, label)` / `render_markdown` / `write_json`  
**Module:** `app.simulation.reporting`  
**Input:** `SimulationResult`, `label: str` (e.g. `"SYNTHETIC / HYPOTHETICAL"`)  
**Output:** `Dict[str, object]` / markdown string / JSON file. Includes run summary, performance tiers (gross / spread-adjusted / fully-adjusted), rejection reasons, by-symbol/by-strategy/by-regime/by-grade, cost sensitivity, result digest. All performance labeled synthetic/research.

---

## 2. Orchestration Layer Contracts (new, `app/pipeline/`)

### 2.1 PipelineOrchestrator

**Constructor:** `PipelineOrchestrator(market_data_engine, strategy_engine, simulation_engine, config, clock)`  
All dependencies injected explicitly; no hidden global state; no implicit DB selection.

**Method:** `run(symbol, replay_bounds, initial_equity, cost_schedule) -> PipelineResult`  
Processes one symbol end-to-end:
1. Acquire validated `MarketSnapshot` via replay/live at each evaluation instant
2. Reject invalid/unhealthy snapshot before Strategy (record rejection reason, preserve source/failure info)
3. Call `StrategyEngine.evaluate_symbol(...)`
4. For SELECTED signal: build `RiskApproval` (RESEARCH_SYNTHETIC) with identity/equity matching
5. Submit to `TradeSimulationEngine.run(...)`
6. Collect `SimulationResult`, map to pipeline states, return `PipelineResult`

Multi-symbol: `run_multi(symbols, ...)` → per-symbol `PipelineResult`; one symbol's failure does not corrupt another (§11).

### 2.2 PipelineResult (immutable typed model)

Fields: `run_id`, `run_mode` (`SHADOW_SIM`), `symbol`, `evaluation_timestamp`, `market_data_status`, `snapshot_identity`, `snapshot_quality`, `strategy_result`, `candidate_ids`, `signal_ids`, `approval_ids`, `approval_origin`, `simulation_result`, `trade_outcomes`, `rejection_reasons`, `data_provenance`, `strategy_version`, `simulation_config_version`, `reporting_status`, `pipeline_state` (see §2.4).

### 2.3 Pipeline errors (typed)

Distinct error kinds (no broad silent catches):
1. `InvalidInputError`
2. `MarketDataRejectionError` (stage, reason, symbol, run id, source preserved)
3. `StrategyRejectionError`
4. `NoTradeDecision` (valid outcome, not an error — reported as pipeline state)
5. `SyntheticApprovalRejectionError`
6. `SimulationRejectionError`
7. `PersistenceFailureError`
8. `ReportingFailureError`
9. `InternalError` (programming defect, not converted to no-trade)

Every failure: preserve original cause, record stage + symbol + run identity, fail closed for trade-eligibility uncertainty, no downstream submission after upstream failure.

### 2.4 Pipeline states (§9.2)
`RECEIVED`, `DATA_VALIDATED`, `DATA_REJECTED`, `STRATEGY_EVALUATED`, `NO_TRADE`, `SIGNAL_GENERATED`, `APPROVAL_REJECTED`, `APPROVED_FOR_RESEARCH_SIMULATION`, `SIMULATION_COMPLETED`, `SIMULATION_REJECTED`, `OUTCOME_RECORDED`, `FAILED`.

These are **integration states only** — they do not change existing component enums.

---

## 3. Identity and Provenance Propagation

```
Source Data
    ↓ (symbol, timestamp, source_provenance)
Market Snapshot  → snapshot_timestamp, source_provenance, metadata_version
    ↓
Strategy Candidate → candidate_id (SHA-256 of identity fields)
    ↓
Strategy Signal    → signal_id, source_snapshot_timestamp, source_snapshot_quality, metadata_version, config_version, strategy_version, decision_trace
    ↓
Synthetic Approval → approval.signal_id == signal.signal_id; decision.intent_id == signal.signal_id; origin=RESEARCH_SYNTHETIC; source=SYNTHETIC_RESEARCH_POLICY
    ↓
Simulation Trade   → trade_id, signal_id, candidate_id, approval_source, approval_intent_id, approval_origin, strategy_version, config_version, metadata_version, source_snapshot_quality
    ↓
Report             → result_digest, trade rows with full identity chain
```

Every downstream object references its upstream identity. The report contains no unlinked simulated trades. `SimulationResult.digest()` provides a stable run identity.

---

## 4. Execution-Mode Enforcement (code path, §14.2)

- `PipelineConfig.execution_mode` must be `ExecutionMode.SHADOW_SIM` (`app.config.ExecutionMode.SHADOW_SIM`)
- Any other mode (`LIVE`, `LIVE_BLOCKED`, unsupported) → `InvalidInputError` raised at construction/run time; **no fallback to another mode**
- Enforced in the orchestrator code path, not a UI label

---

## 5. Determinism Contract (§10)

Given identical inputs (market-data files, config, metadata versions, strategy config, approval policy, simulation config, replay bounds), the pipeline must produce identical snapshot IDs, candidate IDs, signal IDs, approval IDs, trade decisions, outcomes, rejection codes, and report content (excluding explicitly documented nondeterministic metadata). No `datetime.now()` in replay/decision paths.

---

## 6. Safety Boundaries (enforced + auditable)

- No `app.risk_engine` / `app.db` import in `app/pipeline/` or `app/simulation/`
- No broker/MT5/XM/network/order-submission code
- No new database tables; Foundation schema untouched
- `OPERATIONAL_FOUNDATION` approvals not issued by the orchestrator
- Static safety audit verifies the above by inspecting the actual source tree

This contract is the basis for Phase 2 design and Phase 3 implementation. No component API changes are required.


---

## 7. Current implementation ownership correction — R4/R6

The original §4 sequence describes the initial contract and is retained as historical design context. The current implementation does not pre-issue portfolio approvals in the orchestrator.

For `run_portfolio()`, `TradeSimulationEngine.run()` owns sequential position/equity/risk state and calls the orchestrator-supplied research approval factory only after its portfolio gates. The factory receives the exact entry time and engine-computed equity. The engine validates the returned approval's type, research-only origin, identity, freshness and equity basis.

The orchestrator must preserve one terminal `PipelineResult` per requested symbol. A valid strategy no-trade outcome remains `NO_TRADE`; invalid market data remains `DATA_REJECTED`; strategy and simulation rejections retain their corresponding states. A simulation is `SIMULATION_COMPLETED` only when at least one trade was actually created for that symbol. See `INT001_REMEDIATION_ROUND6_REPORT.md`.

SHADOW_SIM-only and offline boundaries remain mandatory. This contract does not authorize operational risk approvals, broker connectivity or live execution.
