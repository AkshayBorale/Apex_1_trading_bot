# XM Architecture Review Resolution — APEX-1M

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `db1565e`).
**Companion reports (revised, Revision 2):** `XM_INTEGRATION_FEASIBILITY_REPORT.md`, `XM_SYMBOL_SPECIFICATIONS.md`, `XM_ADAPTER_ARCHITECTURE.md`, `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md`, `APEX1M_FEATURE_COMPLETENESS_MATRIX.md`.
**Scope:** Resolution register for the independent architecture review of the proposed XM MT5 Demo adapter. For every finding: original issue, proposed resolution, relevant files, dependencies, risks, remaining approval requirements.
**Status:** documentation and audit record only. No code implementation. No XM/MT5 connection. No order transmission. No merge. No deployment.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified. All 26 entries of `MASTER_BLOCKER_REGISTER.md` Revision 4.3 remain [BLOCKED].

---

## 1. How to read this register

Findings FND-01 through FND-12 group under the six mandatory correction areas:

| Correction area | Findings | Subject |
|-----------------|----------|---------|
| C-1 Execution-mode architecture | FND-01 | Separate fail-closed Demo execution mode vs SHADOW_SIM |
| C-2 Broker evidence & risk authority | FND-02 … FND-05 | Authenticated broker evidence; B-5, B-6, B-18 |
| C-3 Reservation & order lifecycle | FND-06, FND-07 | Reservation states, crash/network behavior, no timeout release |
| C-4 Metadata model compatibility | FND-08 | `SymbolMetadata` vs `validate_symbol_properties()` |
| C-5 Live market-data integration | FND-09 | Live ingestion path vs replay-oriented ingestion |
| C-6 Feature completeness | FND-10 | Offline vs operational implementation; all features preserved |
| Cross-cutting | FND-11, FND-12 | XM-claim labeling; no hardcoded broker defaults |

For each finding: **Original issue** (what the review found), **Proposed resolution** (documented proposal — not implemented), **Relevant files** (verified against the repository), **Dependencies** (blockers/other findings), **Risks** (if the resolution is not adopted), **Remaining approval requirements** (what must happen before operational Demo execution).

File paths are relative to the repository root unless prefixed with the source tree `APEX-1M-Foundation-Remediated-v0.3.0/`. Every cited path was inspected in the working tree before this report was written.

---

## 2. Findings

### C-1 — Execution-mode architecture

#### FND-01 — Demo execution must not be classified as SHADOW_SIM; no DEMO execution mode exists

**Original issue.** Revision 1 reports described the XM Demo adapter as operating "behind SHADOW_SIM" and gated on `get_execution_mode() == SHADOW_SIM`. SHADOW_SIM is offline simulation only. `app/config.py` defines `ExecutionMode` with exactly two members: `SHADOW_SIM` and `LIVE_BLOCKED`. There is no `DEMO` execution mode, and `get_execution_mode()` returns `LIVE_BLOCKED` for anything other than `SHADOW_SIM`. Classifying broker Demo execution as SHADOW_SIM erases the offline-only invariant and misstates the authorization boundary.

**Proposed resolution.** Introduce a separate, explicit `DEMO` execution mode in `app/config.py` (`ExecutionMode.DEMO`), fail-closed by default: not enabled by any single environment variable, not activatable without independent authorization. The adapter builds and transmits orders only when the mode is `DEMO`; today the mode is `SHADOW_SIM` and no adapter code exists, so nothing is enabled. `SHADOW_SIM` remains the only enabled mode and is not modified. The risk engine already accepts `account_trade_mode` of `DEMO` or `SHADOW_SIM` and rejects `REAL`; pipeline execution-mode enforcement (`app/pipeline/orchestrator.py`) must recognize `DEMO` as a distinct authorized mode with its own gate.

**Relevant files.** `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` (`ExecutionMode`, `get_execution_mode`, `is_live_account_blocked`); `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` (account_trade_mode handling); `APEX-1M-Foundation-Remediated-v0.3.0/app/pipeline/orchestrator.py` (execution-mode enforcement); `APEX-1M-Foundation-Remediated-v0.3.0/LIMITATIONS.txt`, `CAPITAL_PROTECTION.md`.

**Dependencies.** Owner authorization decision (G1 unblock, Phase 2.3 authorization); independent architecture-review acceptance; blocker B-2 (broker diagnostic environment) and B-3 (demo-verified symbol metadata) before the mode can be used.

**Risks if not adopted.** Demo orders would be routed through or labeled as SHADOW_SIM, breaking the offline-simulation guarantee; a single env var could enable execution, bypassing the structural `LIVE_BLOCKED` defense-in-depth.

**Remaining approval requirements.** Independent review accepts the DEMO-mode design; dated owner decision naming scope, conditions, and approver; gate-transition record (G1 unblocked, Phase 2.3 authorized) before any Demo-mode code is enabled.

---

### C-2 — Broker evidence and risk authority

#### FND-02 — Restart reconciliation trusts a caller string; no authenticated broker evidence (blocker B-5)

**Original issue.** `reconcile_on_restart()` (`app/db.py`) releases a dispatched (`submitted`/`open`) position reservation only when the caller supplies `broker_confirmed_absent_intents` and a `reconciliation_reference` string. The reference is recorded in the audit log, but its contents are never authenticated against a broker snapshot. The Master Blocker Register (Rev 4.3) classifies B-5 as [BLOCKED] Critical: "Restart reconciliation has no authenticated complete broker evidence; current release checks only caller reference string."

**Proposed resolution.** Require an authenticated broker snapshot (orders via `orders_get`, positions via `positions_get`, deals via `history_deals_get`) proving that no order, position, or deal exists for the intent, before `release_reservation_after_reconciliation()` may release a submitted/open claim. The `reconciliation_reference` labels the evidence (e.g., broker snapshot hash/identifier); it does not authenticate it. Unresolved or ambiguous broker state retains the reservation and blocks new entries — the risk engine already rejects when unresolved losing deals exist or when unresolved partial closes exceed the reconciliation window. Caller-supplied strings or timestamps are never treated as authenticated evidence.

**Relevant files.** `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` (`reconcile_on_restart`, `release_reservation_after_reconciliation`, `log_audit_event`, `get_unresolved_logical_trades`); `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` (unresolved-deal rejection gates); planned `APEX-1M-Foundation-Remediated-v0.3.0/app/xm_mt5/reconcile.py`, `app/xm_mt5/positions.py`.

**Dependencies.** B-2 (authorized broker diagnostic environment), B-17 (evidence trust roots / broker-origin authenticity), B-5 closure evidence.

**Risks if not adopted.** A dispatched claim released on a caller string alone could free the slot while a broker order is still live → duplicate execution or lost position tracking; on restart, an open broker position could be treated as absent.

**Remaining approval requirements.** B-5 closure: retained complete broker evidence capture spanning dispatch-to-capture, verified freshness/completeness/sequence/anti-replay, crash/restart tests pass. Security reviewer approval of trust model (B-17).

#### FND-03 — Day-start drawdown denominators are caller-supplied (blocker B-6)

**Original issue.** `update_daily_equity_only()` and `evaluate_risk_proposal()` accept caller-supplied `account_day_start_equity` and `apex_day_start_equity`. The engine checks them against persisted state and a 50% plausibility band, but the denominator authority is not broker-derived; an inflated denominator could mask a drawdown breach.

**Proposed resolution.** Source day-start denominators from persisted, accepted broker-day evidence only; day-start equity must derive from verified broker timestamps/equity at broker date start. The existing consistency checks (match with persisted state, APEX start ≤ account start, plausibility band) remain as defense-in-depth but do not confer authority. Broker date must come from verified broker timestamps (see FND-04).

**Relevant files.** `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` (`update_daily_equity_only`, `daily_risk_state`, `_validate_rollover_gap`); `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` (day-start match, drawdown computation); `MASTER_BLOCKER_REGISTER.md` B-6.

**Dependencies.** B-2, B-3, B-4 (commission/swap/fee attribution), B-18 (broker date authority).

**Risks if not adopted.** Caller-inflated day-start equity understates drawdown percent and lets trades proceed past the 2.0% daily lock.

**Remaining approval requirements.** B-6 closure: same-window verified account/position/deal capture; denominators sourced from persisted accepted broker-day evidence; net P&L reconciles commission/swap/fees exactly once.

#### FND-04 — Broker trading date is a caller-supplied string (blocker B-18)

**Original issue.** `broker_trade_date` is supplied by the caller and validated only for format (`_validate_broker_date`: canonical YYYY-MM-DD). A future or manipulated date could roll daily risk locks.

**Proposed resolution.** The broker trade date must derive from verified broker timestamps (MT5 terminal server time/date), not caller input. Reject duplicate, stale, future, skipped, and DST-inconsistent dates; restart lock-stickiness must be preserved. No caller authorization string accepted as proof of date.

**Relevant files.** `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` (`_validate_broker_date`, `get_daily_risk_state`, `update_daily_equity_only` rollover); `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` (broker_trade_date mandatory context); planned `APEX-1M-Foundation-Remediated-v0.3.0/app/xm_mt5/session.py` (terminal identity/time health probe).

**Dependencies.** B-2, B-17.

**Risks if not adopted.** Manipulated broker date advances daily state and rolls drawdown locks, defeating the 2.0% daily cap.

**Remaining approval requirements.** B-18 closure: date derives from verified broker timestamps/offset/calendar with monotonic sequence; duplicate/stale/future/skip/DST rejection; restart lock-stickiness tests pass.

#### FND-05 — Authoritative broker evidence set undefined for Demo mode

**Original issue.** No report defines what constitutes authoritative broker evidence for account equity, broker date, positions, orders, deals, and absent-order confirmation in the Demo execution path.

**Proposed resolution.** Define the evidence set: equity from `account_info()` (equity at broker timestamp); broker date from terminal server date; positions from `positions_get()` filtered by Magic (2002 = APEX, 1001 = foreign/ignored); orders from `orders_get()`; deals from `history_deals_get()`; absent-order confirmation = an authenticated broker snapshot proving no order, position, or deal exists for a given `intent_id`. Every evidence item carries a broker timestamp and sequence; freshness checked against the staleness policy (XAU 20s, BTC/ETH 15s). Unresolved or ambiguous broker state retains reservations and blocks new entries.

**Relevant files.** Planned `APEX-1M-Foundation-Remediated-v0.3.0/app/xm_mt5/positions.py`, `app/xm_mt5/reconcile.py`, `app/xm_mt5/health.py`; `app/db.py`, `app/risk_engine.py`, `app/config.py` (`_STALENESS_BY_BASE`, `M1_BAR_STALE_AFTER_SECONDS`).

**Dependencies.** B-2, B-3, B-4, B-5, B-18, FND-01 (DEMO mode).

**Risks if not adopted.** Adapter decisions rest on unauthenticated or incomplete broker state; partial fills, rejected orders, and closed positions go untracked.

**Remaining approval requirements.** B-5 and B-18 closure evidence; demo verification of each evidence endpoint on the target account.

---

### C-3 — Reservation and order lifecycle

#### FND-06 — Reservation states incomplete; two lifecycles unreconciled

**Original issue.** `position_reservations` (schema v8) allows only `reserved`, `submitted`, `open` (CHECK constraint). `order_intents.status` allows `pending`, `executed`, `rejected`, `expired`. The adapter needs to distinguish reserved, request prepared, submission attempted, broker acknowledged, open, rejected, partially filled, closed, and unknown outcomes, but no single documented lifecycle maps request-building states to DB reservation states.

**Proposed resolution.** Document an extended lifecycle: (1) `reserved` — slot claimed before any order-building (TTL-brokered; time may expire only unreserved claims); (2) request prepared — order request object built and validated, not transmitted; (3) submission attempted — request handed to the terminal bridge, outcome pending; (4) broker acknowledged — fill/reject confirmed by broker snapshot; (5) `open` — confirmed position (Magic 2002); terminal outcomes: `rejected` (broker refusal — release with audit), `partially filled` (retain claim; unresolved partial closes block new entries), `closed` (release after reconciliation), `unknown` (network/crash mid-transition — retain and reconcile, never release by timeout). `transition_position_reservation()` stays monotonic (`reserved`→`submitted`→`open`); `release_unsubmitted_reservation()` remains `reserved`-only so a timeout after dispatch can never free the slot.

**Relevant files.** `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` (`position_reservations` schema, `reserve_apex_position`, `transition_position_reservation`, `release_unsubmitted_reservation`, `release_reservation_after_reconciliation`, `order_intents`); `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` (unresolved-deal gating); planned `app/xm_mt5/orders.py`, `app/xm_mt5/close.py`, `app/xm_mt5/reconcile.py`.

**Dependencies.** B-4 (partial-close semantics), B-5 (authenticated release evidence).

**Risks if not adopted.** A possibly-submitted order released on timeout → duplicate execution; partial fills treated as settled → corrupted PnL attribution and breach of the single-position cap.

**Remaining approval requirements.** Lifecycle transition review; B-4 and B-5 closure before operational Demo execution.

#### FND-07 — Crash/network failure behavior at every transition undocumented

**Original issue.** No transition table exists specifying detection and recovery behavior for terminal drop, reconnect, rejected order, partial fill, and unresolved deals at each lifecycle state.

**Proposed resolution.** Document per-transition behavior: network failure after submission attempted → retain claim, mark `unknown`, reconcile on reconnect using idempotent `make_intent_id()` (`APEX1M_<ASSET>_<PLAYBOOK>_<BAR_TS>_<DIR>`) and broker snapshot; broker acknowledged as rejected → record rejection in audit log, release claim; partially filled → unresolved, block new entries until broker-confirmed complete; terminal mid-session drop → pause order-building, queue, resume on reconnect with no duplicate intents. Time never frees a `submitted`/`open` claim (existing enforcement: `release_unsubmitted_reservation` rejects non-`reserved` states; restart reconciliation requires broker-confirmed absent intents).

**Relevant files.** `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` (reservation/release APIs, `reconcile_on_restart`); planned `APEX-1M-Foundation-Remediated-v0.3.0/app/xm_mt5/health.py` (reconnect with backoff), `app/xm_mt5/reconcile.py`.

**Dependencies.** B-5, B-4, FND-06.

**Risks if not adopted.** Crash between submission and confirmation leaves the slot's state ambiguous; timeout-based release risks duplicate orders.

**Remaining approval requirements.** B-5 closure; independent review of the transition table.

---

### C-4 — Metadata model compatibility

#### FND-08 — `SymbolMetadata` does not expose every field `validate_symbol_properties()` requires

**Original issue.** `validate_symbol_properties()` (`app/symbol_validator.py`) requires broker properties `symbol`, `base_currency`, `contract_size`, `tick_size`, `tick_value`, `point`, `volume_min`, `volume_step`, `volume_max`, `stops_level`, `trade_mode`, `currency_profit`, plus `account_currency` and `expected_base_currency`. `SymbolMetadata` (`app/market_data/models.py`) lacks `point`, `stops_level`, and `trade_mode`, and names the profit currency `profit_currency` where the validator key is `currency_profit`. Feeding `SymbolMetadata` directly into the validator would fail closed (correct behavior), but the mapping from MT5 `symbol_info()` to validator input is undefined.

**Proposed resolution.** Do not hardcode broker defaults (B-23/B-24; no symbol-name/suffix inference). Two options documented: (a) extend `SymbolMetadata` with `point`, `stops_level`, `trade_mode`, `currency_profit`; or (b) introduce a separate validated broker specification model (recommended: `BrokerSymbolSpec`/XM symbol spec in the future `app/xm_mt5/` package) populated from the XM Demo MT5 `symbol_info()` and validated through `validate_symbol_properties()` before any sizing or order-building consumes it. `SymbolMetadata` remains the market-data contract; the broker spec remains the fail-closed validation input. All demo-verified values (per `XM_SYMBOL_SPECIFICATIONS.md` labeling) flow into this model only after XM Demo verification.

**Relevant files.** `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/models.py` (`SymbolMetadata`); `APEX-1M-Foundation-Remediated-v0.3.0/app/symbol_validator.py` (`validate_symbol_properties`); `APEX-1M-Foundation-Remediated-v0.3.0/app/models.py` (`SymbolSpec`, `InstrumentSnapshot`); planned `app/xm_mt5/symbols.py`.

**Dependencies.** B-3 (demo-verified symbol metadata), B-23 (tick-value cross-check), B-24 (profit-currency == account currency).

**Risks if not adopted.** Missing `stops_level`/`trade_mode`/point lets invalid SL/TP geometry or non-full trade mode slip past sizing; hardcoded defaults would silently mis-size gold (100 oz vs 1 oz contract) and breach the 0.5% risk budget.

**Remaining approval requirements.** B-3 closure (fresh retained metadata per asset from demo); design-review decision between options (a) and (b).

---

### C-5 — Live market-data integration

#### FND-09 — Replay-oriented ingestion is not appropriate for live terminal data

**Original issue.** `CSVMarketDataProvider` and `HistoricalReplay` are replay-oriented: explicit virtual/replay clock, `validate_observation_timestamp` checked against a reference clock, source-time scaling, duplicate/out-of-order rules tuned for fixtures. Live terminal ticks arrive asynchronously from the MT5 terminal with broker timestamps, local receipt times, and terminal-assigned sequences; replay semantics (virtual time, out-of-order rejection) would stall or misclassify a live feed.

**Proposed resolution.** Define a correct live ingestion path: the XM Demo provider implements the `MarketDataProvider` protocol (`ticks()`/`candles()`) from `symbol_info_tick()`, `copy_ticks_from*()`, `copy_rates_from*()`. Each tick carries `source_timestamp` (broker time, `require_utc`), `received_at` (local receipt), and `source_sequence` (MT5 tick volume or terminal-assigned monotonic sequence). Dedupe by `(source, symbol, sequence/timestamp/bid/ask)`; reject out-of-order/duplicate sequences as `INVALID` (existing `MarketTick`/`DataQuality` machinery: `OUT_OF_ORDER_SEQUENCE`, `DUPLICATE_SEQUENCE`, `TICK_GAP`, `M1_GAP`). Staleness per `_STALENESS_BY_BASE` (XAU 20s, BTC/ETH 15s) and `M1_BAR_STALE_AFTER_SECONDS` (90s); quality states `STALE`, `DATA_GAP`, `RECOVERY_REQUIRED`; no strategy decisions unless `MarketSnapshot.strategy_eligible` (HEALTHY). Reconnect with backoff on terminal drop; gap recovery replays from the last confirmed broker sequence; M1/M5 construction continues over live ticks.

**Relevant files.** `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/providers.py` (`FutureXMDemoProvider` NotImplementedError placeholder — replacement home for live provider); `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/engine.py` (`MarketDataEngine` ingestion/snapshot quality); `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/models.py` (`MarketTick`, `DataQuality`, `MarketSnapshot.strategy_eligible`); `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/clock.py` (`require_utc`); `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` (`_STALENESS_BY_BASE`, `M1_BAR_STALE_AFTER_SECONDS`).

**Dependencies.** B-3 (symbol metadata before ticks can be sized/validated), B-26 (per-symbol timestamp freshness policy), FND-01 (DEMO mode).

**Risks if not adopted.** Stale ticks treated as fresh → strategy decisions on old prices; replay virtual time blocks live ingestion; undetected gaps produce synthetic-looking bars labeled as live.

**Remaining approval requirements.** B-3 closure; B-26 freshness policy review; demo verification of tick freshness and reconnect behavior on the target terminal.

---

### C-6 — Feature completeness

#### FND-10 — Offline vs operational implementation not distinguished; Demo execution entirely missing

**Original issue.** Feature completeness statuses blend offline-implemented and operational-implemented features. F-6 (automated Demo execution) is **Missing**: `FutureXMDemoProvider` raises `NotImplementedError`; no XM/MT5 adapter, no OrderSend, no demo routing exists. SHADOW_SIM is the only execution mode.

**Proposed resolution.** The feature matrix (§8–9 of `APEX1M_FEATURE_COMPLETENESS_MATRIX.md`) classifies every agreed feature as offline-implemented vs operational-missing/blocked, and preserves all agreed features: three assets (XAUUSD/BTCUSD/ETHUSD), hybrid strategies (trend/breakout/range), M5/M1, ML learning (feature tables only — model/training missing, blockers B-10/B-12/B-13/B-19), portfolio risk (fail-closed 8-level gate), Demo execution (missing, not authorized), SL/TP (risk-side validation implemented; broker attachment missing with the adapter), reconciliation (ledger implemented; broker-authenticated release blocked by B-5), monitoring/reporting (HMAC audit + `summarize()` implemented; no dashboard/export — B-9/B-21), database evidence (single SQLite schema v8 implemented; three-DB design only — B-14), recovery and emergency controls (restart reconciliation + rollover implemented; backup/crash drills missing — B-11/B-15). No agreed feature is removed, simplified, or silently deferred.

**Relevant files.** `APEX1M_FEATURE_COMPLETENESS_MATRIX.md`; `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/providers.py`; `APEX-1M-Foundation-Remediated-v0.3.0/app/` (all protected layers unchanged).

**Dependencies.** B-2, B-3, G1 unblock, Phase 2.3 authorization for the operational Demo path; offline features remain available under SHADOW_SIM regardless.

**Risks if not adopted.** Operational status claimed for offline-only code; features silently deferred without a visible blocker mapping.

**Remaining approval requirements.** Owner decision on feature scope; G1/Phase 2.3 authorization before operational Demo execution; offline features need no new approval.

---

### Cross-cutting findings

#### FND-11 — XM claims not consistently labeled by evidence class

**Original issue.** Reports mix official XM documentation (xm.com, xem.fxsignup.com, XM Help Center), secondary sources (third-party sites), third-party live reads (metatrader-vps.com), and Demo-only-unverified values without always distinguishing them; Demo-only values risk being treated as implementation inputs.

**Proposed resolution.** Label every XM claim `official-XM-docs`, `secondary`, `third-party live read`, or `Demo-only verification` (legend in `XM_SYMBOL_SPECIFICATIONS.md`; source table in `XM_INTEGRATION_FEASIBILITY_REPORT.md`). Demo-only values are never treated as implementation inputs and never hardcoded.

**Relevant files.** All five revised reports; `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` (this register).

**Dependencies.** None.

**Risks if not adopted.** Secondary or Demo-only values baked into adapter sizing or risk parameters without verification.

**Remaining approval requirements.** None (documentation standard).

#### FND-12 — No hardcoded broker defaults anywhere in the adapter path

**Original issue.** B-23/B-24 prohibit hardcoded broker symbol metadata; `validate_symbol_properties()` is fail-closed with no defaults; the adapter must not assume contract sizes, tick values, or volume grids.

**Proposed resolution.** Keep `validate_symbol_properties()` as the sole fail-closed entry point for symbol metadata; the future `app/xm_mt5/symbols.py` resolver populates broker properties from MT5 `symbol_info()` and validates before use; no fallback defaults for gold contract size (100 oz vs 1 oz), stop level, or volume step.

**Relevant files.** `APEX-1M-Foundation-Remediated-v0.3.0/app/symbol_validator.py`; `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/models.py`; planned `app/xm_mt5/symbols.py`.

**Dependencies.** B-3, B-23, B-24.

**Risks if not adopted.** Silent mis-sizing and wrong stop geometry, breaching the 0.5% risk budget and mandatory SL/TP invariant.

**Remaining approval requirements.** B-3 closure (demo-verified metadata).

---

## 3. Summary: findings mapped to reports and sections

| Finding | Report | Section |
|---------|--------|---------|
| FND-01 | `XM_INTEGRATION_FEASIBILITY_REPORT.md` | §1, §3, §4 (C-4); `XM_ADAPTER_ARCHITECTURE.md` §4–5 |
| FND-02 | `XM_ADAPTER_ARCHITECTURE.md` | §2–3; `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` F-8, R-6 |
| FND-03 | `XM_ADAPTER_ARCHITECTURE.md` | §2; Feature Matrix S-6 |
| FND-04 | `XM_ADAPTER_ARCHITECTURE.md` | §2; Feature Matrix R-6 |
| FND-05 | `XM_ADAPTER_ARCHITECTURE.md` | §2–3 |
| FND-06 | `XM_ADAPTER_ARCHITECTURE.md` | §3 |
| FND-07 | `XM_ADAPTER_ARCHITECTURE.md` | §6 |
| FND-08 | `XM_SYMBOL_SPECIFICATIONS.md` | §5 |
| FND-09 | `XM_ADAPTER_ARCHITECTURE.md` | §2–5 |
| FND-10 | `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` | §8–9 |
| FND-11 | `XM_SYMBOL_SPECIFICATIONS.md` (legend); `XM_INTEGRATION_FEASIBILITY_REPORT.md` (§2, §6 sources) | — |
| FND-12 | `XM_SYMBOL_SPECIFICATIONS.md` (§5); `XM_ADAPTER_ARCHITECTURE.md` (§1) | — |

---

## 4. Gate status and unresolved blockers

**Execution mode:** SHADOW_SIM only. `app/config.py` `ExecutionMode` = `SHADOW_SIM` / `LIVE_BLOCKED`; no `DEMO` mode implemented. `LIVE_BLOCKED` structural; `is_live_account_blocked()` returns True for any non-`SHADOW_SIM` env value.

**Authorization:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED. No owner decision, gate-transition record, or independent review acceptance exists for Demo execution.

**Blockers (MASTER_BLOCKER_REGISTER Rev 4.3) relevant to this review, all [BLOCKED]:** B-2 (broker diagnostic environment), B-3 (symbol metadata), B-4 (commission/swap/partial-close semantics), B-5 (authenticated restart reconciliation evidence), B-6 (drawdown denominator authority), B-9 (dashboard/export), B-11 (backup/durability), B-16 (target-host OS ACLs), B-17 (evidence trust roots / broker-origin authenticity), B-18 (broker date authority), B-20 (virtual execution limits), B-23 (tick-value cross-check), B-24 (profit-currency conversion), B-25 (HMAC key custody checks), B-26 (per-symbol timestamp freshness).

**Unresolved after this revision:** every blocker above; the DEMO execution-mode design decision (FND-01); the metadata model option (a)/(b) decision (FND-08); XM Demo-account verification of all Demo-only values (§6 of `XM_SYMBOL_SPECIFICATIONS.md`).

**What this revision does not do:** no code implementation, no XM/MT5 connection, no credentials, no OrderSend, no order transmission, no modification of `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/symbol_validator.py`, `app/simulation/engine.py`, Magic 1001, SHADOW_SIM, VPS services, or execution boundaries; no merge; no deployment; no G1 or Phase 2.3 authorization.