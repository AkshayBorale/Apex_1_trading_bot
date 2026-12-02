# XM Adapter Architecture — APEX-1M (Revision 4)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `3ecfd5dc9e23e578695a20d0e4bd8d8527ffc122`).
**Scope:** Proposed architectural changes for an isolated XM MT5 Demo adapter. Architecture proposal only — no implementation, no XM/MT5 connection, no credentials.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified; no live execution.
**Corrections applied (Revision 4):** reservation held for the entire lifetime of an open position — released only after confirmed final close + reconciliation (R4-01); stricter, consistent disconnect/reconnect recovery with no blind retry, no automatic resume, and stale queued signals expired/discarded (R4-02); detailed rejected/partially-filled mapping with explicit schema/API gaps (R4-03). All Markdown tables repaired (R4-04). Revision 2 and Revision 3 historical records preserved unchanged.

---

## 1. Design principle

The adapter is an **isolated, future operational component**. It must:

| # | Principle | Requirement |
|---|-----------|-------------|
| 1 | Never bypass SHADOW_SIM | SHADOW_SIM is the only enabled execution mode; `LIVE_BLOCKED` is structural. `app/config.py` `ExecutionMode` has only `SHADOW_SIM` and `LIVE_BLOCKED`. XM Demo execution is a separate `DEMO` mode (proposed, not implemented), fail-closed, behind an independent authorization boundary. Demo execution is **not** classified as SHADOW_SIM. |
| 2 | Protected files read-only | Never modify `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/simulation/engine.py`, or `app/symbol_validator.py`. The adapter imports them read-only. |
| 3 | Magic numbers | Never touch Magic 1001 (baseline/foreign); the adapter owns Magic 2002 (APEX) only (`app/models.py` `ApexPosition.magic=2002`). |
| 4 | No hardcoded broker metadata | All contract/tick/volume/stop-level/trade-mode/point values must be read from the XM Demo MT5 terminal and validated through `app/symbol_validator.py` (fail-closed, no defaults) before sizing or order-building (FND-08; B-23/B-24). |
| 5 | No broker-evidence authentication | Caller-supplied date/equity/positions/deals remain unverified (blockers B-5, B-6, B-18 remain open; FND-02…FND-05). |
| 6 | Evidence trust model (R3-03) | Three categories tracked separately, never equivalent: (1) terminal-returned observation, (2) locally HMAC-captured evidence, (3) independently authenticated broker-origin evidence (none available — B-5/B-6/B-18 [BLOCKED]). `reconciliation_reference` (caller string, ≤200 chars) *labels* evidence; it does not *authenticate* it. |

---

## 2. Reusable components (no changes required)

| Component | Path | Role in adapter design |
|-----------|------|------------------------|
| Execution mode & risk constants | `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` | `SHADOW_SIM` default; `LIVE_BLOCKED`; immutable `RISK_LIMITS` (0.5%/2.0%/1 pos/5 trades/3-loss/0.20 spread guard); staleness `_STALENESS_BY_BASE` (XAU 20s / BTC/ETH 15s); `M1_BAR_STALE_AFTER_SECONDS` 90s; `POSITION_RESERVATION_TTL_SECONDS` 30s (broker-time lease before submission only); `UNRESOLVED_DEAL_MAX_AGE_SECONDS` 900s; HMAC key custody. Imported read-only. |
| SQLite schema & state | `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` | Schema v8, WAL, `BEGIN IMMEDIATE`, HMAC audit log, position reservation (slot 1: `reserved`/`submitted`/`open`), daily risk state, intents/trades/deals, restart reconciliation. Single DB at `~/apex-1m/state/apex-1m.db`. **Lifecycle states beyond `reserved`/`submitted`/`open` are not representable in schema v8 — see §6 (R4-01/R3-01).** |
| Fail-closed risk gate | `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` | `evaluate_risk_proposal()` — mandatory broker context, broker-date validation, day-start match, unresolved-deal rejection, spread guard, SL/TP geometry, stops_level, tick-grid alignment, volume grid, atomic reservation. Rejects `REAL` account mode. Enforces `P1: maximum one APEX position already open` (`max_concurrent_positions == 1`) while any APEX position is open. |
| Symbol validator | `APEX-1M-Foundation-Remediated-v0.3.0/app/symbol_validator.py` | `validate_symbol_properties()` — fail-closed; explicit broker properties; no defaults; `profit currency == account currency`; `trade_mode == FULL`. |
| Market Data Engine | `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/engine.py` | Tick ingestion, M1/M5 candle construction, quality states, spread metrics, snapshots, deterministic replay. Reusable for demo tick consumption if the adapter feeds ticks into the engine. |
| Market data models | `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/models.py` | `MarketTick` (`source_timestamp`, `received_at`, `source_sequence`), `MarketCandle`, `SymbolMetadata`, `MarketSnapshot` (`strategy_eligible` requires HEALTHY), `DataQuality`, `SpreadMetrics`. |
| Market data providers | `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/providers.py` | `MarketDataProvider` protocol + `CSVMarketDataProvider` + `SyntheticMarketDataProvider` + `FutureXMDemoProvider` (NotImplementedError placeholder — natural home for a future XM MT5 Demo live provider; replay-oriented providers are not appropriate for live terminal data, FND-09). |
| Strategy Engine | `APEX-1M-Foundation-Remediated-v0.3.0/app/strategy/engine.py` | `StrategyEngine` — M5 direction / M1 entry, trend/breakout/range strategies. Immutable profiles for XAUUSD/BTCUSD/ETHUSD. |
| Pipeline Orchestrator | `APEX-1M-Foundation-Remediated-v0.3.0/app/pipeline/orchestrator.py` | `PipelineOrchestrator` — Market Data → Strategy → Simulation flow; execution-mode enforcement; synthetic research approval issuance. |
| Trade Simulation Engine | `APEX-1M-Foundation-Remediated-v0.3.0/app/simulation/engine.py` | `TradeSimulationEngine` — deterministic offline replay of signals against M1 bars; cost model; SL/TP resolution. Offline only — not extended or wrapped for Demo execution. |
| HMAC audit | `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` (`sign_payload`/`verify_hmac`/`get_hmac_key`); `app/db.py` (`broker_audit_log`) | HMAC-SHA256 audit logging; key at `~/.config/apex-1m/audit_hmac.key`; fail-closed key custody; append-only triggers. Authenticates **local capture only** — not broker origin (R3-03). |

**No new files touch protected modules.** The adapter depends *on* `app/config`, `app/db`, `app/risk_engine`, `app/symbol_validator`, `app/market_data`, `app/strategy`, `app/simulation`, `app/pipeline` — read-only.

---

## 3. New components (to be added — not yet implemented)

Proposed package: `APEX-1M-Foundation-Remediated-v0.3.0/app/xm_mt5/` (new, isolated; imports only from the reusable components above, never writes to protected files). Demo-only.

| New component | Path | Responsibility |
|---------------|------|----------------|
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

| Boundary element | Current state | Adapter impact | Change required? |
|------------------|---------------|----------------|------------------|
| Execution mode | `SHADOW_SIM` default; `LIVE_BLOCKED` structural; no `DEMO` member | Adapter order-building/transmission gated on a proposed fail-closed `DEMO` mode (FND-01), not `SHADOW_SIM`; today nothing is enabled | Yes — propose `DEMO` mode + authorization boundary in `app/config.py`; not implemented |
| Magic number | 2002 = APEX; 1001 = baseline/foreign (protected) | Adapter tags all its orders with Magic 2002; ignores Magic 1001 | No code change; adapter convention |
| Position reservation | Single SQLite slot, `reserved`→`submitted`→`open`; time never frees submitted/open claims | Claim stays `reserved` while the request is built and validated; `submitted` is marked **only** when the validated request is handed to the terminal bridge. Once `open` (position confirmed filled), the reservation is held for the entire lifetime of the open position. **Current implementation:** `release_unsubmitted_reservation()` releases only a `reserved` claim; `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` can delete `submitted`/`open` claims on a caller-supplied reference + broker timestamp — it does not authenticate broker evidence, inspect broker orders/positions/deals, or verify final position closure; `reconcile_on_restart()` trusts the caller-supplied `broker_confirmed_absent_intents` list without independent verification. Neither dispatched-claim release path enforces the final-close invariant; a reference string or audit record is not proof of authenticated broker reconciliation. **Future policy (BLOCKED — NOT IMPLEMENTED):** a dispatched/open reservation remains held until a future guarded, authenticated, fail-closed reconciliation proves account/server identity, complete order/position/deal observations, intent correlation, terminal order status, no remaining open exposure, and complete partial-close/deal accounting; release is enforced atomically by the future guarded API/database transaction; missing/stale/incomplete/contradictory/unauthenticated evidence retains the reservation and blocks new entries. See §6 and §8 for the detailed lifecycle and implementation limitations. | No code change; adapter uses existing API as-is — §6/§8 document actual behavior and limitations |
| SHADOW_SIM | Offline deterministic simulation only | Unchanged — adapter is a separate future operational path behind authorization | None |
| Risk gate | Fail-closed `evaluate_risk_proposal()` | Adapter submits proposals through the same gate; no bypass; `P1: maximum one APEX position already open` blocks any second entry while a position is open | None |
| Audit log | `broker_audit_log` with HMAC v2 + append-only triggers | Adapter events (reservation, submission, reject, reconcile) written to the same log; entries labeled by evidence category per R3-03 | No code change; adapter calls `log_audit_event` |

---

## 5. Protected-file dependencies (must NOT be modified)

| File | Why protected | Adapter relationship |
|------|---------------|----------------------|
| `app/config.py` | Immutable risk constants + HMAC key custody; `ExecutionMode` = SHADOW_SIM/LIVE_BLOCKED only | Imported read-only; proposed `DEMO` mode addition is a design decision, not implemented here |
| `app/db.py` | Schema v8, migrations, WAL, atomic reservations, audit | Imported read-only; reservation/release APIs used as-is (lifecycle states limited to `reserved`/`submitted`/`open`) |
| `app/risk_engine.py` | Fail-closed 8-level gate | Imported read-only; no bypass |
| `app/symbol_validator.py` | Fail-closed symbol validation, no defaults | Imported read-only; broker properties validated before use |
| `app/simulation/engine.py` | Deterministic offline simulation | Imported read-only — adapter does not extend or wrap it for execution |

---

## 6. Reservation and order lifecycle (Revision 4, R4-01 — supersedes R3-01 event 8)

Existing DB reservation states (schema v8 `position_reservations`): `reserved`, `submitted`, `open` (CHECK-constrained). `order_intents.status`: `pending`, `executed`, `rejected`, `expired`. The table below documents the exact lifecycle mapping each logical event to logical state, representable DB state, required DB operation, durability, crash recovery, and release rules. Where schema v8 cannot represent a distinction, that is stated explicitly; no claim is made that schema v8 fully supports the lifecycle.

**Core invariant (R4-01):** a reservation representing an open APEX position must remain held for the entire lifetime of that open position. It is not released on acknowledgement, fill, appearance in `positions_get()`, or initial reconciliation. Release is permitted only after a sufficiently authoritative reconciliation establishes that the APEX position is closed and all related orders/deals/partial-close accounting are resolved. The one-position limit is enforced by `app/risk_engine.py` `P1: maximum one APEX position already open` (`max_concurrent_positions == 1`) while any APEX position is open, and by the single reservation slot being consumed (`state='open'`) — `release_unsubmitted_reservation()` only operates on `reserved`, so a `submitted`/`open` claim can never be freed by timeout.

| # | Logical event | Logical state | Existing DB state (schema v8) | Required DB operation | Durable? | Crash recovery behavior | May the reservation be released? |
|---|---------------|---------------|-------------------------------|-----------------------|----------|-------------------------|----------------------------------|
| 1 | Risk approval granted | `risk_approved` — in-memory RiskDecision; no slot claimed | None representable. No reservation row; `order_intents` may not exist yet. | None (decision in-memory). Optionally `insert_intent()` `status='pending'` before claiming the slot. | Intent row durable if written; the approval itself is not a durable reservation. | Restart re-runs risk evaluation; no slot held, no orphaned claim. | N/A — nothing reserved. |
| 2 | Position slot reserved | `reserved` | `position_reservations.state='reserved'` (slot 1), TTL `expires_broker_ts` | `reserve_apex_position()` — atomic `BEGIN IMMEDIATE` slot claim; deletes only expired `reserved` claims (`expires_broker_ts <= broker_ts`). | Yes — committed row. | Claim survives restart. `reserved` claims expire only by broker_ts TTL; never by wall-clock timeout. | Yes — `release_unsubmitted_reservation()` only while state=`reserved` and before dispatch. |
| 3 | Order request constructed | `request_prepared` — request built from validated proposal + metadata; not transmitted | **Not representable** — no state between `reserved` and `submitted`. | None (in-memory). `request_fingerprint` on the reservation binds the rebuilt request to the claim. | No — in-memory only; rebuildable from persisted intent + fingerprint. | Resume from `reserved`: rebuild from persisted intent; never infer submission occurred. | Yes — claim still `reserved`. |
| 4 | Request validated | `request_validated` — SL/TP geometry, stops_level, tick grid, volume grid, spread guard checked | **Not representable** — no validation state. | None. Validation failure → return to `reserved`; release via `release_unsubmitted_reservation()`. | No. | Rebuild + re-validate from persisted intent on restart. | Yes — still `reserved`. |
| 5 | Request handed to terminal bridge | `submitted` — submission attempted; outcome pending | `position_reservations.state='submitted'` (representable; monotonic `reserved`→`submitted`). | `transition_position_reservation(intent_id, 'submitted')` at hand-off. | Yes — committed row. | Claim survives restart as `submitted`. Outcome ambiguous until broker snapshot classifies it. Restart reconciliation required; never release by timeout. | **No.** Not by timeout. `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` releases `submitted`/`open` on a recorded `reconciliation_reference` alone — it takes no `broker_confirmed_absent_intents`, queries no broker, inspects no positions/orders/deals, authenticates nothing, and can delete an `open` claim while its position is still open. Absent-intent release is `reconcile_on_restart()`'s role. |
| 6 | Submission outcome received or ambiguous | `acknowledged` (classified) or `unknown` (no response — drop) | `submitted` persists. **`unknown`/`ambiguous` not representable** as a distinct state. | Audit-log record (`ORDER_SUBMITTED` / `SUBMISSION_AMBIGUOUS`); no state transition until classified. | Audit durable; state stays `submitted`. | On restart, `reservation_requires_broker_reconciliation=true`; reconcile before any new entry. Retain reservation; stop new entries. | **No.** |
| 7 | Broker acknowledgement confirmed | `acknowledged` — outcome classified (filled/rejected/expired) via broker snapshot matched on Magic 2002 + comment/intent correlation + broker ticket/deal/position | No distinct `acknowledged` state; `order_intents.status` `executed`/`rejected` only after resolution — **not representable** pre-resolution. | Audit-log record with broker ticket/deal ids; intent status update requires a future API. | Audit durable; status update requires future API. | Reconcile against broker snapshot; matched outcomes resolve; unmatched → stay `submitted`, new entries blocked. | Rejected → release only after a future authenticated reconciliation proves no remaining exposure; a broker-rejected outcome alone does not prove no position or deal exists, the existing release API does not independently verify broker rejection/absence/final closure, and a recorded reference is not authenticated broker evidence. Safe release of a dispatched claim remains blocked until the future guarded contract is implemented; the audit record does not prove safe-release preconditions were met. Filled → proceed to event 8 (reservation held). |
| 8 | Position opened (full fill) | `open` — confirmed Magic 2002 position | `state='open'` representable; `trades.status='open'`. | `transition_position_reservation('open')` on confirmed fill; record trade. | Yes. | Open position reconciled via `positions_get()` (Magic 2002); reservation **remains held**; no new entries (risk engine `P1`). | **No.** Held for entire open-position life. |
| 8b | Partially filled order | `partially_filled` — unresolved | **Not representable** as a distinct reservation state; `trades` may record partial fill. | Retain claim (future `partially_filled` state required); unresolved partial closes block new entries. | Yes. | Partial fill retained; no new entries until broker-confirmed complete. | **No.** Retain until fully resolved. |
| 8c | Partially closed position | position still open, partial close booked | `state='open'` retained; `trades`/`processed_deals` record partial close. | Record close in `processed_deals`/`logical_trade_outcomes`; reservation **not** released. | Yes. | Unresolved partial closes block new entries (risk engine). | **No.** Held while any exposure/unresolved deal remains. |
| 9 | Position fully closed or request rejected | `closed` / `rejected` | `trades.status='closed'`/`'rejected'`; `order_intents.status='rejected'`. Reservation `rejected` **not representable** (CHECK constraint lacks it). | Audit record; release reservation via `release_reservation_after_reconciliation()` with recorded `reconciliation_reference` + `broker_ts` (caller string, not authenticated); close recorded in `processed_deals`/`logical_trade_outcomes`. | Yes. | Re-reconcile on restart; never infer closure from local silence. | **Yes** — only after reconciliation-gated release (intended to confirm final close; `release_reservation_after_reconciliation()` itself does NOT verify position closure or authenticate broker evidence). |
| 10 | Reconciliation completed | `reconciled` | **Not representable** — no reconciliation-completed marker; `reconciliation_reference` survives only in audit-log detail. | Audit-log `RESERVATION_RECONCILED` with reference; reservation row deleted on release. | Audit durable. | Reconciliation re-runs on every restart until all dispatched claims settled by broker evidence. | Release already occurred at event 9 (or event 7 for rejection), gated on the recorded reference (reference labels evidence; the release API does not authenticate broker-origin evidence or verify closure). |

**Schema v8 cannot represent:** `request_prepared`, `request_validated`, `submission_attempted`/`unknown`/`ambiguous`, `partially_filled`, reservation `rejected`, `partially closed` vs `fully closed` distinction at the reservation level, and `reconciled` as distinct states; and `order_intents` has no broker correlation columns (ticket, deal, position, comment). The DB also does **not** enforce that an `open` reservation may only be released after the position is confirmed closed — that enforcement is policy (this document) and must be implemented by future schema/API changes plus the adapter's reconciliation gate.

**Future schema/API changes required (documented only — not implemented):**
- Extend `position_reservations.state` CHECK with `preparing`, `submitting`, `partially_filled`, `rejected`, `closed`, `unknown` (or a sidecar `submission_outcome` column); add broker correlation columns to `order_intents` (`broker_ticket`, `broker_deal`, `broker_position`, `correlation_comment`, `submission_attempted_ts`, `outcome_source`).
- Add an intent-outcome/ambiguous-submission evidence table keyed by `intent_id`.
- New APIs: `mark_submission_attempted(intent_id)`, `record_broker_outcome(intent_id, outcome, ticket, deal_id, source)`; `reconcile_on_restart()` requiring an authenticated broker snapshot rather than a caller string only; a release precondition verifying the APEX position is closed before an `open` claim is freed.
- All such changes remain behind blockers B-2/B-3/B-5/B-6/B-18 and the DEMO authorization boundary; nothing in this revision modifies `app/db.py`.

**The current database API does not enforce the intended open-position release invariant.** The lifecycle table describes the required future operational policy, not a guarantee provided by schema v8 or the existing release functions. Existing `release_reservation_after_reconciliation()` and `reconcile_on_restart()` can delete `submitted`/`open` reservations without verifying position closure or authenticating broker-origin evidence; neither compensates for the other, and the P1 risk gate cannot compensate for a live-position reservation being deleted incorrectly.

---

## 7. Failure and recovery scenarios (R4-02 — stricter, consistent disconnect/reconnect)

**Strict disconnect/reconnect policy:**
1. On terminal/network disconnect, immediately stop new order submissions.
2. Any request already handed to the terminal bridge is treated as potentially accepted unless conclusively classified.
3. Retain every reservation associated with a possibly submitted order.
4. Do not blindly retry.
5. Do not release submitted/open claims based on timeout or missing local observations.
6. On reconnect, verify terminal identity, account identity, server, permissions, and health before any operational activity.
7. Reconcile outstanding orders, positions, deals, and account state before considering new entries.
8. If the outcome remains ambiguous, retain the reservation and keep new entries blocked.
9. Require operator intervention if reliable classification cannot be established.
10. Never automatically replay stale queued trading signals after reconnect. A queued signal must be expired or discarded per documented policy and, if appropriate, re-evaluated from fresh market data and a fresh risk decision only after reconciliation has completed.

| Scenario | Detection | Reservation held? | New entries blocked? | Recovery action |
|----------|-----------|-------------------|----------------------|-----------------|
| Disconnect before terminal hand-off | Health monitor / heartbeat fails; request never sent to bridge | Yes — claim still `reserved` | Yes | Retain `reserved` claim; may release via `release_unsubmitted_reservation()` once confirmed unsent; no retry; re-evaluate from fresh data after reconciliation. |
| Disconnect during hand-off | Request sent to bridge; response not received | Yes — claim `submitted` | Yes | Treat as potentially accepted; retain; reconcile on reconnect via broker snapshot; no blind retry. |
| Terminal accepted request, response lost | `order_send()`/`positions_get()`/`history_orders_get()` ambiguous; no matching local confirmation | Yes — claim `submitted` | Yes | Retain; broker-snapshot correlation (Magic 2002 + comment + ticket/deal/position); if no match after authenticated snapshot, remain blocked for operator resolution. |
| Terminal restarted with unresolved submitted claim | Restart; `reservation_requires_broker_reconciliation=true` | Yes — claim `submitted`/`open` | Yes | `reconcile_on_restart()` requires `broker_confirmed_absent_intents` + `reconciliation_reference`; claim held until broker evidence settles it. |
| Reconnect with matching broker order | `orders_get`/`history_orders_get` returns order matching intent correlation | Yes (until classified) | Yes until classified | Classify outcome (filled/rejected/expired); filled → proceed to event 8 (`open`, reservation held); rejected → release after reconciliation. |
| Reconnect with matching position | `positions_get()` returns Magic 2002 position | Yes — claim `open` | Yes — `P1: maximum one APEX position already open` | Position open; reservation held for full position life; no second entry. |
| Reconnect with partial-fill evidence | `positions_get`/`history_deals_get` shows partial fill / partial close | Yes | Yes — unresolved partial closes block new entries | Retain; unresolved partial close blocks new entries until broker-confirmed complete; no auto-replay. |
| Reconnect with no matching observation, incomplete history | `history_orders_get`/`history_deals_get` window too short; no match | Yes — claim `submitted` | Yes | Absence in an incomplete history window is **not** proof of non-acceptance; retain; block; operator resolution required. |
| Reconnect with contradictory/insufficient evidence | Conflicting broker observations or missing correlation fields | Yes | Yes | Remain blocked; operator intervention required; do not infer any outcome. |

**Scenario rows previously implying automatic resume or retry are removed.** Reconnect is never automatic permission to resume execution.

| Scenario group | Policy |
|----------------|--------|
| Queued signals after disconnect | Expired or discarded per documented policy; never auto-replayed. Re-evaluation requires fresh market data + fresh risk decision after reconciliation. |
| Missing broker history | Incomplete window ≠ proof the broker never accepted the order; never infer absence from silence. |
| Terminal observations vs HMAC capture | Terminal-returned observations and locally HMAC-captured evidence are not independently authenticated broker-origin evidence (R3-03). |

---

## 8. Rejected / partially filled mapping (R4-03)

| Outcome | Logical state | `position_reservations` state (v8) | `order_intents.status` (v8) | Trade/deal records (v8) | Exact existing API that can safely perform the transition | Reservation may remain held / be released | Restart behavior | Schema/API support required? |
|---------|---------------|-----------------------------------|-----------------------------|-------------------------|-----------------------------------------------------------|------------------------------------------|------------------|------------------------------|
| Broker-rejected request | `rejected` | `submitted` (retain until release) | `rejected` | `broker_audit_log` rejection event | `release_reservation_after_reconciliation()` with recorded `reconciliation_reference` + `broker_ts` (intended to release after broker-confirmed absence; the API itself does not verify absence, query the broker, or authenticate evidence) | Release only after reconciliation-gated audit record (future position-closure precondition BLOCKED) | Re-reconcile; never infer absence from silence | Broker correlation columns on `order_intents` (future) |
| Accepted, not yet filled | `submitted` (acknowledged, pending fill) | `submitted` | `pending` / `executed` not yet set | None until fill | No existing API; hand-off recorded via `transition_position_reservation('submitted')` | Held — not released | `submitted` persists; reconcile on restart | Future `submitting`/`acknowledged` state |
| Fully filled order | `open` (position confirmed) | `open` | `executed` (future API) | `trades` row `status='open'` | `transition_position_reservation('open')` on confirmed fill | **Held** for entire open-position life (R4-01) | Position reconciled via `positions_get()` (Magic 2002); reservation held | None for hold; release requires close+reconcile (future) |
| Partially filled order | `partially_filled` | **Not representable** | `executed` partial (future) | `trades`/`processed_deals` partial fill | None safely represents unresolved partial fill | **Held** — unresolved partial closes block new entries | Retain; no new entries until broker-confirmed complete | `partially_filled` state + unresolved-deal tracking (future) |
| Partially closed position | position still open | `open` (retained) | `executed` | `processed_deals`/`logical_trade_outcomes` partial close | Record close in `processed_deals`/`logical_trade_outcomes`; **do not release** | **Held** while any exposure/unresolved deal remains | Unresolved partial closes block new entries (risk engine) | None for hold; completion flag logic exists |
| Fully closed position | `closed` | `open` → released | `executed` (closed) | `processed_deals`/`logical_trade_outcomes` complete | `release_reservation_after_reconciliation()` with recorded `reconciliation_reference` + `broker_ts` (intended to release after confirmed close; the API itself does not verify closure or authenticate broker evidence) | **Released** only after reconciliation-gated release (position-closure precondition BLOCKED — NOT IMPLEMENTED) | Re-reconcile on restart; never infer closure from silence | Release-precondition: position confirmed closed (future) |
| Unknown submission outcome | `unknown` | `submitted` (retain) | `pending` (no resolution) | None | No state transition until classified | **Held** — never released by timeout/missing observation | `reservation_requires_broker_reconciliation=true`; block new entries | `unknown` state + evidence table (future) |
| Reconciliation completed | `reconciled` | **Not representable** | n/a | `broker_audit_log` `RESERVATION_RECONCILED` | Audit-log record with reference | Release already occurred at close/reject | Reconciliation re-runs on restart until settled | Reconciliation-completed marker (future) |

**Constraints honored:**
- `order_intents.status='rejected'` does **not** automatically make reservation release safe — a `submitted`/`open` claim is released via `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` (reference + broker_ts only; no absent-intent collection, no broker query, no authentication) or `reconcile_on_restart(..., broker_confirmed_absent_intents, reconciliation_reference)` for absent-intent release; neither authenticates broker evidence.
- Order rejection is **not** proof that no position or deal exists; correlation must be re-checked against broker snapshot.
- A partial fill is **not** a full fill; a partial close is **not** a completed logical trade.
- A reservation is **not** released while any corresponding exposure or unresolved deal remains.
- A caller-provided string is **not** authenticated broker evidence (R3-03).
- Where the existing schema/API cannot safely express a transition, the outcome is labeled **BLOCKED** pending future schema/API changes.

---

## 9. Testing requirements

| Test area | Requirement |
|-----------|-------------|
| Unit tests for new `app/xm_mt5/*` modules | Mock the MetaTrader5 package (no real terminal); cover session health probe, symbol resolution, order-request building, position filtering by magic, close-request building, reconciler output shape, tick composite identity and dedupe |
| Symbol validation tests | Feed demo-observed metadata through `validate_symbol_properties`; confirm fail-closed on missing/invalid fields; profit-currency == account-currency rule |
| Risk gate integration | Confirm adapter proposals pass through `evaluate_risk_proposal()` unchanged; confirm `P1: maximum one APEX position already open` blocks second entry; confirm rejection codes propagate; confirm reservation/release via `app/db` |
| Pipeline integration | Confirm `PipelineOrchestrator.run_portfolio()` can consume adapter signals in SHADOW_SIM; execution-mode enforcement still triggers for non-SHADOW_SIM |
| Offline CI | `pytest` (requirements-ci.txt), `compileall app tests tools`, `python tools/static_audit.py` — must pass with the new package added |
| No broker/MT5 tests | Tests must not connect to XM or MT5; no credentials in repo; no OrderSend |

### R3-04 / R4-02 — Separate SHADOW_SIM and future DEMO pipeline test boundaries (documented coverage; not implemented)

**A. SHADOW_SIM tests.** Existing deterministic offline simulation remains unchanged. No broker connection or order transmission. Existing execution-mode enforcement remains intact.

**B. Future DEMO-mode tests.** Separate proposed execution mode. Requires explicit authorization (stage Z gate). Uses a separate operational orchestration path. Must pass through the approved risk gate. Must not be treated as SHADOW_SIM.

**C. Cross-boundary safety tests.** SHADOW_SIM cannot invoke broker execution. DEMO cannot silently fall back to SHADOW_SIM and pretend a broker action occurred. Missing authorization fails closed. Wrong account identity or execution mode fails closed. No live execution path is introduced. Stale queued signals are not automatically replayed after reconnect.

---

## 10. Conclusion

The smallest safe architecture keeps **all existing protected files untouched** and adds an isolated `app/xm_mt5/` package that depends read-only on the existing market-data, strategy, risk, simulation, pipeline, and database layers. Revision 4 corrects the reservation lifecycle: a reservation representing an open APEX position is held for the entire lifetime of that position and released only after a confirmed final close + reconciliation (R4-01); the one-position limit is enforced by `app/risk_engine.py` `P1` while any APEX position is open. Revision 4 adds a stricter, consistent disconnect/reconnect policy — stop new submissions, retain reservations, no blind retry, no automatic resume, stale queued signals expired/discarded, reconcile before new entries (R4-02); and a detailed rejected/partially-filled mapping with explicit schema/API gaps (R4-03). All Markdown tables are repaired (R4-04). The adapter is a **future, demo-only operational path**; it does not bypass any safety boundary and requires independent authorization before any order-building or transmission code is enabled. Every broker-specific value remains deferred to XM Demo verification per `XM_SYMBOL_SPECIFICATIONS.md`.
