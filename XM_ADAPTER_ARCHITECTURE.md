# XM Adapter Architecture — APEX-1M

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Scope:** Proposed smallest safe architectural changes for an isolated XM MT5 Demo adapter.
**Status:** architecture proposal only — no implementation, no XM/MT5 connection, no credentials.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified; no live execution.

---

## 1. Design principle

The adapter is an **isolated, future operational component** behind the existing SHADOW_SIM execution mode. It must:

- Never bypass SHADOW_SIM (the only permitted execution mode; `LIVE_BLOCKED` is structural).
- Never modify `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/simulation/engine.py`, or `app/symbol_validator.py` (protected files — the capital-protection invariants and schema are immutable at this stage).
- Never touch Magic 1001 (baseline/foreign positions); the adapter owns Magic 2002 (APEX) only.
- Never introduce hardcoded broker symbol metadata; all contract/tick/volume/stop-level values must be read from the XM Demo MT5 terminal via the symbol validator (`app/symbol_validator.py`, fail-closed, no defaults).
- Never authenticate broker evidence at this stage (caller-supplied date/equity/positions/deals remain unverified — blockers B-5, B-6, B-18 remain open).

---

## 2. Reusable components (no changes required)

| Component | Path | Role in adapter design |
|-----------|------|------------------------|
| Execution mode & risk constants | `app/config.py` | `SHADOW_SIM` default; `LIVE_BLOCKED`; immutable `RISK_LIMITS` (0.5%/2.0%/1 pos/5 trades/3-loss/0.20 spread guard). Imported read-only by risk and strategy. |
| SQLite schema & state | `app/db.py` | Schema v8, WAL, `BEGIN IMMEDIATE`, HMAC audit log, position reservation (slot 1), daily risk state, intents/trades/deals, restart reconciliation. Single DB at `~/apex-1m/state/apex-1m.db`. |
| Fail-closed risk gate | `app/risk_engine.py` | `evaluate_risk_proposal()` — 8-level gate: daily lock, REAL-mode block, mandatory broker context, symbol validation, staleness, drawdown, unresolved deals, trade cap, cooldown, concurrency, netting guard, SL/TP geometry, stops_level, tick-grid alignment, spread guard, lot sizing (0.5% budget, max of contract_loss/tick_loss), volume grid, atomic position reservation. |
| Symbol validator | `app/symbol_validator.py` | `validate_symbol_properties()` — fail-closed; requires explicit broker properties (symbol, base_currency, contract_size, tick_size, tick_value, point, volume_min/step/max, stops_level, trade_mode, currency_profit); no defaults, no symbol-name inference, profit currency must equal account currency. |
| Market Data Engine | `app/market_data/engine.py` | Tick ingestion, M1/M5 candle construction, quality states, spread metrics, snapshots, deterministic replay. Reusable for demo tick consumption if the adapter feeds ticks into the engine. |
| Market data models | `app/market_data/models.py` | `MarketTick`, `MarketCandle`, `SymbolMetadata` (contract_size, tick_size, tick_value, digits, volume_min/max/step, profit_currency, etc.), `MarketSnapshot`, `DataQuality`. |
| Market data providers | `app/market_data/providers.py` | `MarketDataProvider` protocol + `CSVMarketDataProvider` + `SyntheticMarketDataProvider` + `FutureXMDemoProvider` (NotImplementedError placeholder — the natural home for a future XM MT5 demo provider). |
| Strategy Engine | `app/strategy/engine.py` | `StrategyEngine` — M5 direction / M1 entry, trend/breakout/range strategies, EMA20/50, VWAP, volume, regime detection, candidate selection, `MarketScanResult`. Immutable profiles for XAUUSD/BTCUSD/ETHUSD. |
| Pipeline Orchestrator | `app/pipeline/orchestrator.py` | `PipelineOrchestrator` — Market Data → Strategy → Simulation flow; `run()`/`run_multi()`/`run_portfolio()`; execution-mode enforcement; synthetic research approval issuance; result assembly. |
| Trade Simulation Engine | `app/simulation/engine.py` | `TradeSimulationEngine` — deterministic offline replay of signals against M1 bars; cost model; SL/TP resolution; equity ledger; loss-streak/cooldown/daily-lock; risk-approval identity checks (SIM-01…SIM-05). |
| Simulation models | `app/simulation/models.py` | `RiskApproval`, `StrategySignal`, `QuoteBar`, `CostSchedule`, `SimulationResult`, `SimulatedTrade`, `RejectionCode`. |
| HMAC audit | `app/config.py` (`sign_payload`/`verify_hmac`/`get_hmac_key`) | HMAC-SHA256 audit logging; key at `~/.config/apex-1m/audit_hmac.key`; fail-closed key custody. |

---

## 3. New components (to be added — not yet implemented)

Proposed package: `app/xm_mt5/` (new, isolated; imports only from the reusable components above, never writes to protected files).

| New component | Path | Responsibility |
|---------------|------|----------------|
| XM MT5 session manager | `app/xm_mt5/session.py` | Wraps the MetaTrader5 Python package: `initialize()`/`shutdown()`, `terminal_info()`/`account_info()` health probe, fail-fast on wrong server/login/demo identity, reconnect with backoff. Does not pass passwords; session is terminal-managed. |
| XM MT5 symbol resolver | `app/xm_mt5/symbols.py` | Resolves tradable symbol strings per account (`GOLD`/`GOLDmicro`/`GOLD#`/`GOLDm#`, `BTCUSD`, `ETHUSD`/`ETHUSD#`); queries `symbol_info()` for contract_size/tick_size/tick_value/digits/volume_min/step/max/stops_level/trade_mode/currency_profit; populates `SymbolMetadata`; feeds `app/symbol_validator.py`. |
| XM MT5 market-data provider | `app/xm_mt5/provider.py` | Implements `MarketDataProvider` protocol: `ticks()`/`candles()` from `symbol_info_tick()`/`copy_rates_from*()`/`copy_ticks_from*()`; replaces `FutureXMDemoProvider`'s NotImplementedError. Demo-only. |
| XM MT5 order translator | `app/xm_mt5/orders.py` | Translates a validated `TradeProposal` + `RiskDecision` into an `order_send()` request (TRADE_ACTION_DEAL) with Magic 2002, volume on the broker grid, SL/TP on the tick grid, respecting stops_level and spread guard. No OrderSend at this stage — builds the request object only; transmission is a future, authorized step. |
| XM MT5 position monitor | `app/xm_mt5/positions.py` | `positions_get()`/`position_get_by_ticket()`; filters Magic 2002 (APEX) vs Magic 1001 (foreign, ignored); produces `ApexPosition`/`ForeignPosition` snapshots for the risk gate; reports open positions for reconciliation. |
| XM MT5 closer | `app/xm_mt5/close.py` | Builds close requests (opposite-volume `TRADE_ACTION_DEAL` / `close_by`) for open APEX positions on SL/TP/expiry. Request-building only at this stage. |
| XM MT5 reconciler | `app/xm_mt5/reconcile.py` | `history_deals_get()`/`history_orders_get()` + `account_info()`; produces broker-confirmed absent intents and deal history for restart reconciliation; writes `reconciliation_reference` to the audit log. Does not authenticate evidence (blocker B-5). |
| XM MT5 health monitor | `app/xm_mt5/health.py` | Terminal uptime, login identity vs configured demo, symbol availability, spread freshness vs staleness policy (XAU 20s / BTC/ETH 15s / M1 bar 90s), reconnect state. |
| XM MT5 config | `app/xm_mt5/config.py` | Demo account configuration (server name, login, symbols, trade permissions) loaded from environment/files — never hardcoded credentials; secrets out of source. |

**No new files touch protected modules.** The adapter depends *on* `app/config`, `app/db`, `app/risk_engine`, `app/symbol_validator`, `app/market_data`, `app/strategy`, `app/simulation`, `app/pipeline` — read-only.

---

## 4. Execution-boundary changes

| Boundary element | Current state | Adapter impact | Change required? |
|------------------|---------------|----------------|------------------|
| Execution mode | `SHADOW_SIM` default; `LIVE_BLOCKED` structural | Adapter operates only when `get_execution_mode() == SHADOW_SIM`; never enables LIVE | No code change; adapter reads mode |
| Magic number | 2002 = APEX; 1001 = baseline/foreign (protected) | Adapter tags all its orders with Magic 2002; ignores Magic 1001 | No code change; adapter convention |
| Position reservation | Single SQLite slot, `reserved`→`submitted`→`open`; time never frees submitted/open claims | Adapter marks reservation `submitted` before any order-building; releases only via `release_reservation_after_reconciliation` with recorded reference | No code change; adapter uses existing API |
| SHADOW_SIM | Offline deterministic simulation only | Unchanged — adapter is a separate future operational path behind authorization | None |
| Risk gate | Fail-closed `evaluate_risk_proposal()` | Adapter submits proposals through the same gate; no bypass | None |
| Audit log | `broker_audit_log` with HMAC v2 + append-only triggers | Adapter events (reservation, submission, fill, reject, reconcile) written to the same log | No code change; adapter calls `log_audit_event` |

---

## 5. Protected-file dependencies (must NOT be modified)

| File | Why protected | Adapter relationship |
|------|---------------|----------------------|
| `app/config.py` | Immutable risk constants + HMAC key custody | Imported read-only (`RISK_LIMITS`, `ExecutionMode`, `get_hmac_key`, `sign_payload`, `verify_hmac`) |
| `app/db.py` | Schema v8, migrations, WAL, atomic reservations, audit | Imported read-only (`ApexDB`, `reserve_apex_position`, `transition_position_reservation`, `release_reservation_after_reconciliation`, `log_audit_event`, `verify_audit_log`) |
| `app/risk_engine.py` | Fail-closed 8-level gate | Imported read-only (`evaluate_risk_proposal`) |
| `app/symbol_validator.py` | Fail-closed symbol validation, no defaults | Imported read-only (`validate_symbol_properties`) |
| `app/simulation/engine.py` | Deterministic offline simulation | Imported read-only (`TradeSimulationEngine`) — adapter does not extend or wrap it for execution |

---

## 6. Failure and recovery scenarios

| Scenario | Detection | Recovery action | Boundary respected? |
|----------|-----------|-----------------|---------------------|
| MT5 terminal not running / not logged in | `initialize()` or `account_info()` fails; health probe fails fast | Adapter refuses to build orders; logs `TERMINAL_UNAVAILABLE`; no order-building | Yes — no execution |
| Wrong server or login identity | `account_info().login` / server != configured demo | Fail fast; log identity mismatch; require operator correction | Yes — no execution |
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

## 7. Testing requirements

| Test area | Requirement |
|-----------|-------------|
| Unit tests for new `app/xm_mt5/*` modules | Mock the MetaTrader5 package (no real terminal); cover session health probe, symbol resolution, order-request building, position filtering by magic, close-request building, reconciler output shape |
| Symbol validation tests | Feed demo-observed metadata (contract sizes, tick grids, volume steps, stops_level) through `validate_symbol_properties`; confirm fail-closed on missing/invalid fields; confirm profit-currency == account-currency rule |
| Risk gate integration | Confirm adapter proposals pass through `evaluate_risk_proposal()` unchanged; confirm rejection codes propagate; confirm position reservation/release via `app/db` |
| Pipeline integration | Confirm `PipelineOrchestrator.run_portfolio()` can consume adapter signals in SHADOW_SIM; execution-mode enforcement still triggers for non-SHADOW_SIM |
| Offline CI | `pytest` (requirements-ci.txt), `compileall app tests tools`, `python tools/static_audit.py` — must pass with the new package added |
| No broker/MT5 tests | Tests must not connect to XM or MT5; no credentials in repo; no OrderSend | 

---

## 8. Conclusion

The smallest safe architecture keeps **all existing protected files untouched** and adds an isolated `app/xm_mt5/` package that depends read-only on the existing market-data, strategy, risk, simulation, pipeline, and database layers. The adapter is a **future, demo-only operational path** behind SHADOW_SIM and the fail-closed risk gate; it does not bypass any safety boundary and requires independent authorization (currently not granted) before any order-building or transmission code is enabled. Every broker-specific value is deferred to XM Demo verification per `XM_SYMBOL_SPECIFICATIONS.md`.
