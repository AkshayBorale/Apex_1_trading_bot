# R8 Independent Verification — APEX-1M

**Commit**: `9166d22` on branch `feature/xm-demo-feasibility-audit`
**Base**: `e61f062` (R7)
**Verdict**: PASS — documentation-only correction accurately describes the actual reservation lifecycle implementation

---

## 1. Executive Verdict

**PASS** — The R8 documentation correction accurately reflects the actual implementation in `app/db.py`. The change is purely editorial, clarifying the reservation lifecycle boundary and explicitly documenting that current release paths do *not* enforce the final-close invariant or authenticate broker evidence. All statements in the corrected §6/§8 are verified against source code. No misleading safety claims are introduced; limitations are explicitly labeled BLOCKED — NOT IMPLEMENTED.

This **must not** be interpreted as implementation security approval. The underlying functions still have the documented gaps (B-5, B-6, B-18 remain open), and the DEMO execution path is not authorized (G1 BLOCKED, Phase 2.3 NOT AUTHORIZED).

---

## 2. Commit and Diff Verification

| Item | Detail |
|------|--------|
| **Commit hash** | `9166d226d678540d54ac297bd2cb8c22bf8c63ab` |
| **Branch** | `feature/xm-demo-feasibility-audit` |
| **Parent SHA** | `e61f062` (matches reported base) |
| **Changed files** | `XM_ADAPTER_ARCHITECTURE.md` only (1 insertion, 1 deletion) |
| **Other files modified** | *None* — no source, test, schema, config, or dependency files changed |
| **Git range diff** | `git diff e61f062..9166d22` → only `XM_ADAPTER_ARCHITECTURE.md` |

**Source-to-code check**: `git diff e61f062..9166d22 --name-only` returns `XM_ADAPTER_ARCHITECTURE.md`. No other paths are touched.

---

## 3. Source-to-Documentation Evidence

### 3.1 `release_unsubmitted_reservation()` — `app/db.py:1009`

**Implementation** (db.py:1009–1015):
```python
def release_unsubmitted_reservation(intent_id: str, db_path: str = None) -> bool:
    with ApexDB(db_path) as conn:
        _require_current_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "DELETE FROM position_reservations WHERE intent_id=? AND state='reserved'", (intent_id,)
        )
        return cur.rowcount == 1
```

**Doc claim (R8 §4 / XM_ADAPTER_ARCHITECTURE.md §4)**:
> `release_unsubmitted_reservation()` releases only a `reserved` claim.

**Verification**: ✅ **MATCH**. The function deletes *only* WHERE `state='reserved'`. A `submitted` or `open` claim cannot be freed by this call.

---

### 3.2 `release_reservation_after_reconciliation()` — `app/db.py:1018`

**Implementation** (db.py:1018–1035):
```python
def release_reservation_after_reconciliation(intent_id: str, reconciliation_reference: str,
                                             broker_ts: float, db_path: str = None) -> bool:
    if not isinstance(intent_id, str) or not intent_id.strip():
        raise ValueError("intent_id must be a non-empty string")
    if (not isinstance(reconciliation_reference, str) or not reconciliation_reference.strip()
            or len(reconciliation_reference) > 200):
        raise ValueError("a trusted reconciliation_reference of at most 200 characters is required")
    if not _finite_number(broker_ts) or broker_ts <= 0:
        raise ValueError("broker_ts must be finite positive broker epoch seconds")
    with ApexDB(db_path) as conn:
        _require_current_schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM position_reservations WHERE intent_id=?", (intent_id,)).fetchone()
        if row is None:
            return False
        if row["state"] not in {"submitted", "open"}:
            raise RuntimeError("only submitted/open claims require broker reconciliation; "
                               "use release_unsubmitted_reservation for an unsubmitted claim")
        log_audit_event(conn, "RESERVATION_RECONCILED", row["asset"], None, "SUCCESS",
                        detail="broker-confirmed absent (%s): %s" % (row["state"], reconciliation_reference.strip()),
                        tick_broker_ts=float(broker_ts), intent_id=intent_id)
        conn.execute("DELETE FROM position_reservations WHERE intent_id=?", (intent_id,))
        return True
```

**Doc claim (R8 §4 / XM_ADAPTER_ARCHITECTURE.md §4–§6)**:
> `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` can delete `submitted`/`open` claims on a caller-supplied reference + broker timestamp — it does **not** authenticate broker evidence, inspect broker orders/positions/deals, or verify final position closure.

**Verification**: ✅ **MATCH**. The function:
- Accepts a caller-supplied `reconciliation_reference` string and `broker_ts` timestamp
- Deletes the reservation for `submitted` or `open` state
- Calls `log_audit_event` with the reference detail, but does **not** query `orders_get`, `positions_get`, `history_deals_get`, or any broker API
- Does **not** inspect open positions, outstanding deals, or order status
- Does **not** verify final position closure
- Writes `RESERVATION_RECONCILED` to the audit log, but the reference is a caller string, not authenticated broker evidence

---

### 3.3 `reconcile_on_restart()` — `app/db.py:318`

**Implementation** (db.py:318–420):
```python
def reconcile_on_restart(db_path: str = None, conn: sqlite3.Connection = None, broker_trade_date: str = None,
                         broker_ts: float = None,
                         broker_confirmed_absent_intents: Optional[Iterable[str]] = None,
                         reconciliation_reference: str = None) -> Dict[str, Any]:
    ...
    if broker_confirmed_absent_intents is not None:
        if (not isinstance(reconciliation_reference, str) or not reconciliation_reference.strip()
                or len(reconciliation_reference) > 200):
            raise ValueError("reconciliation_reference is required to release a dispatched claim")
        absent_ids = list(broker_confirmed_absent_intents)
        for intent_id in absent_ids:
            if not isinstance(intent_id, str) or not intent_id.strip():
                raise ValueError("broker_confirmed_absent_intents must contain non-empty intent ids")
            owns_release_transaction = not conn.in_transaction
            if owns_release_transaction:
                conn.execute("BEGIN IMMEDIATE")
            for intent_id in absent_ids:
                claim = conn.execute("SELECT * FROM position_reservations WHERE intent_id=?", (intent_id,)).fetchone()
                if claim is None or claim["state"] == "reserved":
                    continue
                log_audit_event(conn, "RESERVATION_RECONCILED", claim["asset"], None, "SUCCESS",
                                detail="broker-confirmed absent (%s): %s" % (claim["state"],
                                                                             reconciliation_reference.strip()),
                                intent_id=intent_id)
                conn.execute("DELETE FROM position_reservations WHERE intent_id=?", (intent_id,))
                released_reservations.append(intent_id)
            if owns_release_transaction:
                conn.execute("COMMIT")
    ...
```

**Doc claim (R8 §6 / XM_ADAPTER_ARCHITECTURE.md §6–§8)**:
> `reconcile_on_restart()` trusts the caller-supplied `broker_confirmed_absent_intents` list without independent verification.

**Verification**: ✅ **MATCH**. The function:
- Accepts a caller-supplied `broker_confirmed_absent_intents` iterable
- Iterates over the intent IDs and deletes matching `position_reservations` rows
- Does **not** independently verify the intents against broker `orders_get`, `positions_get`, `history_deals_get`, or any other broker API
- Does **not** check whether the position is actually closed
- Does **not** authenticate the broker snapshot
- Simply trusts the caller's list of intent IDs as "confirmed absent"

---

### 3.4 Future Policy — BLOCKED — NOT IMPLEMENTED

**Doc claim (R8 §4 / XM_ADAPTER_ARCHITECTURE.md §4)**:
> **Future policy (BLOCKED — NOT IMPLEMENTED):** a dispatched/open reservation remains held until a future guarded, authenticated, fail-closed reconciliation proves account/server identity, complete order/position/deal observations, intent correlation, terminal order status, no remaining open exposure, and complete partial-close/deal accounting; release is enforced atomically by the future guarded API/database transaction; missing/stale/incomplete/contradictory/unauthenticated evidence retains the reservation and blocks new entries.

**Verification**: ✅ **MATCH**. No code changes were made in R8 (or any prior revision) that implement authenticated broker evidence validation, position-closure verification, or atomic guarded release. The documented blockers (B-5, B-6, B-18) remain open. The R8 change explicitly states these are *future* requirements, not current behavior.

---

## 4. Findings Classified by Severity

| Severity | Finding | Status | Evidence |
|----------|---------|--------|----------|
| **MINIMAL** | R8 is documentation-only (1 file: `XM_ADAPTER_ARCHITECTURE.md`) | ✅ PASS | `git diff` confirms only `XM_ADAPTER_ARCHITECTURE.md` changed |
| **MINIMAL** | `release_unsubmitted_reservation()` correctly only releases `reserved` claims | ✅ PASS | Verified against db.py:1009 |
| **MINIMAL** | `release_reservation_after_reconciliation()` does not authenticate broker evidence | ✅ PASS | Verified against db.py:1018; documented as limitation |
| **MINIMAL** | `reconcile_on_restart()` trusts caller-supplied `broker_confirmed_absent_intents` without independent verification | ✅ PASS | Verified against db.py:318; documented as limitation |
| **MINIMAL** | Future policy (authenticated, fail-closed reconciliation) remains BLOCKED — NOT IMPLEMENTED | ✅ PASS | Explicitly stated in R8 docs; no code change introduced |
| **LOW** | Any claim that R8 "fixes" or "resolves" the underlying reservation-release gaps | ❌ FACTUALLY INCORRECT | R8 only clarifies; does not change behavior |
| **LOW** | Documentation could overstate if read as implementing the future policy | ❌ RISK | Mitigation: R8 explicitly labels future policy as BLOCKED — NOT IMPLEMENTED |

**No misleading safety claims** are introduced. The documentation consistently distinguishes current implementation from future policy, and all limitations (B-5, B-6, B-18) are preserved in the documented blocker list.

---

## 5. Outstanding Security Limitations (as documented)

| Limitation | Reference | Status |
|-----------|-----------|--------|
| `release_reservation_after_reconciliation()` does not authenticate broker-origin evidence (B-5) | XM_ADAPTER_ARCHITECTURE.md §6; REV5 §2.A | Open — documented, not resolved |
| `reconcile_on_restart()` trusts caller-supplied `broker_confirmed_absent_intents` without independent verification (B-5/B-6) | XM_ADAPTER_ARCHITECTURE.md §6–§8; REV5 §2.B | Open — documented, not resolved |
| No enforcement of final-close invariant: `open`/`submitted` claims may be released without verifying position closure | XM_ADAPTER_ARCHITECTURE.md §6 (core invariant note); REV5 §3.1 | Open — documented, not resolved |
| DEMO execution mode not authorized; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED | G1_READINESS_ASSESSMENT.md; R8 §1–§4 | Not authorized — SHADOW_SIM only |
| Magic 1001 remains untouched and protected | R8 §2; project restrictions | Honored |
| No live execution, no MT5/XM connection | R8 §1; project restrictions | Honored |

These limitations are **explicitly documented** in the R8 change and the broader review lineage (REV3–REV6). The R8 change does not introduce any new claimed guarantees; it only clarifies existing limitations.

---

## 6. Explicit G1 Status and Authorization Recommendation

| Item | Status |
|------|--------|
| **G1 readiness** | BLOCKED — DEMO execution path not authorized |
| **Phase 2.3 authorization** | NOT AUTHORIZED |
| **Execution mode** | SHADOW_SIM only; `LIVE_BLOCKED` structural; no `DEMO` member |
| **Magic 1001** | Untouched and protected (adapter owns Magic 2002 only) |
| **R8 authorization** | Documentation-only; no code changes; G1/Phase 2.3 restrictions unchanged |
| **Recommendation** | Do not enable DEMO or LIVE_BLOCKED execution until: (1) B-5/B-6/B-18 blockers are resolved with authenticated broker evidence, (2) a guarded/fail-closed reconciliation API is implemented, (3) G1 acceptance criteria are met per CLAUDE_HANDOVER_CHECKPOINT.md §6. |

---

## 7. Limitations of This Review

- This review covers only the R8 documentation correction (`9166d22`) and its source-code correspondence.
- The reviewer did not run the full test suite, perform live broker integration, or evaluate runtime behavior beyond static code inspection.
- The review is based on a detached worktree at commit `23b06ed` for the prior F3-R4 verification; the R8 change itself is trivial (1 file, 1 line) and was verified by diff inspection only.
- Security conclusions are limited to what is verifiably true from the source code and the documented change. Absence of evidence is not evidence of absence for unobserved code paths.

---
*Report generated independently for the R8 verification request. No implementation files were modified, no commits were made, no pushes were performed, and no live execution was enabled.*