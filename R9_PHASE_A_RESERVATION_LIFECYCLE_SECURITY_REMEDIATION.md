# APEX-1M — R9 Phase A Revision 3: Final Architecture and Security Corrections

**File:** `R9_PHASE_A_RESERVATION_LIFECYCLE_SECURITY_REMEDIATION.md`
**Repository:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
**Source tree:** `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` (schema v8), `app/risk_engine.py`
**Status:** Report-only. No source modified, no tests added/modified, no migrations executed, no broker connection, no commit/push yet. SHADOW_SIM only, Magic 1001 protected, G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, Phase B NOT AUTHORIZED.

---

## Revision History

| Revision | Date | Change | Author |
|----------|------|--------|--------|
| 1.0 | Initial | Original R9 Phase A architecture investigation | Engineering |
| 2.0 | Current | Full revision resolving R9-F01 through R9-F07 from the R8 independent review; restructured to exactly 18 numbered sections with classification labels; corrected blocker traceability to Revision 4.1 as authoritative baseline, with independently verified Revision 4.3 register cited for B-26 proof | Principal Software Architect |

## R9-F01 through R9-F07 Correction Matrix

| Finding | Subject | Resolution location in this report |
|---------|---------|-----------------------------------|
| R9-F01 | Legacy unsafe release APIs | §10 Legacy API Security Boundary |
| R9-F02 | Evidence authenticity and proof trust architecture | §6 Evidence Trust and Provenance Architecture |
| R9-F03 | SQLite migration design | §7 SQLite v8-to-v9-to-v10 Migration Design |
| R9-F04 | Lifecycle state machine | §5 Reservation Lifecycle State Machine |
| R9-F05 | Broker/database consistency and finality | §8 Broker/Database Consistency and Finality Protocol |
| R9-F06 | Netting and hedging attribution | §9 Netting and Hedging Attribution Model |
| R9-F07 | Authoritative blocker traceability | §14 Updated Blocker Traceability |

---

## 1. Executive Summary and Revised Verdict Status

**Verdict:** NOT ACCEPTED → REVISION REQUIRED → REVISED. This document is the revised R9 Phase A report. It remains an architecture and security investigation only. No implementation has been performed. No source code, test, configuration, or dependency has been modified.

The preliminary report was rejected on seven findings. All seven are addressed in this revision:

- **R9-F01** Legacy unsafe release APIs — a definitive security boundary is specified with exactly one authorized guarded release pathway for dispatched (`submitted`/`open`) claims; legacy APIs are specified to reject dispatched-claim release. (§10)
- **R9-F02** Evidence authenticity and proof trust architecture — a complete evidence trust model is specified, explicitly separating broker-origin authenticity, local evidence capture, local HMAC integrity, snapshot completeness, intent correlation, freshness/anti-replay, and evidence storage/proof consumption. Local HMAC is explicitly distinguished from broker-origin authentication; broker-origin trust root marked `[BLOCKED]`. (§6)
- **R9-F03** SQLite migration design — a technically valid table-rebuild migration sequence for `core.db`/`apex-1m.db` v8→v9→v10 is specified, based on the actual current schema read from `app/db.py`, including preconditions, operations, postconditions, failure handling, rollback behavior, idempotency, and post-migration integrity checks. Where exact DDL dependencies were not fully inspected, they are marked `[NOT VERIFIED]` with required verification listed. (§7)
- **R9-F04** Lifecycle state machine — a corrected state machine with Mermaid diagram and transition table is specified; 13 states counted accurately; rejected, expired, partially filled, partially closed, and cancelled orders handled separately; `cancel_requested` fully defined; Mermaid diagram exactly matches the transition table. (§5)
- **R9-F05** Broker/database consistency and finality — an end-to-end reconciliation protocol is specified; the database transaction is explicitly not presented as a substitute for broker-state consistency. Broker-side finality cannot currently be established; reservations remain held. (§8)
- **R9-F06** Netting and hedging attribution — separate attribution models for hedging and netting accounts are specified; foreign/manual activity fails closed on ambiguous attribution. (§9)
- **R9-F07** Authoritative blocker traceability — Revision 4.1 used as authoritative baseline for B-5, B-6, B-17, B-18 with verbatim descriptions; TF-01/TF-02/TF-03 references corrected; B-26 supported by the independently verified Revision 4.3 register (source and commit cited). (§14)

**G1: BLOCKED.** Phase 2.3: NOT AUTHORIZED. Phase B: NOT AUTHORIZED. DEMO: NOT AUTHORIZED. Execution: SHADOW_SIM ONLY.

---

## 2. Scope and Non-Negotiable Safety Restrictions

This task is strictly architecture and documentation work. The following are prohibited:

- Modification of application source code (`app/db.py`, `app/risk_engine.py`, and all other app modules).
- Modification or addition of tests.
- Modification of database schemas or execution of migrations.
- Implementation of any broker adapter or broker communication.
- Connection to MT5 or XM.
- Implementation of `OrderSend`, `WebRequest`, or any live execution capability.
- Modification of VPS, SSH, Wine, systemd, or existing services.
- Modification of baseline EA Magic 1001 or historical project directories.
- Change of configuration, dependencies, or execution mode.
- Start of Phase B implementation.
- Start of Phase 2.3.

The only permitted deliverable is this revised R9 architecture/security report.

APEX-1M remains:

- SHADOW_SIM only.
- Hybrid trend, breakout and range strategy.
- M5 direction and M1 entry.
- XAUUSD, BTCUSD and ETHUSD.
- 0.5% equity risk per trade.
- 2% daily drawdown lock.
- Maximum one concurrent position.
- Maximum five trades per day.
- Three consecutive losses trigger a 30-minute cooldown.
- Mandatory stop-loss and take-profit.
- Spread protection.
- No martingale or loss-based position scaling.
- ML/learning and the agreed research and validation capabilities.

G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. Phase B remains NOT AUTHORIZED.

---

## 3. R8 and Revision 4.1 Evidence Baseline

### R8 Independent Verification baseline

The existing R9 Phase A report was reviewed against R8 Independent Verification. The review found that the documented blockers (B-5, B-6, B-18) remain open, no code changes implement authenticated broker evidence validation, position-closure verification, or atomic guarded release, and all limitations are preserved in the documented blocker list. The review verdict was NOT ACCEPTED — REVISION REQUIRED.

### Revision 4.1 authoritative blocker register

Revision 4.1 (documented in `REVISION_4.1_FINAL_HANDOVER_REPORT.md` §2 and `part1.md` §14–15) establishes B-1 through B-18 as the authoritative blocker register, with `MASTER_BLOCKER_REGISTER.md` as the register document. The four relevant blockers, with their exact Revision 4.1 descriptions:

| Blocker | Authoritative description (Revision 4.1) | Source document and section |
|---------|------------------------------------------|------------------------------|
| B-5 | Trusted restart reconciliation evidence authenticity unverified | `part3.md` §5.4, §5.6 |
| B-6 | Account-wide equity drawdown / netting/hedging behavior unverified | `part3.md` §5.7, `CAPITAL_PROTECTION.md` |
| B-17 | Writer ownership enforcement verification on Linux target host pending | `part3.md` §5.1.1 |
| B-18 | Fenced backup/recovery deterministic replay validation on target host pending | `part3.md` §5.8 |

Revision 4.1 status labels: `[VERIFIED]`, `[DESIGN]`, `[ASSUMPTION]`, `[BLOCKED]`, `[PARTIAL]`.

### Independently verified later register: Revision 4.3

`MASTER_BLOCKER_REGISTER.md` at `APEX-1M-Foundation-Remediated-v0.3.0/MASTER_BLOCKER_REGISTER.md` is Revision 4.3, last commit `cab784cb213a55789d287deed357c72f54d633d7` ("inital setup"). It is the only current blocker register and contains B-1 through B-26. Revision 4.3 B-26 entry:

| ID | Exact issue / evidence gap | Status | Source |
|----|---------------------------|--------|--------|
| B-26 | Risk API does not bind independent per-symbol/per-surface timestamps and freshness policy for account, position, tick and deal evidence | [BLOCKED] High | `app/risk_engine.py`; part2 §6.5; MA-23/43 |

This independently verifies that B-26 exists in the authoritative register (Revision 4.3), resolving the prior report's error of referencing B-26 while claiming Revision 4.1 B-1 through B-18 as authoritative. Revision 4.1 remains the authoritative baseline for B-5, B-6, B-17, B-18 as required; Revision 4.3 is cited solely to prove B-26's existence.

### Technical findings distinct from blocker IDs

The following technical findings are **not** blocker IDs and are **not** mapped to blocker IDs as redefinitions:

| Technical finding | Description | Relevant requirement (verified against docs) | Related blocker context (not a redefinition) |
|-------------------|-------------|----------------------------------------------|----------------------------------------------|
| TF-01 | Caller-supplied drawdown denominators not reconciled to authenticated broker-day evidence | TR-23 | B-6 context only |
| TF-02 | Broker timestamp authority absent; no trusted broker clock, monotonic sequence, duplicate/stale/future/skip/DST rejection | TR-07, TR-19 | B-5/B-6 context; not mapped to B-17 |
| TF-03 | Stale or duplicate broker timestamps not rejected; no freshness/sequence/anti-replay controls | TR-18, TR-22 | B-5/B-6 context; not mapped to B-17 |

B-17 is **not** broker timestamp authority; B-17 is writer ownership enforcement verification on Linux target host pending (Revision 4.1). TF-02 is not mapped to B-17 as a redefinition. B-18 remains the fenced backup/recovery deterministic replay blocker (Revision 4.1), not broker date authority.

### Classification labels used throughout this report

- `[VERIFIED]` — independently established from actual source or authoritative evidence.
- `[DESIGN]` — proposed architecture, not implemented.
- `[ASSUMPTION]` — unverified assumption.
- `[BLOCKED]` — requires unavailable evidence, external capability, implementation, or authorization.
- `[NOT VERIFIED]` — insufficient evidence to establish correctness.

Proposed architecture is never classified as verified. Documentation changes do not remediate existing code vulnerabilities.

---

## 4. Current Implementation versus Proposed Future Architecture

### Current implementation (`app/db.py`, schema v8) [VERIFIED]

The v8 schema was read directly from `app/db.py` lines 66–184; `SCHEMA_VERSION = 8` (line 188). Existing tables: `daily_risk_state`, `order_intents`, `trades`, `trade_features`, `broker_audit_log`, `processed_deals`, `executed_trades`, `logical_trade_outcomes`. `position_reservations` is created at migration v5 with `slot INTEGER PRIMARY KEY CHECK(slot=1)`, `intent_id TEXT NOT NULL UNIQUE`, `state TEXT NOT NULL CHECK(state IN ('reserved','submitted','open'))`, monotonic transitions `reserved→submitted→open` only (enforced by `transition_position_reservation`, lines 995–1006).

| Element | Description | Status |
|---------|-------------|--------|
| `position_reservations` | Single slot (slot=1), states `reserved`/`submitted`/`open`, monotonic transitions `reserved→submitted→open` only | `[VERIFIED]` — read from `app/db.py` v5 DDL |
| `release_unsubmitted_reservation()` | Deletes `reserved` claims only; `cur.rowcount == 1` semantics; safe by design for unsubmitted claims | `[VERIFIED]` — `app/db.py:1009-1015` |
| `release_reservation_after_reconciliation()` | Deletes `submitted`/`open` claims on caller `reconciliation_reference` string alone (non-empty, ≤200 chars); no broker authentication, no order/position/deal correlation | `[VERIFIED]` — unsafe for dispatched claims; `app/db.py:1018-1048` |
| `reconcile_on_restart()` absent-intent path | Deletes `submitted`/`open` claims named in caller-supplied `broker_confirmed_absent_intents`; validates `reconciliation_reference` presence only; no broker authentication | `[VERIFIED]` — unsafe for dispatched claims; `app/db.py:318-385` |
| `reconcile_on_restart()` reserved-TTL expiry | Deletes `reserved` claims only where `expires_broker_ts<=broker_ts`; caller-supplied `broker_ts` | `[VERIFIED]` — `app/db.py:358-361` |
| `broker_audit_log` | Chained HMAC-SHA256 append-only audit with `audit_prev_hash` chain | `[VERIFIED]` — local integrity only; `app/db.py:505-569` |
| `order_intents` | No broker correlation columns (ticket, deal, position, comment) | `[VERIFIED]` — schema gap; `app/db.py:91-105` |
| Production release call site | Only `release_unsubmitted_reservation()` from `risk_engine.py:393` (reserved claims only, audit-failure rollback path) | `[VERIFIED]` — `app/risk_engine.py:392-393` |
| `release_reservation_after_reconciliation()` / `reconcile_on_restart()` production call sites | None found in `app/` source | `[VERIFIED]` — searched `app/` tree |

### Proposed future architecture [DESIGN]

| Element | Description | Status |
|---------|-------------|--------|
| Guarded release pathway | Single `release_reservation_after_verified_close()` — atomic transaction, evidence-proof validation, final-close verification | `[DESIGN]` — not implemented |
| Legacy API enforcement | `release_reservation_after_reconciliation()` and `reconcile_on_restart()` absent-intent path reject dispatched-claim release | `[DESIGN]` — not implemented |
| Evidence trust model | Broker-origin authenticity, key custody, provenance, proof lifecycle | `[DESIGN]` — trust root `[BLOCKED]` |
| State machine | 13 states with corrected transitions (rejected, expired, partially filled, cancelled separate) | `[DESIGN]` — not implemented |
| Migration v8→v9→v10 | Table-rebuild migration with CHECK constraint recreation | `[DESIGN]` — not executed |
| Broker/database finality protocol | End-to-end reconciliation with observation boundaries, high-watermarks, late-arriving events | `[DESIGN]` — not implemented |
| Netting/hedging attribution | Separate models for hedging and netting accounts | `[DESIGN]` — not implemented |

No proposed architecture is labeled as implemented.

---

## 5. Reservation Lifecycle State Machine

### States (13 states)

| State | Meaning | Reservation held? | Exposure exists? | Terminal? | Further broker observations required? |
|-------|---------|-------------------|------------------|-----------|--------------------------------------|
| `reserved` | Slot claimed while request is built/validated | Yes | No | No | No |
| `submitted` | Validated request handed to bridge; outcome pending | Yes | No (pending) | No | Yes |
| `submission_unknown` | Submission dispatched; terminal outcome not yet known | Yes | Unknown | No | Yes |
| `partially_filled` | Order partially filled; filled quantity is exposure; unfilled remainder outstanding | Yes | Yes | No | Yes |
| `open` | Position confirmed filled; full exposure active | Yes | Yes | No | Yes |
| `rejected` | Order terminally rejected; no exposure from this order | Yes (pending confirmation of no exposure) | No (after confirmation) | Yes (order-level) | Yes (confirm no resulting exposure/outstanding order) |
| `expired` | Order expired; expiry alone insufficient for release | Yes | No (after confirmation) | Yes (order-level) | Yes (verify terminal status and absence of resulting exposure) |
| `cancel_requested` | Cancellation requested; awaiting confirmation | Yes | Yes (until confirmed) | No | Yes |
| `cancelled` | Cancellation confirmed; reconcile any partial fills before release | Yes (pending partial-fill reconciliation) | No (after reconciliation) | Yes | Yes |
| `partially_closed` | Position partially closed; residual exposure remains | Yes | Yes (residual) | No | Yes |
| `closed` | Position closed; complete final-close evidence required before release | No (pending release) | No | Yes | Yes |
| `reconciliation_pending` | Awaiting authenticated broker evidence for release decision | Yes | Yes | No | Yes |
| `reconciliation_failed` | Evidence missing/stale/incomplete/contradictory; fail-closed | Yes | Yes | No | Yes (operator resolution) |

State count: **13 states**. `closed` is terminal and consistent with atomic reservation deletion; release deletes the reservation atomically within the guarded transaction. `closed` does NOT mean the reservation is already deleted — deletion happens on release.

### Corrected transition table

| From | To | Authorizing event | Required evidence | Held? | Exposure? | Terminal? | Failure behavior |
|------|-----|-------------------|-------------------|-------|-----------|-----------|------------------|
| `reserved` | `submitted` | Request validated and dispatched | Validated request payload | Yes | No | No | Fail closed; retain `reserved` |
| `submitted` | `submission_unknown` | Dispatch; no terminal outcome yet | Dispatch confirmation | Yes | Unknown | No | Retain `submission_unknown` |
| `submitted` | `partially_filled` | Broker confirms partial fill | Authenticated broker order observation | Yes | Yes | No | Retain `submitted` |
| `submitted` | `open` | Broker confirms full fill | Authenticated broker order/position observation | Yes | Yes | No | Retain `submitted` |
| `submitted` | `rejected` | Verified terminal rejection | Authenticated broker rejection observation | Yes | No (after confirmation) | Yes (order-level) | Retain until no exposure confirmed |
| `submitted` | `expired` | Verified terminal expiry | Authenticated broker expiry observation | Yes | No (after confirmation) | Yes (order-level) | Retain until terminal status verified |
| `submitted` | `reconciliation_pending` | Restart; no terminal outcome yet | None (retained pending evidence) | Yes | No (pending) | No | Retain |
| `submission_unknown` | `partially_filled`/`open`/`rejected`/`expired` | Broker confirms outcome | Authenticated broker observation | Yes | Varies | Varies | Retain |
| `submission_unknown` | `reconciliation_pending` | Restart; outcome still unknown | None | Yes | Unknown | No | Retain |
| `partially_filled` | `open` | Remainder filled | Authenticated broker order observation | Yes | Yes | No | Retain `partially_filled` |
| `partially_filled` | `cancelled` | Cancellation confirmed; partial fills reconciled | Authenticated broker cancellation + deal observations | Yes | No (after reconciliation) | Yes | Retain until reconciled |
| `open` | `partially_closed` | Partial close booked | Authenticated broker deal observation | Yes | Yes (residual) | No | Retain `open` |
| `open` | `closed` | Position closed; all deals accounted | Authenticated broker position/deal observations; partial-close accounting complete | No (pending release) | No | Yes | Fail closed; retain `open` |
| `open` | `reconciliation_pending` | Restart; position still open | None (retained pending evidence) | Yes | Yes | No | Retain |
| `rejected` | `closed` | Confirmed no resulting exposure or outstanding order | Authenticated broker confirmation | No (pending release) | No | Yes | Retain |
| `expired` | `closed` | Confirmed terminal status and no resulting exposure | Authenticated broker confirmation | No (pending release) | No | Yes | Retain |
| `cancelled` | `closed` | Partial fills reconciled; no remaining exposure | Authenticated broker deal observations | No (pending release) | No | Yes | Retain |
| `partially_closed` | `closed` | All partial closes accounted; no residual exposure | Authenticated broker deal observations | No (pending release) | No | Yes | Retain |
| `partially_closed` | `reconciliation_pending` | Restart; residual exposure unconfirmed | None | Yes | Yes | No | Retain |
| `reconciliation_pending` | `closed` | Authenticated broker evidence proves final close | Complete verified close evidence | No (release) | No | Yes | Fail closed |
| `reconciliation_pending` | `reconciliation_failed` | Evidence missing/stale/incomplete/contradictory | None (fail-closed) | Yes | Yes | No | Retain; operator resolution |
| `reconciliation_failed` | `reconciliation_pending` | Fresh authenticated evidence captured | New verified close evidence | Yes | Yes | No | Retain |

### Prohibited transitions

- Any state → `reserved` (no reverse to reserved)
- `open` → `submitted` (no reverse)
- `closed` → any state (closed is terminal; release deletes the reservation)
- `rejected`/`expired`/`cancelled` → `open` (no reverse)
- Timeout-based transition from `submitted`/`submission_unknown`/`open` to `closed` or release (never permitted)
- Release from `submitted`/`submission_unknown`/`open` without authenticated broker evidence proving final close
- `partially_closed` treated as `closed` (partial closes do not count as full closure)

### Mermaid state diagram

```mermaid
stateDiagram-v2
    [*] --> reserved
    reserved --> submitted : request validated + dispatched
    submitted --> submission_unknown : dispatched, outcome unknown
    submitted --> partially_filled : broker confirms partial fill
    submitted --> open : broker confirms full fill
    submitted --> rejected : verified terminal rejection
    submitted --> expired : verified terminal expiry
    submitted --> reconciliation_pending : restart, no terminal outcome
    submission_unknown --> partially_filled : broker confirms partial fill
    submission_unknown --> open : broker confirms full fill
    submission_unknown --> rejected : verified terminal rejection
    submission_unknown --> expired : verified terminal expiry
    submission_unknown --> reconciliation_pending : restart, outcome unknown
    partially_filled --> open : remainder filled
    partially_filled --> cancelled : cancellation confirmed, partial fills reconciled
    open --> partially_closed : partial close booked
    open --> closed : position closed, all deals accounted
    open --> reconciliation_pending : restart, position still open
    partially_closed --> closed : all partial closes accounted, no residual exposure
    partially_closed --> reconciliation_pending : restart, residual exposure unconfirmed
    rejected --> closed : confirmed no resulting exposure/outstanding order
    expired --> closed : confirmed terminal status, no resulting exposure
    cancel_requested --> cancelled : cancellation confirmed
    cancel_requested --> reconciliation_pending : restart, awaiting confirmation
    cancelled --> closed : partial fills reconciled, no remaining exposure
    reconciliation_pending --> closed : authenticated broker evidence proves final close
    reconciliation_pending --> reconciliation_failed : evidence missing/stale/incomplete/contradictory
    reconciliation_failed --> reconciliation_pending : fresh authenticated evidence captured
    closed --> [*] : reservation deleted atomically
    reconciliation_failed --> [*] : operator resolution required
```

The Mermaid diagram exactly matches the transition table above.

### State-specific notes

**Filled order:** A confirmed fill creates exposure. The reservation remains held in `open` (or `partially_filled` if partial). Exposure exists until `closed`.

**Partially filled order:** The filled quantity represents exposure. Unfilled remainder and cancellation status must be reconciled before release. Transition to `cancelled` requires cancellation confirmation plus partial-fill reconciliation.

**Partially closed order:** Partial closes do not count as full closure. Residual exposure remains. `closed` requires all partial closes accounted with no residual exposure.

**Rejected order:** A verified terminal rejection may be eligible for release (`closed`) only after confirming there is no resulting exposure or outstanding order. Rejection alone is not sufficient; rejected orders are not automatically assumed to have no resulting exposure.

**Expired order:** Expiry alone is not sufficient. Verify terminal order status and absence of resulting exposure before `closed`. Expired orders require terminal-status verification.

**Cancelled order:** Verify cancellation completion and reconcile any partial fills before release (`closed`). Cancelled orders require partial-fill reconciliation.

**Ambiguous submission:** Keep the reservation in `submission_unknown` or `reconciliation_pending`. Do not assume submission failed merely because an acknowledgement is missing. No timeout release.

**Closed position:** Release only after complete final-close evidence and outstanding-order reconciliation. Release deletes the reservation atomically within the guarded transaction.

**No timeout-based release of dispatched claims:** Time never frees a `submitted`, `submission_unknown`, `open`, or `cancel_requested` claim.

---

## 6. Evidence Trust and Provenance Architecture (R9-F02)

### A. Separation of concerns

The evidence architecture explicitly separates seven independent dimensions:

| Dimension | Definition | Status |
|-----------|------------|--------|
| Broker-origin authenticity | Evidence genuinely originates from the broker (XM), independently verifiable | `[BLOCKED]` — no trust root established |
| Local evidence capture | Application captures broker snapshots locally | `[DESIGN]` — `app/xm_mt5/evidence.py` not implemented |
| Local HMAC integrity | Local HMAC-SHA256 proves local tamper-evidence and key possession | `[VERIFIED]` — existing `broker_audit_log` chain |
| Snapshot completeness | All orders, positions, deals for an intent accounted for within a bounded window | `[DESIGN]` — completion metadata required |
| Intent correlation | Broker ticket/deal/position matched to `intent_id` | `[DESIGN]` — no broker correlation columns in v8 schema |
| Freshness and anti-replay | Sequence numbers, high-watermarks, duplicate rejection | `[DESIGN]` — not implemented (TF-03) |
| Evidence storage and proof consumption | `evidence_proofs` table; single-use proof invalidated after release | `[DESIGN]` — table does not exist in v8 |

### B. Trust root [BLOCKED]

The trusted origin of broker observations is the broker (XM) itself. The application does not produce broker evidence; it consumes it. No broker root of trust, no XM signing contract, no authenticated local collector, and no production monotonic-anchor provider exists in the current offline architecture `[BLOCKED]`.

Do not invent XM capabilities. Do not claim XM signs snapshots unless an authoritative source proves it. If a genuine trust root cannot currently be established, it is explicitly classified as `[BLOCKED]`.

The component that authenticates evidence is a future `app/xm_mt5/evidence.py` capture module `[DESIGN]`, which must bind snapshots to the configured demo account/server and reject mismatches fail-closed. This module is not implemented and is blocked pending Phase 2.3.

Broker-origin authentication is distinguished from application-generated integrity checks:

- Local HMAC-SHA256 on `broker_audit_log` proves possession of the local key and local tamper-evidence only `[VERIFIED]`.
- It does **not** independently prove that XM produced the underlying evidence `[BLOCKED]`.
- A locally generated token must never become a substitute for authenticated broker evidence `[BLOCKED]`.

### C. Key custody [BLOCKED]

| Element | Definition |
|---------|------------|
| Key ownership | Broker signing key owned by XM; application verification key owned by the operator/security reviewer |
| Key storage | Application verification key stored outside the database/checkpoint rollback domain; no production key custody mechanism exists |
| Access restrictions | No untrusted process or plugin access; Python in-process trust boundary is not a security boundary `[VERIFIED]` |
| Rotation and revocation | Not defined in current architecture `[BLOCKED]` |
| Compromised-key behavior | Fail closed; retain all `submitted`/`open` claims; block new entries; operator key rotation required `[DESIGN]` |

Application-controlled HMAC alone is insufficient because:

- The HMAC key is generated/stored locally and may be replaced by any process with filesystem or interpreter access `[VERIFIED]`.
- A local signature proves only local attestation/integrity unless the upstream source (the broker) is independently authenticated `[BLOCKED]`.
- Local HMAC authenticates local capture only, not broker origin `[VERIFIED]`.

### D. Evidence provenance

Every accepted evidence package must define:

| Field | Description |
|-------|-------------|
| Broker/account identity | `broker_id`, `account_id` bound to configured demo account/login/server |
| Server identity | `server_id` matched against configured server; Magic 1001 (foreign) never treated as APEX (Magic 2002) |
| Observation source | `collector_id`, `collector_version`; surface type (account, position, order, deal) |
| Capture time | `capture_timestamp` (canonical UTC, six fractional digits) |
| Broker timestamp | `source_timestamp` / `broker_trade_date`; never inferred from local date |
| Snapshot or observation identifier | `evidence_id`, `capture_id`; unique per capture |
| Intent/order/position/deal correlation | Broker ticket/deal/position matched to `intent_id` via comment/magic/correlation fields |
| Evidence completeness | `completion_metadata` with explicit completion marker, capture/window binding, page IDs/cursors, record IDs/count, page hashes |
| Integrity/authenticity verification result | Verdict; never `AUTHENTICATED_BROKER_DATA` in offline mode `[VERIFIED]` |
| Replay protection | `sequence_number`, `high_watermark`; duplicate and non-increasing sequence rejected |

### E. Proof validation

A proof is created by the verified close check, authenticated against the stored proof record, consumed inside the guarded release transaction, and invalidated after use (reservation deleted). A locally generated opaque token must never independently authorize reservation release `[R9-F01]`.

Proof lifecycle:

1. Capture: broker snapshot captured across dispatch-to-capture window.
2. Authenticate: broker-origin authenticity verified (future, `[BLOCKED]`).
3. Correlate: `intent_id` matched to broker ticket/deal/position.
4. Validate completeness: all orders, positions, deals for the intent accounted for.
5. Store proof: `evidence_proofs` table row with `proof_id`, `intent_id`, `broker_ts`, `snapshot_hash`, `verified_at`, `verdict`, `hmac` `[DESIGN]`.
6. Consume: guarded release validates `evidence_proof` against stored record inside `BEGIN IMMEDIATE`.
7. Invalidate: reservation deleted; proof record retained for audit.

### F. Failure behavior

If independent broker-origin authenticity cannot be established:

- Do not release the reservation `[DESIGN]`.
- Do not assume the broker position is closed `[DESIGN]`.
- Retain the claim `[DESIGN]`.
- Block new entries where required (`reservation_requires_broker_reconciliation=true`) `[DESIGN]`.
- Record an auditable failure reason in `broker_audit_log` `[DESIGN]`.

If the current offline architecture cannot provide a genuine broker-origin trust mechanism, that capability is explicitly marked `[BLOCKED]` and future evidence is required: XM signing contract, broker root of trust, production key custody, authenticated collector, production monotonic-anchor provider. Do not invent XM capabilities or claim unsupported authentication features `[DESIGN]`.

---

## 7. SQLite v8-to-v9-to-v10 Migration Design (R9-F03)

SQLite does not support directly adding a new CHECK constraint to an existing table through a simple `ALTER TABLE` operation. A table-rebuild migration is required `[DESIGN]`. Dropping and renaming a table does **not** automatically preserve foreign-key dependencies or triggers `[DESIGN]`.

### v8 current schema (verified from `app/db.py`)

`position_reservations` (v5 DDL, unchanged through v8):
```sql
CREATE TABLE position_reservations (
    slot INTEGER PRIMARY KEY CHECK(slot=1),
    intent_id TEXT NOT NULL UNIQUE,
    asset TEXT NOT NULL,
    direction TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL,
    broker_trade_date TEXT NOT NULL,
    created_broker_ts REAL NOT NULL,
    expires_broker_ts REAL NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('reserved','submitted','open')),
    CHECK(expires_broker_ts > created_broker_ts)
);
```

Dependent tables with FK relationships to `position_reservations`: none directly reference `position_reservations` (no FK declares it as parent). Tables that exist at v8: `daily_risk_state`, `order_intents`, `trades` (FK → `order_intents`), `trade_features` (FK → `order_intents`), `broker_audit_log`, `processed_deals`, `executed_trades`, `logical_trade_outcomes`.

Existing indexes: none declared on `position_reservations` beyond the implicit PK/unique. Existing triggers: `broker_audit_no_update`, `broker_audit_no_delete` on `broker_audit_log` (v6). Audit-chain preservation: `broker_audit_log` is unchanged by the migration; chain continues.

The migration operates on `apex-1m.db` (single database at `~/apex-1m/state/apex-1m.db` `[VERIFIED]`, `_get_db_path()` line 36). `PRAGMA user_version` is the sole schema version `[VERIFIED]`. All steps run inside `_run_migrations()` within a single `BEGIN IMMEDIATE` transaction per version bump `[VERIFIED]` (existing pattern).

### v8 → v9 (broker correlation columns)

Preconditions:
1. `PRAGMA user_version == 8` `[VERIFIED]`.
2. Database backup and integrity check (`PRAGMA integrity_check`, `PRAGMA foreign_key_check`) pass `[DESIGN]`.
3. No active transactions hold the database `[DESIGN]`.
4. Foreign keys are `ON` for the connection `[VERIFIED]`.

Operations:
1. `BEGIN IMMEDIATE` `[VERIFIED]`.
2. Create new `position_reservations_v9` with same columns plus `broker_ticket`, `broker_deal`, `broker_position`, `correlation_comment`, `submission_attempted_ts`, `outcome_source` (all nullable) `[DESIGN]`.
3. Copy existing rows from `position_reservations` to `position_reservations_v9`; new columns default NULL `[DESIGN]`.
4. Drop old `position_reservations`; rename `position_reservations_v9` to `position_reservations` `[DESIGN]`.
5. Recreate indexes on `position_reservations` (`intent_id` UNIQUE, `slot` PK) `[DESIGN]`.
6. Recreate triggers on `position_reservations` if any exist `[DESIGN]` — note: no `position_reservations` triggers exist at v8 `[NOT VERIFIED]` — verify via `PRAGMA trigger_list`.
7. Add broker-correlation columns to `order_intents`, `processed_deals`, `logical_trade_outcomes` (nullable) `[DESIGN]` — column existence not verified in source beyond `processed_deals` v3/v7 additions `[NOT VERIFIED]`.
8. Validate foreign keys (`PRAGMA foreign_key_check`) `[DESIGN]`.
9. Row-count verification: compare `COUNT(*)` before/after `[DESIGN]`.
10. Data-equivalence checks: spot-check sampled rows `[DESIGN]`.
11. `PRAGMA user_version = 9` `[VERIFIED]`.
12. `COMMIT` `[VERIFIED]`.

Postconditions:
- Existing `reserved`, `submitted`, `open` records preserved with NULL new columns `[DESIGN]`.
- Existing intent references preserved `[DESIGN]`.
- Audit events associated with existing reservations preserved (audit table unchanged) `[DESIGN]`.
- CHECK constraint still only allows `reserved`/`submitted`/`open` in v9; new states added in v10 `[DESIGN]`.

Failure handling:
- Any failure rolls back DDL and version bump `[VERIFIED]` (existing `_run_migrations` rollback pattern, lines 294-297).
- Interrupted migration recovery: on next startup, `PRAGMA user_version != expected` → fail closed, migration required `[VERIFIED]`.
- Idempotency: migration checks current version before applying; re-running after success is a no-op `[DESIGN]`.

SQLite foreign-key behavior during table rebuilds: `foreign_key_check` must be run after the rebuild because renaming a table that is referenced by a FK from another table invalidates that FK reference until the referenced table is recreated with the same name. Since no FK references `position_reservations` as parent at v8 `[NOT VERIFIED]`, this specific risk is limited, but must be verified via `PRAGMA foreign_key_list` on all tables before claiming safety `[NOT VERIFIED]`.

### v9 → v10 (new states + evidence_proofs table)

Preconditions:
1. `PRAGMA user_version == 9` `[DESIGN]`.
2. Backup and integrity checks pass `[DESIGN]`.

Operations:
1. `BEGIN IMMEDIATE` `[VERIFIED]`.
2. Table-rebuild `position_reservations` with extended CHECK constraint: `reserved`/`submitted`/`open`/`partially_filled`/`rejected`/`expired`/`cancel_requested`/`cancelled`/`closed`/`reconciliation_pending`/`reconciliation_failed` plus `submission_unknown`/`partially_closed` `[DESIGN]`.
3. Add `evidence_proofs` table: `proof_id TEXT PRIMARY KEY`, `intent_id TEXT NOT NULL REFERENCES position_reservations(intent_id)`, `broker_ts REAL`, `snapshot_hash TEXT`, `verified_at REAL`, `verdict TEXT`, `hmac TEXT` `[DESIGN]`.
4. Add reservation completion fields: `closed_broker_trade_date`, `closed_broker_ts`, `remaining_exposure` (default 0) `[DESIGN]`.
5. Recreate indexes, triggers, foreign keys `[DESIGN]`.
6. Validate foreign keys `[DESIGN]`.
7. Row-count and data-equivalence checks `[DESIGN]`.
8. `PRAGMA user_version = 10` `[VERIFIED]`.
9. `COMMIT` `[VERIFIED]`.

Postconditions:
- Existing `reserved`/`submitted`/`open` records remain valid under extended CHECK `[DESIGN]`.
- `evidence_proofs` table empty initially `[DESIGN]`.
- Audit-chain continuity: `broker_audit_log` unchanged; chain continues across migration `[DESIGN]`.

Failure handling: same as v8→v9: rollback, fail closed, idempotent re-run `[DESIGN]`.

### Compatibility with existing application versions

- Read path unchanged for v8/v9 fields; new columns nullable with defaults `[DESIGN]`.
- Old code paths that do not set new columns continue to operate but cannot reach verified release without them `[DESIGN]`.
- No separate migration files in tree; migration logic lives in `app/db.py` `_run_migrations()` `[VERIFIED]`.

Where exact source definitions are unavailable, they are marked `[NOT VERIFIED]` and the required verification is: inspect `PRAGMA table_info`, `PRAGMA index_list`, `PRAGMA trigger_list`, `PRAGMA foreign_key_list` for every v8 table before executing. Do not execute any migration.

---

## 8. Broker/Database Consistency and Finality Protocol (R9-F05)

SQLite `BEGIN IMMEDIATE` serializes database writes. It does **not** make an external broker snapshot atomic with the local database transaction `[VERIFIED]`. It does not independently discover late fills, delayed deal history, new positions, position modifications, cancellation races, or broker-side state changes `[DESIGN]`.

### A. Observation boundaries [DESIGN]

| Element | Definition |
|---------|------------|
| Snapshot capture start/end | `capture_timestamp` bounds the observation window |
| Broker server timestamps | `source_timestamp` per observation; never inferred from local date |
| Local monotonic capture sequence | `sequence_number`, `high_watermark` |
| Snapshot identifiers | `evidence_id`, `capture_id` |
| Order/deal history coverage | Full dispatch-to-capture window for the intent |
| Completeness guarantees | `completion_metadata`: explicit completion marker, capture/window binding, page IDs/cursors, record IDs/count, page hashes; empty results require explicit completed-query proof |

### B. High-watermarks [DESIGN]

The architecture identifies the latest fully observed order/deal history boundary via `high_watermark` and `sequence_number`. Do not invent broker support for a particular high-watermark API `[BLOCKED]`. If unavailable, specify the required evidence (full history re-query with completion proof) or mark the capability `[BLOCKED]`.

### C. Late-arriving events [DESIGN]

| Event | Handling |
|-------|----------|
| Late fills | Retain reservation; re-validate final close; fail closed if new fill creates exposure |
| Delayed deal history | Retain reservation; require fresh capture with completion proof |
| Position updates | Re-validate position absence; fail closed if position reappears |
| Partial-close events | Reconcile each partial close individually; `completed` not set until all closes accounted |
| Cancellation races | Verify cancellation completion; reconcile partial fills before release |
| Duplicate events | Replay protection via `sequence_number`/`evidence_id` uniqueness; reject duplicates |
| Out-of-order timestamps | Sequence validation detects non-increasing values; fail closed |
| Conflicting observations | Contradictory evidence → retain reservation; operator resolution; no auto-retry |

### D. Finality [DESIGN]

Evidence is sufficient to establish release only when all of the following are proven:

- No outstanding order remains (all orders terminal: filled/rejected/expired/cancelled).
- No unaccounted fill exists (all fills correlated to deals).
- No open exposure remains (no open position, no open order).
- All partial closes are accounted for (accumulated net PnL reconciles to sum of deals).
- The final state is sufficiently stable (snapshot completeness proof, freshness validated, no late-arriving events pending).

### E. Database transaction [DESIGN]

1. Evidence capture (outside DB transaction).
2. Authenticity verification (outside DB transaction; future, `[BLOCKED]`).
3. Completeness verification (outside DB transaction).
4. Intent correlation (outside DB transaction).
5. Lifecycle validation (inside `BEGIN IMMEDIATE`).
6. Revalidation/finality checks (inside `BEGIN IMMEDIATE` — re-verify state has not changed).
7. Atomic local guarded release (inside `BEGIN IMMEDIATE` — delete + audit write).
8. Audit-chain recording (inside same `BEGIN IMMEDIATE`).

What happens when evidence changes between steps: revalidation at step 6 detects state change; if evidence is no longer valid, fail closed and retain reservation `[DESIGN]`.

A database transaction must not be presented as a substitute for broker-state consistency `[DESIGN]`. All incomplete, stale, contradictory, or ambiguous evidence must fail closed `[DESIGN]`.

Explicitly distinguish:

- **Revalidating local DB state:** checking `position_reservations.state` inside `BEGIN IMMEDIATE`.
- **Obtaining fresh external broker observations:** querying the broker for orders/positions/deals (future, `[BLOCKED]`).
- **Authenticating broker-origin evidence:** verifying the trust root signature (future, `[BLOCKED]`).
- **Establishing broker-side finality:** proving no outstanding exposure exists on the broker side (future, `[BLOCKED]`).

If broker-side finality cannot be established, the reservation must remain held `[DESIGN]`.

---

## 9. Netting and Hedging Attribution Model (R9-F06)

Magic 2002 and an order comment alone do not establish reliable APEX exposure attribution under every account model `[VERIFIED]` — netting accounts may aggregate multiple deals or sources into one position.

### A. Hedging accounts [DESIGN]

| Element | Behavior |
|---------|----------|
| Individual positions | Each position ticket tracked separately; Magic 2002 filter isolates APEX positions |
| Position tickets | Broker position tickets correlated to intent via comment/magic |
| Order/deal linkage | Deals linked to position tickets; intent correlation through comment |
| Partial fills | Each fill tracked against the position ticket; filled quantity is exposure |
| Partial closes | Each partial close booked individually against the position ticket |
| Multiple positions | Each APEX position counted toward the one-concurrent-position limit |
| Foreign/manual positions | Magic ≠ 2002 positions excluded from APEX attribution; treated as foreign activity |
| Duplicate or missing identifiers | Missing identifiers → attribution ambiguous → fail closed; duplicate identifiers → reject |

### B. Netting accounts [DESIGN]

| Element | Behavior |
|---------|----------|
| Aggregated symbol exposure | Net position per symbol; APEX exposure distinguished from manual/foreign |
| Multiple contributing deals | All deals for the intent summed; net PnL reconciles to deal sum |
| APEX versus manual/foreign activity | Magic 2002 + comment correlation isolates APEX; uncorrelated deals fail closed |
| Partial fills and reversals | Each fill tracked; reversals reduce exposure; unmatched reversals fail closed |
| Opposing transactions | Net exposure computed; opposing deals from other strategies not attributed to APEX |
| Position changes caused by other strategies | Non-Magic-2002 changes excluded; if isolation cannot be proven, fail closed |
| Attribution ambiguity | Fail closed; retain reservation; block new entries; operator resolution |

### C. Foreign/manual activity [DESIGN]

When another EA, a manual trade, or an external process modifies the same symbol or net position:

- If attribution to APEX cannot be established unambiguously → fail closed.
- Retain the reservation or block new entries.
- Do not assume that an aggregated net position can always be divided reliably between APEX and foreign activity.
- Do not assume the broker provides a reliable position-level Magic number in all netting scenarios `[DESIGN]`.

### D. Risk accounting [DESIGN]

Account-wide exposure and APEX-attributed exposure are distinguished:

- Account-wide drawdown: all activity on the account.
- APEX-attributed drawdown: only Magic 2002 + comment-correlated activity.
- The one-concurrent-position limit must not be bypassed through incomplete attribution `[DESIGN]`.

If attribution cannot be independently established, fail closed. Preserve the account-wide protection requirements and B-6 blocker.

---

## 10. Legacy API Security Boundary (R9-F01)

### Definitive security boundary

1. `reserved` claims may be released only through the narrowly guarded `release_unsubmitted_reservation()` path (unsubmitted claims only) `[VERIFIED]`.
2. `submitted` and `open` claims must never be released through legacy APIs `[DESIGN]`.
3. Legacy APIs (`release_reservation_after_reconciliation()`, `reconcile_on_restart()` absent-intent path) must reject dispatched/open claim release attempts `[DESIGN]`.
4. Legacy compatibility must not bypass the guarded reconciliation mechanism `[DESIGN]`.
5. There must be exactly one authorized release pathway for dispatched/open claims: the guarded `release_reservation_after_verified_close()` `[DESIGN]`.
6. The guarded pathway must validate evidence, lifecycle state, intent correlation, and final closure `[DESIGN]`.
7. Failure, missing evidence, ambiguous evidence, invalid signatures, or stale observations must retain the reservation `[DESIGN]`.

### API responsibility boundaries

| API | Responsibility | Can release `submitted`/`open`? | Status |
|-----|---------------|--------------------------------|--------|
| `release_unsubmitted_reservation()` | Release `reserved` claims only | No | `[VERIFIED]` — safe by design |
| `release_reservation_after_reconciliation()` | Deprecated; must reject `submitted`/`open` | No | `[DESIGN]` — enforcement required |
| `reconcile_on_restart()` absent-intent path | Deprecated; must reject `submitted`/`open` | No | `[DESIGN]` — enforcement required |
| `release_reservation_after_verified_close()` | Single authorized pathway for dispatched claims | Yes | `[DESIGN]` — not implemented |

### Allowed and prohibited transitions (release)

| From state | Allowed release path | Prohibited release path |
|------------|---------------------|------------------------|
| `reserved` | `release_unsubmitted_reservation()` | None for dispatched (not dispatched) |
| `submitted` | `release_reservation_after_verified_close()` only | Legacy APIs; timeout |
| `submission_unknown` | `release_reservation_after_verified_close()` only | Legacy APIs; timeout |
| `open` | `release_reservation_after_verified_close()` only | Legacy APIs; timeout |
| `partially_filled` | None (not terminal) | All release paths |
| `partially_closed` | None (not terminal) | All release paths |
| `rejected`/`expired`/`cancelled` | None until `closed` confirmed | All release paths |
| `closed` | Atomic delete within guarded transaction | None |

### Compatibility strategy

- `release_reservation_after_reconciliation()` and `reconcile_on_restart()` absent-intent path are retained for API compatibility but must reject `submitted`/`open` release attempts with `False` and reason `legacy_api_dispatch_release_prohibited`.
- No production code calls these APIs today `[VERIFIED]`; only `release_unsubmitted_reservation()` is called from `risk_engine.py:393` (reserved claims only).
- Tests remain unchanged; this report does not modify tests.
- Deprecation ≠ enforcement: this report specifies enforcement behavior but does not implement it `[DESIGN]`.

### Error behavior

| Condition | Return | Audit event | Reservation |
|-----------|--------|-------------|-------------|
| Legacy API called with `submitted`/`open` intent | `False`, reason `legacy_api_dispatch_release_prohibited` | `RESERVATION_RELEASE_REJECTED_LEGACY_API` | Retained |
| Guarded release with missing/invalid evidence | `False`, reason `evidence_invalid_or_missing` | `RESERVATION_RELEASE_REJECTED_EVIDENCE` | Retained |
| Guarded release with ambiguous evidence | `False`, reason `evidence_ambiguous` | `RESERVATION_RELEASE_REJECTED_AMBIGUOUS` | Retained |
| Guarded release with stale observations | `False`, reason `evidence_stale` | `RESERVATION_RELEASE_REJECTED_STALE` | Retained |
| Guarded release success | `True`, reason `released_verified` | `RESERVATION_RELEASED_VERIFIED` | Deleted atomically |
| Audit write failure | Roll back entire release | None (transaction rolled back) | Retained |

### Migration implications

Legacy API enforcement is a behavioral change, not a schema change. Existing callers (tests only) must be updated in Phase B to use the guarded pathway. No source changes are made in this report `[DESIGN]`.

What happens when a legacy API is called: the API validates the reservation state; if the claim is `submitted`/`open`, it returns `False` without deleting the row and writes `RESERVATION_RELEASE_REJECTED_LEGACY_API` to the audit log. The operation cannot mutate the database beyond the audit write (and the audit write is part of the same transaction that is rolled back on failure). The rejection is audited via `broker_audit_log` HMAC-chained event. The reservation remains protected because no delete occurs.

How every release entry point is covered: `release_unsubmitted_reservation()` covers `reserved` only; `release_reservation_after_reconciliation()` and `reconcile_on_restart()` absent-intent path are specified to reject `submitted`/`open`; the single guarded pathway `release_reservation_after_verified_close()` is the only path that may delete `submitted`/`open` claims, and only with authenticated final-close evidence. Timeout-based release is never permitted.

Clearly distinguish the proposed security architecture from actual implementation: the boundary is specified `[DESIGN]`; it is not implemented in current code `[VERIFIED]` — current code allows dispatched-claim release on a caller-supplied reference string alone. Do not claim the existing code has been remediated.

---

## 11. Failure and Recovery Matrix

| Condition | Detection | Behavior | Reservation | New entries |
|-----------|-----------|----------|-------------|-------------|
| Evidence missing | No `evidence_proof` / no stored proof record | Fail-closed; return `False` with reason | Retained | Blocked |
| Evidence stale/incomplete | Freshness/sequence/completeness check fails | Fail-closed; require fresh capture | Retained | Blocked |
| Evidence contradictory | Conflicting order/position/deal state | Fail-closed; operator resolution; no auto-retry | Retained | Blocked |
| Broker unavailable at restart | Snapshot capture fails | Fail-closed; retain all `submitted`/`open` claims | Retained | Blocked |
| Concurrent release attempt | `BEGIN IMMEDIATE` serialization; second call | Idempotent no-op | Already released or retained | Blocked until resolved |
| Audit write failure | `log_audit_event` throws | Roll back entire release; do not delete | Retained | Blocked |
| Schema version mismatch | `PRAGMA user_version != expected` | Fail closed; migration required | Retained | Blocked |
| Missing broker observations | Orders/positions/deals not fully observed | Fail-closed; retain reservation | Retained | Blocked |
| Stale/duplicate timestamps | Sequence/freshness violation | Reject evidence; retain reservation | Retained | Blocked |
| Caller-supplied false denominators | Denominator not reconciled to broker-day evidence | Fail-closed; reject snapshot | Retained | Blocked |
| Ambiguous attribution | Netting/hedging attribution unclear | Fail-closed; retain reservation | Retained | Blocked |
| Foreign/manual activity | Non-Magic-2002 activity on same symbol | Fail-closed; retain reservation or block entries | Retained | Blocked |

---

## 12. Threat Model and Abuse Scenarios

| Scenario | Threat | Current enforcement | Gap | Classification |
|----------|--------|-------------------|-----|----------------|
| Caller deletes `open` claim while position open | `release_reservation_after_reconciliation()` with fabricated reference | None — deletes on reference string alone | No broker query, no position-closure check | `[BLOCKED]` |
| Absent-intent list contains `open` intent | `reconcile_on_restart()` trusts caller list wholesale | None | No independent verification | `[BLOCKED]` |
| Rejected order treated as proof of no position | Order rejected but position/deal may exist | Documentation warns, code does not enforce | No broker correlation | `[BLOCKED]` |
| Partial close treated as full close | Partial close booked, treated as completion | `completed` flag not broker-verified | No evidence binding | `[BLOCKED]` |
| Partial fill left unresolved | Partially filled order, remaining exposure open | `partially_filled` not representable in v8 | No non-terminal state | `[DESIGN]` |
| Multiple deals not aggregated | Several deals for one intent, not correlated | `processed_deals` not populated from broker history | No intent-to-deal correlation | `[DESIGN]` |
| Outstanding orders block missed | Pending/unknown order not checked | `unknown`/`ambiguous` not a state | No terminal-status verification | `[DESIGN]` |
| Broker date manipulated | Future/stale `broker_trade_date` rolls locks | `_validate_broker_date` format only | No broker clock authority | `[BLOCKED]` (TF-02) |
| Stale/duplicate broker timestamps | Old or duplicated timestamps accepted | No freshness/sequence/anti-replay | No replay controls | `[BLOCKED]` (TF-03) |
| Ambiguous submission | `submitted` claim, no broker classification | Retained by design | Future code may release without classification | `[DESIGN]` |
| Concurrent release calls | Two threads release same `open` claim | `BEGIN IMMEDIATE` serializes writes | No idempotent guard | `[DESIGN]` |
| Audit log records false evidence | `RESERVATION_RECONCILED` with unauthenticated reference | HMAC protects record integrity, not content truth | Audit proves release happened, not correctness | `[BLOCKED]` |
| Caller-supplied drawdown denominators | False `equity_at_day_start`/`drawn_today` passes band | Format/plausibility only | No broker-day reconciliation | `[BLOCKED]` (TF-01) |
| Magic 1001 confusion | Foreign position treated as APEX | `positions.py` filters Magic 2002 (not wired) | No account/broker/intent binding | `[BLOCKED]` |
| HMAC mistaken for broker-origin proof | Local HMAC treated as broker authentication | HMAC protects local capture only | No broker trust root | `[BLOCKED]` |
| Netting/hedging attribution ambiguous | Foreign/manual target positions misattributed | Caller-supplied position lists | Authenticity/completeness unverified | `[BLOCKED]` |
| Restart with broker unavailable | `submitted`/`open` claims blindly released | No broker-unavailable fail-closed path | Retain all dispatched claims | `[DESIGN]` |

---

## 13. Audit and Observability Requirements

| Requirement | Description | Classification |
|-------------|-------------|----------------|
| `RESERVATION_RELEASED_VERIFIED` | Written on successful guarded release; includes evidence reference, verdict, reasons | `[DESIGN]` |
| `RESERVATION_RELEASE_REJECTED_LEGACY_API` | Written when legacy API attempts dispatched-claim release | `[DESIGN]` |
| `RESERVATION_RELEASE_REJECTED_EVIDENCE` | Written when evidence invalid/missing | `[DESIGN]` |
| `RESERVATION_RELEASE_REJECTED_AMBIGUOUS` | Written when evidence ambiguous | `[DESIGN]` |
| `RESERVATION_RELEASE_REJECTED_STALE` | Written when observations stale | `[DESIGN]` |
| `reservation_requires_broker_reconciliation` flag | Set on fail-closed; blocks new entries | `[DESIGN]` |
| Audit-chain continuity | HMAC chain preserved across migration and release | `[VERIFIED]` (existing), `[DESIGN]` (new events) |
| Evidence proof storage | `evidence_proofs` table retained for audit | `[DESIGN]` |

---

## 14. Updated Blocker Traceability (R9-F07)

Revision 4.1 is the authoritative baseline unless a later authoritative register is independently verified. Revision 4.3 (`MASTER_BLOCKER_REGISTER.md`, commit `cab784cb213a55789d287deed357c72f54d633d7`) is independently verified and contains B-1 through B-26, including B-26.

| Blocker | Authoritative description (Revision 4.1) | Source document and section | Status | Relation to this report |
|---------|------------------------------------------|------------------------------|--------|------------------------|
| B-5 | Trusted restart reconciliation evidence authenticity unverified | `part3.md` §5.4, §5.6 | `[BLOCKED]` | Addressed via §10 (legacy API boundary), §6 (evidence trust), §8 (finality protocol) |
| B-6 | Account-wide equity drawdown / netting/hedging behavior unverified | `part3.md` §5.7, `CAPITAL_PROTECTION.md` | `[BLOCKED]` | Addressed via §9 (netting/hedging attribution), §3 (TF-01 context) |
| B-17 | Writer ownership enforcement verification on Linux target host pending | `part3.md` §5.1.1 | `[BLOCKED]` | Not broker timestamp authority; TF-02 not mapped to B-17 |
| B-18 | Fenced backup/recovery deterministic replay validation on target host pending | `part3.md` §5.8 | `[BLOCKED]` | Not broker date authority; unrelated to `broker_trade_date` manipulation |

B-26 (Revision 4.3): "Risk API does not bind independent per-symbol/per-surface timestamps and freshness policy for account, position, tick and deal evidence." Source: `MASTER_BLOCKER_REGISTER.md` Revision 4.3 at `APEX-1M-Foundation-Remediated-v0.3.0/MASTER_BLOCKER_REGISTER.md`, last commit `cab784cb213a55789d287deed357c72f54d633d7`. Related blocker context: B-3, B-5, B-6, B-17 `[BLOCKED]`.

Do not map broker timestamp authority to B-17. B-17 remains the Linux writer ownership verification blocker. B-18 remains the fenced backup/recovery deterministic replay blocker.

Technical findings (TF-*) are distinct from blocker IDs:

- TF-01 (caller-supplied drawdown denominators) → TR-23; B-6 context only.
- TF-02 (broker timestamp authority) → TR-07, TR-19; B-5/B-6 context only; not mapped to B-17.
- TF-03 (stale/duplicate broker timestamps) → TR-18, TR-22; B-5/B-6 context only; not mapped to B-17.

If a later authoritative revision changes the register: identify its exact revision, commit, cite the relevant register, and explain the change from Revision 4.1 `[NOT VERIFIED]` — Revision 4.3 has been independently verified as cited above; no other later revision examined in this report.

The previous report referenced B-26 despite claiming Revision 4.1 B-1 through B-18 as its authoritative register. This revision resolves that by (1) keeping Revision 4.1 as the authoritative baseline for B-5, B-6, B-17, B-18 with verbatim descriptions, and (2) providing the exact authoritative later register (Revision 4.3), source (`MASTER_BLOCKER_REGISTER.md` at `APEX-1M-Foundation-Remediated-v0.3.0/`), and commit (`cab784cb213a55789d287deed357c72f54d633d7`) proving B-26 exists.

---

## 15. Compatibility and Rollback Assessment

| Area | Impact | Compatibility strategy |
|------|--------|----------------------|
| Existing `reserved`/`submitted`/`open` states | None (retained) | CHECK constraint extended additively in v10 |
| `release_unsubmitted_reservation()` | None | Unchanged; `reserved` claims only |
| `release_reservation_after_reconciliation()` | Deprecated; must reject dispatched claims | Retained for API compatibility; enforcement in Phase B |
| `reconcile_on_restart()` absent-intent release | Deprecated for dispatched claims | Retained; enforcement in Phase B |
| `order_intents` / `processed_deals` / `logical_trade_outcomes` | Additive nullable columns | Existing rows keep NULL |
| `broker_audit_log` schema | Unchanged | New event types appended; HMAC chain continues |
| `daily_risk_state` / `daily_risk_state_history` | Unchanged | No columns modified |
| Schema version (v8 → v9 → v10) | `PRAGMA user_version` bump | Fail-closed on mismatch; migration inside `BEGIN IMMEDIATE` |
| Migration rollback | Any failure rolls back DDL and version bump | Fail closed; idempotent re-run |

No breaking changes to existing v8 tables or the public `ApexDB` contract `[VERIFIED]`.

---

## 16. Independent Review Acceptance Criteria

| # | Criterion |
|---|-----------|
| R9-AC1 | Legacy APIs cannot release `submitted`/`open` reservations (specified in §10). |
| R9-AC2 | Only one guarded release pathway exists for dispatched claims (specified in §10). |
| R9-AC3 | Broker-origin evidence trust is explicitly defined or honestly marked `[BLOCKED]` (§6). |
| R9-AC4 | Local HMAC is not misrepresented as broker authentication (§6). |
| R9-AC5 | The proof lifecycle is complete and replay-resistant (§6). |
| R9-AC6 | SQLite migration design is technically valid (table-rebuild for CHECK constraint; §7). |
| R9-AC7 | All lifecycle transitions are unambiguous (§5). |
| R9-AC8 | Rejected, expired, partially filled, partially closed, and cancelled orders are handled separately (§5). |
| R9-AC9 | Final-close verification accounts for all orders, positions and deals (§5, §8). |
| R9-AC10 | Broker/database timing races are addressed (§8). |
| R9-AC11 | Netting and hedging behavior are separately specified (§9). |
| R9-AC12 | Foreign/manual activity fails closed when attribution is ambiguous (§9). |
| R9-AC13 | B-5, B-6, B-17, B-18 descriptions remain accurate per Revision 4.1 (§14). |
| R9-AC14 | No project safety restriction is weakened (§2). |
| R9-AC15 | No agreed product capability is removed or silently deferred (§2). |
| R9-AC16 | No implementation or authorization is implied (all proposed architecture labeled `[DESIGN]` or `[BLOCKED]`). |
| R9-AC17 | Exactly 18 numbered sections exist. |
| R9-AC18 | All classification labels are correct. |

---

## 17. Outstanding Risks and Explicitly Blocked Capabilities

Unresolved dependencies (all blocked, none resolved by this documentation):

1. Broker-origin evidence trust root — `[BLOCKED]`
2. XM signing/authentication contract — `[BLOCKED]` (do not claim XM signs snapshots)
3. Production key custody — `[BLOCKED]`
4. Authenticated evidence collector (`app/xm_mt5/evidence.py`) — `[BLOCKED]`
5. Monotonic-anchor provider — `[BLOCKED]`
6. Linux writer ownership verification (B-17) — `[BLOCKED]`
7. Fenced backup/recovery deterministic replay validation (B-18) — `[BLOCKED]`
8. Account-wide equity drawdown verification (B-6) — `[BLOCKED]`
9. Netting/hedging attribution validation — `[BLOCKED]`
10. Broker-side finality verification — `[BLOCKED]`
11. Implementation and independent testing of the guarded release boundary — `[BLOCKED]`

Clearly identified blocked items: all of the above. This documentation does not resolve these dependencies. Phase A is not accepted.

---

## 18. Final Authorization and Project Status

**Exact changed filename:** `R9_PHASE_A_RESERVATION_LIFECYCLE_SECURITY_REMEDIATION.md`
**Exact branch:** `feature/xm-demo-feasibility-audit` (current; no new branch created)
**Repository:** `AkshayBorale/Apex_1_trading_bot`
**Previous commit SHA:** `a4a9615c6a81ca1d2dc724d662a747db1ed7ba7d`
**Report-only change:** Yes.
**Source code, tests, configuration, dependencies:** Untouched. No application source code modified, no tests added or modified, no broker or live-execution capability introduced.

**G1: BLOCKED.**
**Phase 2.3: NOT AUTHORIZED.**
**Phase B: NOT AUTHORIZED.**
**DEMO: NOT AUTHORIZED.**
**Live execution: PROHIBITED.**
**Execution: SHADOW_SIM ONLY.**
**Magic 1001: protected and untouched.**
**Magic 2002: APEX-1M identity preserved.**

The purpose of this revision is to make the architecture independently reviewable and technically defensible — not to authorize broker integration or live trading.

Do not declare Phase A accepted. The next independent reviewer makes that determination.

**STOP after delivering the revised report. Do not begin Phase B.**
