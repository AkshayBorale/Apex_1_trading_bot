# R9 — Reservation Lifecycle Security Remediation, Phase A: Architecture Investigation (Revised)

**Repository:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
**Source tree:** `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` (schema v8), `app/risk_engine.py`
**Status:** Investigation and design only. No source modified, no tests written, no commit/push, no MT5/XM connection, SHADOW_SIM only, Magic 1001 protected, G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, DEMO not authorized.
**Blocker authority:** Revision 4.1 blocker register (single authoritative list B-1 through B-18), reconciled in `REVISION_4.1_FINAL_HANDOVER_REPORT.md` §2 and `MASTER_BLOCKER_REGISTER.md` Revision 4.3. Blocker IDs B-5, B-6, B-18 are taken verbatim and are not redefined here.

---

## 0. Blocker Mapping Correction (Mandatory)

The preliminary independent review mis-mapped investigation findings onto blocker IDs. The authoritative Revision 4.1 register defines:

| Blocker | Authoritative definition (Revision 4.1) | Design reference |
|---------|-----------------------------------------|------------------|
| **B-5** | Trusted restart reconciliation evidence authenticity unverified | `part3.md` §5.4, §5.6 |
| **B-6** | Account-wide equity drawdown / netting/hedging behavior unverified | `part3.md` §5.7, `CAPITAL_PROTECTION.md` |
| **B-18** | Fenced backup/recovery deterministic replay validation on target host pending | `part3.md` §5.8 |

**Correction applied:** This report does **not** redefine B-5, B-6, or B-18.

- B-5 is scoped strictly to restart reconciliation evidence authenticity (the `reconciliation_reference` caller string treated as sufficient authorization to delete `submitted`/`open` claims; no broker-origin authentication, no intent/ticket/deal/position correlation).
- B-6 is scoped strictly to account-wide equity drawdown and netting/hedging behavior unverified (day-start denominators, APEX-isolated vs account-wide drawdown, attribution ambiguity under netting/hedging).
- B-18 is scoped strictly to fenced backup/recovery deterministic replay validation on the target host pending (fenced epoch protocol, generation markers, deterministic replay, quiesce budget — not broker date authority).

### Previously mis-mapped findings (now separated)

The investigation surfaced three additional technical findings that the preliminary review had conflated with B-5/B-6/B-18. They are recorded here as **separately identified technical findings**, not as redefinitions of blocker IDs. They are mapped to requirements only where the authoritative documentation has been verified:

| Finding ID | Description | Relevant requirement (verified against docs) | Related blocker (not a redefinition) |
|------------|-------------|----------------------------------------------|--------------------------------------|
| TF-01 | Caller-supplied drawdown denominators (`equity_at_day_start`, `drawn_today`, day-start/plausibility band) are not reconciled to authenticated broker-day evidence; a plausible-but-false snapshot passes local bounds | TR-23 (day-start/current equity sourced from consistent authoritative evidence) | B-6 context (drawdown denominator authority) |
| TF-02 | Broker timestamp authority absent: `broker_ts`/`broker_trade_date` accepted with format validation only; no trusted broker clock, monotonic sequence, or duplicate/stale/future/skip/DST rejection | TR-07 (locks sticky for broker date), TR-19 (broker trading date canonical YYYY-MM-DD; no caller future reset) | B-18 context (date authority), B-17 in Rev 4.3 register |
| TF-03 | Stale or duplicate broker timestamps not rejected; no freshness/sequence/anti-replay controls at the release boundary | TR-18 (stale quote/bar/account/position/deal data rejected independently per symbol/type/window), TR-22 (reservation evidence non-replayed) | B-17/B-26 context (freshness, timestamps) |

None of TF-01/TF-02/TF-03 are blocker IDs, and none are mapped to B-5/B-6/B-18 as redefinitions. Where they overlap blocker concerns, the relationship is noted as "context only."

---

## 1. Current Architecture Overview

The reservation lifecycle is implemented entirely in `app/db.py` (single SQLite database, schema v8, WAL mode, `synchronous=FULL`, `foreign_keys=ON`) with one call site in `app/risk_engine.py`. There is **no** XM/MT5 adapter, no broker communication, and no authenticated broker-evidence capture in the codebase.

### Core tables relevant to reservations

| Table | Purpose | Key columns |
|-------|---------|-------------|
| `position_reservations` (v5) | Single-slot claim (slot=1) | slot, intent_id (UNIQUE), asset, direction, request_fingerprint, broker_trade_date, created_broker_ts, expires_broker_ts, state CHECK(`reserved`/`submitted`/`open`) |
| `order_intents` | Deterministic intent records | intent_id PK, status (`pending`/`executed`/`rejected`/`expired`), intent_data JSON |
| `trades` | Trade log | intent_id FK, magic (default 2002), status (`open`/`closed`/`rejected`/`expired`), pnl, exit_price |
| `processed_deals` | Exactly-once closed trade processing by broker deal ID | deal_id PK, broker_trade_date, net_pnl, ticket, asset, trade_id, is_trade_complete |
| `logical_trade_outcomes` | Logical trade completion tracking | trade_id PK, accumulated_net_pnl, completed (0/1), opened_broker_trade_date, opened_broker_ts, last_deal_broker_ts |
| `daily_risk_state` | Daily drawdown/lock state | id=1, trade_date, equity_at_day_start, drawn_today, total_dd_today, locked, lock_reason, cooldown_until_broker_ts |
| `broker_audit_log` | Chained HMAC-SHA256 append-only audit | event_type, intent_id, ticket, result, detail, tick_broker_ts, hmac_sha256, audit_prev_hash, event_ts |

### Connection & audit contract

- `ApexDB` context manager: WAL, synchronous=FULL, foreign_keys=ON, 4MB cache; commits on success, rolls back on exception.
- Every reservation-releasing function opens `BEGIN IMMEDIATE` (exclusive write transaction) itself when it owns the connection.
- `log_audit_event(conn, ...)` writes a chained HMAC v2 record to `broker_audit_log`; begins its own `BEGIN IMMEDIATE` if not already in a transaction; verifies append-only via DB triggers (`broker_audit_no_update`, `broker_audit_no_delete`).
- `verify_audit_log(conn)` walks the chain verifying each HMAC and `audit_prev_hash` linkage.
- `_validate_broker_date` checks YYYY-MM-DD canonical format only — **syntax, not authority**.

### Schema limitations

Schema v8 cannot represent: `request_prepared`, `request_validated`, `submission_attempted`/`unknown`/`ambiguous`, `partially_filled`, reservation `rejected`, `partially closed` vs `fully closed`, `reconciled` as distinct states. `order_intents` has no broker correlation columns (ticket, deal, position, comment). The DB does **not** enforce that an `open` reservation may only be released after position closure.

---

## 2. Evidence Trust Architecture (Strengthened)

### Evidence producer identity

The broker is the sole evidence producer for reservation-release decisions. The application does not produce broker evidence; it consumes it. Any module that assembles a broker snapshot (`orders_get`, `positions_get`, `history_deals_get`, `account_info`) must be identified as the capture component and bound to a registered `SurfaceContract`. The producer identity must be fixed at build time, not caller-supplied, and must be recorded in every evidence envelope so that a release decision can be traced back to which component captured which snapshot.

### Key custody and signing authority

Local HMAC-SHA256 in `broker_audit_log` provides local tamper-evidence only: it proves the audit record was not altered after local capture. It does **not** prove broker-origin authenticity because:
- The HMAC key is generated/stored locally and may be replaced by any process with filesystem or interpreter access.
- There is no broker root of trust, no Ed25519 broker-signed envelope, and no independent custody anchor outside the database/checkpoint rollback domain.
- A local signature proves only local attestation/integrity unless the upstream source (the broker) is independently authenticated.

Therefore key custody must be treated as a future trust root (blocked pending G1/Phase 2.3), and no local HMAC key may be promoted to broker-origin proof.

### Account/server identity binding

Every evidence envelope must bind `account_id`, `broker_id`, and `server_id` and be compared against the configured demo account/login/server at point of use. Mismatch must fail closed. Magic 1001 (foreign baseline EA) must never be treated as APEX (Magic 2002). Identity fields are claims until independently verified; a name alone is not evidence.

### Canonical serialization and integrity

Evidence must be serialized canonically (UTF-8, NFC strings, sorted object keys, `,`/`:` separators, no insignificant whitespace, decimal strings for financial quantities, UTC timestamps with six fractional digits) and content-addressed with SHA-256 over every field except hash/signature/HMAC metadata. The hash covers the complete envelope so any change to producer identity, timestamps, sequence, window, or payload invalidates the digest. Hashing is integrity, not provenance: it must always be paired with an authenticated source.

### Sequence and freshness validation

Each evidence envelope carries `sequence_number`/`high_watermark` plus `capture_timestamp` and `source_timestamp`. Validation must detect non-increasing sequences, gaps (unless explicitly allowed), duplicate identity/content, clock rollback, future skew, and source/capture ordering violations, using an injected trusted clock that is not supplied by the evidence payload or an untrusted caller. Per-surface freshness policy (pinned maximum age) applies independently per `(symbol, surface)`.

### Snapshot completeness

A broker snapshot is complete only when it covers the full dispatch-to-capture window for the intent: all orders (`orders_get`/`history_orders_get`), all positions (`positions_get` filtered by Magic 2002), all deals (`history_deals_get`), and account equity (`account_info`). Completion requires an explicit completion marker, capture/window binding, page IDs/sequences/cursors, record IDs/count, and page hashes. Empty results require the same explicit completed-query proof — an empty local result is never inferred as broker absence.

### Replay and duplicate-evidence rejection

Accepted evidence consumption stores stream/sequence, evidence/capture IDs, content/payload digests and timestamps under `BEGIN IMMEDIATE` with SQLite uniqueness constraints. Duplicate and concurrency attempts are rejected transactionally. DB digest must equal sidecar checkpoint and independent anchor; missing/corrupt/mismatched state raises recovery required. No automatic reset is permitted.

### Why HMAC alone does not prove broker-origin authenticity

HMAC-SHA256 on `broker_audit_log` authenticates that a record was written by the local process holding the local key and that it has not been modified since. It does not authenticate that the referenced `reconciliation_reference` originated from the broker, that the broker actually confirmed absence of orders/positions/deals, or that the evidence is fresh, complete, and non-replayed. Local HMAC = local attestation of local capture; broker-origin authenticity requires an independent broker trust root that does not exist in v0.4.0 and is blocked pending Phase 2.3.

---

## 3. Reservation Lifecycle Analysis (Strengthened)

### Current states (v8 representable)

| State | Meaning | Releasable by |
|-------|---------|---------------|
| `reserved` | Slot claimed while request is built/validated | `release_unsubmitted_reservation()`; `reconcile_on_restart()` reserved-TTL expiry |
| `submitted` | Validated request handed to bridge; outcome pending | `release_reservation_after_reconciliation()`; `reconcile_on_restart()` absent-intent path |
| `open` | Position confirmed filled | `release_reservation_after_reconciliation()`; `reconcile_on_restart()` absent-intent path |

### States not representable in v8

`request_prepared`, `request_validated`, `submission_attempted`/`unknown`/`ambiguous`, `partially_filled`, reservation `rejected`, `partially closed` vs `fully closed`, `reconciled`.

### Lifecycle coverage requirements

| Coverage area | Requirement | Current v8 state |
|---------------|-------------|------------------|
| Partial fills | A partially filled order must leave the reservation in a non-terminal state until remaining exposure is resolved | Not representable (`partially_filled` absent) |
| Multiple execution deals | Multiple deals for one intent must be correlated and aggregated before release | `processed_deals`/`logical_trade_outcomes` exist but are not populated from authenticated broker history |
| Partial closes | Each partial close must be individually booked and reconciled; partial close must not be treated as full close | `completed` flag exists but is not broker-verified; no `partially closed` state |
| Remaining open exposure | Release only when no open position and no open order remain for the intent | Not broker-verified |
| Outstanding orders | Pending/unknown/ambiguous orders must block release; no timeout release | `unknown`/`ambiguous` not representable; no timeout path |
| Netting and hedging | Magic 2002 isolation vs netting/hedging attribution must be verified against broker account type | Caller-supplied position lists; authenticity/completeness unverified (B-6 context) |
| Restart during reconciliation | On restart, all `submitted`/`open` claims are retained until verified broker evidence confirms final close | `reservation_requires_broker_reconciliation` flag set but no verified release path |
| Concurrent reservation release | Concurrent releases serialized by `BEGIN IMMEDIATE`; second call on already-released row must be idempotent no-op | Second call deletes already-deleted row (rowcount=0, returns True) — no idempotent guard |
| Missing broker observations | Missing/incomplete orders/positions/deals → retain reservation, block new entries, operator resolution | Not implemented |
| Contradictory broker observations | Conflicting order/position/deal state → retain reservation, operator resolution required, no auto-retry | Not implemented |

### Caller / call-path inventory

Production: only `release_unsubmitted_reservation()` (risk_engine.py:393), operating on `reserved` claims only. `release_reservation_after_reconciliation()` and the absent-intent path of `reconcile_on_restart()` are defined but never called in production — they are future API surface that nothing enforces, so future adapter code may call them without authentication.

### Root-cause analysis (corrected blocker mapping)

**B-5 — Trusted restart reconciliation evidence authenticity unverified.** Location: `app/db.py:318-455` (`reconcile_on_restart`), `app/db.py:1018-1048` (`release_reservation_after_reconciliation`). Root cause: both accept caller-supplied evidence (`reconciliation_reference` string; `broker_confirmed_absent_intents` list) and treat it as sufficient authorization to delete `submitted`/`open` reservations. No function queries the broker, authenticates broker-origin evidence, correlates intent_id to broker ticket/deal/position, verifies complete partial-close/deal accounting, or verifies terminal order status. Impact: an `open` claim can be deleted on a caller string alone, freeing the reservation slot and defeating the "maximum one APEX position" capital bound.

**B-6 — Account-wide equity drawdown / netting/hedging behavior unverified.** Location: `app/db.py:636-644` (`_validate_broker_date` — syntax only), `app/risk_engine.py` (day-start match, denominator plausibility), `app/db.py:update_daily_equity_only` (caller-supplied date/equity). Root cause: `broker_trade_date`, `equity_at_day_start`, `drawn_today`, and denominators are caller-provided, validated only for format/plausibility bounds, never sourced from or reconciled to authenticated broker-day evidence. Impact on reservation lifecycle: day-start denominators and broker-trade-date gating feed `reconcile_on_restart()`'s `needs_daily_reset` and daily-state reconstruction; manipulated dates or false denominators can corrupt day-boundary handling during restart. Netting/hedging attribution and account-wide vs APEX-isolated drawdown are not broker-verified.

**B-18 — Fenced backup/recovery deterministic replay validation on target host pending.** Location: `part3.md` §5.8 (authoritative); not a broker-date-authority blocker. Root cause: the fenced epoch protocol (generation markers, deterministic replay, quiesce budget, target-host measurement) is design-only and untested on the target host. It is unrelated to caller-supplied `broker_trade_date` manipulation (which is TF-02 / B-17/B-26 context).

### Cross-cutting root cause

MA-07 / TR-22 / TR-23: the API receives caller-provided trust-critical values and does not bind evidence verification to point of use. `reconciliation_reference` is a caller string (≤200 chars) — local HMAC authenticates local capture only, not broker origin (R3-03). There is no defined trust root, no account/broker/intent binding, no freshness/completeness/sequence/anti-replay controls at the release boundary.

---

## 4. Final-Close Verification Definition

A dispatched reservation (state `submitted` or `open`) may be released **only** when all of the following are proven by authenticated broker evidence:

| Requirement | What must be verified |
|-------------|----------------------|
| Account & server identity | Broker `account_info()` matches configured demo account/login/server; not Magic 1001 |
| Complete order observations | All orders for the intent (Magic 2002 + comment/intent correlation) retrieved; terminal status known (filled/rejected/expired) |
| Complete position observations | `positions_get()` filtered by Magic 2002; confirms APEX position open or absent |
| Complete deal observations | `history_deals_get()` covers full dispatch-to-capture window; all deals for the intent correlated |
| Intent correlation | Broker ticket/deal/position matched to `intent_id` via comment/magic/correlation fields |
| Terminal order status | Order reached terminal state (filled/rejected/expired); no pending/unknown outcome |
| No remaining open exposure | No open position and no open order for the intent |
| Complete partial-close/deal accounting | All partial closes booked; accumulated net PnL reconciles to sum of deals; `is_trade_complete` set |

**Fail-closed rule:** Missing, stale, incomplete, contradictory, or unauthenticated evidence → retain reservation, block new entries, require operator resolution. Never release by timeout, never infer absence from local silence, never infer closure from a rejected order alone.

---

## 5. Threat Model (Complete)

| Scenario | Threat | Current enforcement | Gap |
|----------|--------|-------------------|-----|
| Caller deletes `open` claim while position open | `release_reservation_after_reconciliation()` called with fabricated reference | None — deletes on reference string alone | No broker query, no position-closure check |
| Absent-intent list contains `open` intent | `reconcile_on_restart()` trusts caller-supplied list wholesale | None | No independent verification against broker state |
| Rejected order treated as proof of no position | Order rejected but position/deal may still exist | Documentation warns, code does not enforce | No broker correlation to confirm absence |
| Partial close treated as full close | Partial close booked, treated as completion | `completed` flag not broker-verified | No evidence binding to mark completion |
| Partial fill left unresolved | Partially filled order, remaining exposure open | `partially_filled` not representable | No non-terminal state for unresolved fills |
| Multiple deals not aggregated | Several deals for one intent, not correlated | `processed_deals` not populated from broker history | No intent-to-deal correlation |
| Outstanding orders block missed | Pending/unknown order for intent not checked | `unknown`/`ambiguous` not a state | No terminal-status verification |
| Broker date manipulated | Future/stale `broker_trade_date` rolls locks | `_validate_broker_date` format only | No broker clock authority (TF-02) |
| Stale/duplicate broker timestamps | Old or duplicated timestamps accepted | No freshness/sequence/anti-replay | No replay controls (TF-03) |
| Ambiguous submission (response lost) | `submitted` claim, no broker classification | Retained by design | Future code may release without classification |
| Concurrent release calls | Two threads release same `open` claim | `BEGIN IMMEDIATE` serializes writes | No idempotent guard; rowcount=0 returns True |
| Audit log records false evidence | `RESERVATION_RECONCILED` with unauthenticated reference | HMAC chain protects record integrity, not content truth | Audit proves release happened, not that it was correct |
| Caller-supplied drawdown denominators | False `equity_at_day_start`/`drawn_today` passes plausibility band | Format/plausibility only | No broker-day reconciliation (TF-01) |
| Magic 1001 confusion | Foreign position treated as APEX | `positions.py` filters Magic 2002 (not wired to reservations) | No account/broker/intent binding |
| HMAC mistaken for broker-origin proof | Local HMAC treated as broker authentication | HMAC protects local capture only | No broker trust root (see §2) |
| Netting/hedging attribution ambiguous | Foreign/manual target-symbol positions misattributed | Caller-supplied position lists | Authenticity/completeness unverified (B-6 context) |
| Restart with broker unavailable | `submitted`/`open` claims blindly released | No broker-unavailable fail-closed path | Retain all dispatched claims; block new entries |

---

## 6. Reservation Lifecycle State Machine

```
                          +---------------------+
                          |    reserved         |
                          | (slot claimed)      |
                          +---------+-----------+
                                    |
              request built + validated
                                    v
                          +---------------------+
                          |    submitted        |
                          | (outcome pending)   |
                          +---------+-----------+
                                    |
              broker confirms fill / rejection / expiry
                                    v
                          +---------------------+
                          |      open           |
                          | (position filled)   |
                          +---------+-----------+
                                    |
      authenticated broker evidence proves
      final close: no open position, no open order,
      all deals correlated, partial-close accounting complete
                                    v
                          +---------------------+
                          |   released (deleted)|
                          +---------------------+

Transitions NOT permitted / not representable in v8:
  - submitted -> rejected (reservation rejection)
  - open -> partially closed (distinct from fully closed)
  - any state -> reconciled (no reconciliation-completed marker)
  - open -> reserved (reverse transition)
  - timeout-based release of submitted/open (never permitted)

Release guard (atomic): only the 8-step guarded transaction in §7 may
delete a submitted/open claim, and only after authenticated broker
evidence proves final close. All other paths retain the reservation.
```

State representation in v8: `reserved`/`submitted`/`open` only (CHECK constraint). New states (`partially_filled`, `rejected`, `unknown`, `closed`, `reconciled`, `submission_attempted`) require schema migration (see §9).

---

## 7. Atomic Release Requirements (Guarded Transaction)

A single guarded transaction must release a dispatched reservation. The operation:

1. **Loads the reservation** — `SELECT * FROM position_reservations WHERE intent_id=?` within `BEGIN IMMEDIATE`.
2. **Verifies its current state** — must be `submitted` or `open`; `reserved` claims use `release_unsubmitted_reservation`; nonexistent row → idempotent no-op (`already_released`).
3. **Validates authenticated evidence** — `evidence_proof` is an opaque authenticated token produced by the verified close check (not a caller string); validated against a stored proof record inside the same transaction.
4. **Confirms complete intent/order/position/deal correlation** — broker ticket/deal/position matched to `intent_id`; all orders, positions, deals for the intent accounted for across the dispatch-to-capture window.
5. **Confirms terminal status and zero remaining exposure** — every order terminal (filled/rejected/expired), no open position, no open order for the intent.
6. **Confirms complete partial-close accounting** — all partial closes booked; accumulated net PnL reconciles to sum of deals; `is_trade_complete=1`.
7. **Records the evidence reference and audit event** — writes `RESERVATION_RELEASED_VERIFIED` to `broker_audit_log` with evidence reference, verdict, and reasons, inside the same transaction.
8. **Releases the reservation atomically** — `DELETE FROM position_reservations WHERE intent_id=?`, then `COMMIT`.

**Failure semantics:** Any failure at steps 1–7 retains the reservation, rolls back the transaction, returns `False` with reason, and sets `reservation_requires_broker_reconciliation=true` (blocking new entries). Audit-write failure rolls back the entire release; the reservation is never deleted without its audit record. Idempotent re-release of an already-released reservation returns `True` with reason `already_released` (not an error).

---

## 8. Failure and Recovery Matrix

| Condition | Detection | Behavior | Reservation | New entries |
|-----------|-----------|----------|-------------|-------------|
| Evidence missing | No `evidence_proof` / no stored proof record | Fail-closed; return `False` with reason | Retained | Blocked |
| Evidence stale/incomplete | Freshness/sequence/completeness check fails | Fail-closed; require fresh capture | Retained | Blocked |
| Evidence contradictory | Conflicting order/position/deal state | Fail-closed; operator resolution; no auto-retry | Retained | Blocked |
| Broker unavailable at restart | Snapshot capture fails | Fail-closed; retain all `submitted`/`open` claims | Retained | Blocked |
| Concurrent release attempt | `BEGIN IMMEDIATE` serialization; second call | Idempotent no-op (`already_released`) | Already released (or retained if not yet) | Blocked until resolved |
| Audit write failure | `log_audit_event` throws | Roll back entire release; do not delete | Retained | Blocked |
| Schema version mismatch | `PRAGMA user_version != expected` | Fail closed; migration required | Retained | Blocked |
| Missing broker observations | Orders/positions/deals not fully observed | Fail-closed; retain reservation | Retained | Blocked |
| Stale/duplicate timestamps | Sequence/freshness violation | Reject evidence; retain reservation | Retained | Blocked |
| Caller-supplied false denominators | Denominator not reconciled to broker-day evidence | Fail-closed; reject snapshot | Retained | Blocked |

---

## 9. Schema Migration Proposal

Target: migrate from schema v8 to v9 (then v10) via `_run_migrations()` within `BEGIN IMMEDIATE`; `PRAGMA user_version` is the sole schema version; migration failure rolls back DDL and version bump; user data preserved.

### v8 → v9 (broker correlation)

- Add broker correlation columns to `order_intents`: `broker_ticket`, `broker_deal`, `broker_position`, `correlation_comment`, `submission_attempted_ts`, `outcome_source`.
- Add broker-correlation columns to `processed_deals`/`logical_trade_outcomes` for deal-to-intent linkage.

### v9 → v10 (new states + evidence proofs)

- Extend `position_reservations.state` CHECK with `partially_filled`, `rejected`, `unknown`, `closed`, `reconciled` (or sidecar `submission_outcome`).
- Add `evidence_proofs` table: `proof_id PK`, `intent_id FK`, `broker_ts`, `snapshot_hash`, `verified_at`, `verdict`, `hmac`.
- Add reservation completion fields: `closed_broker_trade_date`, `closed_broker_ts`, `remaining_exposure` (default 0).

### Migration properties

- All DDL/backfills inside `BEGIN IMMEDIATE`; single transaction.
- Runtime reads/writes verify expected version and fail closed if migration needed.
- No separate migration files in tree; migration logic lives in `app/db.py` `_run_migrations()`.
- Backward compatibility: read path unchanged for v8 fields; new columns nullable with defaults; old code paths that do not set new columns continue to operate (but cannot reach verified release without them).

---

## 10. Backward Compatibility Assessment

| Area | Impact | Compatibility strategy |
|------|--------|----------------------|
| Existing `reserved`/`submitted`/`open` states | None (retained) | CHECK constraint extended additively; existing states unchanged |
| `release_unsubmitted_reservation()` | None | Unchanged; still operates on `reserved` claims only |
| `release_reservation_after_reconciliation()` | Deprecated as release path | Retained for API compatibility; not used for verified release; future code must use the guarded transaction |
| `reconcile_on_restart()` absent-intent release | Deprecated for dispatched claims | Retained; flagged as not broker-authenticated; no production caller |
| `order_intents` / `processed_deals` / `logical_trade_outcomes` | Additive columns only | Nullable defaults; existing rows keep NULL for new fields |
| `broker_audit_log` schema | Unchanged | New `RESERVATION_RELEASED_VERIFIED` event type appended; HMAC chain continues |
| `daily_risk_state` / `daily_risk_state_history` | Unchanged | No columns modified; drawdown denominator authority is a trust-layer concern, not schema |
| Callers passing `reconciliation_reference` strings | Must switch to `evidence_proof` tokens | No production callers today; tests updated in Phase B only |
| Schema version (v8 → v9/v10) | `PRAGMA user_version` bump | Fail-closed on mismatch; migration inside `BEGIN IMMEDIATE` |

No breaking changes to existing v8 tables or the public `ApexDB` contract. The only behavioral change is that dispatched (`submitted`/`open`) claims are no longer deletable via caller-supplied reference strings — a security requirement, not a compatibility option.

---

## 11. Acceptance Criteria for R9 Phase B

Before any implementation begins, the following must be satisfied (all design-only, SHADOW_SIM, G1 BLOCKED, Phase 2.3 NOT AUTHORIZED):

| # | Criterion |
|---|-----------|
| B-AC1 | Zero production code paths can delete a `submitted`/`open` reservation without authenticated broker evidence. |
| B-AC2 | `reconciliation_reference` is never treated as proof of broker reconciliation; it is replaced by an opaque `evidence_proof` token produced by verified close. |
| B-AC3 | `reconcile_on_restart()` never trusts a caller-supplied absent-intent list for release without verification. |
| B-AC4 | Broker date/denominators derived from verified broker evidence, never caller-authorized (TF-01/TF-02 addressed at trust layer). |
| B-AC5 | Fail-closed behavior verified for missing/stale/incomplete/contradictory evidence: reservation retained, new entries blocked, operator resolution required. |
| B-AC6 | Evidence trust architecture documented: producer identity, key custody/signing authority, account/server binding, canonical serialization/integrity, sequence/freshness validation, snapshot completeness, replay/duplicate rejection, HMAC-limitation rationale. |
| B-AC7 | Reservation lifecycle state machine covers partial fills, multiple deals, partial closes, remaining open exposure, outstanding orders, netting/hedging, restart during reconciliation, concurrent release, missing/contradictory observations. |
| B-AC8 | Atomic guarded transaction defined: load → verify state → validate evidence → confirm correlation → confirm terminal/zero exposure → confirm partial-close accounting → record evidence+audit → release atomically; any failure retains reservation. |
| B-AC9 | Schema migration proposal (v8→v9→v10) and backward compatibility assessment documented; no source modifications required for acceptance. |
| B-AC10 | Blocker traceability matrix corrected to Revision 4.1 authority: B-5 (restart reconciliation evidence authenticity), B-6 (account-wide drawdown/netting-hedging), B-18 (fenced backup/recovery deterministic replay on target host); IDs not redefined; TF-01/TF-02/TF-03 recorded as separate findings. |
| B-AC11 | All R9 work remains behind blockers B-5/B-6/B-18 and stage Z; G1 remains BLOCKED until independent review acceptance and owner authorization; Phase 2.3 remains NOT AUTHORIZED. |

---

## 12. Safety Status (unchanged)

- **G1: BLOCKED** — reservation lifecycle remediation not yet implemented; independent review acceptance and owner authorization required.
- **Phase 2.3: NOT AUTHORIZED** — no broker/MT5 connection, no OrderSend, no WebRequest.
- **SHADOW_SIM: only supported execution mode.**
- **DEMO: proposed future work only.**
- **Safe release of dispatched/open reservations: BLOCKED — NOT IMPLEMENTED.**
- **Magic 1001: untouched/protected.**

Stop after Phase A. Revised findings presented for independent review before implementation begins.
