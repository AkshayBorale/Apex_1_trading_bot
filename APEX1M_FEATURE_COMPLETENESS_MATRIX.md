# APEX-1M Feature Completeness Matrix (Revision 4)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `3ecfd5dc9e23e578695a20d0e4bd8d8527ffc122`).
**Status:** actual repository status as inspected — not assumptions. Each feature classified `Implemented`, `Partially implemented`, `Missing`, or `Blocked`, **and** further classified as `offline` (SHADOW_SIM simulation path) or `operational` (broker-facing Demo/live path).
**Baseline:** Application v0.4.0 offline release candidate; directory name v0.3.0 is historical packaging provenance. Single SQLite DB (schema v8) at `~/apex-1m/state/apex-1m.db`. SHADOW_SIM only.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED. No broker adapter, demo, live, or production execution is implemented or authorized.
**Corrections applied (Revision 4):** offline implementation vs operational implementation distinguished for every agreed feature (FND-10); all agreed features preserved — three assets, hybrid strategies, M5/M1, ML learning, portfolio risk, Demo execution, SL/TP, reconciliation, monitoring, reporting, database evidence, recovery and emergency controls; none removed, simplified, or silently deferred; metadata-model gap documented (FND-08); reservation held for the entire lifetime of an open position — released only after confirmed final close + reconciliation (R4-01); stricter disconnect/reconnect recovery with no blind retry, no automatic resume, stale queued signals expired/discarded (R4-02); detailed rejected/partially-filled mapping with explicit schema/API gaps (R4-03).

---

## Classification legend

| Class | Meaning |
|-------|---------|
| `Implemented` | Present in repository source, exercised by tests, behavior matches the agreed spec. |
| `Partially implemented` | Present but incomplete: placeholder, design-only, caller-supplied trust gaps, or missing broker authentication. |
| `Missing` | Agreed feature has no code in the repository. |
| `Blocked` | Present in code but cannot be safely exercised pending blocker-register evidence/decisions (G1 BLOCKED / Phase 2.3 NOT AUTHORIZED). |

**Deployment lens:** `offline` = exercises within SHADOW_SIM simulation only; `operational` = reaches a broker/terminal (XM Demo MT5) and can transmit or affect orders. No operational path exists today.

---

## 1. Mission-preserved features (must be preserved in any XM Demo architecture)

| # | Agreed feature | Repository location | Status | Lens | Evidence / notes |
|---|----------------|---------------------|--------|------|------------------|
| F-1 | Hybrid trend/breakout/range strategies | `app/strategy/strategies/` (trend_continuation, momentum_continuation, breakout, breakout_retest, range_reversal); `app/strategy/regime/` (trend/breakout/range/volatility detectors) | **Implemented** | offline | Five strategies; regime → strategy eligibility matrix in `app/strategy/config.py`; exercised by tests (test_trend_strategy, test_breakout_strategy, test_range_strategy, test_momentum_strategy, test_breakout_events, test_breakout_retest, test_regime_detection). |
| F-2 | M5 direction and M1 entry | `app/strategy/engine.py` (M5 regime + M1 scan); `app/market_data/engine.py` (M1/M5 candle construction); `app/pipeline/orchestrator.py` | **Implemented** | offline | M1 buckets built from ticks; M5 built from 5 M1 candles; strategy evaluates snapshot at replay time; `forward_quote_bars` supplies M1 bars to simulation. |
| F-3 | All three instruments (XAUUSD, BTCUSD, ETHUSD) | `app/models.py` (TradeProposal asset enum); `app/strategy/config.py` (DEFAULT_PROFILES); `app/market_data/models.py` (SymbolMetadata) | **Implemented** (canonical assets); **Missing** (broker symbol metadata) | offline | Canonical assets XAUUSD/BTCUSD/ETHUSD; per-symbol profiles (XAU: UTC_CALENDAR_DAY VWAP; BTC/ETH: ROLLING_24H). **No broker symbol metadata populated yet** — adapter future work; metadata model gap documented (FND-08): `SymbolMetadata` lacks `point`, `stops_level`, `trade_mode` required by `validate_symbol_properties()`. |
| F-4 | ML prediction and learning pipeline | `app/db.py` (`trade_features` table); `app/simulation/` | **Partially implemented** | offline | `trade_features` table exists for feature vectors (batch job only, `used_in_ml` flag). No ML model, training, holdout, or statistical plan in tree. Blockers B-10, B-12, B-13, B-19 open. Prediction itself is not implemented; strategy is rule-based, not ML-driven. |
| F-5 | Portfolio-level risk management | `app/risk_engine.py`; `app/db.py` (daily_risk_state, position_reservations slot 1); `app/pipeline/orchestrator.py` (`run_portfolio` shared risk ledger) | **Implemented** | offline | Fail-closed 8-level gate: 0.5% risk/trade, 2.0% daily DD (account + APEX-isolated), 1 concurrent position, 5 trades/day, 3-loss cooldown, spread guard ≤0.20, mandatory SL/TP, stops_level, tick-grid alignment, volume grid, atomic position reservation, netting guard (Magic 2002 vs foreign Magic 1001). Portfolio run shares one risk ledger across symbols. |
| F-6 | Automated Demo execution | None — `FutureXMDemoProvider` in `app/market_data/providers.py` raises NotImplementedError | **Missing** | operational | No XM/MT5 adapter, no OrderSend, no demo routing. SHADOW_SIM is the only execution mode (`app/config.py` `LIVE_BLOCKED`). G1 BLOCKED; Phase 2.3 NOT AUTHORIZED. Proposed `DEMO` execution mode is a separate fail-closed mode, not SHADOW_SIM (FND-01), neither implemented nor activated. |
| F-7 | SL/TP management | `app/risk_engine.py` (mandatory positive SL/TP; directional geometry SL<entry<TP; stops_level; tick-grid); `app/simulation/engine.py` (SL/TP resolution, stop-first ambiguity) | **Implemented** (risk side); broker-side execution **Missing** | offline | Every trade requires mandatory broker-side SL and TP; risk engine validates geometry and stop level before reservation. Simulator resolves SL/TP hits. No broker adapter to actually attach SL/TP to a live/demo order (F-6 missing). |
| F-8 | Trade reconciliation | `app/db.py` (`processed_deals`, `logical_trade_outcomes`, `executed_trades`, `record_closed_trade_outcome`, `get_unresolved_logical_trades`, `reconcile_on_restart`) | **Partially implemented** | offline | Ledger supports partial-close aggregation, cross-date closes, completion flag, unresolved-deal blocking. But restart reconciliation authenticates only a caller `reconciliation_reference` string — not broker evidence (blocker B-5). Per R3-02, an ambiguous submission is never blindly retried: the reservation is retained, new entries stop, and reconciliation against an authenticated broker snapshot happens first; absence is never inferred from silence. Reconciliation release of submitted/open claims is blocked pending authenticated evidence (FND-02…FND-05; R3-03). |
| F-9 | Monitoring and reporting | `app/simulation/reporting.py` (`summarize`); `app/db.py` (`broker_audit_log` HMAC v2, append-only triggers, `verify_audit_log`); `app/pipeline/orchestrator.py` (reporting_status/report per result) | **Partially implemented** | offline | Simulation reporting + HMAC audit chain exist. No dashboard/export builder (blockers B-9, B-21); no external chain-head anchor (tail deletion not provable offline); local HMAC attests local capture only, not broker origin (blocker B-17). |
| F-10 | Database evidence | `app/db.py` (single SQLite schema v8: daily_risk_state, order_intents, trades, trade_features, broker_audit_log, processed_deals, position_reservations, executed_trades, logical_trade_outcomes, daily_risk_state_history); HMAC key custody at `~/.config/apex-1m/audit_hmac.key` | **Partially implemented** | offline | Single DB implemented (not the proposed three-DB core.db/evidence.db/learning.db topology — that is design only, blocker B-14). WAL + synchronous=FULL + foreign keys + bounded cache. HMAC key custody fail-closed (POSIX O_NOFOLLOW/O_DIRECTORY, 0700 dir / 0600 key, atomic link publication). Blocker B-25 (HMAC chmod/ownership checks incomplete). |
| F-11 | Recovery and emergency controls | `app/db.py` (`reconcile_on_restart`, `update_daily_equity_only`, rollover with `_archive_daily_state`, `_validate_rollover_gap`, `release_reservation_after_reconciliation`); daily lock sticky; loss streak/cooldown cross rollover | **Partially implemented** | offline | Restart reconciliation reconstructs state; rollover archives outgoing day; drawdown lock is sticky; unresolved partial closes block new entries. But broker-authenticated evidence for releasing dispatched claims is missing (B-5); backup/restore not drilled (B-11); crash recovery untested (B-15); target-host OS ACLs unverified (B-16). |

---

## 2. Existing safety and security controls (from the mission scope item)

| # | Control | Repository location | Status | Lens | Evidence / notes |
|---|---------|---------------------|--------|------|------------------|
| S-1 | Execution mode SHADOW_SIM / LIVE_BLOCKED | `app/config.py` (`ExecutionMode` enum, `get_execution_mode`, `is_live_account_blocked`) | **Implemented** | offline | SHADOW_SIM default; LIVE requires multiple conditions and returns LIVE_BLOCKED; any non-SHADOW_SIM env value fails closed. Pipeline `validate_execution_mode` refuses non-SHADOW_SIM. No `DEMO` member exists yet (proposed in FND-01). |
| S-2 | Immutable risk constants | `app/config.py` (`_RiskLimits` frozen dataclass, `_ProtectedConfigModule` `__setattr__` guard) | **Implemented** | offline | 0.5%/2.0%/1 pos/5 trades/3-loss/0.20 spread guard cannot be overridden by ML, policy, or env. |
| S-3 | HMAC-SHA256 audit logging with key custody | `app/config.py` (`sign_payload`/`verify_hmac`/`get_hmac_key`); `app/db.py` (`broker_audit_log`, v2 signatures, append-only triggers, `verify_audit_log`) | **Implemented** (local); broker-origin unproven | offline | 32-byte key at `~/.config/apex-1m/audit_hmac.key`; fail-closed custody; chain-head not externally anchored (tail deletion not provable offline; blocker B-17). |
| S-4 | Symbol validation fail-closed | `app/symbol_validator.py` (`validate_symbol_properties`) | **Implemented** | offline | Requires explicit broker properties; no defaults, no symbol-name/suffix inference; profit currency must equal account currency; stops_level; volume grid consistency. `SymbolMetadata` does not expose every required field (gap: `point`, `stops_level`, `trade_mode`) — see FND-08. |
| S-5 | Position reservation (single slot, Magic 2002) | `app/db.py` (`position_reservations` slot=1; `reserve_apex_position`, `transition_position_reservation`, `release_unsubmitted_reservation`, `release_reservation_after_reconciliation`) | **Partially implemented** | offline | **Implemented components:** single reservation slot; atomic `BEGIN IMMEDIATE` reservation creation; monotonic `reserved → submitted → open` transitions; unsubmitted-only release via `release_unsubmitted_reservation()`; broker-time expiry for `reserved` claims; durable reservation state.<br><br>**Not implemented / blocked:** authenticated broker-evidence validation; verification that an open position is actually closed before release (the existing release functions can delete a `submitted`/`open` reservation without verifying position closure or authenticating broker evidence); complete order/position/deal correlation at release time; atomic close-accounting plus guarded release; protection against caller-supplied inaccurate absent-intent lists. Release of a dispatched/open reservation is BLOCKED — NOT IMPLEMENTED pending a future guarded API and schema/API changes. (Blockers: D3, B-5.) |
| S-6 | Daily drawdown lock (2.0% account + APEX-isolated) | `app/risk_engine.py`; `app/db.py` (`daily_risk_state`, `update_daily_equity_only`) | **Implemented** | offline | Persisted per broker date; sticky lock; rollover preserves streak/cooldown; day-start denominator plausibility band 50% (caller-supplied, not authority — blocker B-6). |
| S-7 | Loss-streak breaker (3 losses → 30-min cooldown) | `app/db.py` (`record_closed_trade_outcome`); `app/simulation/engine.py` (cooldown) | **Implemented** | offline | Streak and cooldown persist across rollover; unresolved net-negative partial closes count toward breaker; breakeven/profit resets streak. |
| S-8 | No martingale/grid/averaging/recovery sizing | `app/config.py` docstring; `app/risk_engine.py` (fixed 0.5% budget; `max(contract_loss, tick_loss)`) | **Implemented** | offline | Fixed risk only; confidence (0–1) validated but has no authority over the budget. |
| S-9 | Broker-side mandatory SL/TP | `app/risk_engine.py` (directional geometry, stops_level, tick-grid, positive SL/TP) | **Implemented** (validation); broker attachment missing | offline | Risk engine refuses proposals without valid SL/TP geometry. Actual broker-side SL/TP attachment requires the missing Demo adapter (F-6). |
| S-10 | Trade cap 5/day + concurrency 1 | `app/risk_engine.py`; `app/db.py` (`trades_today`, `record_executed_trade`); `app/simulation/engine.py` | **Implemented** | offline | Daily cap enforced in db and simulator; single APEX position via slot-1 reservation; drawdown lock cannot be reached via consecutive losses (3 × 0.5% ≈ 1.5% < 2.0%) — defense-in-depth. |
| S-11 | Magic 1001 protected / Magic 2002 APEX | `app/models.py` (`ApexPosition.magic=2002`, `ForeignPosition.magic`); `app/risk_engine.py` (netting guard flags foreign positions) | **Implemented** | offline | Foreign/Magic-1001 positions are isolated; adapter must use Magic 2002 only; Magic 1001 changes prohibited (LIMITATIONS.txt). |
| S-12 | Audit immutability triggers | `app/db.py` (migration v6: `broker_audit_no_update`, `broker_audit_no_delete` triggers) | **Implemented** | offline | Triggers reject ordinary UPDATE/DELETE on `broker_audit_log`. Local DB owner can drop triggers; no external anchor (blocker B-17). |

---

## 3. Market data subsystem (mission scope item 1)

| # | Subsystem | Repository location | Status | Lens | Evidence / notes |
|---|-----------|---------------------|--------|------|------------------|
| M-1 | Market Data Engine (tick ingestion, interval construction, live quality, deterministic replay) | `app/market_data/engine.py` (`MarketDataEngine`, `HistoricalReplay`) | **Implemented** | offline | Single-writer; tick ingestion with sequence/fingerprint dedupe; M1→M5 construction; quality states (HEALTHY/DEGRADED/INCOMPLETE/STALE/DATA_GAP/INVALID/RECOVERY_REQUIRED); spread metrics; deterministic `HistoricalReplay` with source-time scaling. Replay-oriented — not appropriate as-is for live terminal data (FND-09); live path goes through the future `app/xm_mt5/provider.py`. Per R3-05 the live provider uses documented MqlTick fields only (`time`, `bid`, `ask`, `last`, `volume`, `time_msc`, `flags`, `volume_real`); MT5 exposes no guaranteed unique monotonic sequence, so `source_sequence` is a conservative composite with documented collision limitations; dedupe, out-of-order handling, gap detection, reconnect, backfill limits, staleness (XAU 20s / BTC/ETH 15s / M1 bar 90s), and strategy evaluation only when `MarketSnapshot.strategy_eligible` (HEALTHY) are all documented, not implemented. |
| M-2 | Market data models (tick, candle, snapshot, metadata, quality) | `app/market_data/models.py` | **Implemented** | offline | `MarketTick` (source_timestamp, received_at, source_sequence), `MarketCandle`, `SymbolMetadata`, `MarketSnapshot`, `DataQuality`, `SpreadMetrics`; strict validation. `SymbolMetadata` lacks validator fields `point`, `stops_level`, `trade_mode` (FND-08). |
| M-3 | Market data config (immutable thresholds) | `app/market_data/config.py` (`MarketDataConfig`) | **Implemented** | offline | Frozen dataclass; symbols, staleness seconds, spread warn/reject ticks, require_m5, retention, clock skew. |
| M-4 | Market data providers (CSV, synthetic, XM placeholder) | `app/market_data/providers.py` (`CSVMarketDataProvider`, `SyntheticMarketDataProvider`, `FutureXMDemoProvider`) | **Partially implemented** | offline (CSV/synthetic); operational (XM placeholder — Missing) | CSV and synthetic providers implemented; `FutureXMDemoProvider` is a NotImplementedError protocol placeholder — no MetaTrader import, terminal init, or connection. |
| M-5 | Timestamp & candle validation | `app/market_data/validation.py` | **Implemented** | offline | `validate_observation_timestamp` (future-timestamp rejection, clock skew); `validate_candle_interval` (M1/M5 alignment, no rounding); canonical timestamp helpers. |
| M-6 | Clock (system/replay, UTC required) | `app/market_data/clock.py` | **Implemented** | offline | `SystemClock`, `ReplayClock`, `require_utc`; caller timestamps never accepted; replay uses explicit virtual time. |
| M-7 | Staleness policy (XAU 20s / BTC/ETH 15s tick; M1 bar 90s) | `app/config.py` (`_STALENESS_BY_BASE`, `M1_BAR_STALE_AFTER_SECONDS`); `app/models.py` (`get_staleness_threshold`, `InstrumentSnapshot.is_stale`) | **Implemented** | offline | Per-asset staleness thresholds; tick uses base-currency threshold; completed M1 bar uses separate 90s limit (bar-close time). |

---

## 4. Strategy subsystem (mission scope item 1)

| # | Subsystem | Repository location | Status | Lens | Evidence / notes |
|---|-----------|---------------------|--------|------|------------------|
| ST-1 | Strategy engine facade (canonical context, reject forged contexts) | `app/strategy/engine.py` (`StrategyEngine`) | **Implemented** | offline | Rebuilds context from validated snapshot/series; discards caller profile/indicators/regime; `evaluate_market` selects at most one intent across symbols. |
| ST-2 | Indicators (EMA20, EMA50, ATR, RSI, ADX, VWAP, volume, candle metrics, market structure) | `app/strategy/indicators/` | **Implemented** | offline | EMA, ATR, RSI, ADX, VWAP, volume, candle_metrics, market_structure, builder. |
| ST-3 | Regime detection (trend/breakout/range/volatility/unknown) | `app/strategy/regime/` | **Implemented** | offline | `regime_detector` + detectors; `REGIME_STRATEGY_ELIGIBILITY` matrix (HIGH_VOLATILITY/UNKNOWN → no eligible strategy). |
| ST-4 | Opportunity scanning & candidate ranking/dedup | `app/strategy/opportunity/` | **Implemented** | offline | Scanner, candidate_generator, candidate_ranker, deduplicator, watchlist. |
| ST-5 | Signal generation & validation | `app/strategy/signals/` | **Implemented** | offline | `build_signal`, `signal_models`, `signal_validator`. |
| ST-6 | Filters (candle, data quality, reward/risk, spread, structural, volatility) | `app/strategy/filters/` | **Implemented** | offline | Six filter modules. |
| ST-7 | Diagnostics (decision trace, rejection reasons) | `app/strategy/diagnostics/` | **Implemented** | offline | DecisionTrace, rejection_reasons. |
| ST-8 | Outcome tracking & performance metrics | `app/strategy/evaluation/` | **Implemented** | offline | outcome_tracker, performance_metrics, strategy_report. |
| ST-9 | Strategy config & profiles (provisional; XAU/BTC/ETH) | `app/strategy/config.py` | **Implemented** | offline | Profiles marked PROVISIONAL; import capital limits read-only from `app/config`; never override protected risk policy. |
| ST-10 | Strategy replay & synthetic replay | `app/strategy/replay.py`; `tools/strategy_synthetic_replay.py` | **Implemented** | offline | Deterministic replay tooling. |

---

## 5. Pipeline & simulation (mission scope item 1)

| # | Subsystem | Repository location | Status | Lens | Evidence / notes |
|---|-----------|---------------------|--------|------|------------------|
| P-1 | Pipeline orchestrator (market data → strategy → simulation) | `app/pipeline/orchestrator.py` | **Implemented** | offline | `run`/`run_multi`/`run_portfolio`; execution-mode enforcement; synthetic research approval issuance (`build_research_approval`, `ApprovalOrigin.RESEARCH_SYNTHETIC`); result assembly with digests; reporting failures explicit. |
| P-2 | Pipeline approval (research-only, labels RESEARCH_SYNTHETIC) | `app/pipeline/approval.py` | **Implemented** | offline | Wraps `RiskDecision` as `RiskApproval`; validates identity (decision.intent_id == signal.signal_id); does not consult Foundation risk engine or DB. |
| P-3 | Trade simulation engine (deterministic offline replay) | `app/simulation/engine.py` | **Implemented** | offline | `TradeSimulationEngine.run`; cost model; SL/TP resolution; stop-first ambiguity; equity ledger; loss streak/cooldown/daily-lock; risk-approval identity checks SIM-01…SIM-05; spread guard; RR gate. |
| P-4 | Simulation models & enums | `app/simulation/models.py`, `app/simulation/enums.py`, `app/simulation/costs.py` | **Implemented** | offline | `RiskApproval`, `StrategySignal`, `QuoteBar`, `CostSchedule`, `SimulationResult`, `SimulatedTrade`, `RejectionCode`, `TradeResult`, cost computation. |
| P-5 | Simulation reporting | `app/simulation/reporting.py` | **Implemented** | offline | `summarize()` labeled `SYNTHETIC / HYPOTHETICAL`. |

---

## 6. Risk & database (mission scope item 1)

| # | Subsystem | Repository location | Status | Lens | Evidence / notes |
|---|-----------|---------------------|--------|------|------------------|
| R-1 | Risk engine (fail-closed 8-level gate) | `app/risk_engine.py` | **Implemented** | offline | P0–P8 gates as classified in F-5/S-2–S-10. |
| R-2 | Typed data models | `app/models.py` | **Implemented** | offline | `TradeProposal`, `RiskDecision`, `ApexPosition`, `ForeignPosition`, `AccountSnapshot`, `InstrumentSnapshot`, `SymbolSpec`, `DealPnLComponents`. |
| R-3 | SQLite schema v8 & migrations | `app/db.py` (`SCHEMA_VERSION=8`, `_run_migrations`) | **Implemented** | offline | WAL, synchronous=FULL, foreign keys, bounded cache; ordered transactional migrations; `user_version` ledger; data preserved across migrations. |
| R-4 | HMAC audit log | `app/db.py` (`broker_audit_log`, `log_audit_event`, `verify_audit_log`) | **Implemented** (local) | offline | HMAC-SHA256 v2 chain; append-only triggers; verification validates signatures + order. |
| R-5 | Position reservation & release | `app/db.py` | **Partially implemented** | offline | Slot 1; fingerprint; monotonic `reserved → submitted → open` states; `release_unsubmitted_reservation()` only on `reserved`; timeout never frees dispatched claim.<br><br>**Not enforced:** `release_reservation_after_reconciliation()` can delete `submitted`/`open` claims without authenticating broker-origin evidence or verifying position closure; `reconcile_on_restart()` trusts caller-supplied `broker_confirmed_absent_intents` and does not independently verify the list. Safe release of a dispatched/open reservation is BLOCKED — NOT IMPLEMENTED pending future guarded API and schema/API changes. |
| R-6 | Restart reconciliation | `app/db.py` (`reconcile_on_restart`) | **Partially implemented** | offline | Reconstructs state; unsubmitted expired claims cleared by time; submitted/open claims need `broker_confirmed_absent_intents` + `reconciliation_reference` (string-only, not authenticated — blocker B-5). Per R3-03 the evidence categories are not equivalent: terminal-returned observation (`account_info()`, `positions_get()`, `orders_get()`, `history_orders_get()`, `history_deals_get()`), locally HMAC-captured evidence (audit chain — local integrity only), and independently authenticated broker-origin evidence (none available — B-5/B-6/B-18 retained). The `reconciliation_reference` labels evidence; it does not authenticate it. |
| R-7 | Daily rollover & history archive | `app/db.py` (`update_daily_equity_only`, `_archive_daily_state`, `daily_risk_state_history`) | **Implemented** | offline | Rollover may skip weekends only; weekday gap needs `rollover_authorization` (string-only, not evidence — blocker B-18); outgoing day archived before replacement. |

---

## 7. Offline vs operational implementation summary

| Agreed feature | Offline (SHADOW_SIM) status | Operational (broker-facing) status | Notes |
|----------------|-----------------------------|-----------------------------------|-------|
| Three assets (XAUUSD/BTCUSD/ETHUSD) | Implemented (canonical) | Missing (broker symbol metadata not populated) | Metadata gap: FND-08 |
| Hybrid strategies (trend/breakout/range) | Implemented | N/A (strategy layer is offline by design) | — |
| M5/M1 construction | Implemented | N/A | — |
| ML learning | Partially implemented (tables only) | N/A | Model/training missing; B-10/B-12/B-13/B-19 |
| Portfolio risk | Implemented | N/A (risk gate is mode-agnostic; Demo proposals route through it) | Gate accepts DEMO/SHADOW_SIM account_trade_mode; rejects REAL |
| Demo execution | N/A | Missing | `FutureXMDemoProvider` NotImplementedError; F-6; stage Z gate |
| SL/TP | Implemented (validation) | Missing (broker attachment) | Requires Demo adapter |
| Reconciliation | Partially implemented | Blocked (B-5 authenticated evidence) | Release of dispatched claims blocked |
| Monitoring & reporting | Partially implemented | N/A | No dashboard/export (B-9/B-21); no broker-origin proof (B-17) |
| Database evidence | Partially implemented | N/A | Single DB; three-DB design only (B-14) |
| Recovery & emergency controls | Partially implemented | N/A | Backup/crash drills missing (B-11/B-15); target ACLs (B-16) |

**Preservation statement:** All agreed mission-preserved features are either implemented or partially implemented with identified blockers in the offline path; none are removed, simplified, or silently deferred. The XM Demo adapter (F-6, operational) is the one agreed feature that is entirely missing and must not be implemented until G1 is unblocked, Phase 2.3 is authorized, and blockers B-2/B-3 are resolved through XM Demo verification.

---

## 8. Tooling, tests, and CI (for delivery validation)

| # | Item | Repository location | Status | Evidence / notes |
|---|------|---------------------|--------|------------------|
| T-1 | CI workflow | `.github/workflows/apex-offline-quality.yml` | **Implemented** | `pytest`, `compileall app tests tools`, `tools/static_audit.py`; `requirements-ci.txt` pins pytest==8.4.2. Working directory `APEX-1M-Foundation-Remediated-v0.3.0`. |
| T-2 | Test suite (main app) | `tests/` | **Implemented** | 803 passed, 1 skipped (CI-equivalent run with requirements-ci.txt installed). Collection errors only in external `trust-validation-harness-*` packages (not APEX-1M app code). |
| T-3 | Static audit | `tools/static_audit.py` | **Implemented** | Offline boundary clean; no broker/MT5/network in app code. |
| T-4 | Documentation & evidence audits | `tools/documentation_audit.py`, `tools/documentation_arithmetic_audit.py`, `tools/market_data_documentation_audit.py`, `tools/strategy_documentation_audit.py`, `tools/trade_simulation_audit.py` | **Implemented** | Run as part of CI; reports exist (DOCUMENTATION_VERIFICATION_REPORT.md, etc.). |

---

## 9. Features NOT implemented (agreed but absent)

| # | Agreed feature | Status | Lens | Blocker(s) |
|---|----------------|--------|------|------------|
| N-1 | XM MT5 Demo adapter / automated Demo execution | **Missing** | operational | B-2, B-3, C-1..C-3; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED |
| N-2 | Three-database architecture (core.db/evidence.db/learning.db) | **Missing** (design only) | offline | B-14; single DB retained until authorized |
| N-3 | Backup/restore drilled | **Missing** | offline | B-11 |
| N-4 | Dashboard/export stack | **Missing** | offline | B-9, B-21 |
| N-5 | ML model/training/holdout | **Missing** | offline | B-10, B-12, B-13, B-19 |
| N-6 | External chain-head anchor / broker-origin authenticity | **Missing** | offline | B-17 |
| N-7 | Live execution / OrderSend / broker WebRequest | **Prohibited** | operational | LIMITATIONS.txt; SHADOW_SIM only |

---

## 10. Overall completeness

- **Implemented:** Market Data Engine, M1/M5 construction, strategy engine (trend/breakout/range, indicators, regime, filters, signals, diagnostics, evaluation), all three instrument profiles (canonical), portfolio-level risk management, fail-closed execution mode, immutable risk constants, HMAC audit (local), symbol validation fail-closed, position reservation, daily drawdown lock, loss-streak breaker, trade cap/concurrency, Magic 2002/1001 isolation, pipeline orchestrator, research approvals, deterministic simulation, simulation reporting, SQLite schema v8 with migrations, restart reconciliation, rollover archive, CI + test suite + static audit.
- **Partially implemented:** ML/learning (tables only, no model), trade reconciliation (ledger exists but broker-authenticated release blocked), monitoring/reporting (audit+reporting exist but no dashboard/export, no broker-origin proof), database evidence (single DB implemented; three-DB design only), recovery (restart+rollover exist; backup/crash-recovery/target-ACL not drilled).
- **Missing:** XM MT5 Demo adapter (operational), three-DB topology, backup/restore drill, dashboard/export, ML model/training, external chain-head anchor.
- **Blocked (present but not safely exercisable):** reconciliation release of dispatched claims (B-5), drawdown denominator authority (B-6), broker-date trust (B-18), symbol metadata hardcoding prohibition until demo-verified (B-23/B-24).

**Bottom line:** All agreed mission-preserved features are either implemented or partially implemented with identified blockers; none are silently removed or postponed. The XM Demo adapter (F-6) is the one agreed feature that is entirely missing and must not be implemented until G1 is unblocked, Phase 2.3 is authorized, and blockers B-2/B-3 are resolved through XM Demo verification.