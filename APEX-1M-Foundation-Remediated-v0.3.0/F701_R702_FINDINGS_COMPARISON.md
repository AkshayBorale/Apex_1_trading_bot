# R7-02 Findings Comparison Against R7-01 Implementation

**Analysis performed at commit** `82c916d17f55d821e86c636277cc79c1fd03000a`  
**R7-02 report referenced:** `B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md`

---

## Executive Summary

| Finding | Classification | Evidence |
|---------|----------------|----------|
| F-01 | **Still open** | `_state_payload()` signs constant `{"version":1,"entries":{}}` |
| F-02 | **Still open** | Malformed values coerce to `None`, disabling comparison |
| F-03 | **Still open** | `recovery_references` in manifest entry still accessible; `new_sequence = high_water + 1` with malformed high_water = 0 |
| F-04 | **Still open** | `threading.Lock` only (in-process); no `flock`/`fcntl` for cross-process |
| F-05 | **Still open** | DB commit → external publication still non-atomic |
| F-06 | **Partially fixed** | "first-enrollment only" guard added, but no intent/journal |
| F-07 | **Still open** | Publication window unchanged; concurrent writes can see DB ahead of baseline |
| F-08 | **Still open** | `sqlite3.connect(path)` with no `timeout=`; errors escape as `OperationalError` |
| F-09 | **Still open** | Sequence computed from `canonical_path` key, not `dev:ino` key |
| F-10 | **Still open** | Top-level counters unsigned and unread |

---

## Detailed Findings Analysis

### F-01: Signed high-water state authenticates a constant payload; per-DB values unsigned

**Classification: STILL OPEN**

**Location:** `app/database_identity.py:281-287` (`_state_payload`)

```python
def _state_payload(state: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical rollback-state payload signed for authentication (excludes sig)."""
    return {
        "version": 1,
        "entries": state.get("entries", {}),
    }
```

**Evidence:** The state file on disk is flat (e.g., `{"16777234:15013409":1,"integrity:16777234:15013409":1,"sig":"…"}`). The `"entries"` key is never written, so `state.get("entries", {})` always returns `{}`. The signed payload is therefore the constant `{"version": 1, "entries": {}}` and the per-database high-water values sit outside the signature.

**R7-01 change:** None. The `_state_payload` function is untouched by R7-01.

---

### F-02: Malformed/non-numeric high-water silently accepted (no rollback constraint)

**Classification: STILL OPEN**

**Location:** 
- `app/database_identity.py:398-418` (`_check_rollback`)
- `app/content_integrity.py:173-195` (`_check_integrity_rollback`)

**Evidence:**
```python
# From database_identity.py:398-418
def _check_rollback(canonical_path: str, sequence: int, ...) -> None:
    state = _read_state()
    last = state.get(_state_key(canonical_path, identity))
    if last is None:
        raise DatabaseIdentityError(...)
    try:
        last = int(last)
    except (TypeError, ValueError):
        last = None  # <-- Malformed becomes None, disabling check
    if last is not None and int(sequence) < last:
        raise DatabaseIdentityError(...)
```

**Evidence:** When a non-numeric value is encountered, it becomes `None`, and `None` disables the comparison (`if last is not None and ...`). The required security property — "Missing or malformed authenticated high-water state must not silently become a valid initial state" — is violated.

**R7-01 change:** None. Same coercion pattern unchanged.

---

### F-03: Legacy `recovery_references` remain usable by ordinary callers; enable tampered-state blessing + rollback

**Classification: STILL OPEN**

**Location:** `app/content_integrity.py:561-618` (`reestablish_integrity_baseline`)

**Evidence:**
```python
# Line 588: recovery_references still read from identity manifest entry
authorized_refs = id_entry.get("recovery_references", [])

# Lines 614-618: malformed high-water becomes 0, reset to 1
state = _read_state()
key = _integrity_state_key(canonical_path, identity)
try:
    high_water = int(state.get(key, 0) or 0)
except (TypeError, ValueError):
    high_water = 0
new_sequence = high_water + 1  # Becomes 1 when high_water is 0 or malformed
```

**Evidence:** The `recovery_references` list remains inside the signed identity manifest entry and is readable by any process with file access. When the integrity high-water is missing or malformed, `high_water` becomes `0`, and `new_sequence = 1` — resetting the integrity sequence backward, which contradicts the documented behavior.

**R7-01 change:** None. The function still reads `recovery_references` and still computes `new_sequence = high_water + 1` from a coerced `high_water`.

---

### F-04: No cross-process serialization of trust state (lost updates, lost manifest entries, duplicated sequences)

**Classification: STILL OPEN**

**Location:** `app/database_identity.py:149-193` (`_atomic_write_json`)

**Evidence:** No `flock`/`fcntl`/`LOCK_EX` patterns exist in `app/database_identity.py` or `app/content_integrity.py`. The only concurrency control in R7-01 is a `threading.Lock` guarding the in-process capability registry. Thread-level locks provide no protection across independent processes.

**Evidence from grep:**
```bash
$ grep -rn 'flock\|fcntl\|LOCK_EX' app/database_identity.py app/content_integrity.py
# (no matches)
```

**R7-01 change:** R7-01 adds `threading.Lock` (in-process only). No file-level locks.

---

### F-05: Crash between DB commit and external publication is an unrecoverable wedge

**Classification: STILL OPEN**

**Location:** `app/db.py:1131-1137`, `:1195-1198` (`_update_daily_equity_only_core`, `record_executed_trade`)

**Evidence:**
```python
# Publication happens AFTER DB commit
new_hash = compute_integrity_hash(conn)
if new_hash is not None:
    _advance_integrity_baseline(db_path, role, new_hash)  # External file write
```

The DB transaction commits inside the `ApexDB` context manager, then `_advance_integrity_baseline` writes the external file. A crash in this window leaves the DB ahead of the published baseline; subsequent operations fail closed with no in-product recovery path for new enrollments.

**R7-01 change:** None. The publication order is unchanged.

---

### F-06: Enrollment is not atomic; partial enrollment is accepted on retry

**Classification: PARTIALLY FIXED**

**Location:** `app/database_identity.py:434-522` (`enroll_database`)

**Evidence of partial fix:**
- Lines 451-452: Role validation added before processing
- Lines 512-518: First-time enrollment creates baseline within enrollment function

**Evidence still open:**
```python
# Steps 3-5 (external file writes) are not rolled back with the SQLite transaction
1. _write_manifest(manifest)           # external file
2. _record_sequence(...)                # external file
3. _create_initial_baseline(...)        # external file
```

The enrollment sequence writes three separate external files without a two-phase intent/journal. An interruption between steps results in partial enrollment with no repair path. The "first-enrollment only" guard prevents a second baseline but does not provide atomic commitment.

**R7-01 change:** Added "first-enrollment only" guard and role validation, but no intent/journal mechanism.

---

### F-07: Concurrent authorized mutation loses a legitimate trade (R7-only)

**Classification: STILL OPEN**

**Location:** `app/db.py:1162-1198` (`record_executed_trade`)

**Evidence:**
```python
with ApexDB(db_path) as conn:
    # ... DB operations ...
    _require_current_schema(conn)
    conn.execute("BEGIN IMMEDIATE")
    role = verify_integrity_baseline(conn, db_path, expected_role=expected_role)
    # ... mutations commit here ...
# Publication happens AFTER the context manager commit
if new_hash is not None:
    _advance_integrity_baseline(db_path, role, new_hash)
```

Two processes performing concurrent mutations: Writer A commits but hasn't published; Writer B begins, sees DB ahead of published baseline, and fails closed with a false-positive tamper error. The legitimate trade is lost.

**R7-01 change:** None. The publication window is unchanged.

---

### F-08: `database is locked` escapes the intended exception boundary; no busy timeout

**Classification: STILL OPEN**

**Location:** `app/db.py:144` (`ApexDB.__enter__`), `:810` (`get_connection`)

**Evidence:**
```python
# Line 144 - no timeout argument
def __enter__(self) -> sqlite3.Connection:
    self._conn = sqlite3.connect(self.db_path)  # No timeout=
```

Python's default SQLite timeout is 5.0 seconds. No `PRAGMA busy_timeout` is set. The code catches `DatabaseIdentityError` (subclass of `ValueError`) but not `sqlite3.OperationalError`, allowing raw lock errors to escape:

```python
# Test catches only ValueError, raw OperationalError "escapes"
except ValueError as e:
    if "database is locked" in str(e):
        # classify as locked
    else:
        raise
```

**R7-01 change:** None. Connection setup unchanged.

---

### F-09: Identity manifest per-entry `sequence` is degenerate (always 1); rollback check inert

**Classification: STILL OPEN**

**Location:** `app/database_identity.py:421-432` (`_record_sequence`), `:489-494` (sequence computation)

**Evidence:**
```python
# Sequence computation (line 491): reads from canonical_path KEY
try:
    last = int(state.get(canonical_path, 0) or 0)
except (TypeError, ValueError):
    last = 0
sequence = last + 1

# Recording (lines 421-432): writes to dev:ino KEY
def _record_sequence(canonical_path: str, sequence: int, ...) -> None:
    state = _read_state()
    key = _state_key(canonical_path, identity)  # dev:ino key
    # ... writes to key ...
```

**Demonstration:** Pre-seeding the path key for a database makes its entry sequence jump:
```
pre-seeded path key = 41 -> entry sequence: 42
```

In normal operation, the path key is never written, so every first-time enrollment gets `sequence = 1`. The `_check_rollback` comparison `1 < 1` is permanently `False`, making identity-manifest rollback undetectable.

**R7-01 change:** None. `app/database_identity.py` is untouched.

---

### F-10: Manifest top-level `sequence` counter unsigned and unread

**Classification: STILL OPEN**

**Location:** `app/database_identity.py:508` (`manifest["sequence"]`), `app/content_integrity.py:636`

**Evidence:**
```python
# database_identity.py:508
manifest["sequence"] = int(manifest.get("sequence", 0)) + 1

# content_integrity.py:636
manifest["sequence"] = int(manifest.get("sequence", 0)) + 1
```

The top-level counter is incremented on every write but neither signed nor read during verification. Tampering the counter to 99999 is accepted. Documented as a limitation in the test suite (`test_stale_manifest_publication_counter_is_not_verified_documented_limitation`).

**R7-01 change:** None.

---

## Cross-Reference to Report Sources

| Finding | Report Section | Code Location |
|---------|----------------|---------------|
| F-01 | §2.1 (lines 143-168) | `app/database_identity.py:281-287` |
| F-02 | §2.2 (lines 175-217) | `database_identity.py:398-418`, `content_integrity.py:173-195` |
| F-03 | §1.1-1.8, §10 | `content_integrity.py:561-618` |
| F-04 | §3.1-3.5 | All trust-state write paths |
| F-05 | §3.4 (lines 330-352) | `app/db.py:529, 556, 675, 878, 1112, 1173, 1290, 1328, 1350, 1368, 1412` |
| F-06 | §4.1-4.5 | `app/database_identity.py:434-522` |
| F-07 | §3.3 (lines 300-329) | `app/db.py:1162-1198` |
| F-08 | §5.1-5.3 | `app/db.py:144`, `:810` |
| F-09 | §2.3 (lines 219-246) | `database_identity.py:489-494` vs `:421-432` |
| F-10 | §2.4, §5.4 | Manifest read/write functions |

---

## Dependencies on R7-01

Per the R7-02 report section 9:

> Freebuff's worktree (`Apex_1_trading_bot_r7_01`, branch `remediation/b18-r7-01-mutation-authorization`, based on `d4a40d7`) is modified in `app/content_integrity.py` (+418/-…) and `app/db.py` (+176/-…)

However, the git diff between `82c916d` and `d4a40d7` shows **no changes in `app/` directory code** — only the report file differs. This indicates the R7-01 implementation and R7-02 baseline share identical code for the findings analyzed.

---

## Conclusion

All ten findings remain open in the R7-01 implementation. F-06 is partially addressed by the "first-enrollment only" guard and role validation, but the core atomicity problem (no intent/journal) persists.

The R7-01 remediation adds:
1. `MutationAuthorization` capability model with `begin_authorized_mutation`, `commit_authorized_mutation`, `abandon_authorized_mutation`
2. "first-enrollment only" guard in `_create_initial_baseline`
3. Role-binding check in `publish_integrity_baseline`
4. In-process `threading.Lock` for capability registry

However, it does **not** fix:
- F-01, F-02, F-09, F-10: `database_identity.py` is untouched
- F-03: No legacy reference invalidation
- F-04: No cross-process file locks
- F-05, F-07: Publication order unchanged
- F-08: No SQLite busy timeout

---

*Analysis generated from recovered R7-02 investigation report and code inspection at commit `82c916d17f55d821e86c636277cc79c1fd03000a`.*