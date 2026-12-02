# XM Adapter Architecture — APEX-1M (Revision 3)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `fbdc1d63333b38f4451791b423cc1d04fe6affc9`).
**Scope:** Proposed architectural changes for an isolated XM MT5 Demo adapter. Architecture proposal only — no implementation, no XM/MT5 connection, no credentials.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified; no live execution.
**Corrections applied (Revision 3):** exact reservation/order lifecycle with per-event DB-state mapping and crash behavior (R3-01); strict ambiguous-submission recovery policy, no blind retry (R3-02); broker evidence trust model — terminal observation / locally HMAC-captured / independently authenticated broker-origin are not equivalent (R3-03); three separate SHADOW_SIM / future DEMO / cross-boundary test boundaries (R3-04); live tick identity from documented MT5 fields, no assumed monotonic sequence (R3-05). Revision 2 corrections retained (FND-01…FND-12); `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` remains the unchanged Revision 2 record; `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` is the Revision 3 resolution register.

---

## 1. Design principle

The adapter is an **isolated, future operational component**. It must:

- Never bypass SHADOW_SIM (the only enabled execution mode; `LIVE_BLOCKED` is structural). `app/config.py` `ExecutionMode` has only `SHADOW_SIM` and `LIVE_BLOCKED`. XM Demo execution is a separate `DEMO` mode (proposed, not implemented), fail-closed, behind an independent authorization boundary. Demo execution is **not** classified as SHADOW_SIM.
- Never modify `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/simulation/engine.py`, or `app/symbol_validator.py` (protected files — capital-protection invariants and schema immutable at this stage). The adapter imports them read-only.
- Never touch Magic 1001 (baseline/foreign positions); the adapter owns Magic 2002 (APEX) only (`app/models.py` `ApexPosition.magic=2002`).
- Never introduce hardcoded broker symbol metadata; all contract/tick/volume/stop-level/trade-mode/point values must be read from the XM Demo MT5 terminal and validated through `app/symbol_validator.py` (fail-closed, no defaults) before sizing or order-building (FND-08; B-23/B-24).
- Never authenticate broker evidence at this stage: caller-supplied date/equity/positions/deals remain unverified (blockers B-5, B-6, B-18 remain open; FND-02…FND-05).
- **Evidence trust model (R3-03):** three categories are tracked separately and are never treated as equivalent:
  1. *Terminal-returned observation* — data returned by the locally logged-in MT5 terminal (`account_info()`, `positions_get()`, `orders_get()`, `history_orders_get()`, `history_deals_get()`). Unauthenticated by the adapter; may be stale, partial, or limited by history window.
  2. *Locally captured evidence* — terminal observations persisted to `broker_audit_log` under the HMAC-SHA256 chain with append-only triggers. Authenticates local capture integrity and time-ordering only; does not prove broker origin.
  3. *Independently authenticated broker-origin evidence* — evidence whose origin and integrity can be independently established. **None currently available; blockers B-5, B-6, B-18 remain [BLOCKED].** A locally generated `reconciliation_reference` (caller string, ≤200 chars) *labels* evidence in the audit log; it does not *authenticate* it.

---

## 2. Reusable components (no changes required)

|| Component | Path | Role in adapter design ||
|-----------|------|--------------------------||
| Execution mode & risk constants | `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` | `SHADOW_SIM` default; `LIVE_BLOCKED`; immutable `RISK_LIMITS` (0.5%/2.0%/1 pos/5 trades/3-loss/0.20 spread guard); staleness `_STALENESS_BY_BASE` (XAU 20s / BTC/ETH 15s); `M1_BAR_STALE_AFTER_SECONDS` 90s; HMAC key custody. Imported read-only. |
| SQLite schema & state | `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` | Schema v8, WAL, `BEGIN IMMEDIATE`, HMAC audit log, position reservation (slot 1: `reserved`/`submitted`/`open`), daily risk state, intents/trades/deals, restart reconciliation. Single DB at `~/apex-1m/state/apex-1m.db`. **Lifecycle states beyond `reserved`/`submitted`/`open` are not representable in schema v8 — see §6 (R3-01).** |
| Fail-closed risk gate | `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` | `evaluate_risk_proposal()` — mandatory broker context (broker date, broker properties, account currency, equity, timestamps), broker-date validation, day-start match with persisted state, unresolved-deal rejection, spread guard, SL/TP geometry, stops_level, tick-grid alignment, volume grid, atomic reservation. Rejects `REAL` account mode. |
| Symbol validator | `APEX-1M-Foundation-Remediated-v0.3.0/app/symbol_validator.py` | `validate_symbol_properties()` — fail-closed; requires explicit broker properties; no defaults, no symbol-name inference; `profit currency == account currency`; `trade_mode == FULL`. |
| Market Data Engine | `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/engine.py` | Tick ingestion, M1/M5 candle construction, quality states, spread metrics, snapshots, deterministic replay. Reusable for demo tick consumption if the adapter feeds ticks into the engine. |
| Market data models | `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/models.py` | `MarketTick` (`source_timestamp`, `received_at`, `source_sequence`), `MarketCandle`, `SymbolMetadata`, `MarketSnapshot` (`strategy_eligible` requires HEALTHY), `DataQuality`, `SpreadMetrics`. |
| Market data providers | `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/providers.py` | `MarketDataProvider` protocol + `CSVMarketDataProvider` + `SyntheticMarketDataProvider` + `FutureXMDemoProvider` (NotImplementedError placeholder — the natural home for a future XM MT5 Demo live provider; replay-oriented providers are not appropriate for live terminal data, FND-09). |
| Strategy Engine | `APEX-1M-Foundation-Remediated-v0.3.0/app/strategy/engine.py` | `StrategyEngine` — M5 direction / M1 entry, trend/breakout/range strategies. Immutable profiles for XAUUSD/BTCUSD/ETHUSD. |
| Pipeline Orchestrator | `APEX-1M-Foundation-Remediated-v0.3.0/app/pipeline/orchestrator.py` | `PipelineOrchestrator` — Market Data → Strategy → Simulation flow; execution-mode enforcement; synthetic research approval issuance. |
| Trade Simulation Engine | `APEX-1M-Foundation-Remediated-v0.3.0/app/simulation/engine.py` | `TradeSimulationEngine` — deterministic offline replay of signals against M1 bars; cost model; SL/TP resolution. Offline only — not extended or wrapped for Demo execution. |
| HMAC audit | `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` (`sign_payload`/`verify_hmac`/`get_hmac_key`); `app/db.py` (`broker_audit_log`) | HMAC-SHA256 audit logging; key at `~/.config/apex-1m/audit_hmac.key`; fail-closed key custody; append-only triggers. Authenticates **local capture only** — not broker origin (R3-03). |

**No new files touch protected modules.** The adapter depends *on* `app/config`, `app/db`, `app/risk_engine`, `app/symbol_validator`, `app/market_data`, `app/strategy`, `app/simulation`, `app/pipeline` — read-only.

---

## 3. New components (to be added — not yet implemented)

Proposed package: `APEX-1M-Foundation-Remediated-v0.3.0/app/xm_mt5/` (new, isolated; imports only from the reusable components above, never writes to protected files). Demo-only.

|| New component | Path | Responsibility ||
|---------------|------|------------------||
| XM MT5 session manager | `app/xm_mt5/session.py` | Wraps the MetaTrader5 Python package: `initialize()`/`shutdown()`, `terminal_info()`/`account_info()` health probe, fail-fast on wrong server/login/demo identity, reconnect with backoff. Does not pass passwords; session is terminal-managed. |
| XM MT5 symbol resolver | `app/xm_mt5/symbols.py` | Resolves tradable symbol strings per account (`GOLD`/`GOLDmicro`/`GOLD#`/`GOLDm#`, `BTCUSD`, `ETHUSD`/`ETHUSD#`); queries `symbol_info()` for contract_size/tick_size/tick_value/digits/volume_min/step/max/stops_level/trade_mode/currency_profit/base_currency/point; populates broker properties; feeds `app/symbol_validator.py`. |
| XM MT5 market-data provider | `app/xm_mt5/provider.py` | Implements `MarketDataProvider` protocol: `ticks()`/`candles()` from `symbol_info_tick()`/`copy_rates_from*()`/`copy_ticks_from*()`. Each tick: `source_timestamp` (broker, `require_utc`), `received_at`, `source_sequence`. **Tick identity per R3-05:** MT5 exposes no guaranteed unique monotonic sequence (MqlTick fields: `time`, `bid`, `ask`, `last`, `volume`, `time_msc`, `flags`, `volume_real`); `source_sequence` is a conservative composite of `(source, symbol, time_msc, bid, ask, volume, flags)` with documented collision limitations, never broker-authenticated. Dedupe on the composite; staleness per config; `STALE`/`DATA_GAP`/`RECOVERY_REQUIRED` quality states; reconnect with backoff. Replaces `FutureXMDemoProvider`'s NotImplementedError. Demo-only. |
| XM MT5 order translator | `app/xm_mt5/orders.py` | Translates a validated `TradeProposal` + `RiskDecision` into an `order_send()` request (TRADE_ACTION_DEAL) with Magic 2002, volume on the broker grid, SL/TP on the tick grid, respecting stops_level and spread guard. Request-building only at this stage; transmission is a future, authorized step. |
| XM MT5 position monitor | `app/xm_mt5/positions.py` | `positions_get()`/`position_get_by_ticket()`; filters Magic 2002 (APEX) vs Magic 1001 (foreign, ignored); produces `ApexPosition`/`ForeignPosition` snapshots for the risk gate; reports open positions for reconciliation. |
| XM MT5 closer | `app/xm_mt5/close.py` | Builds close requests (opposite-volume `TRADE_ACTION_DEAL` / `close_by`) for open APEX positions on SL/TP/expiry. Request-building only at this stage. |
| XM MT5 reconciler | `app/xm_mt5/reconcile.py` | `history_deals_get()`/`history_orders_get()` + `account_info()`; produces broker-confirmed absent intents and deal history for restart reconciliation; writes `reconciliation_reference` to the audit log. Does not authenticate evidence (blocker B-5) — the reference labels evidence, it does not authenticate it (R3-03). |
| XM MT5 health monitor | `app/xm_mt5/health.py` | Terminal uptime, login identity vs configured demo, symbol availability, spread freshness vs staleness policy, reconnect state. |
| XM MT5 config | `app/xm_mt5/config.py` | Demo account configuration (server name, login, symbols, trade permissions) loaded from environment/files — never hardcoded credentials; secrets out of source. |

---

## 4. Execution-boundary changes

|| Boundary element | Current state | Adapter impact | Change required? ||
|------------------|---------------|----------------|----------------|------------------|
| Execution mode | `SHADOW_SIM` default; `LIVE_BLOCKED` structural; no `DEMO` member | Adapter order-building/transmission gated on a proposed fail-closed `DEMO` mode (FND-01), not `SHADOW_SIM`; today nothing is enabled | Yes — propose `DEMO` mode + authorization boundary in `app/config.py`; not implemented |
| Magic number | 2002 = APEX; 1001 = baseline/foreign (protected) | Adapter tags all its orders with Magic 2002; ignores Magic 1001 | No code change; adapter convention |
| Position reservation | Single SQLite slot, `reserved`→`submitted`→`open`; time never frees submitted/open claims | Reservation stays `reserved` while the order request is built and validated. `submitted` is marked **only when the validated request is handed to the terminal bridge** (submission attempted), not before order-building. Release only via `release_reservation_after_reconciliation()` with recorded reference, or `release_unsubmitted_reservation()` for `reserved`-only claims | No code change; adapter uses existing API (lifecycle corrected in §6, R3-01) |
| SHADOW_SIM | Offline deterministic simulation only | Unchanged — adapter is a separate future operational path behind authorization | None |
| Risk gate | Fail-closed `evaluate_risk_proposal()` | Adapter submits proposals through the same gate; no bypass | None |
| Audit log | `broker_audit_log` with HMAC v2 + append-only triggers | Adapter events (reservation, submission, reject, reconcile) written to the same log; entries labeled by evidence category per R3-03 | No code change; adapter calls `log_audit_event` |

---

## 5. Protected-file dependencies (must NOT be modified)

|| File | Why protected | Adapter relationship ||
|------|---------------|----------------------||
| `app/config.py` | Immutable risk constants + HMAC key custody; `ExecutionMode` = SHADOW_SIM/LIVE_BLOCKED only | Imported read-only; proposed `DEMO` mode addition is a design decision, not implemented here |
| `app/db.py` | Schema v8, migrations, WAL, atomic reservations, audit | Imported read-only; reservation/release APIs used as-is (lifecycle states limited to `reserved`/`submitted`/`open`) |
| `app/risk_engine.py` | Fail-closed 8-level gate | Imported read-only; no bypass |
| `app/symbol_validator.py` | Fail-closed symbol validation, no defaults | Imported read-only; broker properties validated before use |
| `app/simulation/engine.py` | Deterministic offline simulation | Imported read-only — adapter does not extend or wrap it for execution |

---

## 6. Reservation and order lifecycle (Revision 3, R3-01 — replaces FND-06/FND-07 narrative)

Existing DB reservation states (schema v8 `position_reservations`): `reserved`, `submitted`, `open` (CHECK-constrained). `order_intents.status`: `pending`, `executed`, `rejected`, `expired`. The table below documents the **exact lifecycle** mapping the ten logical events to logical states, representable DB states, required DB operations, durability, crash recovery, and release rules. Where schema v8 cannot represent a distinction, that is stated explicitly; no claim is made that schema v8 fully supports the lifecycle.

| # | Logical event | Logical state | Existing DB state (schema v8) | Required DB operation | Durable? | Crash recovery behavior | May the reservation be released? |
|---|---------------|---------------|-------------------------------|-----------------------|----------|-------------------------|----------------------------------|
| 1 | Risk approval granted | `risk_approved` — in-memory RiskDecision; no slot claimed yet | None representable. No reservation row; `order_intents` may not exist yet. | None (decision is in-memory). Optionally `insert_intent()` with `status='pending'` before claiming the slot. | Intent row durable if written; the approval itself is not a durable reservation. | Restart re-runs risk evaluation; no slot held, so no orphaned claim. | N/A — nothing reserved. |
| 2 | Position slot reserved | `reserved` | `position_reservations.state='reserved'` (slot 1), TTL `expires_broker_ts` | `reserve_apex_position()` — atomic `BEGIN IMMEDIATE` slot claim; deletes only expired `reserved` claims (`expires_broker_ts <= broker_ts`). | Yes — committed row. | Claim survives restart. `reserved` claims expire only by broker_ts TTL; never by wall-clock timeout. | Yes — `release_unsubmitted_reservation()` only while state=`reserved` and before dispatch. |
| 3 | Order request constructed | `request_prepared` — request object built from validated proposal + metadata; not transmitted | **Not representable** — schema v8 has no state between `reserved` and `submitted`. | None (in-memory object). `request_fingerprint` on the reservation (existing column) binds the rebuilt request to the claim. | No — in-memory only; rebuildable from persisted intent + fingerprint. | Resume from `reserved`: rebuild the request from the persisted intent; never infer submission occurred. | Yes — claim still `reserved`; `release_unsubmitted_reservation()` allowed. |
| 4 | Request validated | `request_validated` — SL/TP geometry, stops_level, tick grid, volume grid, spread guard checked | **Not representable** — schema v8 has no validation state. | None. Validation failure → no state change; return to `reserved` and release via `release_unsubmitted_reservation()`. | No. | Rebuild + re-validate from the persisted intent on restart. | Yes — still `reserved`. |
| 5 | Request handed to the terminal bridge | `submitted` — submission attempted; outcome pending | `position_reservations.state='submitted'` (representable; monotonic `reserved`→`submitted`). | `transition_position_reservation(intent_id, 'submitted')` at hand-off. | Yes — committed row. | Claim survives restart as `submitted`. **Outcome is ambiguous until a broker snapshot classifies it.** Restart reconciliation required; never release by timeout. | **No.** Not by timeout. Only `release_reservation_after_reconciliation()` with `broker_confirmed_absent_intents` + `reconciliation_reference`. |
| 6 | Submission outcome received or becomes ambiguous | `acknowledged` (response classified) or `unknown` (no response — network/terminal drop) | `submitted` persists. **`unknown`/`ambiguous` is not representable** as a distinct reservation state in schema v8. | Audit-log record (`ORDER_SUBMITTED` / `SUBMISSION_AMBIGUOUS` with detail); no state transition until outcome classified. | Audit record durable; state stays `submitted`. | On restart, `reservation_requires_broker_reconciliation=true`; reconcile before any new entry. Retain the reservation; stop new entries. | **No.** |
| 7 | Broker acknowledgement confirmed | `acknowledged` — outcome classified (filled / rejected / expired) via broker snapshot matched on Magic 2002 + comment/intent correlation + broker ticket/deal/position | No distinct `acknowledged` state; `order_intents.status` `executed`/`rejected` only after resolution — **not representable** pre-resolution. | Audit-log record with broker ticket/deal ids; intent status update requires a future API. | Audit durable; status update requires future API. | Reconcile against broker snapshot; matched outcomes resolve; unmatched → stay `submitted`, new entries blocked. | Rejected → release with audit record after reconciliation. Filled → proceed to event 8. |
| 8 | Position opened or partially filled | `open` (confirmed Magic 2002 position) or `partially_filled` (unresolved) | `state='open'` representable for a full fill; `trades.status='open'`. **`partially_filled` is not representable** as a distinct reservation state. | `transition_position_reservation('open')` on confirmed fill; record trade. Partial fill → retain claim (future `partially_filled` state required); unresolved partial closes block new entries. | Yes. | Open position reconciled via `positions_get()` (Magic 2002); partial fill retained; no new entries until broker-confirmed complete. | Full fill → release only after reconciliation. Partial fill → **No** (retain). |
| 9 | Position closed or rejected | `closed` / `rejected` | `trades.status='closed'`/`'rejected'`; `order_intents.status='rejected'`. **Reservation `rejected` not representable** (CHECK constraint lacks it). | Audit record; release reservation via `release_reservation_after_reconciliation()` with broker-confirmed absence + reference; close recorded in `processed_deals`/`logical_trade_outcomes`. | Yes. | Re-reconcile on restart; never infer closure from local silence. | Yes — only after reconciliation-gated release. |
| 10 | Reconciliation completed | `reconciled` | **Not representable** — no reconciliation-completed marker; `reconciliation_reference` survives only in the audit-log detail. | Audit-log `RESERVATION_RECONCILED` with reference; reservation row deleted on release. | Audit durable. | Reconciliation re-runs on every restart until all dispatched claims are settled by broker evidence. | Release already occurred at event 7 or 9, gated on the recorded reference. |

**Invariant (enforced by existing code):** never release a possibly submitted order based only on timeout — `release_unsubmitted_reservation()` rejects `submitted`/`open` states; restart reconciliation requires `broker_confirmed_absent_intents` + recorded `reconciliation_reference` (R3-02 governs what evidence suffices).

**Schema v8 cannot represent:** `request_prepared`, `request_validated`, `submission_attempted`/`unknown`/`ambiguous`, `partially_filled`, reservation `rejected`, and `reconciled` as distinct states; and `order_intents` has no broker correlation columns (ticket, deal, position, comment).

**Future schema/API changes required (documented only — not implemented):**
- Extend `position_reservations.state` CHECK with `preparing`, `submitting`, `partially_filled`, `rejected`, `closed`, `unknown` (or a sidecar `submission_outcome` column), and add broker correlation columns to `order_intents` (`broker_ticket`, `broker_deal`, `broker_position`, `correlation_comment`, `submission_attempted_ts`, `outcome_source`).
- Add an intent-outcome/ambiguous-submission evidence table keyed by `intent_id`.
- New APIs: `mark_submission_attempted(intent_id)`, `record_broker_outcome(intent_id, outcome, ticket, deal_id, source)`, `reconcile_on_restart()` requiring an authenticated broker snapshot rather than a caller string only.
- All such changes remain behind blockers B-2/B-3/B-5/B-6/B-18 and the DEMO authorization boundary; nothing in this revision modifies `app/db.py`.

---

## 7. Failure and recovery scenarios

|| Scenario | Detection | Recovery action | Boundary respected? ||
|----------|-----------|-----------------|---------------------||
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
| Network/terminal mid-session drop | Health monitor; heartbeat | Pause order-building; queue; resume on reconnect; no duplicate intents | Yes — idempotent intent IDs |

### Strict recovery policy for ambiguous submissions (R3-02)

**Failure mode analyzed:** client submits a request → terminal or network connection drops → the broker may have accepted the order → the client does not receive the response → the application restarts.

1. **Identifier generated before submission:** `make_intent_id()` (`app/db.py`) = `APEX1M_<ASSET>_<PLAYBOOK>_<BAR_TS>_<DIR>`, generated client-side before order-building; stored in `order_intents.intent_id` and `position_reservations.intent_id`.
2. **Correlation fields:** Magic 2002 (APEX), `comment` carrying the intent id/hash (MT5 64-char comment limit), broker-assigned `ticket`/`order`/`deal`/`position` (known only after acceptance), and terminal `request_id` (assigned at dispatch, held in terminal memory).
3. **MT5 exposes no reliable client-supplied identifier across all relevant history objects:** `orders_get`, `history_orders_get`, `history_deals_get`, and `positions_get` return broker ticket, magic, comment (where preserved), and times; there is no guaranteed persistent client intent ID across orders, deals, and positions; terminal `request_id` is stored in terminal memory and is not broker-authenticated. **Unverified MT5/XM behavior — comment preservation across history objects, ticket stability, and `request_id` persistence require official MetaQuotes documentation or XM Demo verification.**
4. **Sufficiency:** comment (64 chars, not guaranteed unique), magic (shared across EAs/strategies on the account), and ticket (known only post-acceptance) are each insufficient alone. Correlation is best-effort on `(magic, comment, symbol, volume, price window, time window)`.
5. **No reliable correlation:** the outcome remains `unknown`; the reservation is retained; new entries are blocked; operator resolution is required. Absence is never inferred from silence — a missing order in a local snapshot or an incomplete history window is not proof the broker never accepted it.
6. **Retry is prohibited:** while any `submitted`/`open` claim is unresolved; while broker state is ambiguous; after restart until reconciliation completes.
7. **Evidence required to conclude an order was NOT accepted:** an authenticated broker snapshot (orders + positions + deals over the correlation window) proving no order, position, or deal matches the intent's correlation set, recorded with a `reconciliation_reference`. The reference labels the evidence; it does not authenticate it (blocker B-5 open).

---

## 8. Testing requirements

|| Test area | Requirement ||
|-----------|-------------||
| Unit tests for new `app/xm_mt5/*` modules | Mock the MetaTrader5 package (no real terminal); cover session health probe, symbol resolution, order-request building, position filtering by magic, close-request building, reconciler output shape, tick composite identity and dedupe |
| Symbol validation tests | Feed demo-observed metadata (contract sizes, tick grids, volume steps, stops_level, trade_mode, point) through `validate_symbol_properties`; confirm fail-closed on missing/invalid fields; profit-currency == account-currency rule |
| Risk gate integration | Confirm adapter proposals pass through `evaluate_risk_proposal()` unchanged; confirm rejection codes propagate; confirm position reservation/release via `app/db` |
| Pipeline integration | Confirm `PipelineOrchestrator.run_portfolio()` can consume adapter signals in SHADOW_SIM; execution-mode enforcement still triggers for non-SHADOW_SIM |
| Offline CI | `pytest` (requirements-ci.txt), `compileall app tests tools`, `python tools/static_audit.py` — must pass with the new package added |
| No broker/MT5 tests | Tests must not connect to XM or MT5; no credentials in repo; no OrderSend |

### R3-04 — Separate SHADOW_SIM and future DEMO pipeline test boundaries (documented coverage; not implemented)

**A. SHADOW_SIM tests.** Existing deterministic offline simulation remains unchanged. No broker connection or order transmission. Existing execution-mode enforcement remains intact.

**B. Future DEMO-mode tests.** Separate proposed execution mode. Requires explicit authorization (stage Z gate). Uses a separate operational orchestration path. Must pass through the approved risk gate. Must not be treated as SHADOW_SIM.

**C. Cross-boundary safety tests.** SHADOW_SIM cannot invoke broker execution. DEMO cannot silently fall back to SHADOW_SIM and pretend a broker action occurred. Missing authorization fails closed. Wrong account identity or execution mode fails closed. No live execution path is introduced.

---

## 9. Conclusion

The smallest safe architecture keeps **all existing protected files untouched** and adds an isolated `app/xm_mt5/` package that depends read-only on the existing market-data, strategy, risk, simulation, pipeline, and database layers. Revision 3 corrects the reservation lifecycle: the claim stays `reserved` while the request is built and validated, and `submitted` is marked only at hand-off to the terminal bridge — never before order-building, never released by timeout. Revision 3 adds a strict ambiguous-submission recovery policy (never blindly retry; retain the reservation; stop new entries; reconcile first), a three-category broker evidence trust model (terminal observation / locally HMAC-captured / independently authenticated broker-origin — not equivalent; `reconciliation_reference` labels but does not authenticate), three separate test boundaries for SHADOW_SIM vs future DEMO vs cross-boundary safety, and a documented MT5 tick identity built from documented MqlTick fields with no assumed broker-guaranteed monotonic sequence. The adapter is a **future, demo-only operational path**; it does not bypass any safety boundary and requires independent authorization before any order-building or transmission code is enabled. Every broker-specific value remains deferred to XM Demo verification per `XM_SYMBOL_SPECIFICATIONS.md`.
