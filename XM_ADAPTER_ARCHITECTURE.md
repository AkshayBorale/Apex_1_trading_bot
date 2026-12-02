# XM Adapter Architecture — APEX-1M (Revision 2)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `db1565e`).
**Scope:** Proposed architectural changes for an isolated XM MT5 Demo adapter. Architecture proposal only — no implementation, no XM/MT5 connection, no credentials.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified; no live execution.
**Corrections applied (Revision 2):** separate fail-closed Demo execution mode vs SHADOW_SIM (FND-01); broker-authoritative evidence, no caller-string authentication (FND-02…FND-05); documented reservation/order lifecycle with crash behavior at every transition and no timeout release of dispatched claims (FND-06, FND-07); metadata model compatibility (FND-08); live ingestion path distinct from replay (FND-09); offline vs operational feature separation (FND-10).

---

## 1. Design principle

The adapter is an **isolated, future operational component**. It must:

- Never bypass SHADOW_SIM (the only enabled execution mode; `LIVE_BLOCKED` is structural). `app/config.py` `ExecutionMode` has only `SHADOW_SIM` and `LIVE_BLOCKED`. XM Demo execution is a separate `DEMO` mode (proposed, not implemented), fail-closed, behind an independent authorization boundary. Demo execution is **not** classified as SHADOW_SIM.
- Never modify `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/simulation/engine.py`, or `app/symbol_validator.py` (protected files — capital-protection invariants and schema immutable at this stage). The adapter imports them read-only.
- Never touch Magic 1001 (baseline/foreign positions); the adapter owns Magic 2002 (APEX) only (`app/models.py` `ApexPosition.magic=2002`).
- Never introduce hardcoded broker symbol metadata; all contract/tick/volume/stop-level/trade-mode/point values must be read from the XM Demo MT5 terminal and validated through `app/symbol_validator.py` (fail-closed, no defaults) before sizing or order-building (FND-08; B-23/B-24).
- Never authenticate broker evidence at this stage: caller-supplied date/equity/positions/deals remain unverified (blockers B-5, B-6, B-18 remain open; FND-02…FND-05).

---

## 2. Reusable components (no changes required)

| Component | Path | Role in adapter design |
|-----------|------|------------------------|
| Execution mode & risk constants | `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` | `SHADOW_SIM` default; `LIVE_BLOCKED`; immutable `RISK_LIMITS` (0.5%/2.0%/1 pos/5 trades/3-loss/0.20 spread guard); staleness `_STALENESS_BY_BASE` (XAU 20s / BTC/ETH 15s); `M1_BAR_STALE_AFTER_SECONDS` 90s; HMAC key custody. Imported read-only. |
| SQLite schema & state | `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` | Schema v8, WAL, `BEGIN IMMEDIATE`, HMAC audit log, position reservation (slot 1: `reserved`/`submitted`/`open`), daily risk state, intents/trades/deals, restart reconciliation. Single DB at `~/apex-1m/state/apex-1m.db`. |
| Fail-closed risk gate | `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` | `evaluate_risk_proposal()` — mandatory broker context (broker date, broker properties, account currency, equity, timestamps), broker-date validation, day-start match with persisted state, unresolved-deal rejection, spread guard, SL/TP geometry, stops_level, tick-grid alignment, volume grid, atomic reservation. Rejects `REAL` account mode. |
| Symbol validator | `APEX-1M-Foundation-Remediated-v0.3.0/app/symbol_validator.py` | `validate_symbol_properties()` — fail-closed; requires explicit broker properties; no defaults, no symbol-name inference; `profit currency == account currency`; `trade_mode == FULL`. |
| Market Data Engine | `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/engine.py` | Tick ingestion, M1/M5 candle construction, quality states, spread metrics, snapshots, deterministic replay. Reusable for demo tick consumption if the adapter feeds ticks into the engine. |
| Market data models | `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/models.py` | `MarketTick` (source_timestamp, received_at, source_sequence), `MarketCandle`, `SymbolMetadata`, `MarketSnapshot` (`strategy_eligible` requires HEALTHY), `DataQuality`, `SpreadMetrics`. |
| Market data providers | `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/providers.py` | `MarketDataProvider` protocol + `CSVMarketDataProvider` + `SyntheticMarketDataProvider` + `FutureXMDemoProvider` (NotImplementedError placeholder — the natural home for a future XM MT5 Demo live provider; replay-oriented providers are not appropriate for live terminal data, FND-09). |
| Strategy Engine | `APEX-1M-Foundation-Remediated-v0.3.0/app/strategy/engine.py` | `StrategyEngine` — M5 direction / M1 entry, trend/breakout/range strategies. Immutable profiles for XAUUSD/BTCUSD/ETHUSD. |
| Pipeline Orchestrator | `APEX-1M-Foundation-Remediated-v0.3.0/app/pipeline/orchestrator.py` | `PipelineOrchestrator` — Market Data → Strategy → Simulation flow; execution-mode enforcement; synthetic research approval issuance. |
| Trade Simulation Engine | `APEX-1M-Foundation-Remediated-v0.3.0/app/simulation/engine.py` | `TradeSimulationEngine` — deterministic offline replay of signals against M1 bars; cost model; SL/TP resolution. Offline only — not extended or wrapped for Demo execution. |
| HMAC audit | `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` (`sign_payload`/`verify_hmac`/`get_hmac_key`); `app/db.py` (`broker_audit_log`) | HMAC-SHA256 audit logging; key at `~/.config/apex-1m/audit_hmac.key`; fail-closed key custody; append-only triggers. |

**No new files touch protected modules.** The adapter depends *on* `app/config`, `app/db`, `app/risk_engine`, `app/symbol_validator`, `app/market_data`, `app/strategy`, `app/simulation`, `app/pipeline` — read-only.

---

## 3. New components (to be added — not yet implemented)

Proposed package: `APEX-1M-Foundation-Remediated-v0.3.0/app/xm_mt5/` (new, isolated; imports only from the reusable components above, never writes to protected files). Demo-only.

| New component | Path | Responsibility |
|---------------|------|----------------|
| XM MT5 session manager | `app/xm_mt5/session.py` | Wraps the MetaTrader5 Python package: `initialize()`/`shutdown()`, `terminal_info()`/`account_info()` health probe, fail-fast on wrong server/login/demo identity, reconnect with backoff. Does not pass passwords; session is terminal-managed. |
| XM MT5 symbol resolver | `app/xm_mt5/symbols.py` | Resolves tradable symbol strings per account (`GOLD`/`GOLDmicro`/`GOLD#`/`GOLDm#`, `BTCUSD`, `ETHUSD`/`ETHUSD#`); queries `symbol_info()` for contract_size/tick_size/tick_value/digits/volume_min/step/max/stops_level/trade_mode/currency_profit/base_currency/point; populates broker properties; feeds `app/symbol_validator.py`. |
| XM MT5 market-data provider | `app/xm_mt5/provider.py` | Implements `MarketDataProvider` protocol: `ticks()`/`candles()` from `symbol_info_tick()`/`copy_rates_from*()`/`copy_ticks_from*()`. Each tick: `source_timestamp` (broker, `require_utc`), `received_at`, `source_sequence`. Dedupe `(source, symbol, sequence/timestamp/bid/ask)`; staleness per config; `STALE`/`DATA_GAP`/`RECOVERY_REQUIRED` quality states; reconnect with backoff. Replaces `FutureXMDemoProvider`'s NotImplementedError. Demo-only. |
| XM MT5 order translator | `app/xm_mt5/orders.py` | Translates a validated `TradeProposal` + `RiskDecision` into an `order_send()` request (TRADE_ACTION_DEAL) with Magic 2002, volume on the broker grid, SL/TP on the tick grid, respecting stops_level and spread guard. Request-building only at this stage; transmission is a future, authorized step. |
| XM MT5 position monitor | `app/xm_mt5/positions.py` | `positions_get()`/`position_get_by_ticket()`; filters Magic 2002 (APEX) vs Magic 1001 (foreign, ignored); produces `ApexPosition`/`ForeignPosition` snapshots for the risk gate; reports open positions for reconciliation. |
| XM MT5 closer | `app/xm_mt5/close.py` | Builds close requests (opposite-volume `TRADE_ACTION_DEAL` / `close_by`) for open APEX positions on SL/TP/expiry. Request-building only at this stage. |
| XM MT5 reconciler | `app/xm_mt5/reconcile.py` | `history_deals_get()`/`history_orders_get()` + `account_info()`; produces broker-confirmed absent intents and deal history for restart reconciliation; writes `reconciliation_reference` to the audit log. Does not authenticate evidence (blocker B-5) — the reference labels evidence, it does not authenticate it. |
| XM MT5 health monitor | `app/xm_mt5/health.py` | Terminal uptime, login identity vs configured demo, symbol availability, spread freshness vs staleness policy, reconnect state. |
| XM MT5 config | `app/xm_mt5/config.py` | Demo account configuration (server name, login, symbols, trade permissions) loaded from environment/files — never hardcoded credentials; secrets out of source. |

---

## 4. Execution-boundary changes

| Boundary element | Current state | Adapter impact | Change required? |
|------------------|---------------|----------------|------------------|
| Execution mode | `SHADOW_SIM` default; `LIVE_BLOCKED` structural; no `DEMO` member | Adapter order-building/transmission gated on a proposed fail-closed `DEMO` mode (FND-01), not `SHADOW_SIM`; today nothing is enabled | Yes — propose `DEMO` mode + authorization boundary in `app/config.py`; not implemented |
| Magic number | 2002 = APEX; 1001 = baseline/foreign (protected) | Adapter tags all its orders with Magic 2002; ignores Magic 1001 | No code change; adapter convention |
| Position reservation | Single SQLite slot, `reserved`→`submitted`→`open`; time never frees submitted/open claims | Adapter marks reservation `submitted` before any order-building; releases only via `release_reservation_after_reconciliation` with recorded reference, or `release_unsubmitted_reservation` for unsubmitted claims | No code change; adapter uses existing API |
| SHADOW_SIM | Offline deterministic simulation only | Unchanged — adapter is a separate future operational path behind authorization | None |
| Risk gate | Fail-closed `evaluate_risk_proposal()` | Adapter submits proposals through the same gate; no bypass | None |
| Audit log | `broker_audit_log` with HMAC v2 + append-only triggers | Adapter events (reservation, submission, reject, reconcile) written to the same log | No code change; adapter calls `log_audit_event` |

---

## 5. Protected-file dependencies (must NOT be modified)

| File | Why protected | Adapter relationship |
|------|---------------|----------------------|
| `app/config.py` | Immutable risk constants + HMAC key custody; `ExecutionMode` = SHADOW_SIM/LIVE_BLOCKED only | Imported read-only; proposed `DEMO` mode addition is a design decision, not implemented here |
| `app/db.py` | Schema v8, migrations, WAL, atomic reservations, audit | Imported read-only; reservation/release APIs used as-is |
| `app/risk_engine.py` | Fail-closed 8-level gate | Imported read-only; no bypass |
| `app/symbol_validator.py` | Fail-closed symbol validation, no defaults | Imported read-only; broker properties validated before use |
| `app/simulation/engine.py` | Deterministic offline simulation | Imported read-only — adapter does not extend or wrap it for execution |

---

## 6. Reservation and order lifecycle (Revision 2, FND-06/FND-07)

Existing DB reservation states (schema v8 `position_reservations`): `reserved`, `submitted`, `open` (CHECK-constrained). `order_intents.status`: `pending`, `executed`, `rejected`, `expired`. The adapter lifecycle documents the full set of outcomes and the crash/network behavior at every transition:

| Transition | Detection | Behavior on crash/network failure | Release rule |
|------------|-----------|-----------------------------------|--------------|
| Reserved → request prepared | Order request built from validated proposal + metadata | Claim stays `reserved`; TTL expires only unreserved claims (`expires_broker_ts <= broker_ts`) | `release_unsubmitted_reservation()` only when state = `reserved` |
| Request prepared → submission attempted | Request handed to terminal bridge | Outcome unknown → mark unknown, retain claim, reconcile on reconnect via idempotent `make_intent_id()` + broker snapshot | Never release on timeout |
| Submission attempted → broker acknowledged | Fill/reject confirmed by `positions_get`/`orders_get`/`history_deals_get` | Ambiguous → retain claim, block new entries, require broker reconciliation | Release only with broker-confirmed absent intents + reference |
| → open | Confirmed Magic 2002 position | Position open on broker → claim transitions to `open`; release only after reconciliation | `release_reservation_after_reconciliation()` |
| → rejected | Broker refusal (return codes, requote, invalid) | Record rejection in audit log; release claim | Audit-recorded release |
| → partially filled | Partial fill not yet settled | Unresolved; partial closes block new entries (risk engine) until broker-confirmed complete | Retain |
| → closed | Fully closed on broker | Release after reconciliation | Reconciliation-gated |
| → unknown | Network/terminal drop mid-transition | Retain; reconcile; never infer absence from silence | Reconciliation-gated |

**Invariant:** never release a possibly submitted order based only on timeout (enforced: `release_unsubmitted_reservation` rejects `submitted`/`open` states; restart reconciliation requires `broker_confirmed_absent_intents` + `reconciliation_reference`).

---

## 7. Failure and recovery scenarios

| Scenario | Detection | Recovery action | Boundary respected? |
|----------|-----------|-----------------|---------------------|
| MT5 terminal not running / not logged in | `initialize()` or `account_info()` fails; health probe fails fast | Adapter refuses to build orders; logs `TERMINAL_UNAVAILABLE`; no order-building | Yes — no execution |
| Wrong server or login identity | `account_info().login`/server != configured demo | Fail fast; log identity mismatch; require operator correction | Yes — no execution |
| Symbol not in Market Watch / metadata missing | `symbol_info()` returns None or fails validator | Symbol disabled; `SYMBOL_NOT_ENABLED` rejection; no sizing | Yes — fail closed |
| Spread exceeds guard (spread/SL > 0.20) | Risk engine spread guard | Proposal rejected (`P1: spread guard failed`); no reservation | Yes |
| SL/TP violates stops_level or tick grid | Risk engine / validator | Proposal rejected (`P0: ... stops_level` / tick alignment); no reservation | Yes |
| Position slot already held (Magic 2002 open) | Risk engine concurrency check | `P1: maximum one APEX position already open` | Yes |
| Daily trade cap (5) or drawdown lock (2.0%) reached | Risk engine | `P1: daily executed-trade cap reached` / `P0: daily drawdown lock active` | Yes |
| 3-loss cooldown active | Risk engine | `P1: 3-loss cooldown active` | Yes |
| Order partially filled / unresolved | Position monitor + reconciliation | Unresolved partial closes block new entries; `UNRESOLVED_DEAL_MAX_AGE_SECONDS` | Yes |
| Restart with dispatched (submitted/open) claim | `reconcile_on_restart()` + `reservation_requires_broker_reconciliation` | Claim held; released only with `broker_confirmed_absent_intents` + recorded `reconciliation_reference` | Yes — time never frees it |
| Network/terminal mid-session drop | Health monitor; heartbeat | Pause order-building; queue; resume on reconnect; no duplicate intents (deterministic `make_intent_id`) | Yes — idempotent intent IDs |

---

## 8. Testing requirements

| Test area | Requirement |
|-----------|-------------|
| Unit tests for new `app/xm_mt5/*` modules | Mock the MetaTrader5 package (no real terminal); cover session health probe, symbol resolution, order-request building, position filtering by magic, close-request building, reconciler output shape |
| Symbol validation tests | Feed demo-observed metadata (contract sizes, tick grids, volume steps, stops_level, trade_mode, point) through `validate_symbol_properties`; confirm fail-closed on missing/invalid fields; profit-currency == account-currency rule |
| Risk gate integration | Confirm adapter proposals pass through `evaluate_risk_proposal()` unchanged; confirm rejection codes propagate; confirm position reservation/release via `app/db` |
| Pipeline integration | Confirm `PipelineOrchestrator.run_portfolio()` can consume adapter signals in SHADOW_SIM; execution-mode enforcement still triggers for non-SHADOW_SIM |
| Offline CI | `pytest` (requirements-ci.txt), `compileall app tests tools`, `python tools/static_audit.py` — must pass with the new package added |
| No broker/MT5 tests | Tests must not connect to XM or MT5; no credentials in repo; no OrderSend |

---

## 9. Conclusion

The smallest safe architecture keeps **all existing protected files untouched** and adds an isolated `app/xm_mt5/` package that depends read-only on the existing market-data, strategy, risk, simulation, pipeline, and database layers. Revision 2 corrects the execution-mode architecture: Demo execution is a separate fail-closed `DEMO` mode, not SHADOW_SIM, gated behind independent authorization (not granted). The adapter is a **future, demo-only operational path**; it does not bypass any safety boundary and requires independent authorization before any order-building or transmission code is enabled. Every broker-specific value is deferred to XM Demo verification per `XM_SYMBOL_SPECIFICATIONS.md`.