# APEX-1M — R9 Phase A Revision 9: NULL Exposure Semantics Correction

**File:** `R9_PHASE_A_RESERVATION_LIFECYCLE_SECURITY_REMEDIATION.md`
**Repository:** `AkshayBorale/Apex_1_trading_bot`
**Branch:** `feature/xm-demo-feasibility-audit`
**Revision 4 baseline commit:** `ac9c1aa1f68b86d1a3790718769bdc96f037f0d2`
**Revision 5 predecessor commit:** `24c6bc968e216f4c5ba094157d0120236fb142d9`
**Revision 6 predecessor commit:** `448f68acbff2caaa4883b8f9f26363c830ce8c71`
**Revision 7 predecessor commit:** `d4cd889b17bb90f824d0899cbefa371cc71a7a5c`
**Revision 8 final commit SHA:** `d525ff3e906864250655afa9d4612684e960917c` — Revision 8 is the immediate predecessor of Revision 9; its final commit SHA is recorded here as verified provenance (see §18).
**Status:** Report-only. No source modified, no tests added/modified, no migrations executed, no broker connection. SHADOW_SIM only, Magic 1001 protected, G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, Phase B NOT AUTHORIZED, DEMO NOT AUTHORIZED.

---

## Revision History

| Revision | Date | Change | Author |
|----------|------|--------|--------|
| 1.0 | Initial | Original R9 Phase A architecture investigation | Engineering |
| 2.0 | Current baseline | Full revision resolving R9-F01 through R9-F07; restructured to 18 sections | Principal Software Architect |
| 3.0 | Superseded | R9 Phase A Revision 3; committed as cdd884e | Principal Software Architect |
| 4.0 | Superseded | R9 Phase A Revision 4; committed as ac9c1aa1; resolves independent-review findings R9-R3-F01 through R9-R3-F06 of Revision 3; version-qualified blocker IDs; proof-retention schema; corrected state machine; corrected migration design | Principal Software Architect |
| 5.0 | Superseded | R9 Phase A Revision 5; committed as 24c6bc968e216f4c5ba094157d0120236fb142d9; corrects independent-review findings R9-R4-F01 through R9-R4-F04 of Revision 4; lifecycle transition count corrected to 31 actual state transitions; proof consumption made durably auditable with consumed_at and atomic guarded release; SQLite EXCEPT ALL replaced with compatible equivalence checks; all blocker references version-qualified (R4.1-*, R4.3-*); exact commit provenance recorded for Revision 4 (ac9c1aa1) | Principal Software Architect |
| 6.0 | Superseded | R9 Phase A Revision 6; corrects independent-review findings R9-R4-F01 through R9-R4-F05 of Revision 5; lifecycle transition count corrected to 31 actual state transitions; proof consumption made durably auditable with consumed_at and atomic guarded release; SQLite EXCEPT ALL replaced with compatible equivalence checks; all blocker references version-qualified (R4.1-*, R4.3-*); exact commit provenance recorded for Revision 4 (ac9c1aa1) and Revision 5 predecessor (24c6bc968e216f4c5ba094157d0120236fb142d9) | Principal Software Architect |
| 7.0 | Superseded | R9 Phase A Revision 7; corrects the independent Revision 6 review findings R9-R4-F01 and R9-R4-F03: transition-table terminal reservation-lifecycle column corrected for all rejected/expired/cancelled entries (§5); v8→v9 and v9→v10 migrations rewritten as complete replacement sequences with explicit column-mapped copy SQL (no `SELECT *`), drop-and-rename to install each schema under `position_reservations`, storage-class-aware (`typeof`) duplicate-aware equivalence in both directions, pre-migration FK/trigger/index/view inspection with fail-closed abort, trigger Case 1 / Case 2 handling, new-field default validation, and commit only after all integrity checks (§7); Revision 6 F02/F04/F05 corrections preserved without regression | Principal Software Architect |

|| 8.0 | Superseded | R9 Phase A Revision 8; committed as d525ff3e906864250655afa9d4612684e960917c; corrects independent-review findings R7-F01 and R7-F02 of Revision 7: `remaining_exposure` made nullable with `CHECK(remaining_exposure IS NULL OR remaining_exposure >= 0)` — `NULL` means exposure not authoritatively established, numeric zero means affirmatively established zero exposure, positive values represent measured residual exposure, negative values prohibited, `NULL` never authorizes release, and no synthetic broker closure evidence is introduced; v9→v10 migration copy preserves `NULL` for `remaining_exposure` on all existing rows unless an authoritative source establishes a value, with explicit post-copy null validation (§7); R7-F02 corrects opening revision identity metadata to Revision 8 with Revision 7 as predecessor (§1, §18); all Revision 7 F01–F05 accepted corrections preserved without revision (§1). | Principal Software Architect ||
|| 9.0 | This revision | R9 Phase A Revision 9; corrects independent-review finding R8-F01 of Revision 8: NULL exposure semantics completed in §7 — NULL must never be coerced to zero (`COALESCE(..., 0)`, `IFNULL(..., 0)`, `NVL(..., 0)`, and equivalent fallback expressions or application-level substitutions prohibited), NULL comparison results never resolve to successful zero-exposure decisions, risk calculations fail closed when `remaining_exposure` is NULL, NULL never authorizes transition to `closed`, reservation release, or deletion, and numeric zero may be established only by a successful authoritative reconciliation satisfying complete order, position, and deal observations, partial-fill and partial-close accounting, netting/hedging attribution, freshness and anti-replay checks, and broker-origin trust and evidence requirements; all Revision 8 accepted corrections preserved without revision (§1, §7, §18). | Principal Software Architect ||

## R9-R4-F01 through R9-R4-F05 Correction Matrix

| Finding | Subject | Resolution location in this report |
|---------|---------|-----------------------------------|
| R9-R4-F01 | Lifecycle semantics and transition consistency | §5 Reservation Lifecycle State Machine |
| R9-R4-F02 | Atomic single-use proof consumption | §6 Evidence Trust and Provenance Architecture |
| R9-R4-F03 | SQLite migration correctness and completeness | §7 SQLite v8-to-v9-to-v10 Migration Design |
| R9-R4-F04 | Blocker reference version qualification | §3 §7 §14 and throughout (§5, §6, §8, §10, §12, §16) |
| R9-R4-F05 | Exact commit provenance | §1 Revision History, §18 Final Authorization and Project Status |
| R7-F01 | remaining_exposure migration semantics (nullable, CHECK non-negative, NULL means unverified) | §7 SQLite v8-to-v9-to-v10 Migration Design |
|| R7-F02 | Revision identity metadata corrected to Revision 8 | §1 Executive Summary, §18 Final Authorization and Project Status ||
|| R8-F01 | NULL exposure semantics incomplete | §7 Exposure field meaning and authority — mandatory semantics A–E: no NULL-to-zero coercion (COALESCE/IFNULL/NVL and equivalents prohibited), NULL comparison semantics, fail-closed risk calculation, closure/release semantics, authoritative zero establishment ||

---

## 1. Executive Summary and Revised Verdict Status

**Verdict:** NOT ACCEPTED → REVISION REQUIRED → REVISED (Revision 8) → REVISED (Revision 9). This document is the revised R9 Phase A report (Revision 9). It remains an architecture and security investigation only. No implementation has been performed. No source code, test, configuration, or dependency has been modified.

Revision 7 was independently reviewed and returned findings R7-F01 and R7-F02 requiring correction; F01, F02, F03, F04, and F05 were accepted in Revision 7 and are preserved in this Revision 9 without revision, along with all accepted Revision 8 corrections. The remaining independent-review finding from Revision 8, R8-F01 (NULL exposure semantics incomplete), is corrected in §7:

- **R8-F01** NULL exposure semantics — §7 now explicitly prohibits coercing NULL `remaining_exposure` to zero (no `COALESCE(remaining_exposure, 0)`, `IFNULL(remaining_exposure, 0)`, `NVL(remaining_exposure, 0)`, or equivalent fallback expressions or application-level substitutions), defines NULL comparison semantics (NULL = unknown exposure, never resolvable to a successful zero-exposure decision), mandates fail-closed risk calculation when `remaining_exposure` is NULL, prohibits NULL from authorizing transition to `closed`, reservation release, or deletion, and establishes that numeric zero may be established only by a successful authoritative reconciliation meeting all existing evidence requirements (complete order, position, and deal observations; partial-fill and partial-close accounting; netting/hedging attribution; freshness and anti-replay checks; broker-origin trust and evidence).

- **R9-R4-F01** Lifecycle semantics — terminal-state contradictions corrected: the transition-table "Terminal reservation-lifecycle?" column for all transitions entering `rejected`, `expired`, and `cancelled` is now `No` (broker-order terminality remains `Yes`); `closed` remains the only terminal reservation-lifecycle state; the state-definition table, transition table, Mermaid diagram, exposure semantics, reservation retention/deletion separation, and `open → closed` two-case failure handling remain consistent (§5); 31 actual transitions preserved.
- **R9-R4-F02** Atomic single-use proof consumption — accepted in Revision 6 and preserved without revision: `evidence_proofs.intent_id REFERENCES order_intents(intent_id)`, no `rolled_back` state, pending/consumed consistency CHECK, complete guarded UPDATE with `consumption_state = 'pending' AND consumed_at IS NULL`, exactly-one affected-row requirements, atomic rollback, `BEGIN IMMEDIATE` serialization, replay rejection (§6).
- **R9-R4-F03** SQLite migration design — corrected: v8→v9 and v9→v10 rewritten as complete table-replacement sequences with explicit column-mapped copy SQL (no `SELECT *`), drop-and-rename installing each schema under `position_reservations`, storage-class-aware (`typeof`) duplicate-aware equivalence in both directions, pre-migration FK/trigger/index/view inspection with fail-closed abort, trigger Case 1 / Case 2 handling, new-field default validation, and commit only after all integrity checks; no migration executed (§7).
- **R9-R4-F04** Blocker reference version qualification — accepted in Revision 6 and preserved without revision: all blocker references version-qualified (`R4.1-B1`…`R4.1-B18`, `R4.3-B1`…`R4.3-B26`); no unqualified blocker reference where the version is material (§3, §7, §14).
- **R9-R4-F05** Exact commit provenance — accepted in Revision 6 and preserved without revision: Revision 4 baseline `ac9c1aa1f68b86d1a3790718769bdc96f037f0d2`, Revision 5 predecessor `24c6bc968e216f4c5ba094157d0120236fb142d9`, Revision 6 predecessor `448f68acbff2caaa4883b8f9f26363c830ce8c71`; no fabricated or self-referential final SHA; Revision 8 SHA supplied externally after push (§1, §18).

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

Revision 4.1 (documented in `REVISION_4.1_FINAL_HANDOVER_REPORT.md` §2 and `part1.md` §14–15) establishes R4.1-B1 through R4.1-B18 as the authoritative blocker register, with `MASTER_BLOCKER_REGISTER.md` as the register document. Version-qualified identifiers are used throughout this report when discussing multiple register revisions:

- `R4.1-B5`: Trusted restart reconciliation evidence authenticity unverified — `part3.md` §5.4, §5.6
- `R4.1-B6`: Account-wide equity drawdown / netting/hedging behavior unverified — `part3.md` §5.7, `CAPITAL_PROTECTION.md`
- `R4.1-B17`: Writer ownership enforcement verification on Linux target host pending — `part3.md` §5.1.1
- `R4.1-B18`: Fenced backup/recovery deterministic replay validation on target host pending — `part3.md` §5.8

### Independently verified later register: Revision 4.3

`MASTER_BLOCKER_REGISTER.md` at `APEX-1M-Foundation-Remediated-v0.3.0/MASTER_BLOCKER_REGISTER.md` is Revision 4.3, last commit `cab784cb213a55789d287deed357c72f54d633d7` ("inital setup"). It is the only current blocker register and contains R4.3-B1 through R4.3-B26. Version-qualified entries:

- `R4.3-B17`: Evidence trust roots and broker-origin authenticity are unspecified; local signatures only attest local capture bytes — `part2 §4.4–4.5; MA-05/06`
- `R4.3-B18`: Broker trading date can be manipulated through caller input; future date may roll locks — `part3 §5.1.2; MA-03`
- `R4.3-B26`: Risk API does not bind independent per-symbol/per-surface timestamps and freshness policy for account, position, tick and deal evidence — `app/risk_engine.py`; part2 §6.5; MA-23/43

This independently verifies that R4.3-B26 exists in the authoritative register (Revision 4.3). Revision 4.1 remains the authoritative baseline for R4.1-B5, R4.1-B6, R4.1-B17, R4.1-B18 as required; Revision 4.3 is cited solely for R4.3-B26 and its related blockers.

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
| 2 | `submitted` | Validated request handed to bridge; outcome pending | Yes | Unknown (possible exposure; outcome pending) | No | No | Yes (`reserved` → `submitted`) |
| 3 | `submission_unknown` | Submission dispatched; terminal broker outcome not yet known | Yes | Unknown | No | No | Yes (`submitted` → `submission_unknown`) |
| 4 | `partially_filled` | Order partially filled; filled quantity is exposure; unfilled remainder outstanding | Yes | Yes | No | No | Yes (`submitted` → `partially_filled`, `submission_unknown` → `partially_filled`) |
| 5 | `open` | Position confirmed filled; full exposure active | Yes | Yes | No | No | Yes (`submitted` → `open`, `partially_filled` → `open`) |
| 6 | `rejected` | Order terminally rejected by broker; no new exposure from this order | Yes (pending confirmation of no exposure) | No (after confirmation) | Yes | No (intermediate — requires closure transition to `closed`) | Yes (`submitted` → `rejected`, `submission_unknown` → `rejected`) |
| 7 | `expired` | Order expired at broker; expiry alone insufficient for release | Yes (pending confirmation of no exposure) | No (after confirmation) | Yes | No (intermediate — requires closure transition to `closed`) | Yes (`submitted` → `expired`, `submission_unknown` → `expired`) |
| 8 | `cancel_requested` | Cancellation requested; awaiting broker confirmation | Yes | Yes (until confirmed) | No | No | Yes (`submitted` → `cancel_requested`, `partially_filled` → `cancel_requested`, `open` → `cancel_requested`) |
| 9 | `cancelled` | Cancellation confirmed at broker; reconcile any partial fills before release | Yes (pending partial-fill reconciliation) | No (after reconciliation) | Yes | No (intermediate — requires closure transition to `closed`) | Yes (`cancel_requested` → `cancelled`, `partially_filled` → `cancelled`) |
| 10 | `partially_closed` | Position partially closed; residual exposure remains | Yes | Yes (residual) | No | No | Yes (`open` → `partially_closed`) |
| 11 | `closed` | Position closed at broker; complete final-close evidence required before release | Yes (pending release — reservation still held) | No | Yes | Yes | Yes (`open` → `closed`, `rejected` → `closed`, `expired` → `closed`, `cancelled` → `closed`, `partially_closed` → `closed`, `reconciliation_pending` → `closed`) |
| 12 | `reconciliation_pending` | Awaiting authenticated broker evidence for release decision | Yes | Yes (unknown until verified) | No | No | Yes (`submitted` → `reconciliation_pending`, `submission_unknown` → `reconciliation_pending`, `open` → `reconciliation_pending`, `partially_closed` → `reconciliation_pending`, `cancel_requested` → `reconciliation_pending`, `reconciliation_failed` → `reconciliation_pending`) |
| 13 | `reconciliation_failed` | Evidence missing/stale/incomplete/contradictory; fail-closed; operator resolution required | Yes | Yes | No | No | Yes (`reconciliation_pending` → `reconciliation_failed`) |

State count: **13 states**. Terminal-state semantics: `rejected`, `expired`, and `cancelled` are terminal broker-order outcomes of a particular intent — the broker will not emit further outcomes for that order — but they are NOT terminal reservation-lifecycle states. Each requires a later closure transition to `closed` (after confirming no remaining exposure or outstanding order) before the reservation can be released. `closed` is the only terminal reservation-lifecycle state: all orders are terminal, no open exposure remains, and all deals are accounted; the reservation is still held (not deleted) until release executes. `reconciliation_failed` is non-terminal (it may return to `reconciliation_pending` on fresh authenticated evidence) but has no automatic path to completion — operator resolution is required. Reservation deletion is a separate atomic action performed only on successful guarded release.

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
| `submission_unknown` | `rejected` | Verified terminal rejection | Authenticated broker rejection observation | Yes | No (after confirmation) | Yes | No | Retain until no exposure confirmed |
| `submission_unknown` | `expired` | Verified terminal expiry | Authenticated broker expiry observation | Yes | No (after confirmation) | Yes | No | Retain until terminal status verified |
| `submission_unknown` | `reconciliation_pending` | Restart; outcome still unknown | None (retained pending evidence) | Yes | Unknown | No | No | Retain |
| `submission_unknown` | `cancel_requested` | Cancellation requested | Cancellation request event | Yes | Yes | No | No | Retain `submission_unknown` |
| `submitted` | `partially_filled` | Broker confirms partial fill | Authenticated broker order observation | Yes | Yes | No | No | Retain `submitted` |
| `submitted` | `open` | Broker confirms full fill | Authenticated broker order/position observation | Yes | Yes | No | No | Retain `submitted` |
| `submitted` | `rejected` | Verified terminal rejection | Authenticated broker rejection observation | Yes | No (after confirmation) | Yes | No | Retain until no exposure confirmed |
| `submitted` | `expired` | Verified terminal expiry | Authenticated broker expiry observation | Yes | No (after confirmation) | Yes | No | Retain until terminal status verified |
| `submitted` | `reconciliation_pending` | Restart; no terminal outcome yet | None (retained pending evidence) | Yes | Unknown (possible; pending reconciliation) | No | No | Retain |
| `submitted` | `cancel_requested` | Cancellation requested | Cancellation request event | Yes | Yes | No | No | Retain `submitted` |
| `partially_filled` | `open` | Remainder filled | Authenticated broker order observation | Yes | Yes | No | No | Retain `partially_filled` |
| `partially_filled` | `cancelled` | Cancellation confirmed; partial fills reconciled | Authenticated broker cancellation + deal observations | Yes | No (after reconciliation) | Yes | No | Retain until reconciled |
| `partially_filled` | `cancel_requested` | Cancellation requested | Cancellation request event | Yes | Yes | No | No | Retain `partially_filled` |
| `open` | `partially_closed` | Partial close booked | Authenticated broker deal observation | Yes | Yes (residual) | No | No | Retain `open` |
| `open` | `closed` | Position closed; all deals accounted | Authenticated broker position/deal observations; partial-close accounting complete | Yes (pending release) | No | Yes | Yes | Fail closed; retain `open` |
| `open` | `cancel_requested` | Cancellation requested | Cancellation request event | Yes | Yes | No | No | Retain `open` |
| `open` | `reconciliation_pending` | Restart; position still open | None (retained pending evidence) | Yes | Yes | No | No | Retain |
| `cancel_requested` | `cancelled` | Cancellation confirmed | Authenticated broker cancellation observation | Yes | No (after reconciliation) | Yes | No | Retain `cancel_requested` if unconfirmed |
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

**`open → closed` failure handling — two distinct cases:** (1) Failure to establish a valid closure outcome: if authenticated broker evidence does not prove final close (position not closed, deals not all accounted, or an outstanding order remains), the transition to `closed` must NOT occur — the reservation stays in `open` (or its current state), fail closed, and no state advancement happens; `closed` is never falsely established. (2) Failure of the guarded reservation-release transaction: `closed` is already established as a durable lifecycle outcome; a release failure (proof-consumption guard failure, reservation deletion failure, or audit-write failure) must NOT undo the established `closed` outcome and must NOT silently delete the reservation — the entire release transaction rolls back, the reservation remains held in `closed` state, and the release is retryable once valid proof and authenticated close evidence exist. The established `closed` outcome remains durable across release retries; only the guarded release transaction (delete + proof consumption + audit write) is atomic and rolls back as a unit.

**Failure during release retains the reservation:** If the guarded release transaction fails at any point, the entire transaction rolls back, the reservation remains held in its current state, and no unsafe state advancement occurs; a reservation held in `closed` stays in `closed` and is not deleted.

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
        CHECK(consumption_state IN ('pending', 'consumed')),
    UNIQUE(proof_id),
    CHECK(
        (consumption_state = 'pending' AND consumed_at IS NULL AND consumed_by_release_id IS NULL)
        OR (consumption_state = 'consumed' AND consumed_at IS NOT NULL AND consumed_by_release_id IS NOT NULL)
    )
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
| `consumption_state` | Proof lifecycle state: `pending` or `consumed`. No `rolled_back` persisted state exists — a state written inside a transaction that rolls back cannot survive that rollback. Failed-attempt audit evidence, if required, is written in a separate transaction after the failed transaction has rolled back (for example, a `RESERVATION_RELEASE_REJECTED_*` audit event), never as a durable `rolled_back` proof row. |

**Proof lifecycle and permitted states:**

1. `pending` — proof created and stored, not yet consumed
2. `consumed` — proof consumed by a successful guarded release; `consumed_at` and `consumed_by_release_id` set, and the database-level consistency CHECK requires both to be non-NULL

**How proof ownership is bound to the intent:** `evidence_proofs.intent_id` references `order_intents(intent_id)`, the durable intent record that outlives the reservation. The proof is owned by the intent, not by any particular reservation row, so reservation deletion cannot orphan or invalidate the proof.

### F. Atomic guarded-release operation and proof consumption

**Atomic guarded-release transaction sequence [DESIGN]:**

1. `BEGIN IMMEDIATE` — acquire the write lock, serializing concurrent release attempts on the same database.
2. Verify the intended reservation, proof, intent, and release relationships:
   - Reservation exists for `intent_id` and is in `closed` state (else reject `reservation_not_closed`).
   - Proof exists for `intent_id`/`proof_id` in `evidence_proofs` (FK → `order_intents(intent_id)` binds the proof to the durable intent).
   - The release request's `intent_id` matches the reservation's `intent_id` and the proof's `intent_id` (intended release/intent relationship validated).
   - Revalidate finality: no new broker evidence has arrived that would change the close determination; fail closed if evidence is stale or contradictory.
3. Perform the guarded proof-consumption update:
   `UPDATE evidence_proofs SET consumption_state = 'consumed', consumed_at = <durable_timestamp>, consumed_by_release_id = <release_id> WHERE intent_id = ? AND proof_id = ? AND consumption_state = 'pending' AND consumed_at IS NULL`
4. Check the affected-row count of the update (`changes()`).
5. Require exactly one row to have been consumed. If the count is not exactly one, the guard failed (proof already consumed, already in a terminal consumption state, or `consumed_at` already set) — roll back the complete transaction, preserve the pending proof and reservation state, and reject the replay.
6. Perform the guarded reservation deletion:
   `DELETE FROM position_reservations WHERE intent_id = ? AND state = 'closed'`
7. Check the affected-row count of the deletion (`changes()`).
8. Require exactly one reservation to have been deleted. If the count is not exactly one (for example, the reservation was already deleted by an earlier successful release), roll back the complete transaction — which also undoes the proof consumption from step 3 — preserve state, and reject the replay.
9. Write the audit event `RESERVATION_RELEASED_VERIFIED` (evidence reference, verdict, reasons), then `COMMIT` — reservation deletion, proof consumption, and audit write become durable together, or not at all.

**Concurrency and replay:** `BEGIN IMMEDIATE` serializes concurrent release attempts; a second attempt blocks on the write lock, then either sees `consumption_state != 'pending'` / `consumed_at IS NOT NULL` (guard at step 3–5 fails → rejected `proof_already_consumed`) or finds the reservation already deleted (step 6–8 count is zero → rolled back, rejected). No proof is ever partially consumed and no reservation is partially deleted: every guard failure or affected-row count different from exactly one rolls back the complete transaction.

**Replay prevention:** A replay attempt (second release call for the same intent/proof) is rejected because `consumption_state = 'pending' AND consumed_at IS NULL` fails — the proof is already `consumed` (first release succeeded) or the reservation is already gone (zero rows deleted). Either way the replay is safely rejected with `False` and no durable state change.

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

SQLite does **not** support `EXCEPT ALL`. Duplicate-aware equivalence checks use grouped full-row signatures with multiplicity (`GROUP BY` all columns plus `COUNT(*)`), compared in both directions with `EXCEPT` — detailed in §7.A.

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

### Pre-migration schema inspection [DESIGN]

Before any table replacement, the following must be inspected against the actual live schema. SQLite-compatible catalog queries:

**Foreign keys referencing `position_reservations` (as parent):**
Execute `PRAGMA foreign_key_list('tablename')` for every v8 table (`daily_risk_state`, `order_intents`, `trades`, `trade_features`, `broker_audit_log`, `processed_deals`, `executed_trades`, `logical_trade_outcomes`) and inspect each result. Any row whose `table` column is `position_reservations` is a dependent foreign key that must be accounted for before the table rebuild. None are known to exist `[NOT VERIFIED]` — this must be confirmed before execution.

**Foreign keys declared by `position_reservations`:**
`PRAGMA foreign_key_list('position_reservations')` — at v8 this table declares no foreign keys `[NOT VERIFIED]` — must be confirmed before execution.

**Triggers attached to the table:**
```sql
SELECT name, tbl_name, sql FROM sqlite_schema
WHERE type = 'trigger' AND tbl_name = 'position_reservations';
```
- **Case 1 — No triggers exist:** If the query returns no rows, explicitly record that no table-specific triggers need recreation for that verified schema instance. This condition must be confirmed by executing the query before migration; it must not be assumed.
- **Case 2 — One or more triggers exist:** Capture the exact original SQL definition (name, tbl_name, sql) before any table drop. Do not blindly replay a statement that references the old table name. For each captured trigger: identify the trigger name, the associated table, and the full SQL definition; determine whether the SQL remains valid after table replacement; provide a corrected replacement definition if necessary; verify the recreated trigger after migration. If a trigger cannot be safely preserved or its definition cannot be established, abort the migration.

**Indexes attached to the table:**
`PRAGMA index_list('position_reservations')` — distinguish explicit application-created indexes from SQLite constraint-implied autoindexes (PRIMARY KEY / UNIQUE). Constraint-implied indexes are recreated by the table DDL and do not need separate `CREATE INDEX` statements; do not invent application-created index SQL for SQLite-generated autoindexes.

**Views and other dependent objects:**
Inspect `sqlite_schema` for any view or other object that references `position_reservations`; if any dependent object exists that is not accounted for, abort the migration.

The migration must not proceed when an unaccounted dependency exists. Unknown dependencies are a fail-closed abort condition.

### Duplicate-aware full-row equivalence check (SQLite-compatible)

`EXCEPT ALL` is not supported in SQLite and is not used. Equal row counts and matching NULL counts are insufficient to prove equivalent table contents. The proposed method compares grouped full-row signatures with multiplicity in both directions, including storage class (`typeof(column)`) where storage-class preservation matters:

**v8 → v9 carried-over columns** (`slot`, `intent_id`, `asset`, `direction`, `request_fingerprint`, `broker_trade_date`, `created_broker_ts`, `expires_broker_ts`, `state`):

```sql
-- Signatures from the old table
SELECT slot, typeof(slot),
       intent_id, typeof(intent_id),
       asset, typeof(asset),
       direction, typeof(direction),
       request_fingerprint, typeof(request_fingerprint),
       broker_trade_date, typeof(broker_trade_date),
       created_broker_ts, typeof(created_broker_ts),
       expires_broker_ts, typeof(expires_broker_ts),
       state, typeof(state),
       COUNT(*) AS multiplicity
FROM position_reservations
GROUP BY slot, typeof(slot),
         intent_id, typeof(intent_id),
         asset, typeof(asset),
         direction, typeof(direction),
         request_fingerprint, typeof(request_fingerprint),
         broker_trade_date, typeof(broker_trade_date),
         created_broker_ts, typeof(created_broker_ts),
         expires_broker_ts, typeof(expires_broker_ts),
         state, typeof(state)
EXCEPT
-- Signatures from the new table
SELECT slot, typeof(slot),
       intent_id, typeof(intent_id),
       asset, typeof(asset),
       direction, typeof(direction),
       request_fingerprint, typeof(request_fingerprint),
       broker_trade_date, typeof(broker_trade_date),
       created_broker_ts, typeof(created_broker_ts),
       expires_broker_ts, typeof(expires_broker_ts),
       state, typeof(state),
       COUNT(*) AS multiplicity
FROM position_reservations_v9
GROUP BY slot, typeof(slot),
         intent_id, typeof(intent_id),
         asset, typeof(asset),
         direction, typeof(direction),
         request_fingerprint, typeof(request_fingerprint),
         broker_trade_date, typeof(broker_trade_date),
         created_broker_ts, typeof(created_broker_ts),
         expires_broker_ts, typeof(expires_broker_ts),
         state, typeof(state);

-- Reverse direction: signatures in the new table not in the old table
SELECT slot, typeof(slot),
       intent_id, typeof(intent_id),
       asset, typeof(asset),
       direction, typeof(direction),
       request_fingerprint, typeof(request_fingerprint),
       broker_trade_date, typeof(broker_trade_date),
       created_broker_ts, typeof(created_broker_ts),
       expires_broker_ts, typeof(expires_broker_ts),
       state, typeof(state),
       COUNT(*) AS multiplicity
FROM position_reservations_v9
GROUP BY slot, typeof(slot),
         intent_id, typeof(intent_id),
         asset, typeof(asset),
         direction, typeof(direction),
         request_fingerprint, typeof(request_fingerprint),
         broker_trade_date, typeof(broker_trade_date),
         created_broker_ts, typeof(created_broker_ts),
         expires_broker_ts, typeof(expires_broker_ts),
         state, typeof(state)
EXCEPT
SELECT slot, typeof(slot),
       intent_id, typeof(intent_id),
       asset, typeof(asset),
       direction, typeof(direction),
       request_fingerprint, typeof(request_fingerprint),
       broker_trade_date, typeof(broker_trade_date),
       created_broker_ts, typeof(created_broker_ts),
       expires_broker_ts, typeof(expires_broker_ts),
       state, typeof(state),
       COUNT(*) AS multiplicity
FROM position_reservations
GROUP BY slot, typeof(slot),
         intent_id, typeof(intent_id),
         asset, typeof(asset),
         direction, typeof(direction),
         request_fingerprint, typeof(request_fingerprint),
         broker_trade_date, typeof(broker_trade_date),
         created_broker_ts, typeof(created_broker_ts),
         expires_broker_ts, typeof(expires_broker_ts),
         state, typeof(state);
```

**v9 → v10 carried-over columns** (all v9 columns: the v8 set plus `broker_ticket`, `broker_deal`, `broker_position`, `correlation_comment`, `submission_attempted_ts`, `outcome_source`): same pattern, comparing `position_reservations` (v9) against `position_reservations_v10`, including `typeof(...)` for every carried-over column.

Both directional comparisons must return zero rows. Why this proves equivalence:

- **Missing rows:** a row in the old table produces a signature absent from the new table → caught by the first query.
- **Additional rows:** a row in the new table produces a signature absent from the old table → caught by the second query.
- **Duplicate multiplicity differences:** `COUNT(*)` is part of the compared signature → caught in both directions.
- **Changed values:** every carried-over column and its `typeof` storage class is part of the grouped signature → any value or storage-class change changes the signature → caught.
- **NULL versus non-NULL:** SQLite `GROUP BY` groups NULLs together → a NULL versus non-NULL produces different signatures → caught.
- **Changed keys:** key columns (`slot`, `intent_id`) are included → caught.
- **Storage-class changes:** `typeof(column)` is included for every carried-over column → INTEGER vs REAL differences are detected where storage-class preservation matters.

Limitation: SQLite type affinity may coerce values on insert (e.g., `'5'` stored as TEXT vs `5` stored as INTEGER); the `typeof` comparison detects storage-class differences after insert. Row counts (`SELECT COUNT(*)`) are a quick pre-check only and never replace the two-direction grouped comparison.

### Indexes and triggers [DESIGN]

No indexes or triggers are defined on `position_reservations` at v8 beyond those implied by constraints; this must be confirmed pre-migration via the `sqlite_schema` trigger inspection query above and `PRAGMA index_list`. Migration-created objects:

**Indexes (constraint-implied, created by table DDL):**
- `position_reservations` (`slot` PK via `CHECK(slot=1)` rowid alias, `intent_id` UNIQUE) — created by the v9 step 2 and v10 step 2 `CREATE TABLE` statements; no separate `CREATE INDEX` statement is required. Verified post-migration with `PRAGMA index_list('position_reservations')` and `SELECT name, tbl_name, sql FROM sqlite_schema WHERE type IN ('table','index') AND tbl_name = 'position_reservations';` — the PK/unique origin must match the DDL above.
- `evidence_proofs` (`proof_id` PRIMARY KEY, `UNIQUE(proof_id)`) — created by the v10 step 4 `CREATE TABLE` statement. Verified post-migration with `PRAGMA index_list('evidence_proofs')`.

**Triggers:** handled by Case 1 / Case 2 in the pre-migration inspection above.
- If no triggers exist at v8 (confirmed by the `sqlite_schema` query), record that no `position_reservations` triggers need recreation for that verified schema instance.
- If triggers exist, capture their exact SQL before any table drop, re-create them after the rename (corrected if the old table reference is stale), and verify post-migration that the recreated definitions match. Any mismatch aborts the migration.
- `broker_audit_no_update` and `broker_audit_no_delete` on `broker_audit_log` (v6) are unaffected by the migration — `broker_audit_log` is not rebuilt — and are verified via the same `sqlite_schema` query with `tbl_name = 'broker_audit_log'`.

Do not invent explicit index SQL for SQLite-generated autoindexes; identify constraint-implied indexes as constraint-implied rather than pretending they have separate application-created `CREATE INDEX` statements.

### v8 → v9 (broker correlation columns) [DESIGN]

**Preconditions:**
1. `PRAGMA user_version == 8` `[VERIFIED]`.
2. Database backup and integrity check (`PRAGMA integrity_check`, `PRAGMA foreign_key_check`) pass `[DESIGN]`.
3. No active transactions hold the database `[DESIGN]`.
4. Foreign keys are `ON` for the connection `[VERIFIED]`.
5. Verify no FK references `position_reservations` as parent via `PRAGMA foreign_key_list` on all tables `[NOT VERIFIED]`.
6. Run pre-migration schema inspection (FK dependencies, triggers, indexes, views) per §7 `[DESIGN]`.

**Operations:**
1. `BEGIN IMMEDIATE` `[DESIGN]` (existing `_run_migrations()` pattern verified; this specific invocation proposed).
2. Create `position_reservations_v9` with the complete v9 DDL — all v8 columns retained, plus nullable broker-correlation columns `[DESIGN]`:

```sql
CREATE TABLE position_reservations_v9 (
    slot INTEGER PRIMARY KEY CHECK(slot=1),
    intent_id TEXT NOT NULL UNIQUE,
    asset TEXT NOT NULL,
    direction TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL,
    broker_trade_date TEXT NOT NULL,
    created_broker_ts REAL NOT NULL,
    expires_broker_ts REAL NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('reserved','submitted','open')),
    broker_ticket TEXT,
    broker_deal TEXT,
    broker_position TEXT,
    correlation_comment TEXT,
    submission_attempted_ts REAL,
    outcome_source TEXT,
    CHECK(expires_broker_ts > created_broker_ts)
);
```

v9 DDL constraints: `slot` primary key (`CHECK(slot=1)`); `intent_id` NOT NULL UNIQUE; `asset`, `direction`, `request_fingerprint`, `broker_trade_date`, `created_broker_ts`, `expires_broker_ts` NOT NULL; `state` NOT NULL CHECK limited to `reserved`/`submitted`/`open` (new v10 states added only in the v10 rebuild); `CHECK(expires_broker_ts > created_broker_ts)`; all new v9 broker-correlation columns nullable with implicit DEFAULT NULL.

3. Explicit data copy — no `SELECT *`; explicit destination and source column lists; only original v8 columns mapped from the old table; new broker-correlation columns are not in the copy list and initialize to NULL per their defaults:

```sql
INSERT INTO position_reservations_v9 (
    slot, intent_id, asset, direction, request_fingerprint, broker_trade_date,
    created_broker_ts, expires_broker_ts, state
)
SELECT
    slot, intent_id, asset, direction, request_fingerprint, broker_trade_date,
    created_broker_ts, expires_broker_ts, state
FROM position_reservations;
```

4. Row-count verification: `SELECT COUNT(*)` from old and new tables must match `[DESIGN]`.
5. Data-equivalence verification: storage-class-aware duplicate-aware grouped `EXCEPT` check (§7.A) on all carried-over v8 columns → zero rows in both directions `[DESIGN]` (complete check, not sampled spot checks).
6. Verify no records omitted or duplicated: equivalence result zero rows plus matching row counts `[DESIGN]`.
7. Verify dependent foreign-key relationships remain valid: `PRAGMA foreign_key_check` after the copy `[DESIGN]`.
8. Drop old `position_reservations` `[DESIGN]`.
9. Rename `position_reservations_v9` → `position_reservations` `[DESIGN]` — this installs the v9 schema under the application's expected table name.
10. Recreate constraint-implied indexes (created by the v9 table DDL; verified via `PRAGMA index_list` and `sqlite_schema`) `[DESIGN]`.
11. Recreate triggers per Case 1 / Case 2 (§7 pre-migration inspection; verified via `sqlite_schema`; any mismatch aborts) `[DESIGN]`.
12. Verify final table definition (`PRAGMA table_info('position_reservations')`, `sqlite_schema`) `[DESIGN]`.
13. `PRAGMA integrity_check` `[DESIGN]`.
14. `PRAGMA foreign_key_check` `[DESIGN]`.
15. Verify index and trigger definitions match expectations `[DESIGN]`.
16. `PRAGMA user_version = 9` `[DESIGN]` — only after all validation checks pass.
17. `COMMIT` `[DESIGN]` — only after all mandatory checks pass.
18. Any failure → roll back the complete migration transaction; the database remains at the pre-migration version `[DESIGN]`.

**Postconditions:**
- Existing `reserved`, `submitted`, `open` records preserved with NULL new columns `[DESIGN]`.
- Existing intent references preserved `[DESIGN]`.
- Audit events associated with existing reservations preserved (audit table unchanged) `[DESIGN]`.
- CHECK constraint still only allows `reserved`/`submitted`/`open` in v9; new states added in v10 `[DESIGN]`.

Failure handling: any failure (validation mismatch, copy error, equivalence check non-empty, FK violation, integrity check failure, index/trigger definition mismatch, lock acquisition failure) rolls back DDL, data copy, and version bump together `[DESIGN]`. Interrupted-migration recovery: on next startup, `PRAGMA user_version != expected` → fail closed, migration required `[VERIFIED]` (existing pattern). Idempotency: migration checks current version before applying; re-running after success is a no-op `[DESIGN]`.

### v9 → v10 (new states + evidence_proofs table) [DESIGN]

**Preconditions:**
1. `PRAGMA user_version == 9` `[DESIGN]`.
2. Backup and integrity checks pass `[DESIGN]`.
3. Run pre-migration schema inspection (FK dependencies, triggers, indexes, views) per §7 `[DESIGN]`.

**Operations:**
1. `BEGIN IMMEDIATE` `[DESIGN]`.
2. Create `position_reservations_v10` with the complete v10 DDL — all v9 columns retained, extended `state` CHECK covering all 13 lifecycle states, plus reservation completion fields `closed_broker_trade_date`, `closed_broker_ts`, `remaining_exposure` `[DESIGN]`:

```sql
CREATE TABLE position_reservations_v10 (
    slot INTEGER PRIMARY KEY CHECK(slot=1),
    intent_id TEXT NOT NULL UNIQUE,
    asset TEXT NOT NULL,
    direction TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL,
    broker_trade_date TEXT NOT NULL,
    created_broker_ts REAL NOT NULL,
    expires_broker_ts REAL NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('reserved','submitted','submission_unknown','partially_filled','open','rejected','expired','cancel_requested','cancelled','partially_closed','closed','reconciliation_pending','reconciliation_failed')),
    broker_ticket TEXT,
    broker_deal TEXT,
    broker_position TEXT,
    correlation_comment TEXT,
    submission_attempted_ts REAL,
    outcome_source TEXT,
    closed_broker_trade_date TEXT,
    closed_broker_ts REAL,
    remaining_exposure REAL CHECK(remaining_exposure IS NULL OR remaining_exposure >= 0),
    CHECK(expires_broker_ts > created_broker_ts)
);
```

v10 DDL constraints: `slot` primary key (`CHECK(slot=1)`); `intent_id` NOT NULL UNIQUE; `asset`, `direction`, `request_fingerprint`, `broker_trade_date`, `created_broker_ts`, `expires_broker_ts` NOT NULL; `state` NOT NULL with CHECK covering all 13 states (`reserved`, `submitted`, `submission_unknown`, `partially_filled`, `open`, `rejected`, `expired`, `cancel_requested`, `cancelled`, `partially_closed`, `closed`, `reconciliation_pending`, `reconciliation_failed`); `CHECK(expires_broker_ts > created_broker_ts)`; `closed_broker_trade_date`, `closed_broker_ts`, `remaining_exposure` completion fields (`remaining_exposure` nullable, `CHECK(remaining_exposure IS NULL OR remaining_exposure >= 0)`, no default that asserts zero exposure; `closed_broker_trade_date`/`closed_broker_ts` nullable); new broker-correlation columns nullable with implicit DEFAULT NULL. Existing `reserved`/`submitted`/`open` records remain valid under the extended CHECK.

3. Explicit data copy — no `SELECT *`; explicit destination and source column lists; every v9 column preserved; new closure fields are not in the copy list and initialize to NULL (`closed_broker_trade_date` NULL, `closed_broker_ts` NULL, `remaining_exposure` NULL — no default asserts zero exposure); existing rows retain their original lifecycle state; no reservation is marked `closed` during migration and no synthetic broker closure evidence is created:

```sql
INSERT INTO position_reservations_v10 (
    slot, intent_id, asset, direction, request_fingerprint, broker_trade_date,
    created_broker_ts, expires_broker_ts, state,
    broker_ticket, broker_deal, broker_position, correlation_comment,
    submission_attempted_ts, outcome_source
)
SELECT
    slot, intent_id, asset, direction, request_fingerprint, broker_trade_date,
    created_broker_ts, expires_broker_ts, state,
    broker_ticket, broker_deal, broker_position, correlation_comment,
    submission_attempted_ts, outcome_source
FROM position_reservations;
```

4. Add `evidence_proofs` table (referencing `order_intents(intent_id)`, per R9-R4-F02) — complete DDL:

```sql
CREATE TABLE evidence_proofs (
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
        CHECK(consumption_state IN ('pending', 'consumed')),
    UNIQUE(proof_id),
    CHECK(
        (consumption_state = 'pending' AND consumed_at IS NULL AND consumed_by_release_id IS NULL)
        OR (consumption_state = 'consumed' AND consumed_at IS NOT NULL AND consumed_by_release_id IS NOT NULL)
    )
);
```

evidence_proofs constraints: `proof_id` PRIMARY KEY (UNIQUE); `intent_id` NOT NULL FK → `order_intents(intent_id)` (durable identity that outlives the reservation, permitting reservation deletion without FK violation); `created_ts` NOT NULL; `broker_ts`, `snapshot_hash`, `verified_at`, `verdict`, `hmac`, `consumed_at`, `consumed_by_release_id` nullable; `consumption_state` NOT NULL DEFAULT 'pending' with CHECK limited to `pending`/`consumed` (no `rolled_back` persisted state); cross-field CHECK requiring `consumed_at` and `consumed_by_release_id` to be both NULL (`pending`) or both non-NULL (`consumed`) `[DESIGN]`.

5. Row-count verification: `SELECT COUNT(*)` from old and new tables must match `[DESIGN]`.
6. Data-equivalence verification: storage-class-aware duplicate-aware grouped `EXCEPT` check (§7.A) on all carried-over v9 columns → zero rows in both directions `[DESIGN]` (complete check, not sampled spot checks).
7. Post-copy null validation: `SELECT COUNT(*) FROM position_reservations_v10 WHERE remaining_exposure IS NOT NULL` must return 0 — proving every copied row received `NULL` for `remaining_exposure` because no authoritative source was used to establish a value `[DESIGN]`.
8. Verify no records omitted or duplicated: equivalence result zero rows plus matching row counts `[DESIGN]`.
9. Verify dependent foreign-key relationships remain valid: `PRAGMA foreign_key_check` after the copy `[DESIGN]`.
10. Drop old `position_reservations` `[DESIGN]`.
11. Rename `position_reservations_v10` → `position_reservations` `[DESIGN]` — this installs the v10 schema under the application's expected table name.
12. Recreate constraint-implied indexes (created by the v10 table DDL; verified via `PRAGMA index_list` and `sqlite_schema`) `[DESIGN]`.
13. Recreate triggers per Case 1 / Case 2 (§7 pre-migration inspection; verified via `sqlite_schema`; any mismatch aborts) `[DESIGN]`.
14. Verify final table definition (`PRAGMA table_info('position_reservations')`, `sqlite_schema`) `[DESIGN]`.
15. `PRAGMA integrity_check` `[DESIGN]`.
16. `PRAGMA foreign_key_check` `[DESIGN]`.
17. Verify index and trigger definitions match expectations `[DESIGN]`.
18. `PRAGMA user_version = 10` `[DESIGN]` — only after all validation checks pass.
19. `COMMIT` `[DESIGN]` — only after all mandatory checks pass.
20. Any failure → roll back the complete migration transaction; the database remains at the pre-migration version `[DESIGN]`.

**Postconditions:**
- Existing `reserved`/`submitted`/`open` records remain valid under extended CHECK `[DESIGN]`.
- `evidence_proofs` table empty initially `[DESIGN]`.
- Audit-chain continuity: `broker_audit_log` unchanged; chain continues across migration `[DESIGN]`.

### New-field validation [DESIGN]

**v9 rebuild:** verify newly introduced broker-correlation fields (`broker_ticket`, `broker_deal`, `broker_position`, `correlation_comment`, `submission_attempted_ts`, `outcome_source`) have the expected initial value NULL for every copied row.

**v10 rebuild:** verify the initial values of `closed_broker_trade_date` (NULL), `closed_broker_ts` (NULL), and `remaining_exposure` (NULL) for every copied row.

Do not create false closure timestamps. Do not generate synthetic broker evidence. Do not set `closed` for existing records merely because a field is introduced. Do not claim that an existing reservation is safe to release based on migration defaults.

### Exposure field meaning and authority [DESIGN]

The `remaining_exposure` field is a stored exposure measurement, not proof that a broker position exists or does not exist. Its unit and interpretation must be explicitly tied to the broker's authoritative volume representation before implementation.

**Field value definitions:**
- `NULL` — exposure not authoritatively established. The exposure state is unknown; no reconciliation has confirmed presence or absence of exposure.
- Numeric zero — authoritative reconciliation has established that no remaining exposure exists. Zero is an established fact, never a default.
- Positive value — measured residual exposure remaining after reconciled fills, partial closes, and netting/hedging attribution.
- Negative values — prohibited by the `CHECK(remaining_exposure IS NULL OR remaining_exposure >= 0)` constraint (v10 DDL, §7).
- The field is a stored measurement, not proof of broker-side finality.
- Canonical unit, attribution, and authoritative source remain blocked until established.

**A. NULL must never be coerced to zero.**
The following are prohibited. These examples are illustrative, not an exhaustive list:
- `COALESCE(remaining_exposure, 0)`, `IFNULL(remaining_exposure, 0)`, `NVL(remaining_exposure, 0)`, or any equivalent SQL fallback expression.
- Application-level substitutions that replace NULL with 0 before comparison, calculation, serialization, or deserialization.
- Default values, casts, compatibility adapters, or type conversions that convert NULL into numeric zero.
- Any comparison or branch that interprets NULL as affirmative evidence of zero exposure.

**B. Comparison semantics when `remaining_exposure` is NULL.**
- The exposure amount is unknown.
- Comparisons requiring a known numeric exposure must not resolve to zero.
- A NULL comparison result must not be converted into a successful zero-exposure decision.
- Unknown exposure must remain distinguishable from confirmed zero exposure throughout the lifecycle; any branch that cannot distinguish NULL from zero is prohibited.

**C. Risk calculation semantics when `remaining_exposure` is NULL.**
- Any risk calculation that requires an authoritative remaining-exposure value must fail closed.
- Do not calculate risk as though NULL were zero.
- Do not reduce reserved risk or available capacity based on an unknown exposure value.
- Do not permit new exposure merely because the stored field is NULL.
- Preserve the reservation and block any decision that requires a known exposure value.
- Do not invent a substitute volume, conversion factor, broker API, or inferred measurement to replace the missing value.

**D. Closure and release semantics when `remaining_exposure` is NULL.**
- NULL never authorizes transition to `closed`.
- NULL never authorizes reservation release or deletion.
- NULL never proves that a broker position is absent.
- Numeric zero is acceptable only after the required authoritative reconciliation (see E).
- Positive residual exposure prevents final closure.
- Missing, incomplete, stale, contradictory, or unattributable evidence remains fail-closed.

**E. Authoritative zero establishment.**
Only a successful authoritative reconciliation may establish numeric zero for `remaining_exposure`. That reconciliation must satisfy all existing requirements:
- Complete order observations.
- Complete position observations.
- Complete deal observations.
- Partial-fill and partial-close accounting.
- Netting/hedging attribution.
- Freshness and anti-replay checks.
- Broker-origin trust and evidence requirements.

No existing evidence requirement is weakened or replaced. If the authoritative source, unit, attribution, or trust root remains unavailable, the value remains `NULL` and the capability remains `[BLOCKED]`.

Deal aggregation, partial fills, partial closes, netting, hedging, and attribution ambiguity remain subject to the existing evidence and reconciliation requirements (§8, §9).

Do not invent an XM API, broker volume conversion, signing contract, or broker-origin trust mechanism.

### Migration safety [DESIGN]

All operations below are proposed and `[DESIGN]`; no migration has been executed or validated against any database.

- **Pre-migration validation:** backup the database file; `PRAGMA integrity_check` and `PRAGMA foreign_key_check` must pass; confirm `PRAGMA user_version` equals the expected starting version (8 for v8→v9, 9 for v9→v10); confirm no active transactions hold the database; confirm `PRAGMA foreign_keys = ON` for the connection; verify no FK references `position_reservations` as parent via `PRAGMA foreign_key_list` on every v8 table `[NOT VERIFIED]`; capture existing `position_reservations` triggers via the `sqlite_schema` query (§7) before any table drop `[NOT VERIFIED]`.
- **Transaction boundaries:** every migration step for a version bump runs inside a single `BEGIN IMMEDIATE` transaction (existing `_run_migrations()` pattern `[VERIFIED]`, this specific invocation `[DESIGN]`); `PRAGMA user_version` bump and `COMMIT` are part of the same transaction.
- **Foreign-key enforcement and validation:** foreign keys are `ON` for the connection; `PRAGMA foreign_key_check` runs after the rebuild and before the version bump; any FK violation aborts the migration.
- **Data-copy procedure:** explicit `INSERT INTO ... SELECT ...` with explicit destination and source column lists (§7 v8→v9 step 3 and v9→v10 step 3); no `SELECT *`; new columns initialize to NULL (`remaining_exposure` remains NULL for copied rows; no default asserts zero exposure in v10).
- **Full row-equivalence verification:** row counts must match; the two-direction storage-class-aware grouped `EXCEPT` check (§7.A) must return zero rows on all carried-over columns — complete check, never sampled spot checks.
- **Index and trigger recreation:** constraint-implied indexes are created by the table DDL; captured triggers are re-executed (corrected if the old table reference is stale) after the rename (§7 Case 1 / Case 2); post-migration definitions are verified by re-running the `sqlite_schema` queries and requiring exact text match.
- **Post-migration integrity checks:** `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, `PRAGMA user_version == <new version>`, and `PRAGMA index_list` verification must all pass before `COMMIT`.
- **Rollback behavior:** any failure (validation mismatch, copy error, equivalence check non-empty, FK violation, integrity check failure, index/trigger definition mismatch, lock acquisition failure) rolls back the complete transaction — DDL, data copy, and version bump — leaving the database at the pre-migration version.
- **Abort conditions:** the migration aborts (and rolls back) if any precondition fails, any equivalence or integrity check returns a mismatch, `PRAGMA foreign_key_check` reports violations, any post-migration verification fails, or any dependency/trigger/index cannot be accounted for.
- **Interrupted-migration recovery:** on next startup, `PRAGMA user_version != expected` → fail closed, migration required `[VERIFIED]` (existing pattern).
- **Idempotency:** migration checks current version before applying; re-running after success is a no-op `[DESIGN]`.
- **No execution:** no migration DDL, data copy, or version bump has been executed against any database; all v9/v10 operations remain `[DESIGN]`.

### Compatibility with existing application versions

- Read path unchanged for v8/v9 fields; new columns nullable with defaults `[DESIGN]`.
- Old code paths that do not set new columns continue to operate but cannot reach verified release without them `[DESIGN]`.
- No separate migration files in tree; migration logic lives in `app/db.py` `_run_migrations()` `[VERIFIED]`.

### Verified vs proposed distinction

- `[VERIFIED]`: database path `~/apex-1m/state/apex-1m.db`; `SCHEMA_VERSION = 8`; `PRAGMA user_version` sole version; existing `BEGIN IMMEDIATE` per version bump pattern; rollback on failure; `position_reservations` v5 DDL; no `evidence_proofs` table at v8; `order_intents.intent_id` is PRIMARY KEY.
- `[DESIGN]`: all proposed DDL for v9/v10; `evidence_proofs` table definition; FK referencing `order_intents`; all migration operations beyond version bump; trigger recreation; column additions to dependent tables; duplicate-aware storage-class-aware grouped `EXCEPT` equivalence checks (`EXCEPT ALL` unsupported and unused).
- `[NOT VERIFIED]`: no FK references `position_reservations` as parent; no `position_reservations` triggers at v8; column existence on `order_intents`, `processed_deals`, `logical_trade_outcomes`.

Where exact source definitions are unavailable, they are marked `[NOT VERIFIED]` and the required verification is: inspect `PRAGMA table_info`, `PRAGMA index_list`, `sqlite_schema` triggers, `PRAGMA foreign_key_list` for every v8 table before executing. Do not execute any migration.

---

## 8. Broker/Database Consistency and Finality Protocol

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

Revision 4.1 is the authoritative baseline unless a later authoritative register is independently verified. Revision 4.3 (`MASTER_BLOCKER_REGISTER.md`, commit `cab784cb213a55789d287deed357c72f54d633d7`) is independently verified and contains R4.3-B1 through R4.3-B26, including R4.3-B26.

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

The previous report's Revision 4.1 baseline covered R4.1-B1 through R4.1-B18 while later references named R4.3-B26 from a different register — a version confusion this revision resolves by (1) keeping Revision 4.1 as the authoritative baseline for R4.1-B5, R4.1-B6, R4.1-B17, R4.1-B18 with verbatim descriptions, and (2) providing the exact authoritative later register (Revision 4.3), source (`MASTER_BLOCKER_REGISTER.md` at `APEX-1M-Foundation-Remediated-v0.3.0/`), and commit (`cab784cb213a55789d287deed357c72f54d633d7`) proving R4.3-B26 exists.

No unqualified blocker reference remains where the version is material. All blocker references in §3, §7, §14, and throughout the document are version-qualified (`R4.1-*` or `R4.3-*`).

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
**Revision 4 baseline commit SHA:** `ac9c1aa1f68b86d1a3790718769bdc96f037f0d2`
**Revision 5 predecessor commit SHA:** `24c6bc968e216f4c5ba094157d0120236fb142d9`
**Revision 6 predecessor commit SHA:** `448f68acbff2caaa4883b8f9f26363c830ce8c71`
**Revision 7 predecessor commit SHA:** `d4cd889b17bb90f824d0899cbefa371cc71a7a5c`
**Revision 8 final commit SHA:** `d525ff3e906864250655afa9d4612684e960917c`
**Revision 9 final commit SHA:** not recorded here — a document cannot reliably contain its own final commit SHA as ordinary committed content, because adding it changes the file and therefore changes the commit hash. The final Revision 9 SHA is supplied externally after this commit is pushed to `origin/feature/xm-demo-feasibility-audit`.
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
