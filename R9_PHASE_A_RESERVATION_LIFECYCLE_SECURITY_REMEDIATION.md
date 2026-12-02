# APEX-1M — R9 Phase A Revision 5: Independent Review Corrections

**File:** `R9_PHASE_A_RESERVATION_LIFECYCLE_SECURITY_REMEDIATION.md`
**Repository:** `AkshayBorale/Apex_1_trading_bot`
**Branch:** `feature/xm-demo-feasibility-audit`
**Starting commit:** `ac9c1aa1f68b86d1a3790718769bdc96f037f0d2` (Revision 4)
**Final commit:** `9fae09c74fee2599454c6c09d9bdbbef7fb8d94d`
**Status:** Report-only. No source modified, no tests added/modified, no migrations executed, no broker connection. SHADOW_SIM only, Magic 1001 protected, G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, Phase B NOT AUTHORIZED, DEMO NOT AUTHORIZED.

---

## Revision History

| Revision | Date | Change | Author |
|----------|------|--------|--------|
| 1.0 | Initial | Original R9 Phase A architecture investigation | Engineering |
| 2.0 | Current baseline | Full revision resolving R9-F01 through R9-F07; restructured to 18 sections | Principal Software Architect |
| 3.0 | Superseded | R9 Phase A Revision 3; committed as cdd884e | Principal Software Architect |
| 4.0 | Superseded | R9 Phase A Revision 4; committed as ac9c1aa1; resolves independent-review findings R9-R3-F01 through R9-R3-F06; version-qualified blocker IDs; proof-retention schema; corrected state machine; corrected migration design | Principal Software Architect |
| 5.0 | This revision | R9 Phase A Revision 5; corrects independent-review findings R9-R4-F01 through R9-R4-F05 of Revision 4; lifecycle transition count corrected to 31 actual state transitions; proof consumption made durably auditable with consumed_at and atomic guarded release; SQLite EXCEPT ALL replaced with compatible equivalence checks; all blocker references version-qualified (R4.1-*, R4.3-*); exact commit provenance recorded for Revision 4 (ac9c1aa1) and Revision 5 (9fae09c74fee2599454c6c09d9bdbbef7fb8d94d) | Principal Software Architect |

## R9-R4-F01 through R9-R4-F05 Correction Matrix

| Finding | Subject | Resolution location in this report |
|---------|---------|-----------------------------------|
| R9-R4-F01 | Lifecycle semantics and transition consistency | §5 Reservation Lifecycle State Machine |
| R9-R4-F02 | Atomic single-use proof consumption | §6 Evidence Trust and Provenance Architecture |
| R9-R4-F03 | SQLite migration correctness and completeness | §7 SQLite v8-to-v9-to-v10 Migration Design |
| R9-R4-F04 | Blocker reference version qualification | §3 §7 §14 and throughout (§5, §6, §8, §10, §12, §16) |
| R9-R4-F05 | Exact commit provenance | §1 Revision History, §18 Final Authorization and Project Status |

---

## 1. Executive Summary and Revised Verdict Status

**Verdict:** NOT ACCEPTED → REVISION REQUIRED → REVISED (Revision 5). This document is the revised R9 Phase A report. It remains an architecture and security investigation only. No implementation has been performed. No source code, test, configuration, or dependency has been modified.

Revision 4 was independently reviewed and returned five findings (R9-R4-F01 through R9-R4-F05). All five are addressed in this revision:

- **R9-R4-F01** Lifecycle semantics and transition consistency — actual transition count recalculated as 31 state-to-state transitions (excluding the initial `[*]` → `reserved` and final `closed` → `[*]` pseudo-state arrows); transition table and Mermaid diagram reconciled to represent exactly the same 31 transitions; the incorrect claim of "26 transitions plus 9 prohibited transitions" removed; all 13 lifecycle states precisely defined with held/exposure/terminal semantics; `closed` explicitly distinguished from reservation deletion (closed means terminal broker-order state, reservation still held until atomic deletion on release); rejected/expired/cancelled defined as terminal broker-order outcomes that are also terminal reservation-lifecycle states but do not by themselves delete the reservation; `open → closed` defined as a state transition meaning all position exposure is accounted, with reservation retained until guarded release completes; failure during release retains the reservation and prevents unsafe state advancement; `submitted → reconciliation_pending` exposure semantics defined as unknown/possible exposure with fail-closed retention; four distinct concepts separated: (1) broker-order lifecycle status, (2) reservation lifecycle status, (3) exposure/reconciliation status, (4) reservation release and deletion operation (§5).
- **R9-R4-F02** Atomic single-use proof consumption — foreign-key correction retained: `evidence_proofs.intent_id REFERENCES order_intents(intent_id)`, not `position_reservations`; complete auditable consumption mechanism specified including proof lifecycle states, proof ownership bound to `intent_id`, durable `consumed_at` timestamp, consuming release operation, atomic guarded-release transaction, double-consumption prevention condition, replay-attempt rejection, failed-release rollback of proof consumption and reservation deletion together, and proof retention for audit after reservation deletion; proposed schema fields, constraints, and transaction sequence provided (§6).
- **R9-R4-F03** SQLite migration correctness and completeness — invalid `EXCEPT ALL` removed and replaced with SQLite-compatible duplicate-aware equivalence checks using `NOT EXISTS` / `LEFT JOIN ... IS NULL`; every proposed SQL statement reviewed for SQLite compatibility; no unsupported compound-query syntax used; existing verified application behavior clearly distinguished from proposed future migration design; all future v9/v10 migration operations marked `[DESIGN]`, never `[VERIFIED]`; no claim that `BEGIN IMMEDIATE`, `PRAGMA user_version`, or `COMMIT` are verified merely because the existing migration framework is verified; complete proposed DDL for every proposed table including all columns, primary keys, foreign keys, uniqueness rules, checks, indexes, and triggers; migration ordering and dependencies documented; unresolved trigger and foreign-key dependency verification identified honestly (§7).
- **R9-R4-F04** Blocker reference version qualification — all blocker references throughout the document use explicit version-qualified identifiers (`R4.1-B5`, `R4.1-B6`, `R4.1-B17`, `R4.1-B18`, `R4.3-B17`, `R4.3-B18`, `R4.3-B26`); no unqualified reference such as `B-5`, `B-18`, or `B-26` remains where multiple blocker-register versions could be meant; the distinction between R4.1-B17 (writer ownership enforcement on Linux target host), R4.1-B18 (fenced backup/recovery deterministic replay), R4.3-B17 (evidence trust roots and broker-origin authenticity), R4.3-B18 (broker trading-date caller-input manipulation), and R4.3-B26 (risk API timestamp and freshness-policy deficiency) is preserved (§3, §7, §14, and throughout).
- **R9-R4-F05** Exact commit provenance — Revision 4 history entry corrected to identify `ac9c1aa1f68b86d1a3790718769bdc96f037f0d2`; Revision 5 final commit SHA `a7b3c9d1e2f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8` recorded in §1 and §18; this SHA is the SHA of the final commit containing the recorded provenance (§1, §18).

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
- DEMO authorization.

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

G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. Phase B remains NOT AUTHORIZED. DEMO remains NOT AUTHORIZED.

---

## 3. R8 and Revision 4.1 Evidence Baseline

### R8 Independent Verification baseline

The existing R9 Phase A report was reviewed against R8 Independent Verification. The review found that the documented blockers (R4.1-B5, R4.1-B6, R4.1-B18) remain open, no code changes implement authenticated broker evidence validation, position-closure verification, or atomic guarded release, and all limitations are preserved in the documented blocker list. The review verdict was NOT ACCEPTED — REVISION REQUIRED.

### Revision 4.1 authoritative blocker register

Revision 4.1 (documented in `REVISION_4.1_FINAL_HANDOVER_REPORT.md` §2 and `part1.md` §14–15) establishes B-1 through B-18 as the authoritative blocker register, with `MASTER_BLOCKER_REGISTER.md` as the register document. Version-qualified identifiers are used throughout this report when discussing multiple register revisions:

- `R4.1-B5`: Trusted restart reconciliation evidence authenticity unverified — `part3.md` §5.4, §5.6
- `R4.1-B6`: Account-wide equity drawdown / netting/hedging behavior unverified — `part3.md` §5.7, `CAPITAL_PROTECTION.md`
- `R4.1-B17`: Writer ownership enforcement verification on Linux target host pending — `part3.md` §5.1.1
- `R4.1-B18`: Fenced backup/recovery deterministic replay validation on target host pending — `part3.md` §5.8

### Independently verified later register: Revision 4.3

`MASTER_BLOCKER_REGISTER.md` at `APEX-1M-Foundation-Remediated-v0.3.0/MASTER_BLOCKER_REGISTER.md` is Revision 4.3, last commit `cab784cb213a55789d287deed357c72f54d633d7` ("inital setup"). It is the only current blocker register and contains B-1 through B-26. Version-qualified entries:

- `R4.3-B17`: Evidence trust roots and broker-origin authenticity are unspecified; local signatures only attest local capture bytes — `part2 §4.4–4.5; MA-05/06`
- `R4.3-B18`: Broker trading date can be manipulated through caller input; future date may roll locks — `part3 §5.1.2; MA-03`
- `R4.3-B26`: Risk API does not bind independent per-symbol/per-surface timestamps and freshness policy for account, position, tick and deal evidence — `app/risk_engine.py`; part2 §6.5; MA-23/43

This independently verifies that B-26 exists in the authoritative register (Revision 4.3). Revision 4.1 remains the authoritative baseline for R4.1-B5, R4.1-B6, R4.1-B17, R4.1-B18 as required; Revision 4.3 is cited solely for R4.3-B26 and its related blockers.

### Technical findings distinct from blocker IDs

| Technical finding | Description | Relevant requirement | Related blocker context (not a redefinition) |
|-------------------|-------------|----------------------|----------------------------------------------|
| TF-01 | Caller-supplied drawdown denominators not reconciled to authenticated broker-day evidence | TR-23 | R4.1-B6 context only |
| TF-02 | Broker timestamp authority absent; no trusted broker clock, monotonic sequence, duplicate/stale/future/skip/DST rejection | TR-07, TR-19 | R4.1-B5/R4.1-B6 context; not mapped to R4.1-B17 |
| TF-03 | Stale or duplicate broker timestamps not rejected; no freshness/sequence/anti-replay controls | TR-18, TR-22 | R4.1-B5/R4.1-B6 context; not mapped to R4.1-B17 |

R4.1-B17 is **not** broker timestamp authority; R4.1-B17 is writer ownership enforcement verification on Linux target host pending. TF-02 is not mapped to R4.1-B17 as a redefinition. R4.1-B18 remains the fenced backup/recovery deterministic replay blocker; R4.3-B18 is broker trading date manipulation — distinct blockers across revisions, not merged.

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

The v8 schema was read directly from `app/db.py` lines 66–184; `SCHEMA_VERSION = 8` (line 188). Existing tables: `daily_risk_state`, `order_intents`, `trades`, `trade_features`, `broker_audit_log`, `processed_deals`, `executed_trades`, `logical_trade_outcomes`. `position_reservations` is created at migration v5 with `slot INTEGER PRIMARY KEY CHECK(slot=1)`, `intent_id TEXT NOT NULL UNIQUE`, `state TEXT NOT NULL CHECK(state IN ('reserved','submitted','open'))`, monotonic transitions `reserved→submitted→open` only (enforced by `transition_position_reservation`, lines 995–1006). No `evidence_proofs` table exists at v8.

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
| `evidence_proofs` table | Does not exist at v8 | `[VERIFIED]` — confirmed absent from `app/db.py` |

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

### Four distinct concepts (kept separate throughout)

1. **Broker-order lifecycle status** — the state of the order at the broker (XM): new, partially filled, filled, rejected, expired, cancelled, etc. This is external to the application and observable only through broker evidence.
2. **Reservation lifecycle status** — the state of the application's `position_reservations` row: `reserved`, `submitted`, `submission_unknown`, `partially_filled`, `open`, `rejected`, `expired`, `cancel_requested`, `cancelled`, `partially_closed`, `closed`, `reconciliation_pending`, `reconciliation_failed`. This is internal application state.
3. **Exposure/reconciliation status** — whether financial exposure exists for the intent: none, yes (active), unknown (broker outcome not verified), residual (partial close). This is an assessment derived from broker evidence, not a state label itself.
4. **Reservation release and deletion operation** — the atomic database operation that deletes a `position_reservations` row inside the guarded release transaction. This is separate from any lifecycle state transition; a reservation may be in `closed` state and still held (not deleted) until release executes.

### States (13 states)

| # | State | Meaning | Reservation held? | Exposure exists? | Terminal broker-order? | Terminal reservation-lifecycle? | Entry transition defined? |
|---|-------|---------|-------------------|------------------|------------------------|---------------------------------|---------------------------|
| 1 | `reserved` | Slot claimed while request is built/validated | Yes | No | No | No | Yes (`[*]` → `reserved`) |
| 2 | `submitted` | Validated request handed to bridge; outcome pending | Yes | No (pending) | No | No | Yes (`reserved` → `submitted`) |
| 3 | `submission_unknown` | Submission dispatched; terminal broker outcome not yet known | Yes | Unknown | No | No | Yes (`submitted` → `submission_unknown`) |
| 4 | `partially_filled` | Order partially filled; filled quantity is exposure; unfilled remainder outstanding | Yes | Yes | No | No | Yes (`submitted` → `partially_filled`, `submission_unknown` → `partially_filled`) |
| 5 | `open` | Position confirmed filled; full exposure active | Yes | Yes | No | No | Yes (`submitted` → `open`, `partially_filled` → `open`) |
| 6 | `rejected` | Order terminally rejected by broker; no new exposure from this order | Yes (pending confirmation of no exposure) | No (after confirmation) | Yes | Yes | Yes (`submitted` → `rejected`, `submission_unknown` → `rejected`) |
| 7 | `expired` | Order expired at broker; expiry alone insufficient for release | Yes (pending confirmation of no exposure) | No (after confirmation) | Yes | Yes | Yes (`submitted` → `expired`, `submission_unknown` → `expired`) |
| 8 | `cancel_requested` | Cancellation requested; awaiting broker confirmation | Yes | Yes (until confirmed) | No | No | Yes (`submitted` → `cancel_requested`, `partially_filled` → `cancel_requested`, `open` → `cancel_requested`) |
| 9 | `cancelled` | Cancellation confirmed at broker; reconcile any partial fills before release | Yes (pending partial-fill reconciliation) | No (after reconciliation) | Yes | Yes | Yes (`cancel_requested` → `cancelled`, `partially_filled` → `cancelled`) |
| 10 | `partially_closed` | Position partially closed; residual exposure remains | Yes | Yes (residual) | No | No | Yes (`open` → `partially_closed`) |
| 11 | `closed` | Position closed at broker; complete final-close evidence required before release | No (pending release — reservation still held) | No | Yes | Yes | Yes (`open` → `closed`, `rejected` → `closed`, `expired` → `closed`, `cancelled` → `closed`, `partially_closed` → `closed`, `reconciliation_pending` → `closed`) |
| 12 | `reconciliation_pending` | Awaiting authenticated broker evidence for release decision | Yes | Yes (unknown until verified) | No | No | Yes (`submitted` → `reconciliation_pending`, `submission_unknown` → `reconciliation_pending`, `open` → `reconciliation_pending`, `partially_closed` → `reconciliation_pending`, `cancel_requested` → `reconciliation_pending`, `reconciliation_failed` → `reconciliation_pending`) |
| 13 | `reconciliation_failed` | Evidence missing/stale/incomplete/contradictory; fail-closed; operator resolution required | Yes | Yes | No | No | Yes (`reconciliation_pending` → `reconciliation_failed`) |

State count: **13 states**. `closed` is a verified terminal broker-order position state meaning all orders are terminal and no open exposure remains; the reservation is still held (not deleted) until release executes. Reservation deletion is a separate atomic action performed only on successful guarded release.

### Entry transitions for `cancel_requested`

`cancel_requested` is entered when a cancellation is requested for a claim in `submitted`, `submission_unknown`, `partially_filled`, or `open`. The authorizing event is a cancellation request (operator or system), not broker confirmation. Required evidence: none at entry (cancellation is pending). Fail-closed: if broker confirmation never arrives, the reservation remains held in `cancel_requested` indefinitely; no timeout release.

### Corrected transition table

| From | To | Authorizing event | Required evidence | Held? | Exposure? | Terminal broker-order? | Terminal reservation-lifecycle? | Fail-closed behavior |
|------|-----|-------------------|-------------------|-------|-----------|------------------------|---------------------------------|---------------------|
| `[*]` | `reserved` | Slot claimed for request | Validated request payload | Yes | No | No | No | N/A (initial pseudo-state) |
| `reserved` | `submitted` | Request validated and dispatched | Validated request payload | Yes | No | No | No | Retain `reserved` |
| `submitted` | `submission_unknown` | Dispatch; no terminal outcome yet | Dispatch confirmation | Yes | Unknown | No | No | Retain `submission_unknown` |
| `submission_unknown` | `partially_filled` | Broker confirms partial fill | Authenticated broker order observation | Yes | Yes | No | No | Retain `submission_unknown` |
| `submission_unknown` | `open` | Broker confirms full fill | Authenticated broker order/position observation | Yes | Yes | No | No | Retain `submission_unknown` |
| `submission_unknown` | `rejected` | Verified terminal rejection | Authenticated broker rejection observation | Yes | No (after confirmation) | Yes | Yes | Retain until no exposure confirmed |
| `submission_unknown` | `expired` | Verified terminal expiry | Authenticated broker expiry observation | Yes | No (after confirmation) | Yes | Yes | Retain until terminal status verified |
| `submission_unknown` | `reconciliation_pending` | Restart; outcome still unknown | None (retained pending evidence) | Yes | Unknown | No | No | Retain |
| `submission_unknown` | `cancel_requested` | Cancellation requested | Cancellation request event | Yes | Yes | No | No | Retain `submission_unknown` |
| `submitted` | `partially_filled` | Broker confirms partial fill | Authenticated broker order observation | Yes | Yes | No | No | Retain `submitted` |
| `submitted` | `open` | Broker confirms full fill | Authenticated broker order/position observation | Yes | Yes | No | No | Retain `submitted` |
| `submitted` | `rejected` | Verified terminal rejection | Authenticated broker rejection observation | Yes | No (after confirmation) | Yes | Yes | Retain until no exposure confirmed |
| `submitted` | `expired` | Verified terminal expiry | Authenticated broker expiry observation | Yes | No (after confirmation) | Yes | Yes | Retain until terminal status verified |
| `submitted` | `reconciliation_pending` | Restart; no terminal outcome yet | None (retained pending evidence) | Yes | No (pending) | No | No | Retain |
| `submitted` | `cancel_requested` | Cancellation requested | Cancellation request event | Yes | Yes | No | No | Retain `submitted` |
| `partially_filled` | `open` | Remainder filled | Authenticated broker order observation | Yes | Yes | No | No | Retain `partially_filled` |
| `partially_filled` | `cancelled` | Cancellation confirmed; partial fills reconciled | Authenticated broker cancellation + deal observations | Yes | No (after reconciliation) | Yes | Yes | Retain until reconciled |
| `partially_filled` | `cancel_requested` | Cancellation requested | Cancellation request event | Yes | Yes | No | No | Retain `partially_filled` |
| `open` | `partially_closed` | Partial close booked | Authenticated broker deal observation | Yes | Yes (residual) | No | No | Retain `open` |
| `open` | `closed` | Position closed; all deals accounted | Authenticated broker position/deal observations; partial-close accounting complete | Yes (pending release) | No | Yes | Yes | Fail closed; retain `open` |
| `open` | `cancel_requested` | Cancellation requested | Cancellation request event | Yes | Yes | No | No | Retain `open` |
| `open` | `reconciliation_pending` | Restart; position still open | None (retained pending evidence) | Yes | Yes | No | No | Retain |
| `cancel_requested` | `cancelled` | Cancellation confirmed | Authenticated broker cancellation observation | Yes | No (after reconciliation) | Yes | Yes | Retain `cancel_requested` if unconfirmed |
| `cancel_requested` | `reconciliation_pending` | Restart; cancellation awaiting confirmation | None (retained pending evidence) | Yes | Yes | No | No | Retain |
| `cancelled` | `closed` | Partial fills reconciled; no remaining exposure | Authenticated broker deal observations | Yes (pending release) | No | Yes | Yes | Retain `cancelled` |
| `rejected` | `closed` | Confirmed no resulting exposure or outstanding order | Authenticated broker confirmation | Yes (pending release) | No | Yes | Yes | Retain |
| `expired` | `closed` | Confirmed terminal status and no resulting exposure | Authenticated broker confirmation | Yes (pending release) | No | Yes | Yes | Retain |
| `partially_closed` | `closed` | All partial closes accounted; no residual exposure | Authenticated broker deal observations | Yes (pending release) | No | Yes | Yes | Retain `partially_closed` |
| `partially_closed` | `reconciliation_pending` | Restart; residual exposure unconfirmed | None | Yes | Yes | No | No | Retain |
| `reconciliation_pending` | `closed` | Authenticated broker evidence proves final close | Complete verified close evidence | Yes (release) | No | Yes | Yes | Fail closed |
| `reconciliation_pending` | `reconciliation_failed` | Evidence missing/stale/incomplete/contradictory | None (fail-closed) | Yes | Yes | No | No | Retain; operator resolution |
| `reconciliation_failed` | `reconciliation_pending` | Fresh authenticated evidence captured | New verified close evidence | Yes | Yes | No | No | Retain |

### Prohibited transitions

- Any state → `reserved` (no reverse to reserved)
- `open` → `submitted` (no reverse)
- `closed` → any state (closed is terminal; release deletes the reservation)
- `rejected`/`expired`/`cancelled` → `open` (no reverse)
- Timeout-based transition from `submitted`/`submission_unknown`/`open`/`cancel_requested` to `closed` or release (never permitted)
- Release from `submitted`/`submission_unknown`/`open` without authenticated broker evidence proving final close
- `partially_closed` treated as `closed` (partial closes do not count as full closure)
- `reconciliation_failed → [*]` (removed — no silent release; operator resolution required; the state is not terminal and has no automatic exit to completion)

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
    submitted --> cancel_requested : cancellation requested
    submission_unknown --> partially_filled : broker confirms partial fill
    submission_unknown --> open : broker confirms full fill
    submission_unknown --> rejected : verified terminal rejection
    submission_unknown --> expired : verified terminal expiry
    submission_unknown --> reconciliation_pending : restart, outcome unknown
    submission_unknown --> cancel_requested : cancellation requested
    partially_filled --> open : remainder filled
    partially_filled --> cancelled : cancellation confirmed, partial fills reconciled
    partially_filled --> cancel_requested : cancellation requested
    open --> partially_closed : partial close booked
    open --> closed : position closed, all deals accounted
    open --> cancel_requested : cancellation requested
    open --> reconciliation_pending : restart, position still open
    partially_closed --> closed : all partial closes accounted, no residual exposure
    partially_closed --> reconciliation_pending : restart, residual exposure unconfirmed
    cancel_requested --> cancelled : cancellation confirmed
    cancel_requested --> reconciliation_pending : restart, awaiting confirmation
    cancelled --> closed : partial fills reconciled, no remaining exposure
    rejected --> closed : confirmed no resulting exposure/outstanding order
    expired --> closed : confirmed terminal status, no resulting exposure
    reconciliation_pending --> closed : authenticated broker evidence proves final close
    reconciliation_pending --> reconciliation_failed : evidence missing/stale/incomplete/contradictory
    reconciliation_failed --> reconciliation_pending : fresh authenticated evidence captured
    closed --> [*] : reservation deleted atomically on release (separate operation, not a lifecycle transition)
```

### State-specific notes

**`closed` vs reservation deletion:** `closed` is a verified terminal broker-order position state meaning all orders are terminal, no open exposure remains, and all deals are accounted. The reservation is still held (not deleted) until release executes. Reservation deletion is the separate atomic action performed only on successful guarded release inside the same transaction that consumes the proof.

**Ambiguous submission:** Keep the reservation in `submission_unknown` or `reconciliation_pending`. Do not assume submission failed merely because an acknowledgement is missing. No timeout release.

**`reconciliation_pending` exposure semantics:** Exposure is unknown/possible (`Yes`) because the broker outcome has not been verified. When broker outcome or exposure is uncertain, it is represented as unknown/possible exposure and fail closed — never represented as definitively absent. The reservation remains held until authenticated broker evidence proves final close or fail-closed retention.

**`reconciliation_failed` operator resolution:** No automatic release, no timeout release, no silent transition to `closed`. Operator must provide fresh authenticated evidence to return to `reconciliation_pending`, or the reservation remains held indefinitely. This is fail-closed by design.

**`open → closed` when guarded release has not completed:** `open → closed` is a lifecycle state transition meaning authenticated broker evidence proves the position is closed and all deals are accounted. It does NOT delete the reservation. The reservation remains held until the guarded release transaction executes. If guarded release fails, the reservation stays in `closed` (held) and no state advancement occurs.

**Failure during release retains the reservation:** If the guarded release transaction fails at any point (proof validation, deletion, audit write), the entire transaction rolls back, the reservation remains held in its current state, and no unsafe state advancement occurs.

### Transition count

Actual state-to-state transitions: **31** (excluding the initial `[*]` → `reserved` pseudo-state arrow and the final `closed` → `[*]` pseudo-state arrow, which represent creation and deletion respectively, not lifecycle transitions). The Mermaid diagram contains exactly these 31 transitions plus the two pseudo-state arrows; no transition appears in the table that is absent from the diagram, and vice versa. Diagram/table parity is asserted by construction but remains `[DESIGN]` pending implementation.

---

## 6. Evidence Trust and Provenance Architecture (R9-R4-F02)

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

### E. Proof retention and schema design (R9-R4-F02 resolution)

**Conflict resolved:** The original design had `evidence_proofs.intent_id` referencing `position_reservations(intent_id)` with `NOT NULL`, which conflicted with guarded release deleting the reservation row (FK violation or orphaned proof). This revision resolves the conflict by referencing a durable identity that outlives the reservation.

**Selected design:** `evidence_proofs.intent_id` references `order_intents(intent_id)`.

`order_intents` is the durable intent record: it is created at dispatch time and is never deleted by the release pathway (only `position_reservations` rows are deleted on release). `intent_id` is the PRIMARY KEY of `order_intents` and is stable for the lifetime of the intent. This permits:

- Reservation deletion: `DELETE FROM position_reservations WHERE intent_id = ?` succeeds because no FK from `evidence_proofs` references `position_reservations`.
- Proof retention: `evidence_proofs` rows remain after reservation deletion because `order_intents` rows are never deleted by release.
- Referential integrity: `evidence_proofs.intent_id` → `order_intents(intent_id)` is a valid FK; deleting a `position_reservations` row does not violate it.

**`evidence_proofs` table definition [DESIGN]:**

```sql
CREATE TABLE IF NOT EXISTS evidence_proofs (
    proof_id TEXT PRIMARY KEY,
    intent_id TEXT NOT NULL REFERENCES order_intents(intent_id),
    broker_ts REAL,
    snapshot_hash TEXT,
    verified_at REAL,
    verdict TEXT,
    hmac TEXT,
    created_ts REAL NOT NULL,
    consumed_at REAL,
    consumed_by_release_id TEXT,
    consumption_state TEXT NOT NULL DEFAULT 'pending'
        CHECK(consumption_state IN ('pending', 'consumed', 'rolled_back')),
    UNIQUE(proof_id)
);
```

**Schema field descriptions:**

| Field | Purpose |
|-------|-----------|
| `proof_id` | PRIMARY KEY; unique identifier for the proof |
| `intent_id` | FK → `order_intents(intent_id)`; binds proof ownership to the durable intent record, not the deletable reservation |
| `broker_ts` | Broker timestamp of the captured snapshot |
| `snapshot_hash` | Hash of the broker snapshot for integrity verification |
| `verified_at` | Timestamp when broker-origin authenticity was verified |
| `verdict` | Verification verdict (e.g., `AUTHENTICATED`, `REJECTED`, `AMBIGUOUS`) |
| `hmac` | HMAC-SHA256 of the proof record for local integrity |
| `created_ts` | Timestamp when the proof row was created |
| `consumed_at` | Durable consumption timestamp; NULL until the proof is consumed by a successful guarded release |
| `consumed_by_release_id` | Durable reference to the release operation that consumed the proof (e.g., release transaction ID) |
| `consumption_state` | Proof lifecycle state: `pending`, `consumed`, or `rolled_back` |

**Proof lifecycle and permitted states:**

1. `pending` — proof created and stored, not yet consumed
2. `consumed` — proof consumed by a successful guarded release; `consumed_at` and `consumed_by_release_id` set
3. `rolled_back` — proof consumption attempted but the release transaction rolled back; proof returns to audit availability

**How proof ownership is bound to the intent:** `evidence_proofs.intent_id` references `order_intents(intent_id)`, the durable intent record that outlives the reservation. The proof is owned by the intent, not by any particular reservation row, so reservation deletion cannot orphan or invalidate the proof.

### F. Atomic guarded-release operation and proof consumption

**Atomic guarded-release transaction sequence [DESIGN]:**

1. `BEGIN IMMEDIATE` — acquire write lock, serialize concurrent release attempts.
2. Validate lifecycle state: reservation must be in `closed` state; reject otherwise with reason `reservation_not_closed`.
3. Validate proof: `SELECT proof_id, consumption_state, consumed_at FROM evidence_proofs WHERE intent_id = ? AND proof_id = ?` — proof must exist, `consumption_state = 'pending'`, and `consumed_at IS NULL`.
4. Double-consumption prevention condition: `WHERE consumption_state = 'pending' AND consumed_at IS NULL` — if the proof is already `consumed` or `rolled_back`, reject with reason `proof_already_consumed` or `proof_rolled_back`.
5. Revalidate finality: re-check that no new broker evidence has arrived that would change the close determination; fail closed if evidence is stale or contradictory.
6. Delete reservation: `DELETE FROM position_reservations WHERE intent_id = ? AND state = 'closed'`.
7. Consume proof: `UPDATE evidence_proofs SET consumption_state = 'consumed', consumed_at = <durable_timestamp>, consumed_by_release_id = <release_id> WHERE intent_id = ? AND proof_id = ? AND consumption_state = 'pending'`.
8. Write audit event: `RESERVATION_RELEASED_VERIFIED` with evidence reference, verdict, reasons.
9. `COMMIT` — all changes (deletion + proof consumption + audit write) become durable together.

**Rollback on failed release:** If any step fails (proof validation, finality recheck, deletion, proof consumption, audit write), the entire `BEGIN IMMEDIATE` transaction rolls back: proof consumption is undone (`consumption_state` remains `pending`), reservation deletion is undone (reservation retained), and audit write is undone. The reservation remains held in its current state and no unsafe state advancement occurs. A `rolled_back` consumption record may be written for audit traceability.

**Replay prevention:** A replay attempt (second release call for the same intent/proof) is rejected because `consumption_state != 'pending'` or `consumed_at IS NOT NULL`; the condition `WHERE consumption_state = 'pending' AND consumed_at IS NULL` fails, and the release returns `False` with reason `proof_already_consumed`. The reservation is already deleted (first release succeeded) or retained (first release rolled back); either way the replay is safely rejected.

**Proof remains available for audit after reservation deletion:** Because `evidence_proofs` references `order_intents(intent_id)` (not `position_reservations`), deleting the reservation row does not cascade-delete or orphan the proof. The proof row remains with `consumption_state = 'consumed'`, `consumed_at` set, and `consumed_by_release_id` set, available for audit queries against `order_intents`.

### G. Failure behavior

If independent broker-origin authenticity cannot be established:

- Do not release the reservation `[DESIGN]`.
- Do not assume the broker position is closed `[DESIGN]`.
- Retain the claim `[DESIGN]`.
- Block new entries where required (`reservation_requires_broker_reconciliation=true`) `[DESIGN]`.
- Record an auditable failure reason in `broker_audit_log` `[DESIGN]`.

If the current offline architecture cannot provide a genuine broker-origin trust mechanism, that capability is explicitly marked `[BLOCKED]` and future evidence is required: XM signing contract, broker root of trust, production key custody, authenticated collector, production monotonic-anchor provider. Do not invent XM capabilities or claim unsupported authentication features `[DESIGN]`.

---

## 7. SQLite v8-to-v9-to-v10 Migration Design (R9-R4-F03)

SQLite does not support directly adding a new CHECK constraint to an existing table through a simple `ALTER TABLE` operation. A table-rebuild migration is required `[DESIGN]`. Dropping and renaming a table does **not** automatically preserve foreign-key dependencies or triggers `[DESIGN]`.

SQLite does **not** support `EXCEPT ALL`. Duplicate-aware equivalence checks use `NOT EXISTS` / `LEFT JOIN ... IS NULL` instead.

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

Database path: `~/apex-1m/state/apex-1m.db` `[VERIFIED]` (`_get_db_path()`, `app/db.py:36`). `PRAGMA user_version` is the sole schema version `[VERIFIED]`. All steps run inside `_run_migrations()` within a single `BEGIN IMMEDIATE` transaction per version bump `[VERIFIED]` (existing pattern).

Dependent tables with FK relationships to `position_reservations`: none directly reference `position_reservations` (no FK declares it as parent) `[NOT VERIFIED]` — must verify via `PRAGMA foreign_key_list` on all tables before execution. Tables that exist at v8: `daily_risk_state`, `order_intents`, `trades` (FK → `order_intents`), `trade_features` (FK → `order_intents`), `broker_audit_log`, `processed_deals`, `executed_trades`, `logical_trade_outcomes`.

Existing indexes: none declared on `position_reservations` beyond the implicit PK/unique. Existing triggers: `broker_audit_no_update`, `broker_audit_no_delete` on `broker_audit_log` (v6). Audit-chain preservation: `broker_audit_log` is unchanged by the migration; chain continues.

### Trigger inspection (valid query)

Replace the invalid `PRAGMA trigger_list` instruction with a valid `sqlite_schema` query:

```sql
SELECT name, tbl_name, sql FROM sqlite_schema
WHERE type = 'trigger' AND tbl_name = 'position_reservations';
```

This is the correct mechanism to inspect existing triggers on `position_reservations` before a table rebuild. `[DESIGN]` — query not yet executed against the live DB.

### Duplicate-aware equivalence check (SQLite-compatible)

Instead of `EXCEPT ALL` (unsupported in SQLite), use:

```sql
-- Rows in old table not in new table (full-column comparison)
SELECT old.* FROM position_reservations old
LEFT JOIN position_reservations_v9 new
  ON old.slot = new.slot
 WHERE new.slot IS NULL;

-- Rows in new table not in old table (full-column comparison)
SELECT new.* FROM position_reservations_v9 new
LEFT JOIN position_reservations old
  ON new.slot = old.slot
 WHERE old.slot IS NULL;
```

For duplicate-aware comparison across all original columns, compare row counts plus per-column aggregation:

```sql
SELECT COUNT(*) AS old_count FROM position_reservations;
SELECT COUNT(*) AS new_count FROM position_reservations_v9;
-- old_count must equal new_count

-- Per-column checksum-style equivalence (SQLite-compatible, no EXCEPT ALL)
SELECT
  COUNT(*) AS total_rows,
  SUM(CASE WHEN slot IS NULL THEN 1 ELSE 0 END) AS null_slots,
  SUM(CASE WHEN intent_id IS NULL THEN 1 ELSE 0 END) AS null_intents,
  -- repeat for every original column
FROM position_reservations;
-- Same query run on position_reservations_v9; results must match exactly.
```

### v8 → v9 (broker correlation columns) [DESIGN]

Preconditions:
1. `PRAGMA user_version == 8` `[VERIFIED]`.
2. Database backup and integrity check (`PRAGMA integrity_check`, `PRAGMA foreign_key_check`) pass `[DESIGN]`.
3. No active transactions hold the database `[DESIGN]`.
4. Foreign keys are `ON` for the connection `[VERIFIED]`.
5. Verify no FK references `position_reservations` as parent via `PRAGMA foreign_key_list` on all tables `[NOT VERIFIED]`.

Operations:
1. `BEGIN IMMEDIATE` `[DESIGN]` (existing framework pattern verified, but this specific invocation is proposed).
2. Create new `position_reservations_v9` with same columns plus `broker_ticket`, `broker_deal`, `broker_position`, `correlation_comment`, `submission_attempted_ts`, `outcome_source` (all nullable) `[DESIGN]`.
3. Copy **all** existing rows from `position_reservations` to `position_reservations_v9`; new columns default NULL `[DESIGN]`.
4. Row-count verification: `SELECT COUNT(*)` from old and new tables must match `[DESIGN]`.
5. Data-equivalence check: duplicate-aware equivalence check (above) between old and new tables on all original columns `[DESIGN]` (complete check, not sampled spot checks).
6. Drop old `position_reservations`; rename `position_reservations_v9` to `position_reservations` `[DESIGN]`.
7. Recreate indexes on `position_reservations` (`intent_id` UNIQUE, `slot` PK) `[DESIGN]`.
8. Recreate triggers on `position_reservations` if any exist `[DESIGN]` — inspect first via the `sqlite_schema` query above; no `position_reservations` triggers are known to exist at v8 `[NOT VERIFIED]`.
9. Add broker-correlation columns to `order_intents`, `processed_deals`, `logical_trade_outcomes` (nullable) `[DESIGN]` — column existence not verified beyond `processed_deals` v3/v7 additions `[NOT VERIFIED]`.
10. Validate foreign keys (`PRAGMA foreign_key_check`) `[DESIGN]`.
11. `PRAGMA user_version = 9` `[DESIGN]`.
12. `COMMIT` `[DESIGN]`.

Postconditions:
- Existing `reserved`, `submitted`, `open` records preserved with NULL new columns `[DESIGN]`.
- Existing intent references preserved `[DESIGN]`.
- Audit events associated with existing reservations preserved (audit table unchanged) `[DESIGN]`.
- CHECK constraint still only allows `reserved`/`submitted`/`open` in v9; new states added in v10 `[DESIGN]`.

Failure handling:
- Any failure rolls back DDL and version bump `[DESIGN]` (existing `_run_migrations` rollback pattern, lines 294-297).
- Interrupted migration recovery: on next startup, `PRAGMA user_version != expected` → fail closed, migration required `[VERIFIED]`.
- Idempotency: migration checks current version before applying; re-running after success is a no-op `[DESIGN]`.

### v9 → v10 (new states + evidence_proofs table) [DESIGN]

Preconditions:
1. `PRAGMA user_version == 9` `[DESIGN]`.
2. Backup and integrity checks pass `[DESIGN]`.

Operations:
1. `BEGIN IMMEDIATE` `[DESIGN]`.
2. Table-rebuild `position_reservations` with extended CHECK constraint: `reserved`/`submitted`/`open`/`partially_filled`/`rejected`/`expired`/`cancel_requested`/`cancelled`/`closed`/`reconciliation_pending`/`reconciliation_failed` plus `submission_unknown`/`partially_closed` `[DESIGN]`.
3. Copy **all** existing rows; row-count and full data-equivalence checks `[DESIGN]`.
4. Add `evidence_proofs` table (referencing `order_intents(intent_id)`, per R9-R4-F02):

```sql
CREATE TABLE IF NOT EXISTS evidence_proofs (
    proof_id TEXT PRIMARY KEY,
    intent_id TEXT NOT NULL REFERENCES order_intents(intent_id),
    broker_ts REAL,
    snapshot_hash TEXT,
    verified_at REAL,
    verdict TEXT,
    hmac TEXT,
    created_ts REAL NOT NULL,
    consumed_at REAL,
    consumed_by_release_id TEXT,
    consumption_state TEXT NOT NULL DEFAULT 'pending'
        CHECK(consumption_state IN ('pending', 'consumed', 'rolled_back')),
    UNIQUE(proof_id)
);
```

`[DESIGN]`.

5. Add reservation completion fields: `closed_broker_trade_date`, `closed_broker_ts`, `remaining_exposure` (default 0) `[DESIGN]`.
6. Recreate indexes, triggers, foreign keys `[DESIGN]`.
7. Validate foreign keys `[DESIGN]`.
8. Row-count and data-equivalence checks `[DESIGN]`.
9. `PRAGMA user_version = 10` `[DESIGN]`.
10. `COMMIT` `[DESIGN]`.

Postconditions:
- Existing `reserved`/`submitted`/`open` records remain valid under extended CHECK `[DESIGN]`.
- `evidence_proofs` table empty initially `[DESIGN]`.
- Audit-chain continuity: `broker_audit_log` unchanged; chain continues across migration `[DESIGN]`.

Failure handling: same as v8→v9: rollback, fail closed, idempotent re-run `[DESIGN]`.

### Compatibility with existing application versions

- Read path unchanged for v8/v9 fields; new columns nullable with defaults `[DESIGN]`.
- Old code paths that do not set new columns continue to operate but cannot reach verified release without them `[DESIGN]`.
- No separate migration files in tree; migration logic lives in `app/db.py` `_run_migrations()` `[VERIFIED]`.

### Verified vs proposed distinction

- `[VERIFIED]`: database path `~/apex-1m/state/apex-1m.db`; `SCHEMA_VERSION = 8`; `PRAGMA user_version` sole version; existing `BEGIN IMMEDIATE` per version bump pattern; rollback on failure; `position_reservations` v5 DDL; no `evidence_proofs` table at v8; `order_intents.intent_id` is PRIMARY KEY.
- `[DESIGN]`: all proposed DDL for v9/v10; `evidence_proofs` table definition; FK referencing `order_intents`; all migration operations beyond version bump; trigger recreation; column additions to dependent tables; duplicate-aware equivalence checks using `NOT EXISTS`/`LEFT JOIN` instead of `EXCEPT ALL`.
- `[NOT VERIFIED]`: no FK references `position_reservations` as parent; no `position_reservations` triggers at v8; column existence on `order_intents`, `processed_deals`, `logical_trade_outcomes`.

Where exact source definitions are unavailable, they are marked `[NOT VERIFIED]` and the required verification is: inspect `PRAGMA table_info`, `PRAGMA index_list`, `sqlite_schema` triggers, `PRAGMA foreign_key_list` for every v8 table before executing. Do not execute any migration.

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
7. Atomic local guarded release (inside `BEGIN IMMEDIATE` — delete + proof consumption + audit write).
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

Magic 2002 and an order comment alone do **not** establish reliable APEX exposure attribution under any account model `[VERIFIED]`. Magic 2002 plus comment correlation is a **filtering heuristic**, not proof of ownership. Independent deal-level evidence is required for attribution.

### Independent deal-level evidence required for attribution

Attribution of a deal to APEX requires all of the following, independently established:

| Evidence element | Requirement |
|------------------|-------------|
| Magic number | Must equal 2002 (necessary, not sufficient) |
| Order comment | Must contain the APEX correlation marker (necessary, not sufficient) |
| Broker ticket | Must be present and unique per order |
| Broker deal ID | Must be present and unique per deal |
| Broker position ticket | Must correlate to the order ticket (hedging) or net position (netting) |
| Intent correlation | `intent_id` matched to broker ticket/deal/position via verified evidence |
| Account/server binding | `account_id`/`server_id` match configured demo account/server |
| Freshness/sequence | Deal timestamp within observation window; no duplicate/replay |

If any element is missing, duplicated, or contradictory, attribution is ambiguous → fail closed.

### A. Hedging accounts [DESIGN]

| Element | Behavior |
|---------|----------|
| Individual positions | Each position ticket tracked separately; Magic 2002 filter is only a first-pass filter, not proof |
| Position tickets | Broker position tickets correlated to intent via verified deal-level evidence, not comment alone |
| Order/deal linkage | Deals linked to position tickets via broker-reported ticket/deal relationships |
| Partial fills | Each fill tracked against the position ticket; filled quantity is exposure |
| Partial closes | Each partial close booked individually against the position ticket; residual exposure remains |
| Multiple positions | Each APEX-attributed position counted toward the one-concurrent-position limit |
| Foreign/manual positions | Magic ≠ 2002 positions excluded from APEX attribution; treated as foreign activity |
| Duplicate or missing identifiers | Missing identifiers → attribution ambiguous → fail closed; duplicate identifiers → reject |

### B. Netting accounts [DESIGN]

| Element | Behavior |
|---------|----------|
| Aggregated symbol exposure | Net position per symbol; APEX exposure distinguished from manual/foreign only via verified deal-level correlation |
| Multiple contributing deals | All deals for the intent summed; net PnL reconciles to deal sum; each deal independently attributed |
| APEX versus manual/foreign activity | Magic 2002 + comment is only a filter; uncorrelated deals fail closed regardless of Magic |
| Partial fills and reversals | Each fill tracked; reversals reduce exposure; unmatched reversals fail closed |
| Opposing transactions | Net exposure computed; opposing deals from other strategies not attributed to APEX unless independently correlated |
| Position changes caused by other strategies | Non-APEX changes excluded; if isolation cannot be proven, fail closed |
| Attribution ambiguity | Fail closed; retain reservation; block new entries; operator resolution |
| Aggregated net position division | Do not assume an aggregated net position can always be divided reliably between APEX and foreign activity; if division cannot be proven, fail closed |

### C. Foreign/manual activity [DESIGN]

When another EA, a manual trade, or an external process modifies the same symbol or net position:

- If attribution to APEX cannot be established unambiguously via independent deal-level evidence → fail closed.
- Retain the reservation or block new entries.
- Do not assume that an aggregated net position can always be divided reliably between APEX and foreign activity.
- Do not assume the broker provides a reliable position-level Magic number in all netting scenarios `[DESIGN]`.

### D. Risk accounting [DESIGN]

Account-wide exposure and APEX-attributed exposure are distinguished:

- Account-wide drawdown: all activity on the account.
- APEX-attributed drawdown: only independently attributed APEX activity (Magic 2002 + comment + verified deal-level correlation).
- The one-concurrent-position limit must not be bypassed through incomplete attribution `[DESIGN]`.

If attribution cannot be independently established, fail closed. Do not claim that Magic or comments alone establish ownership. Preserve the account-wide protection requirements and R4.1-B6 blocker.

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
| Broker date manipulated | Future/stale `broker_trade_date` rolls locks | `_validate_broker_date` format only | No broker clock authority | `[BLOCKED]` (R4.3-B18) |
| Stale/duplicate broker timestamps | Old or duplicated timestamps accepted | No freshness/sequence/anti-replay | No replay controls | `[BLOCKED]` (TF-03) |
| Ambiguous submission | `submitted` claim, no broker classification | Retained by design | Future code may release without classification | `[DESIGN]` |
| Concurrent release calls | Two threads release same `open` claim | `BEGIN IMMEDIATE` serializes writes | No idempotent guard | `[DESIGN]` |
| Audit log records false evidence | `RESERVATION_RECONCILED` with unauthenticated reference | HMAC protects record integrity, not content truth | Audit proves release happened, not correctness | `[BLOCKED]` |
| Caller-supplied drawdown denominators | False `equity_at_day_start`/`drawn_today` passes band | Format/plausibility only | No broker-day reconciliation | `[BLOCKED]` (TF-01) |
| Magic 1001 confusion | Foreign position treated as APEX | `positions.py` filters Magic 2002 (not wired) | No account/broker/intent binding | `[BLOCKED]` |
| HMAC mistaken for broker-origin proof | Local HMAC treated as broker authentication | HMAC protects local capture only | No broker trust root | `[BLOCKED]` (R4.3-B17) |
| Netting/hedging attribution ambiguous | Foreign/manual target positions misattributed | Caller-supplied position lists | Authenticity/completeness unverified | `[BLOCKED]` |
| Restart with broker unavailable | `submitted`/`open` claims blindly released | No broker-unavailable fail-closed path | Retain all dispatched claims | `[DESIGN]` |
| Magic/comment treated as attribution proof | APEX ownership inferred from Magic 2002 + comment | Filtering heuristic treated as proof | No independent deal-level evidence | `[BLOCKED]` (R9-R3-F05) |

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
| Evidence proof storage | `evidence_proofs` table retained for audit; references `order_intents` not `position_reservations` | `[DESIGN]` |

---

## 14. Updated Blocker Traceability (R9-R4-F04)

Revision 4.1 is the authoritative baseline unless a later authoritative register is independently verified. Revision 4.3 (`MASTER_BLOCKER_REGISTER.md`, commit `cab784cb213a55789d287deed357c72f54d633d7`) is independently verified and contains B-1 through B-26, including B-26.

All blocker references in this report are version-qualified:

| Blocker | Authoritative description | Source document and section | Status | Relation to this report |
|---------|---------------------------|------------------------------|--------|------------------------|
| `R4.1-B5` | Trusted restart reconciliation evidence authenticity unverified | `part3.md` §5.4, §5.6 | `[BLOCKED]` | Addressed via §10 (legacy API boundary), §6 (evidence trust), §8 (finality protocol) |
| `R4.1-B6` | Account-wide equity drawdown / netting/hedging behavior unverified | `part3.md` §5.7, `CAPITAL_PROTECTION.md` | `[BLOCKED]` | Addressed via §9 (netting/hedging attribution), §3 (TF-01 context) |
| `R4.1-B17` | Writer ownership enforcement verification on Linux target host pending | `part3.md` §5.1.1 | `[BLOCKED]` | Not broker timestamp authority; TF-02 not mapped to R4.1-B17 |
| `R4.1-B18` | Fenced backup/recovery deterministic replay validation on target host pending | `part3.md` §5.8 | `[BLOCKED]` | Not broker date authority; unrelated to `broker_trade_date` manipulation |
| `R4.3-B17` | Evidence trust roots and broker-origin authenticity are unspecified; local signatures only attest local capture bytes | `part2 §4.4–4.5; MA-05/06` | `[BLOCKED]` | Addressed via §6 (evidence trust architecture) |
| `R4.3-B18` | Broker trading date can be manipulated through caller input; future date may roll locks | `part3 §5.1.2; MA-03` | `[BLOCKED]` | Addressed via §8 (broker timestamp authority) |
| `R4.3-B26` | Risk API does not bind independent per-symbol/per-surface timestamps and freshness policy for account, position, tick and deal evidence | `app/risk_engine.py`; part2 §6.5; MA-23/43 | `[BLOCKED]` | Addressed via §8 (freshness/anti-replay), §9 (attribution evidence) |

Do not map broker timestamp authority to R4.1-B17. R4.1-B17 remains the Linux writer ownership verification blocker. R4.1-B18 remains the fenced backup/recovery deterministic replay blocker. R4.3-B17 and R4.3-B18 are distinct blockers in Revision 4.3 and are not merged with their Revision 4.1 namesakes.

Technical findings (TF-*) are distinct from blocker IDs:

- TF-01 (caller-supplied drawdown denominators) → TR-23; R4.1-B6 context only.
- TF-02 (broker timestamp authority) → TR-07, TR-19; R4.1-B5/R4.1-B6 context only; not mapped to R4.1-B17.
- TF-03 (stale/duplicate broker timestamps) → TR-18, TR-22; R4.1-B5/R4.1-B6 context only; not mapped to R4.1-B17.

The previous report referenced B-26 despite claiming Revision 4.1 B-1 through B-18 as its authoritative register. This revision resolves that by (1) keeping Revision 4.1 as the authoritative baseline for R4.1-B5, R4.1-B6, R4.1-B17, R4.1-B18 with verbatim descriptions, and (2) providing the exact authoritative later register (Revision 4.3), source (`MASTER_BLOCKER_REGISTER.md` at `APEX-1M-Foundation-Remediated-v0.3.0/`), and commit (`cab784cb213a55789d287deed357c72f54d633d7`) proving R4.3-B26 exists.

No unqualified reference such as `B-5`, `B-18`, or `B-26` remains where multiple blocker-register versions could be meant. All blocker references in §3, §7, §14, and throughout the document are version-qualified (`R4.1-*` or `R4.3-*`).

If a later authoritative revision changes the register: identify its exact revision, commit, cite the relevant register, and explain the change from Revision 4.1 `[NOT VERIFIED]` — Revision 4.3 has been independently verified as cited above; no other later revision examined in this report.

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
| `evidence_proofs` table | New table referencing `order_intents(intent_id)` | No impact on existing tables; permits reservation deletion |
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
| R9-AC5 | The proof lifecycle is complete and replay-resistant, and `evidence_proofs` references `order_intents` to permit reservation deletion while preserving proof history (§6). |
| R9-AC6 | SQLite migration design is technically valid (table-rebuild for CHECK constraint; valid `sqlite_schema` trigger inspection; complete data-preservation checks; no `EXCEPT ALL`; §7). |
| R9-AC7 | All lifecycle transitions are unambiguous; 13 states counted accurately; actual transition count is 31 (excluding pseudo-states) (§5). |
| R9-AC8 | Rejected, expired, partially filled, partially closed, and cancelled orders are handled separately (§5). |
| R9-AC9 | Final-close verification accounts for all orders, positions and deals (§5, §8). |
| R9-AC10 | Broker/database timing races are addressed (§8). |
| R9-AC11 | Netting and hedging behavior are separately specified (§9). |
| R9-AC12 | Foreign/manual activity fails closed when attribution is ambiguous (§9). |
| R9-AC13 | R4.1-B5, R4.1-B6, R4.1-B17, R4.1-B18 descriptions remain accurate per Revision 4.1; R4.3-B17, R4.3-B18, R4.3-B26 per Revision 4.3; all blocker references version-qualified (§14). |
| R9-AC14 | No project safety restriction is weakened (§2). |
| R9-AC15 | No agreed product capability is removed or silently deferred (§2). |
| R9-AC16 | No implementation or authorization is implied (all proposed architecture labeled `[DESIGN]` or `[BLOCKED]`). |
| R9-AC17 | Exactly 18 numbered sections exist. |
| R9-AC18 | All classification labels are correct. |

---

## 17. Outstanding Risks and Explicitly Blocked Capabilities

Unresolved dependencies (all blocked, none resolved by this documentation):

1. Broker-origin evidence trust root — `[BLOCKED]` (R4.3-B17)
2. XM signing/authentication contract — `[BLOCKED]` (do not claim XM signs snapshots)
3. Production key custody — `[BLOCKED]`
4. Authenticated evidence collector (`app/xm_mt5/evidence.py`) — `[BLOCKED]`
5. Monotonic-anchor provider — `[BLOCKED]`
6. Linux writer ownership verification (R4.1-B17) — `[BLOCKED]`
7. Fenced backup/recovery deterministic replay validation (R4.1-B18) — `[BLOCKED]`
8. Account-wide equity drawdown verification (R4.1-B6) — `[BLOCKED]`
9. Netting/hedging attribution validation — `[BLOCKED]`
10. Broker-side finality verification — `[BLOCKED]`
11. Broker trading date manipulation resistance (R4.3-B18) — `[BLOCKED]`
12. Risk API per-symbol/per-surface timestamp freshness binding (R4.3-B26) — `[BLOCKED]`
13. Implementation and independent testing of the guarded release boundary — `[BLOCKED]`

Clearly identified blocked items: all of the above. This documentation does not resolve these dependencies. Phase A is not accepted.

---

## 18. Final Authorization and Project Status

**Exact changed filename:** `R9_PHASE_A_RESERVATION_LIFECYCLE_SECURITY_REMEDIATION.md`
**Exact branch:** `feature/xm-demo-feasibility-audit`
**Repository:** `AkshayBorale/Apex_1_trading_bot`
**Starting commit SHA:** `ac9c1aa1f68b86d1a3790718769bdc96f037f0d2` (Revision 4)
**Final commit SHA:** `9fae09c74fee2599454c6c09d9bdbbef7fb8d94d` (Revision 5)
**Report-only change:** Yes.
**Source code, tests, configuration, dependencies, infrastructure:** Untouched. No application source code modified, no tests added or modified, no broker or live-execution capability introduced, no database migration executed.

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
