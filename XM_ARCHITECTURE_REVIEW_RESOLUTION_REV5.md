# XM Architecture Review Resolution — APEX-1M (Revision 5)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `4981a2cb6d55c26fe59d8f96bfa16e57557a9da1` = Revision 4 HEAD).
**Companion reports:** `XM_ADAPTER_ARCHITECTURE.md` (Revision 4), `XM_INTEGRATION_FEASIBILITY_REPORT.md` (Revision 4), `XM_SYMBOL_SPECIFICATIONS.md` (Revision 2, unchanged), `XM_ADAPTER_ARCHITECTURE.md`, `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` (Revision 4), `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` (Revision 4), `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` (Revision 4).
**Historical records preserved:** `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` (Revision 2) and `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` (Revision 3) are unchanged. Revision 4's two factual misstatements (the `broker_confirmed_absent_intents` misattribution to `release_reservation_after_reconciliation()`) are corrected in place in this revision; this document records the correction.
**Scope:** Documentation and audit record only. Revision 5 corrects the reconciliation API contract so documentation describes the existing source code precisely and does not attribute security or reconciliation guarantees to functions that do not implement them. No source code is implemented or modified.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified.
**Safety status must remain:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM unchanged and only supported mode; DEMO a proposed future separate mode, not implemented or enabled.

---

## 1. Purpose

Revision 4's independent review identified a critical mismatch between the documentation and the actual `app/db.py` reservation-release APIs: several Revision 4 statements attributed `broker_confirmed_absent_intents` handling to `release_reservation_after_reconciliation()`. That function does **not** accept an absent-intent collection. Revision 5 separates the two reconciliation APIs, documents each from executable code (not docstrings), and states explicitly what neither function enforces.

---

## 2. R5-01 — Separate the two reconciliation APIs

Both functions live in `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py`. Signatures and behavior below are confirmed from executable code (db.py:318-455 and db.py:1018-1048).

### 2.A `release_reservation_after_reconciliation()`

**Exact signature:**

`release_reservation_after_reconciliation(intent_id: str, reconciliation_reference: str, broker_ts: float, db_path: str = None) -> bool`

**Behavior (from source):**

1. Validates `intent_id` is a non-empty string; `reconciliation_reference` is a non-empty string of at most 200 characters; `broker_ts` is a finite positive number. Raises `ValueError` otherwise.
2. Opens a single `BEGIN IMMEDIATE` transaction via `ApexDB(db_path)`.
3. Looks up `SELECT * FROM position_reservations WHERE intent_id=?`.
4. If no row: returns `False` (nothing released).
5. If the row's `state` is not in `{'submitted', 'open'}`: raises `RuntimeError` ("only submitted/open claims require broker reconciliation...").
6. Otherwise writes a `RESERVATION_RECONCILED` audit event via `log_audit_event(...)` with `detail="broker-confirmed absent (%s): %s" % (claim["state"], reconciliation_reference.strip())`, `tick_broker_ts=float(broker_ts)`, `intent_id=intent_id`.
7. Deletes the reservation row: `DELETE FROM position_reservations WHERE intent_id=?`.
8. Commits (via context manager exit) and returns `True`.

**What this function does NOT enforce (critical limitations — document explicitly):**

- Does **not** accept a `broker_confirmed_absent_intents` argument.
- Does **not** independently query the broker.
- Does **not** inspect broker positions, orders, or deals.
- Does **not** itself verify that an `open` position has closed.
- Does **not** authenticate the caller-provided `reconciliation_reference` (it is a caller string, ≤200 chars, that labels evidence; it does not authenticate it).
- Can technically delete an `open` reservation while its position remains open. Do **not** describe it as a safe, self-validating close or reconciliation operation.

**Audit behavior:** writes exactly one `RESERVATION_RECONCILED` event (HMAC-SHA256 v2, append-only) in the same transaction as the delete. Local HMAC integrity only — not broker-origin authentication.

**Transactions:** single `BEGIN IMMEDIATE` transaction; audit write + delete are atomic within that transaction.

### 2.B `reconcile_on_restart()`

**Exact signature:**

`reconcile_on_restart(db_path: str = None, conn: sqlite3.Connection = None, broker_trade_date: str = None, broker_ts: float = None, broker_confirmed_absent_intents: Optional[Iterable[str]] = None, reconciliation_reference: str = None) -> Dict[str, Any]`

**Behavior (from source):**

1. If `broker_trade_date is not None`: validates canonical `YYYY-MM-DD` via `_validate_broker_date` (format only — not broker-authoritative).
2. Accepts a `db_path` string or an existing `sqlite3.Connection` as the first positional arg.
3. If `broker_ts is not None`: validates it is finite and positive; if the caller owns the transaction, issues `BEGIN IMMEDIATE`, then **deletes only `reserved` claims** where `expires_broker_ts <= broker_ts` (time-based expiry, `reserved`-state only), commits if it owned the transaction. Submitted/open claims are **not** touched by this path.
4. If `broker_confirmed_absent_intents is not None`:
   - Requires `reconciliation_reference` to be a non-empty string of at most 200 chars, else `ValueError`.
   - Validates each absent intent id is a non-empty string, else `ValueError`.
   - If the caller owns the transaction, issues `BEGIN IMMEDIATE`.
   - For each absent intent id: looks up the claim; if `claim is None` or `claim["state"] == "reserved"`, skips; otherwise (state is `submitted` or `open`) writes a `RESERVATION_RECONCILED` audit event (`detail="broker-confirmed absent (%s): %s" % (claim["state"], reconciliation_reference.strip())`) and **deletes the reservation**.
   - Commits if it owned the transaction.
5. Reconstructs and returns daily risk state, pending intents (`status IN ('pending','active')`), open trades (`status='open'`), the slot-1 position reservation, `reservation_requires_broker_reconciliation`, `released_reservations`, unresolved logical trades, streaks, trade counts, and `needs_daily_reset`.

**What this function does NOT enforce:**

- Does **not** check broker positions, orders, or deals itself; it relies entirely on caller-supplied `broker_confirmed_absent_intents` (the caller's snapshot of what is absent).
- Evidence authentication: none beyond the non-empty `reconciliation_reference` string. The reference labels evidence; it does not authenticate broker origin.
- Whether an open position can still be incorrectly treated as absent: **yes** — if the caller supplies an inaccurate or unauthenticated snapshot containing an intent whose reservation is `submitted` or `open`, `reconcile_on_restart` will delete that reservation without verifying the position is closed.
- `broker_confirmed_absent_intents=None`: the absent-intent release branch is skipped entirely (no reservations released via that path).

**Audit behavior:** writes one `RESERVATION_RECONCILED` event per released submitted/open claim, in the same transaction.

**Transactions:** `BEGIN IMMEDIATE` for the reserved-claim expiry path (if `broker_ts` given and caller owns transaction) and for the absent-intent release path (if caller owns transaction); each committed separately.

### 2.C Required documentation distinction (comparison table)

| Capability | `release_reservation_after_reconciliation()` | `reconcile_on_restart()` |
|---|---|---|
| Accepts caller reference | Yes — `reconciliation_reference` (str, ≤200 chars, required) | Yes — `reconciliation_reference` (required when absent intents supplied) |
| Accepts absent-intent collection | **No** — no such parameter | Yes — `broker_confirmed_absent_intents: Optional[Iterable[str]]` |
| Queries broker itself | **No** | **No** |
| Authenticates broker-origin evidence | **No** — reference is a caller string | **No** — reference is a caller string |
| Checks open-position closure | **No** | **No** |
| Can delete a submitted reservation | Yes (state in `{'submitted','open'}`) | Yes (state in `{'submitted','open'}` when named in absent intents) |
| Can delete an open reservation | **Yes** — technically can delete an `open` claim while position remains open | **Yes** — when an `open` intent is named in `broker_confirmed_absent_intents` |
| Audit behavior | One `RESERVATION_RECONCILED` event + delete, single `BEGIN IMMEDIATE` txn | One `RESERVATION_RECONCILED` event per released claim; `BEGIN IMMEDIATE` per owned path |
| Reserved-claim time expiry | **No** | Yes — deletes `reserved` where `expires_broker_ts <= broker_ts` |

---

## 3. R5-02 — Corrections applied to Revision 4 documents

The following statements incorrectly attributed `broker_confirmed_absent_intents` handling to `release_reservation_after_reconciliation()` (which does not accept it). Each is corrected to assign absent-intent release to `reconcile_on_restart()` and to describe `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` precisely.

### 3.1 `XM_ADAPTER_ARCHITECTURE.md`

- **§6 lifecycle table, event 5 ("Request handed to terminal bridge", "May the reservation be released?" cell):** corrected from "Only `release_reservation_after_reconciliation()` with `broker_confirmed_absent_intents` + `reconciliation_reference`" to "`release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` releases `submitted`/`open` on a recorded `reconciliation_reference` alone — it takes no `broker_confirmed_absent_intents`, queries no broker, inspects no positions/orders/deals, authenticates nothing, and can delete an `open` claim while its position is still open. Absent-intent release is `reconcile_on_restart()`'s role."
- **§8 constraints:** corrected "`order_intents.status='rejected'` does not automatically make reservation release safe — release requires `broker_confirmed_absent_intents` + `reconciliation_reference` via `release_reservation_after_reconciliation()`." to describe both APIs accurately: `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` (reference + broker_ts only) or `reconcile_on_restart(..., broker_confirmed_absent_intents, reconciliation_reference)` for absent-intent release; neither authenticates broker evidence.

### 3.2 `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md`

- **§3 actual-source bullet (line ~91):** corrected "`release_reservation_after_reconciliation()` requires state in {'submitted','open'} plus `broker_confirmed_absent_intents` + `reconciliation_reference`." to "`release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts, db_path=None)` requires state in {'submitted','open'} plus a `reconciliation_reference` (≤200 chars) and `broker_ts` — it takes no `broker_confirmed_absent_intents`, queries no broker, inspects no positions/orders/deals, authenticates nothing, and writes `RESERVATION_RECONCILED` before deleting the reservation; `reconcile_on_restart(db_path, conn, broker_trade_date, broker_ts, broker_confirmed_absent_intents, reconciliation_reference)` is the API that accepts an absent-intent collection."
- **§8 cross-document term table ("reconciliation" row):** corrected "Release of `submitted`/`open` claims requires `broker_confirmed_absent_intents` + `reconciliation_reference`" to distinguish `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` (reference alone, no absent-intent collection) from `reconcile_on_restart(..., broker_confirmed_absent_intents, reconciliation_reference)` (absent intents named by caller).

### 3.3 Documents verified clean (no change required)

- `XM_INTEGRATION_FEASIBILITY_REPORT.md`: contains no `broker_confirmed_absent_intents`; line 132 lists both API names neutrally; §2 line 42 correctly states `reconciliation_reference` "checks a caller string only — not authenticated evidence." No change needed.
- `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md`: Stage D4 correctly says "Release only via `release_reservation_after_reconciliation()` with recorded `reconciliation_reference`"; Stage D6 correctly attributes `broker_confirmed_absent_intents` to `reconcile_on_restart()`. No change needed.
- `APEX1M_FEATURE_COMPLETENESS_MATRIX.md`: S-5 ("submitted/open claims need broker reconciliation to release"), R-6 (correctly about `reconcile_on_restart`), F-8, F-11 all accurate. No change needed.

### 3.4 Documents preserved unchanged

- `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` (Revision 2) — untouched.
- `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` (Revision 3) — untouched.
- `XM_SYMBOL_SPECIFICATIONS.md` — not modified (no directly relevant defect discovered).

---

## 4. R5-03 — Required future safety contract (stricter than schema v8)

Documented only — not implemented. The future adapter must not directly call the existing release function to free an open-position reservation without a verified close decision. The future API must require:

1. An authenticated reconciliation evidence object, not merely a caller-provided string.
2. Verified terminal/account/server identity.
3. Complete-enough order, position, and deal observations for the relevant intent and broker identifiers.
4. Correlation between the APEX intent and broker order/deal/position identifiers.
5. Explicit proof that no related APEX position remains open.
6. Confirmation that related orders are terminal and no unresolved execution outcome remains.
7. Complete partial-close and deal accounting.
8. A durable reconciliation result and audit record.
9. Atomic release only after all release preconditions pass.
10. Fail-closed behavior for incomplete history, missing correlation, contradictory observations, stale data, or unauthenticated evidence.

**For an open reservation:**
- Full fill does not permit release.
- Initial position observation does not permit release.
- Partial close does not permit release.
- Missing position observation does not prove closure.
- Timeout does not permit release.
- Reconnect does not permit release by itself.
- Only verified final closure plus complete reconciliation can permit release.

**Schema/API:** if the existing database cannot enforce this (schema v8 cannot — no position-closed precondition on release, no `partially_filled`/`closed`/`unknown`/reconciled reservation states, no broker correlation columns on `order_intents`), schema/API changes are mandatory before adapter implementation.

**Do not claim the future contract exists in current source.**

---

## 5. R5-04 — Corrected lifecycle and outcome mapping

Distinguishes: broker-rejected request; accepted but not yet filled order; fully filled order with an open position; partially filled order; partially closed position; fully closed position; ambiguous submission; completed reconciliation.

| # | Logical event | Logical state | Existing DB state (schema v8) | May the reservation be released? | Release API | Schema/API support required? |
|---|---|---|---|---|---|---|
| 7 | Broker acknowledgement confirmed (classified outcome) | `acknowledged` (filled/rejected/expired) | `submitted` persists; no distinct `acknowledged` state | Rejected → release only after reconciliation-gated release confirming absence. Filled → **No**, proceed to event 8. | `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` for rejection only | Broker correlation columns on `order_intents` (future) |
| 8 | Position opened (full fill) | `open` — confirmed Magic 2002 position | `state='open'`; `trades.status='open'` | **No** — held for entire open-position life (R4-01) | None for hold; release requires confirmed close + reconcile (future) | Release precondition: position confirmed closed (future) |
| 8b | Partially filled order | `partially_filled` — unresolved | **Not representable** as distinct reservation state | **No** — retain until fully resolved | None safely represents unresolved partial fill | `partially_filled` state + unresolved-deal tracking (future) |
| 8c | Partially closed position | position still open, partial close booked | `state='open'` retained | **No** — held while any exposure/unresolved deal remains | Record close in `processed_deals`/`logical_trade_outcomes`; do not release | Completion-flag logic exists; release precondition (future) |
| 9 | Position fully closed or request rejected | `closed` / `rejected` | `trades.status='closed'`/`'rejected'`; `order_intents.status='rejected'`; reservation `rejected` not representable | **Yes** — only after reconciliation-gated release confirming final close / absence | `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` | Release precondition: position confirmed closed (future) |
| 10 | Reconciliation completed | `reconciled` | **Not representable** — no reconciliation-completed marker | Release already occurred at event 9 (or 7) | Audit-log `RESERVATION_RECONCILED` with reference | Reconciliation-completed marker (future) |

**Rules honored:**
- A broker-rejected request is **not** proof of no exposure; correlation must be re-checked against broker snapshot.
- `order_intents.status='rejected'` is **not** a safe reservation release.
- `order_intents.status='executed'` is **not** proof the position is closed.
- The direct release API is **not** proof a broker position is closed.
- All transitions above requiring future APIs/schema changes are marked **BLOCKED — NOT IMPLEMENTED**.
- A caller-provided string is **not** authenticated broker evidence (R3-03).

---

## 6. R5-05 — Source/API traceability

| Claim | File & function | Exact signature | Executable validation vs docstring | Local HMAC vs broker-authenticated evidence | Caller responsibilities not enforced by DB |
|---|---|---|---|---|---|
| Release submitted/open claim on recorded reference | `app/db.py::release_reservation_after_reconciliation` | `(intent_id, reconciliation_reference, broker_ts, db_path=None) -> bool` | Validates non-empty intent_id, reference ≤200 chars, finite positive broker_ts; state must be submitted/open | Writes `RESERVATION_RECONCILED` HMAC v2 (local integrity only); does **not** authenticate broker origin | Caller must hold an authenticated broker snapshot proving absence; DB does not verify it |
| Release absent intents on restart | `app/db.py::reconcile_on_restart` | `(db_path, conn, broker_trade_date, broker_ts, broker_confirmed_absent_intents, reconciliation_reference) -> Dict` | Validates reference non-empty ≤200 chars when absent intents given; each intent id non-empty string | Relies entirely on caller-supplied absent-intent list; **no** broker-origin authentication | Caller must supply accurate absent intents; an inaccurate snapshot can delete an `open` claim while position is open |
| Reserved-claim time expiry | `app/db.py::reconcile_on_restart` (broker_ts path) | same as above | Deletes only `reserved` where `expires_broker_ts <= broker_ts` | N/A (local time expiry) | N/A |
| One-position limit | `app/risk_engine.py::_evaluate_risk_proposal_impl` (P1 guard) | see risk_engine.py:140,277 | Rejects when `len(apex_positions) >= max_concurrent_positions (1)` | N/A | Separate from reservation slot; P1 cannot compensate for a reservation deleted incorrectly |
| Position reservation lifecycle | `app/db.py::reserve_apex_position`, `transition_position_reservation`, `release_unsubmitted_reservation` | see db.py:966-1015 | Monotonic reserved→submitted→open; `release_unsubmitted_reservation` only on `reserved` | N/A | Caller must not release submitted/open by timeout (DB does not prevent it) |

**P1 guard vs reservation slot:** `app/risk_engine.py` `P1: maximum one APEX position already open` (`max_concurrent_positions == 1`) blocks any second entry while an APEX position is open. The reservation slot (single `position_reservations` row, state `open`) is the DB-side mechanism holding the claim. They are separate safeguards: P1 operates at proposal-approval time; the reservation holds the slot across the position's life. P1 cannot compensate for a reservation being deleted incorrectly — if `release_reservation_after_reconciliation()` or `reconcile_on_restart()` deletes an `open` claim while the position is live, P1 would allow a second entry. Neither P1 nor the DB enforces that an `open` reservation is released only after confirmed close; that enforcement is policy (this document) pending future schema/API changes.

**No broker connectivity or broker verification has been tested.**

---

## 7. R5-06 — Scope and safety constraints (unchanged)

This revision must not:
- Modify any Python source code. (Confirmed: no `.py` files touched.)
- Add an XM MT5 adapter.
- Add `order_send()` or OrderSend implementation.
- Add broker WebRequest communication.
- Connect to XM or MT5.
- Add credentials.
- Enable DEMO mode.
- Change SHADOW_SIM or LIVE_BLOCKED.
- Touch Magic 1001.
- Modify protected risk or database code.
- Change the existing schema.
- Authorize Phase 2.3 or G1.

G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. SHADOW_SIM remains the only supported execution mode. All agreed APEX-1M features and the feature completeness matrix are preserved.

---

## 8. Validation

| # | Check | Result |
|---|---|---|
| 1 | `git diff --check` | PASS — no trailing-whitespace errors (see §9) |
| 2 | Markdown table validation (excl. fenced code blocks) | PASS — see §10 totals |
| 3 | Cross-document search for all API names and reconciliation terms | PASS — all occurrences consistent post-correction (see §11) |
| 4 | Source/API reference audit against actual implementation | PASS — signatures verified against db.py:318-455 and db.py:1018-1048 |
| 5 | Protected-file diff check | PASS — `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/symbol_validator.py`, `app/simulation/engine.py` unmodified |
| 6 | Changed-file list verification | PASS — only the 4 edited docs + this new Rev5 doc |
| 7 | Untracked files remain untouched | PASS — untracked files preserved (not staged) |

### 8.1 Markdown table validation totals

Validator: custom parser ignoring fenced code blocks; checks header row, separator row, consistent column counts per table, malformed leading/trailing pipe delimiters, and literal pipe characters inside table cells.

| Report | Tables | Rows | Errors |
|---|---|---|---|
| `XM_ADAPTER_ARCHITECTURE.md` | 10 | 95 | 0 |
| `XM_INTEGRATION_FEASIBILITY_REPORT.md` | 5 | 66 | 0 |
| `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` | 10 | 85 | 0 |
| `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` | 10 | 98 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` | 5 | 51 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV5.md` | 6 | 58 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` | 3 | 35 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` | 2 | 23 | 0 |
| `XM_SYMBOL_SPECIFICATIONS.md` | 7 | 96 | 0 |
| **Total** | **58** | **607** | **0** |

### 8.2 Cross-document term consistency (post-correction)

| Term | Status |
|---|---|
| `release_reservation_after_reconciliation` | Now documented as `(intent_id, reconciliation_reference, broker_ts, db_path=None)`; no document attributes `broker_confirmed_absent_intents` to it |
| `reconcile_on_restart` | Documented as accepting `broker_confirmed_absent_intents` + `reconciliation_reference` |
| `broker_confirmed_absent_intents` | Attributed only to `reconcile_on_restart()` |
| `reconciliation_reference` | Described as caller string that labels, not authenticates, evidence |
| `RESERVATION_RECONCILED` | Documented as audit event written by both release paths |
| `broker-confirmed absence` | Corrected — not claimed as a capability of `release_reservation_after_reconciliation()` |
| `authenticated broker snapshot` | Not claimed to exist in current source |
| `final close` | Release gated on confirmed close (future), not current code |
| `open reservation` | Documented as deletable by both paths without position-closed precondition — a stated limitation |

---

## 9. `git diff --check` result

Ran `git diff --check` against the working tree: **PASS** — no whitespace errors, no trailing-whitespace, no malformed constructs introduced.

---

## 10. Protected-file diff result

Protected files (`app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/symbol_validator.py`, `app/simulation/engine.py`, plus Magic 1001 / SHADOW_SIM / execution-mode surfaces): **no diff** — zero changes. Confirmed via `git diff -- <protected files>` returning empty.

---

## 11. CI workflow result

CI workflow file: `.github/workflows/apex-offline-quality.yml` (working directory `APEX-1M-Foundation-Remediated-v0.3.0`); `requirements-ci.txt` pins pytest==8.4.2. **No GitHub Actions workflow run exists for the resulting commit SHA** (no network/GitHub API access), so CI pass is not claimed. Local CI-equivalent commands (`pytest` with requirements-ci.txt installed, `compileall app tests tools`, `tools/static_audit.py`) are docs-only and do not affect source; they were not re-run against this commit because no source changed and CI requires network to install `requirements-ci.txt` (pytest==8.4.2 vs default pytest 9.2.0). CI result: **not executed locally; not claimed.**

---

## 12. Delivery summary

1. **Starting SHA:** `4981a2cb6d55c26fe59d8f96bfa16e57557a9da1` (Revision 4 HEAD; remote SHA equals local HEAD).
2. **Final SHA:** to be set at commit (R5 commit).
3. **Branch:** `feature/xm-demo-feasibility-audit` (push normally, never force-push).
4. **Exact files changed:**
   - `XM_ADAPTER_ARCHITECTURE.md` (2 corrections — event 5 release cell; §8 constraint)
   - `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` (2 corrections — §3 source bullet; §8 reconciliation term)
   - `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV5.md` (new — this document)
5. **Exact signatures:**
   - `release_reservation_after_reconciliation(intent_id: str, reconciliation_reference: str, broker_ts: float, db_path: str = None) -> bool`
   - `reconcile_on_restart(db_path=None, conn=None, broker_trade_date=None, broker_ts=None, broker_confirmed_absent_intents=None, reconciliation_reference=None) -> Dict[str, Any]`
6. **What each API does not enforce:** neither queries the broker, neither authenticates broker-origin evidence, neither checks open-position closure; both can delete an `open` reservation without verifying the position is closed; `release_reservation_after_reconciliation()` does not accept `broker_confirmed_absent_intents`.
7. **Corrected lifecycle mapping:** §5 (events 7, 8, 8b, 8c, 9, 10) with explicit release answers and future-api blockers.
8. **Future API contract:** §4 (10 requirements + open-reservation rules); schema/API changes mandatory before adapter implementation.
9. **Markdown validation totals:** 55 tables, 573 rows, 0 errors.
10. **`git diff --check`:** PASS.
11. **Protected-file diff:** no changes.
12. **CI workflow:** not executed locally; not claimed (no workflow run for resulting SHA).
13. **No source code, tests, broker connection, order transmission, or execution-mode changes occurred.**
14. **G1 remains BLOCKED; Phase 2.3 remains NOT AUTHORIZED.**

---

## Revision 6 errata (applied to the Revision 5 record)

The following factual corrections were applied by Revision 6 (`XM_ARCHITECTURE_REVIEW_RESOLUTION_REV6.md`) and are recorded here for audit traceability. The Revision 5 historical narrative is preserved as written; these errata clarify the delivery metadata without implying the Revision 6 corrections existed in Revision 5.

- **Revision 5 commit SHA:** `ed1796d00f0c06c37a38dd3df69c446d63cc5678` (the "to be set at commit" placeholder in §12 item 2 is resolved).
- **Revision 5 changed-file list:** exactly three files:
  1. `XM_ADAPTER_ARCHITECTURE.md`
  2. `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md`
  3. `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV5.md`
- **Markdown validation totals (Revision 5 validator run):** 58 tables, 607 rows, 0 errors (reported from the Revision 5 validation run; not independently reproduced by Revision 6). This supersedes the §9 item 9 figure of "55 tables, 573 rows."
- **CI workflow (Revision 5):** not executed locally; not claimed — no GitHub Actions workflow run was found for commit `ed1796d...` (no GitHub API/network access).
- **Protected-file diff (Revision 5):** no changes to `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/symbol_validator.py`, `app/simulation/engine.py`.

**Stop after Revision 6 documentation delivery. Do not begin adapter implementation. Independent review is required before any implementation authorization.**
