# INT-001 Preimplementation Audit

**Work Order:** INT-001 — End-to-End Product Integration: Market Data → Strategy → Risk Boundary → Shadow Simulation → Evidence & Reporting  
**Branch:** `feature/int001-shadow-pipeline`  
**Baseline branch:** `feature/market-data-engine-v1.0.0`  
**Baseline SHA:** `344ee02ed11e9af78d8c8e1b58f5c7d855cfce44`  
**Execution mode:** SHADOW_SIM only  
**Working tree:** clean at baseline  
**Repository:** `AkshayBorale/Apex_1_trading_bot` (path: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0`)

This audit is the Phase 0 deliverable (INT-001 §15, §3.3). No implementation code exists yet. It records the baseline, the component contracts, the missing integration points, and the proposed minimal architecture before any source changes are made.

---

## 1. Exact Git Baseline

| Item | Value |
|---|---|
| Repository | `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot` |
| Baseline branch | `feature/int001-shadow-pipeline` (created from `feature/market-data-engine-v1.0.0`) |
| Baseline SHA | `344ee02ed11e9af78d8c8e1b58f5c7d855cfce44` |
| Working tree | clean |
| Remote tracking | `origin/feature/market-data-engine-v1.0.0` matches local |
| Protected files unchanged | `app/db.py`, `app/risk_engine.py`, `app/config.py`, `app/models.py`, `app/symbol_validator.py`, existing `app/market_data`, `app/strategy`, `app/simulation` |

No existing `feature/int001-shadow-pipeline` branch existed before creation. No force-push, no history rewrite, no merge.

---

## 2. Component Inventory

All components live under `APEX-1M-Foundation-Remediated-v0.3.0/app/`. The Evidence Interface (`evidence_interface/`) lives under `design/evidence-interface-v1.0.1/` and is a separate design package; it is not part of the `app/` runtime product.

### 2.1 Market Data Engine (`app/market_data/`)

| File | Purpose |
|---|---|
| `engine.py` | `MarketDataEngine`, `HistoricalReplay`, `Clock`, `SystemClock`, `ReplayClock`; snapshot evaluation at live or replay time |
| `models.py` | `MarketTick`, `MarketCandle`, `SymbolMetadata`, `DataQuality`, `QualityState`, `SpreadMetrics`, `MarketSnapshot`, `MarketMode`, `CandleStatus` |
| `providers.py` | `CSVMarketDataProvider`, `SyntheticMarketDataProvider`, `FutureXMDemoProvider`, `MarketDataProvider` |
| `repository.py` | `MarketDataRepository` — persists versioned `SymbolMetadata` on caller-owned SQLite connection; creates Market Data-owned tables only |
| `validation.py` | `validate_candle_interval`, `validate_observation_timestamp` |
| `clock.py` | `Clock`, `SystemClock`, `ReplayClock`, `require_utc` |
| `config.py` | `MarketDataConfig` — frozen; symbols, freshness, gap, skew, retention, price basis, spread thresholds, `require_m5` |

### 2.2 Strategy Engine (`app/strategy/`)

| File | Purpose |
|---|---|
| `engine.py` | `StrategyEngine` — `evaluate_context`, `evaluate_symbol`, `evaluate_engine_snapshot`, `evaluate_market`; returns `ScanResult`/`MarketScanResult` |
| `models.py` | `Candidate`, `StrategySignal`, `StrategyContext`, `MarketSeries`, `DecisionTrace`, `Evidence`, `IndicatorSnapshot`, `RegimeAssessment`, `ScanResult`, etc. |
| `config.py` | `StrategyConfig`, `SymbolProfile`, `ScoringWeights`, `CONFIG_VERSION`, `STRATEGY_VERSION`, `CAPITAL_PROTECTION`, `default_config` |
| `market_adapter.py` | `MarketDataHistoryProvider`, `StrategyContext` builder — read-only, validates M1/M5 anchor identity |
| `history_provider.py` | isolated completed-candle access boundary |
| `costs.py`, `enums.py`, `replay.py` + `indicators/`, `regime/`, `strategies/`, `opportunity/`, `filters/`, `signals/`, `diagnostics/`, `evaluation/` |

### 2.3 Trade Simulation Engine (`app/simulation/`)

| File | Purpose |
|---|---|
| `engine.py` | `TradeSimulationEngine` — `run(signals, bars_by_symbol, metadata_by_symbol, approvals, initial_equity, cost_schedule)` → `SimulationResult` |
| `models.py` | `QuoteBar`, `Ohlc`, `CostSchedule`, `RiskApproval`, `SimulationConfig`, `SimulationEvent`, `SimulatedTrade`, `SimulationResult` |
| `costs.py` | `gross_pnl`, `spread_price`, `conservative_exit_spread`, `compute_costs`, `contract_unit_value`, `stress_r` |
| `risk.py` | `FoundationRiskGate` (disabled, raises `OperationalRiskGateForbidden`), `approval_from_decision`, `approval_identity_problem` |
| `reporting.py` | `summarize`, `write_json`, `render_markdown` |
| `enums.py` | `ApprovalOrigin`, `DataBasis`, `CostStatus`, `CostTier`, `EventType`, `PriceBasis`, `RejectionCode`, `TradeResult` |

### 2.4 Foundation (protected — do not modify)

| File | Purpose |
|---|---|
| `app/config.py` | `ExecutionMode` (`SHADOW_SIM`, `LIVE_BLOCKED`), `RiskLimits` (0.5% risk/trade, 2.0% daily DD, 1 concurrent position, 5 trades/day, 3-loss breaker, 30-min cooldown, 20% spread/stop guard), `RISK_LIMITS` |
| `app/models.py` | `SymbolSpec`, `InstrumentSnapshot`, `TradeProposal`, `RiskDecision`, `DealPnLComponents`, `ApexPosition`, `ForeignPosition`, `AccountSnapshot` |
| `app/db.py` | `ApexDB` (SQLite WAL), schema v8, `daily_risk_state`, `order_intents`, `trades`, `broker_audit_log`, `position_reservations`, `logical_trade_outcomes`, etc. |
| `app/risk_engine.py` | `evaluate_risk_proposal` — operational approval gate; persists audit rows and reserves operational position slot |
| `app/symbol_validator.py` | `validate_symbol_properties` — fail-closed broker metadata validation |

---

## 3. Existing API Inventory

### Market Data — public surface (`app.market_data.__init__`)
`MarketDataEngine.snapshot_live(symbol)`, `snapshot_at_replay_time(symbol, replay_time)`, `quality_live`, `quality_at_replay_time`, `spread_live`, `spread_at_replay_time`, `complete_live_candles`, `complete_replay_candles`; `HistoricalReplay(advance, step, progress)`; `CSVMarketDataProvider`, `SyntheticMarketDataProvider`; `MarketDataRepository`; `validate_candle_interval`, `validate_observation_timestamp`; `Clock`/`SystemClock`/`ReplayClock`.

### Strategy — public surface (`app.strategy.__init__`)
`StrategyEngine()` with:
- `evaluate_context(ctx)` → `ScanResult` (tests/tooling; does NOT trust caller indicators/regime/profile/metadata)
- `evaluate_symbol(snapshot, m1_series, m5_series)` → `ScanResult`
- `evaluate_engine_snapshot(market_engine, snapshot)` → `ScanResult`
- `evaluate_market({symbol: (snapshot, m1, m5)})` → `MarketScanResult(results, selected, signals, no_trade)`
`build_signal(snapshot, ...)`, `validate_signal(signal, ...)`; `ScanResult`/`MarketScanResult` contain `candidates`, `signals`, `no_trade` results with reasons.

### Simulation — public surface (`app.simulation.__init__`)
`TradeSimulationEngine(SimulationConfig()).run(signals, bars_by_symbol, metadata_by_symbol, approvals, initial_equity=..., cost_schedule=...)` → `SimulationResult` (immutable; `.digest()` stable SHA-256).
`RiskApproval(signal_id, decision, volume, equity, account_currency, source, approved_at, origin=ApprovalOrigin)` — origin required; `RESEARCH_SYNTHETIC` or `OPERATIONAL_FOUNDATION`.

### Foundation — public surface
`evaluate_risk_proposal(proposal, account_equity, current_spread, apex_positions, foreign_positions, account_margin_mode, db_path, ...)` → `RiskDecision`. **Protected; must not be called from the orchestration layer or simulator.**

---

## 4. Actual Data Models and Important Fields

### Market Snapshot (`MarketSnapshot`, app/market_data/models.py)
- `symbol`, `timeframe`, `snapshot_timestamp` (UTC), `quality` (`DataQuality`/`QualityState`), `strategy_eligible` (bool), `spread` (`SpreadMetrics`), `metadata_version`, `observation_metadata_version`, `source_provenance`, `mode`, `m1`/`m5` candle identities.

### Market Candle (`MarketCandle`)
- `symbol`, `timeframe` (`M1`/`M5`), `start_time`, `end_time`, `open`/`high`/`low`/`close` (`Decimal`), `volume`, `status` (`CandleStatus.COMPLETE` required), `price_basis`, `source`, `source_provenance`.

### Symbol Metadata (`SymbolMetadata`)
- `tick_size`, `digits`, `contract_size`, `version`, `validate_price(...)`, contract/tick economics.

### Strategy Signal (`StrategySignal`, app/strategy/models.py)
- `signal_id`, `symbol`, `direction`, `evaluation_time` (== `source_snapshot_timestamp`), `source_snapshot_timestamp`, `source_snapshot_quality` (`HEALTHY`), `entry_price`, `stop_loss`, `take_profit`, `metadata_version`, `config_version` (`apex-strategy-config-1.0.1`), `strategy_version` (`1.0.1`), `regime`, `grade`, `status` (`SELECTED`), `decision_trace`.

### Simulation Trade (`SimulatedTrade`, app/simulation/models.py)
- `trade_id`, `signal_id`, `candidate_id`, `symbol`, `direction`, `entry_time`, `signal_evaluation_time`, `entry_price`, `stop_loss`, `take_profit`, `volume`, `gross_pnl`, `spread_cost`, `spread_adjusted_pnl`, `commission_cost`, `swap_cost`, `slippage_cost`, `fully_adjusted_pnl`, `net_pnl`, `result` (`TradeResult`), `data_basis`, `approximate`, `approval_source`, `approval_intent_id`, `approval_origin`, `strategy_version`, `config_version`, `metadata_version`, `source_snapshot_quality`.

### Risk Approval (`RiskApproval`, app/simulation/models.py)
- `signal_id`, `decision` (`RiskDecision`), `volume`, `equity`, `account_currency`, `source`, `approved_at`, `origin` (`ApprovalOrigin.RESEARCH_SYNTHETIC` for INT-001).

---

## 5. Timestamp Conventions

- All timestamps are **aware UTC `datetime`** values, enforced by `require_utc(...)` (rejects naive, non-UTC, or future-dated).
- `QuoteBar` bars must be exactly **M1** (60 seconds), `end - start == timedelta(minutes=1)`.
- Strategy requires `signal.evaluation_time == signal.source_snapshot_timestamp`.
- Simulation: approval must be `<= entry bar start` and age ≤ 15 minutes (`max_approval_age_minutes`); equity at approval time == equity at entry.
- Replay uses explicit replay time; **no wall-clock substitution** in replay (no `datetime.now()` in decision paths).
- `TradeResult.resolved` excludes `OPEN` and `DATA_GAP`.
- No broker calendar offline; UTC calendar day used for daily limits (disclosed limitation in `SIMULATION_LIMITATIONS.md` #7).

---

## 6. Symbol and Metadata Conventions

- Supported base currencies: `XAU`, `BTC`, `ETH` (from `symbol_validator.SUPPORTED_BASE_CURRENCIES`).
- Symbols are exact, case-sensitive strings; no trimming/uppercasing/normalization in `MarketDataConfig`.
- `validate_symbol_properties` requires explicit broker properties: `symbol`, `base_currency`, `contract_size`, `tick_size`, `tick_value`, `point`, `volume_min`, `volume_step`, `volume_max`, `stops_level`, `trade_mode` (`FULL`), `currency_profit` (== `account_currency`).
- `SymbolMetadata.tick_size`/`digits` validate price alignment; `validate_price` per instrument.
- No broker symbol suffixes or contract economics assumed; unsupported symbols rejected independently.
- INT-001 intended instruments: `XAUUSD`, `BTCUSD`, `ETHUSD` — but actual support must be established from configured metadata, not assumed.

---

## 7. Persistence Ownership

| Owner | Persists | Database |
|---|---|---|
| Market Data repository | versioned `SymbolMetadata` | Market Data-owned tables on caller-owned `ApexDB` connection (no schema-version change to core) |
| Foundation (`app/db.py`) | `daily_risk_state`, `order_intents`, `trades`, `position_reservations`, `broker_audit_log`, etc. | operational Foundation DB (schema v8) — **protected; Simulation must not write here** |
| Strategy | none (immutable dataclasses returned) | external repository may persist using `candidate_id`/`signal_id` as idempotency key (not in scope) |
| Simulation | none (in-memory, no persistence) | restart = fresh engine over identical inputs |

INT-001 must **not** create a new database, new tables, or cross-database transactions (§13, §10.3).

---

## 8. Existing Error and Rejection Models

### Simulation rejection codes (`RejectionCode`, app/simulation/enums.py)
`INVALID_SIGNAL`, `DUPLICATE_SIGNAL`, `UNSUPPORTED_VERSION`, `STALE_SIGNAL`, `UNKNOWN_SYMBOL`, `METADATA_MISMATCH`, `NO_FORWARD_DATA`, `INVALID_MARKET_DATA`, `RISK_APPROVAL_UNAVAILABLE`, `RISK_APPROVAL_MISMATCH`, `RISK_APPROVAL_EQUITY_MISMATCH`, `RISK_REJECTED`, `STALE_RISK_APPROVAL`, `RISK_EXCEEDS_LIMIT`, `MIN_LOT_OVERFLOW`, `INVALID_VOLUME`, `METADATA_INCOMPLETE`, `SPREAD_UNAVAILABLE`, `SPREAD_GUARD_FAILED`, `RR_BELOW_MINIMUM`, `POSITION_ALREADY_OPEN`, `DAILY_TRADE_LIMIT`, `DAILY_DRAWDOWN_LOCK`, `LOSS_STREAK_COOLDOWN`, `SIGNAL_EXPIRED`.

### Market Data rejection
`MarketSnapshot` carries `quality.reasons` / rejections per component; `strategy_eligible` derived from healthy evidence.

### Strategy rejection
`StrategyEvaluation` / `ScanResult` carry `rejection_reasons` per strategy; `NO_TRADE` with structured `RejectionReason`; candidates/signals never thrown away on partial failure.

### Error vs rejection distinction (§8 of SIMULATION_API_INTERFACE.md)
- Construction errors (`ValueError`) — malformed inputs, programmer/data contract failures.
- Signal rejections — recorded in `result.rejections`; run continues.

---

## 9. Existing Integration Code

**None.** There is no `app/pipeline/` package and no orchestration layer connecting Market Data → Strategy → Simulation → Reporting. Each component is standalone with no cross-component consumer implemented (`MARKET_DATA_ARCHITECTURE.md` §1: "No Strategy Engine consumer is implemented in this repository"). This is the gap INT-001 fills.

---

## 10. Missing Integration Points

| Gap | Detail |
|---|---|
| Orchestration service | No service accepts a market-data source, validates snapshots, calls Strategy, applies research approval, submits to Simulation, collects results |
| Research approval policy | No named synthetic research approval policy wiring `ApprovalOrigin.RESEARCH_SYNTHETIC` + `SYNTHETIC_RESEARCH_POLICY` into the flow |
| Approval issuance | No code builds a `RiskApproval` from a `StrategySignal` + synthetic decision with identity matching (`signal_id == decision.intent_id`) |
| Symbol metadata bridging | No code converts `SymbolMetadata` (market data) into the metadata-by-symbol map Simulation requires |
| QuoteBar construction | No code converts completed M1 `MarketCandle` → `QuoteBar` (requires `price_basis == "MID"`, `status == COMPLETE`) |
| Pipeline result model | No typed, immutable pipeline result exposing run ID, symbol, snapshot identity, signal/approval IDs, simulation result, rejection reasons |
| Rejection propagation | No fail-closed path rejecting before Strategy eligibility when market data is invalid/unhealthy |
| Safety-boundary audit | No automated check that Simulation does not import `app.risk_engine` / `app.db` and that no broker dependency was added |

---

## 11. Potential Contract Mismatches

| Mismatch | Resolution |
|---|---|
| Market Data `MarketCandle` → Simulation `QuoteBar` | `QuoteBar.from_mid_candle(candle)` requires `timeframe == "M1"`, `status == COMPLETE`, `price_basis == "MID"`; only M1 completed candles qualify. M5 candles are strategy context only. |
| Strategy signal `metadata_version` vs Simulation `SymbolMetadata.version` | Simulation requires `signal.metadata_version == SymbolMetadata.version`; orchestrator must pass the same metadata version used at decision time. |
| Strategy `config_version` (`apex-strategy-config-1.0.1`) / `strategy_version` (`1.0.1`) | Simulation requires `strategy_version == "1.0.1"` and `config_version == "apex-strategy-config-1.0.1"`; orchestrator must not alter these. |
| Signal grade/status | Simulation requires `status == SELECTED`, grade A/B, source quality `HEALTHY`. Orchestrator only forwards SELECTED signals. |
| `Reward/risk` | Strategy applies `profile.min_reward_risk = 2.0` net-of-spread; Simulation requires RR ≥ 2.0. Consistent; orchestrator must not relax. |
| Approval equity | Simulation requires `approval.equity == equity at approval time == equity at entry`; orchestrator must track running equity and set approval equity accordingly. |
| `APPROVAL_ORIGIN` | INT-001 uses `RESEARCH_SYNTHETIC`; `OPERATIONAL_FOUNDATION` is forbidden unless an independently authorized Foundation decision exists (not in scope). |

No component API needs to be altered for convenience; mismatches are resolved in the orchestration layer by explicit conversion/validation (§15 Phase 1).

---

## 12. Existing Test Coverage

| Suite | Result (baseline `344ee02`) |
|---|---|
| Full application tests (`tests/`) | **740 passed**, 0 failed, 0 skipped (2.34s) |
| Python compilation | 132 files, 0 errors |
| Simulation tests | `tests/simulation/` — determinism, risk, risk identity, daily baseline, pricing, costs, foundation isolation, portfolio, reporting, integration, lifecycle, variable spread, offline |
| Strategy tests | `tests/strategy/` — 35 test files incl. safety boundaries, canonical context, replay determinism, multi-symbol, deduplication |
| Market Data tests | `tests/test_market_data_engine.py` + v101–v104 remediation tests |
| Regression tests | `test_apex_remediation_regressions.py`, `test_v040_remediation_regressions.py`, `test_capital_protection_patch.py`, `test_hmac_key_security.py` |

The Evidence Interface package (`design/evidence-interface-v1.0.1/tests/`) has 310 tests passing on its own branch (`remediation/f7-trusted-clock-boundary`) but is **not** part of this `app/` baseline and is not modified by INT-001.

No existing test skips conceal defects; no pipeline tests exist yet.

---

## 13. Proposed Minimal Integration Architecture

**Package:** `app/pipeline/` (new). Thin orchestration service only — no business logic duplication, no generic framework, no dependency injection.

### Modules (subject to final design in Phase 2)

| Module | Responsibility |
|---|---|
| `orchestrator.py` | `PipelineOrchestrator.run(symbol, market_data_source, replay_bounds, ...)` → `PipelineResult`; coordinates the flow |
| `models.py` | `PipelineResult`, `PipelineState`, `SymbolResult`, immutable typed models |
| `errors.py` | typed pipeline errors (invalid input, market-data rejection, strategy rejection, no-trade, approval rejection, simulation rejection, persistence/reporting failure, internal error) |
| `config.py` | pipeline-level config (execution mode enforcement `SHADOW_SIM`, symbols, timeframes M5/M1, equity, approval policy name) |
| `approval.py` | synthetic research approval issuance: `ApprovalOrigin.RESEARCH_SYNTHETIC`, `SYNTHETIC_RESEARCH_POLICY`, identity/equity matching |

### Dataflow (INT-001 §4.1)
```
Synthetic/Historical Market Data
    │ MarketDataEngine.snapshot_at_replay_time / snapshot_live
    ▼
MarketSnapshot (validated: quality HEALTHY, strategy_eligible, M1+M5 complete)
    │ Data quality validation (existing Market Data mechanisms)
    ▼
StrategyEngine.evaluate_symbol(snapshot, m1_series, m5_series)
    │ SELECTED candidate → StrategySignal (preserve identity/provenance)
    ▼
Synthetic research approval (RESEARCH_SYNTHETIC, SYNTHETIC_RESEARCH_POLICY)
    │ identity: signal_id == decision.intent_id; equity matches
    ▼
TradeSimulationEngine.run(signals, bars, metadata, approvals, equity, cost_schedule)
    │ costs applied exactly once
    ▼
PipelineResult (typed, immutable) → report (existing simulation reporting)
```

### Constraints (non-negotiable)
- `SHADOW_SIM` only; `LIVE` / unsupported mode → explicit refusal, no fallback (§14.2)
- No `app.risk_engine` / `app.db` import from orchestrator or simulation (§7.1)
- No broker/MT5/XM/network/execution code (§14.1)
- No new database tables / no Foundation schema change (§13)
- Deterministic: identical inputs → identical signal/approval/trade IDs, P&L, rejection codes (§10)
- All dependencies explicit; no hidden global mutable state; no implicit wall-clock in replay

---

## 14. Files Expected to Change

### New files (additive — no existing file modified unless noted)
- `app/pipeline/__init__.py`
- `app/pipeline/orchestrator.py`
- `app/pipeline/models.py`
- `app/pipeline/errors.py`
- `app/pipeline/config.py`
- `app/pipeline/approval.py`
- `tests/pipeline/test_pipeline_orchestrator.py` (positive flows)
- `tests/pipeline/test_pipeline_rejection_matrix.py` (INT-001-T02…T35 rejection scenarios)
- `tests/pipeline/test_pipeline_determinism.py` (INT-001-T22)
- `tests/pipeline/test_pipeline_foundation_isolation.py` (INT-001-T26)
- `tests/pipeline/test_pipeline_execution_mode.py` (INT-001-T27, T28)
- `INT001_INTERFACE_CONTRACT.md` (Phase 1 deliverable)
- `INT001_IMPLEMENTATION_DESIGN.md` (Phase 2 deliverable)
- `INT001_IMPLEMENTATION_REPORT.md` (Phase 7)
- `INT001_TEST_REPORT.md` (Phase 7)
- `INT001_STATIC_AUDIT_REPORT.md` (Phase 7)
- `INT001_REPLAY_DETERMINISM_REPORT.md` (Phase 7)
- `INT001_DATABASE_ISOLATION_REPORT.md` (Phase 7)
- `CHANGELOG.md` update

### Files explicitly protected from changes (INT-001 §19.1)
- `app/db.py`
- `app/risk_engine.py`
- `app/config.py` (capital-protection constants)
- `app/models.py`
- `app/symbol_validator.py`
- existing `app/market_data/*`
- existing `app/strategy/*`
- existing `app/simulation/*`
- accepted Evidence Interface code
- historical evidence packages
- baseline EA code
- Magic 1001 behavior

If a component API is insufficient, the deficiency is documented rather than making an unauthorized architectural change (§19.1).

---

## 15. Contract Validation Verdict

The integration path is **technically valid**:

1. Market Data Engine exposes `snapshot_at_replay_time` / `snapshot_live` returning validated `MarketSnapshot` with `strategy_eligible` — the intended future consumer boundary (`MARKET_DATA_ARCHITECTURE.md` §1).
2. Strategy Engine exposes `evaluate_symbol(snapshot, m1_series, m5_series)` returning `ScanResult` with `StrategySignal` — the real public API (`STRATEGY_API_INTEGRATION.md`).
3. Simulation Engine exposes `TradeSimulationEngine.run(...)` accepting `Sequence[StrategySignal]`, `Mapping[str, Sequence[QuoteBar]]`, `Mapping[str, SymbolMetadata]`, `Mapping[signal_id, RiskApproval]` — the real public API (`SIMULATION_API_INTERFACE.md`).
4. `QuoteBar.from_mid_candle(candle)` provides the M1 candle → QuoteBar conversion contract.
5. `RiskApproval` with `ApprovalOrigin.RESEARCH_SYNTHETIC` supports synthetic research approvals; `FoundationRiskGate` is disabled to enforce the boundary (`SIMULATION_RISK_APPROVAL_INTEGRATION.md`).
6. All contract mismatches are resolvable in the orchestration layer without altering component APIs.
7. Safety boundaries (no Foundation risk call, no broker, SHADOW_SIM only) are enforceable in code.

**Phase 0 is complete.** The audit identifies a valid integration path. Proceed to Phase 1 (`INT001_INTERFACE_CONTRACT.md`).
