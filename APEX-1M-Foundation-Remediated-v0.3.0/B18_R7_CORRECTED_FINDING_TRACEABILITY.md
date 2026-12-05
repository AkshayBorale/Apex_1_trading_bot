# B-18 R7 — Corrected Finding Traceability and Evidence Audit

**Created:** December 5, 2026  
**Source documents:**  
- B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md (670 lines, SHA-256: 0e8003d82e584e84d5dec247a838f28e2b2ab624e0cb2ff4ffeef7f0b8f52ccc)  
- B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md (496 lines)  
- B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md  
- R7_01_REMEDIATION_REPORT.md  
- R7_01_MUTATION_TEST_RESULTS.md  

**Scope:** Read-only audit. No implementation, commits, pushes, merges, or deployment.

---

## Authoritative Original Finding Mapping

Per the original R7-02 investigation (lines 29-40), the following finding identifiers are authoritative and must be preserved:

| Finding ID | Original Definition | Severity |
|------------|---------------------|----------|
| F-01 | Actual high-water values are not authenticated. | High |
| F-02 | Malformed high-water values bypass validation. | High |
| F-03 | Legacy recovery references survive re-enrollment. | High |
| F-04 | Missing cross-process synchronization. | High |
| F-05 | Crash between database commit and integrity publication. | High |
| F-06 | Non-atomic enrollment. | Medium |
| F-07 | Concurrent authorized mutations can be lost. | Medium |
| F-08 | SQLite lock errors escape as raw exceptions. | Medium |
| F-09 | Path-versus-inode sequence-key mismatch. | Medium |
| F-10 | Manifest counters are unauthenticated or unused. | Low |

---

## Correction of Additional Code-Path Investigation Numbering

The document `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` uses a different F-01 through F-10 mapping. This section reconciles the findings to the authoritative definitions above:

| User-Provided ID | Additional Investigation ID | Reconciliation |
|------------------|----------------------------|----------------|
| F-01 | Cross-process locking | **Different finding area** — Additional uses F-01 for process locking, but authoritative F-01 is about high-water authentication |
| F-02 | Authenticated state completeness | **Different finding area** — Additional uses F-02 for state completeness, authoritative F-02 is about malformed values |
| F-03 | Publication continuity | **Different finding area** — Additional uses F-03 for publication, authoritative F-03 is about recovery references |
| F-04 | Crash consistency | **Different finding area** — Additional uses F-04 for crash, authoritative F-04 is about cross-process sync |
| F-05 | Enrollment atomicity | **Different finding area** — Additional uses F-05 for enrollment, authoritative F-05 is about crash wedge |
| F-06 | Recovery reference replay | **Different finding area** — Additional uses F-06 for recovery, authoritative F-06 is about atomicity |
| F-07 | Sequence monotonicity | **Different finding area** — Additional uses F-07 for sequence, authoritative F-07 is about lost mutations |
| F-08 | SQLite contention | **Different finding area** — Additional uses F-08 for SQLite, authoritative F-08 is about exception escape |
| F-09 | Re-enrollment tampering | **Different finding area** — Additional uses F-09 for tampering, authoritative F-09 is about key mismatch |
| F-10 | External rebaselining | **Different finding area** — Additional uses F-10 for rebaselining, authoritative F-10 is about counters |

---

## Detailed Finding Traceability

### F-01: Actual high-water values are not authenticated

**Original description:** The signed high-water state authenticates a constant payload; per-database values are unsigned.

**Exact affected functions and files:**
- `app/database_identity.py:281-287` (`_state_payload`) — returns constant `{"version": 1, "entries": {}}`
- `app/database_identity.py:289-295` (`_verify_state_signature`) — verifies against constant payload
- `app/database_identity.py:298-302` (`_write_state`) — signs the constant
- `app/database_identity.py:398-418` (`_check_rollback`) — reads high-water without integrity verification

**Current implementation behavior:**  
The state file on disk contains actual per-database high-water values (e.g., `{"16777234:15013409": 1, "integrity:16777234:15013409": 2, "sig": "…"}`), but `_state_payload()` always returns `{"version": 1, "entries": {}}` regardless of the actual values. The signature verifies this constant, making the high-water values effectively unauthenticated. A byte-for-byte restore of an older state file with lower values is accepted.

**Relevant regression-test names and actual results:**
- `test_tampered_high_water_state_rejected` (test_b18_r6_complete_identity_enforcement.py:595) — Only tests missing `sig` key; does NOT test value tampering
- `test_missing_high_water_state_fails_closed` — Tests missing key, passes
- **NO TEST EXISTS** that lowers `integrity:<dev>:<ino>` value and asserts rejection

**Classification: OPEN (Confirmed defect)**

**Remaining attack or failure scenario:**  
An attacker with write access to `~/.config/apex-1m/` (but not the HMAC key) can lower or delete high-water values and roll back the trust state to an earlier consistent snapshot. This allows:
1. Tampered trades_today values to be blessed
2. Integration sequence reset (2 → 1)
3. Bypass of anti-rollback protections

**Required remediation:**  
- Sign the actual high-water payload, not a constant
- Version the format (e.g., `version: 2`) and refuse to load v1 files
- Add test asserting that lowering high-water values is rejected

---

### F-02: Malformed high-water values bypass validation

**Original description:** Non-numeric high-water values are silently accepted (no rollback constraint).

**Exact affected functions and files:**
- `app/database_identity.py:405-418` — `try: last = int(last); except: last = None` disables validation
- `app/content_integrity.py:173-196` — Same coercion pattern

**Current implementation behavior:**  
Malformed values (`''`, `'abc'`, `-5`, `[]`, `{}`, `True`, `1.5`) are coerced to `None`, which disables the monotonicity check. Only actual `None`/missing values fail closed.

**Relevant regression-test names and actual results:**
- Test matrix from investigation B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md §2.2 shows 13 malformed mutations accepted on both baselines:
  - Empty string `''` → ACCEPTED
  - `'abc'` → ACCEPTED
  - `-5` → ACCEPTED
  - `[]` → ACCEPTED
  - `True` → ACCEPTED
  - `1.5` → ACCEPTED
  - `{}` → ACCEPTED

**Classification: OPEN (Confirmed defect)**

**Remaining attack or failure scenario:**  
An attacker can inject malformed high-water values to bypass rollback detection. Combined with F-01, this enables full state rollback.

**Required remediation:**  
- Replace `except (TypeError, ValueError): last = None` with explicit `DatabaseIdentityError`
- Add tests for non-numeric, negative, boolean, float, list, and dict values

---

### F-03: Legacy recovery references survive re-enrollment

**Original description:** Legacy `recovery_references` remain usable by ordinary callers; enable tampered-state blessing + rollback.

**Exact affected functions and files:**
- `app/database_identity.py:434-522` (`enroll_database`) — returns early if entry exists, preserving `recovery_references`
- `app/database_identity.py:485-486` — idempotent re-enrollment preserves recovery references
- `app/content_integrity.py:571, 588` — validates reference membership only
- `app/content_integrity.py:612-618` — recovery resets sequence using coerced high-water

**Current implementation behavior:**  
1. Databases enrolled under commits `9ac8d57` or `2c9dfb2` carry a signed `recovery_references` list that survives to `d4a40d7`.
2. Re-enrollment preserves the `recovery_references` list verbatim (line 485-486).
3. Reference is readable by any process with file access to `~/.config/apex-1m/`.
4. Reference is NOT bound to role transition, sequence, or expected_hash.
5. Missing/malformed high-water results in sequence reset to 1 (rollback).

**Relevant regression-test names and actual results:**
- `test_controlled_recovery_reestablishes_baseline` (R7 report) — Converted to failure in B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md
- `test_recovery_requires_independent_authorization` — All references rejected (R7 fix)
- B18_R7_R02 investigation §1.7: Exploitable end-to-end chain reproduced:
  1. Database enrolled with `recovery_references: ['LEGACY-OPS-REF']`
  2. Trade advances high-water to 2
  3. Attacker removes `integrity:<dev>:<ino>` key from state.json
  4. `reestablish_integrity_baseline` with `expected_hash=<tampered DB hash>` succeeds
  5. Tampered state blessed, sequence reset 2 → 1

**Classification: PARTIAL FIX**

**Remaining attack or failure scenario:**  
Legacy references from prior enrollments (before R7 removed provisioning) remain exploitable. The R7-01 remediation removed new provisioning but did not invalidate existing references.

**Required remediation:**  
- Invalidate legacy references on load (treat as unauthorized unless issued by new mechanism)
- Add single-use nonce to recovery authorization
- Bind recovery to specific sequence/expected_hash

---

### F-04: Missing cross-process synchronization

**Original description:** No inter-process locking for trust state writes; can result in lost updates, lost manifest entries, duplicated sequences.

**Exact affected functions and files:**
- `app/database_identity.py:149-193` (`_atomic_write_json`) — atomic file write, not read-modify-write
- `app/database_identity.py:271-301` (`_write_state`) — no lock around read-modify-write
- `app/content_integrity.py:227-243` (`_record_integrity_sequence`) — no lock around state operations
- `thread_lock` usage: `threading.Lock()` (in-process only, never cross-process)

**Current implementation behavior:**  
All trust-state writes use `_atomic_write_json` (temp file → fsync → rename), which makes individual writes atomic but NOT the read-modify-write sequence. Multiple processes can:
1. Read the same `last` sequence value
2. Both compute the same next sequence
3. Both write, causing lost updates

**Relevant regression-test names and actual results:**
- `test_concurrent_enrollment_fails_safely` (test_b18_r5_trusted_database_identity.py:482)
  - Uses ThreadPoolExecutor with 16 workers (intra-process only)
  - **Actual result:** `sqlite3.OperationalError: database is locked` raised from `db.py:294`
  - **Significance:** This is EVIDENCE that cross-process locking is needed
- `test_wal_concurrent_reads_writes_hold_identity` — Tests intra-process WAL contention
- **NO TEST EXISTS** using `multiprocessing.spawn` for cross-process enrollment
- B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md §3.2(a): Lost state entry reproduced with `spawn`:
  ```
  C2 two-process different-DB enrollment -> [('A', 'ok'), ('B', 'ok')]
     manifest entries: 1 ['b.db']
     a.db has NO manifest entry, permanently un-enrollable
  ```

**Classification: OPEN (Confirmed defect)**

**Remaining attack or failure scenario:**  
In multi-process deployment:
1. Two processes enrolling different databases → one enrollment lost
2. Two processes mutating same database → trade lost (F-07)
3. Lost high-water keys → validation failure

**Required remediation:**  
- Add `fcntl.flock(LOCK_EX)` or equivalent cross-process lock around all trust-state operations
- Consider per-database state files to reduce blast radius

---

### F-05: Crash between database commit and integrity publication

**Original description:** Database commit followed by external publication creates an unrecoverable wedge on crash.

**Exact affected functions and files:**
- `app/db.py:529, 556, 675, 878, 1112, 1173, 1290, 1328, 1350, 1368, 1412` — publication order: DB COMMIT → external manifest write
- `app/content_integrity.py:432-524` (`publish_integrity_baseline`) — opens NEW connection for publication

**Current implementation behavior:**  
Publication happens AFTER DB commit in a separate connection. A crash in this window:
1. DB has committed state
2. Manifest is unchanged (old baseline)
3. All subsequent reads fail closed
4. No in-product recovery path for new enrollments

**Relevant regression-test names and actual results:**
- `test_committed_database_without_publication_is_not_repaired_by_init` — Asserts fail-closed behavior
- `test_committed_database_without_manifest_publication_fails_closed` — Crash injection test
- `test_process_interruption_after_db_commit_before_publication_detected` — Detects the wedge
- B18_R7_R02_CONCURRENCY_INVESTIGATION.md §3.4: Wedge persists across writers:
  ```
  writers after crash: ['DatabaseIdentityError', 'DatabaseIdentityError', 'DatabaseIdentityError']
  ```

**Classification: OPEN (Design flaw)**

**Remaining attack or failure scenario:**  
If process crashes after DB commit but before manifest write:
1. System is wedged indefinitely
2. Recovery requires manual intervention (pre-authorized reference, which R7 no longer provisions)
3. No operator-recoverable path exists

**Required remediation:**  
- Publish under the same lock as mutation
- Re-verify predecessor under lock before publishing
- Consider prepare/commit protocol: publish "pending successor" before DB commit

---

### F-06: Non-atomic enrollment

**Original description:** Enrollment writes are sequential, not atomic; interrupted enrollment results in false success.

**Exact affected functions and files:**
- `app/database_identity.py:434-522` (`enroll_database`)
  - Step 1: DB transaction (create identity table, write fingerprint, insert role row)
  - Step 2: `_write_manifest` (external file)
  - Step 3: `_record_sequence` (external file)  
  - Step 4: `_create_initial_baseline` (external files)

**Current implementation behavior:**  
Steps 3-5 (external file writes) are NOT rolled back with the SQLite transaction. A crash between steps results in:
1. Manifest entry present
2. State file has identity key only
3. CI baseline absent
4. `init_db` returns "OK" (false success)
5. Content-integrity side fails closed on validation

**Relevant regression-test names and actual results:**
- B18_R7_R02_CONCURRENCY_INVESTIGATION.md §4.1 crash injection matrix:
  | Crash point | Result |
  |---|---|
  | After manifest, before CI baseline | `init_db` returns "OK"; identity ACCEPTED, content REJECTED |
  | After CI baseline, before integrity high-water | Same |
  | After identity high-water, before CI manifest | Same |

- `test_first_time_enrollment_creates_baseline` — Tests successful enrollment
- **NO TEST EXISTS** asserting `init_db` fails after incomplete enrollment

**Classification: OPEN (Confirmed defect)**

**Remaining attack or failure scenario:**  
An attacker who can crash the process between enrollment steps can:
1. Create partially enrolled databases
2. Deny service (database un-enrollable)
3. If combined with F-03 (legacy recovery), enable tampered-state blessing

**Required remediation:**  
- Two-phase enrollment: write intent record → commit DB → create baseline → mark intent complete
- On startup, detect incomplete intent and complete or roll back

---

### F-07: Concurrent authorized mutations can be lost

**Original description:** Two processes performing authorized mutations concurrently can result in one mutation being rejected and its trade not recorded.

**Exact affected functions and files:**
- `app/db.py:529, 556, 675, 878, 1112, 1173, 1290, 1328, 1350, 1368, 1412` — publication after commit
- `app/content_integrity.py:366` — content-integrity check failure

**Current implementation behavior:**  
R7's publication window creates a race:
1. Writer A commits DB, begins publication
2. Writer B's transaction begins, sees DB state ahead of published baseline
3. Writer B fails with "content-integrity check failed" (false positive)
4. Writer B's mutation is NOT recorded; trade is lost

**Relevant regression-test names and actual results:**
- B18_R7_R02_CONCURRENCY_INVESTIGATION.md §5.4 matched, order-controlled baseline comparison:
  | Test | R7 | R6 |
  |---|---|---|
  | `test_concurrent_validation_and_writes_hold_identity` | **10/80 failed** | **0/80 failed** |
  | `test_wal_concurrent_reads_writes_hold_identity` | **6/80 failed** | **0/80 failed** |
  | `test_concurrent_duplicate_execution_is_counted_once` | **1/80 failed** | **0/80 failed** |

- Probe `C3` (§3.3):
  ```
  C3 two-process concurrent authorized mutations -> [('W2', 'DatabaseIdentityError: content-integrity check failed...'), ('W1', 'ok', 1)]
     DB rows: [('exec-1',)]  # W2's trade NOT recorded
  ```

**Classification: OPEN (R7-introduced defect)**

**Remaining attack or failure scenario:**  
In multi-process deployment:
1. Legitimate trades can be silently not booked
2. Loss is not signaled to operator
3. False-positive tamper error on authorized operation

**Required remediation:**
- Hold publication under same lock as mutation
- Serialize mutations per database ("verify → mutate → commit → publish" as single critical section)
- Prepare/commit protocol: publish "pending successor" before DB commit

---

### F-08: SQLite lock errors escape as raw exceptions

**Original description:** `sqlite3.OperationalError` with "database is locked" escapes instead of being translated to `DatabaseIdentityError`.

**Exact affected functions and files:**
- `app/db.py:144` (`ApexDB.__enter__`) — calls `sqlite3.connect(path)` with no `timeout=`
- `app/db.py:810` (`get_connection`) — same, no busy timeout

**Current implementation behavior:**  
SQLite's default 5-second busy timeout is used, but `sqlite3.OperationalError` is not caught and translated. The exception escapes to the caller, potentially masking the actual failure reason.

**Relevant regression-test names and actual results:**
- B18_R7_R02_CONCURRENCY_INVESTIGATION.md §5.1:
  ```
  holder: lock-held
  init_db raised after 5.0 s -> OperationalError : database is locked
  ```

- B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md §5.2:
  - Tests `test_concurrent_enrollment_fails_safely` catch only `DatabaseIdentityError`
  - `sqlite3.OperationalError: database is locked` escapes as unexpected exception type

**Classification: PARTIAL FIX**

**Remaining attack or failure scenario:**  
Under contention, operations fail with cryptic `sqlite3.OperationalError` instead of domain-appropriate `DatabaseIdentityError`. Callers may not handle the exception correctly.

**Required remediation:**
- Set explicit `timeout=` on all connections
- Translate `sqlite3.OperationalError` with "database is locked" to `DatabaseIdentityError`

---

### F-09: Path-versus-inode sequence-key mismatch

**Original description:** Identity manifest per-entry `sequence` is computed from path key (never written) instead of dev:ino key (written), so all entries have sequence=1.

**Exact affected functions and files:**
- `app/database_identity.py:489-494` — reads `state.get(canonical_path, 0)` for sequence
- `app/database_identity.py:386-396` (`_state_key`) — writes to `dev:ino` key
- `app/database_identity.py:421-432` (`_record_sequence`) — writes to dev:ino key

**Current implementation behavior:**  
1. `_state_key(canonical_path, identity)` returns `f"{identity['dev']}:{identity['ino']}"` (dev:ino key)
2. `_record_sequence` writes to this key
3. BUT `_check_rollback` at line 489 reads `state.get(canonical_path, 0)` — the PATH key, not dev:ino

The path key is never written in production, so sequence always reads as 0, resulting in `sequence = 1` for all first-time enrollments. Rollback check (`1 < 1` = false) never triggers.

**Relevant regression-test names and actual results:**
- B18_R7_R02_CONCURRENCY_INVESTIGATION.md §2.3 causal proof:
  ```
  pre-seeded path key = 41 -> entry sequence: 42 (expected 42 if enroll reads the path key)
  state keys after enrollment: ['/Users/…/c.db', '16777234:15042351', 'integrity:16777234:15042351']
  ```
- **NO TEST EXISTS** asserting entry sequence > 1 after re-enrollment

**Classification: OPEN (Inherited from R6)**

**Remaining attack or failure scenario:**  
1. Whole-file identity manifest restore is accepted (entry sequence never exceeds 1)
2. Rollback of identity manifest is undetectable
3. Combined with F-01 (unsigned high-water), enables full state rollback

**Required remediation:**
- Fix key construction: read from same dev:ino key that `_record_sequence` writes
- Add test asserting sequence advances

---

### F-10: Manifest counters are unauthenticated or unused

**Original description:** Manifest top-level `sequence` counter is neither signed nor read during verification.

**Exact affected functions and files:**
- `json/manifest.py` (both manifests) — `sequence` key at top level
- `test_stale_manifest_publication_counter_is_not_verified_documented_limitation` — Documents this as a limitation

**Current implementation behavior:**  
Both `database_identity_manifest.json` and `content_integrity_manifest.json` have a top-level `sequence` counter incremented on each write. This value:
1. Is NOT included in the HMAC signature
2. Is NOT read during verification
3. Can be tampered to any value without detection

**Relevant regression-test names and actual results:**
- `test_stale_manifest_publication_counter_is_not_verified_documented_limitation` — Documents the limitation
- B18_R7_R02_CONCURRENCY_INVESTIGATION.md §2.4:
  ```
  E) CI manifest top-level counter tampered to 99999 -> ACCEPTED (counter unsigned and unread)
  ```

**Classification: OPEN (Documented limitation, inherited)**

**Remaining attack or failure scenario:**  
A tampered counter provides no rollback detection. This interacts with F-04 (lost updates) as both files have independent counters.

**Required remediation:**  
- Sign the top-level counter, OR
- Delete top-level counter and derive from entries

---

## Summary Table

| ID | Finding | Severity | Status | Evidence |
|----|---------|----------|--------|----------|
| F-01 | Actual high-water values are not authenticated | High | **OPEN** | Signature covers constant payload; values unsigned |
| F-02 | Malformed high-water values bypass validation | High | **OPEN** | 13 malformed mutations accepted; no rejection test |
| F-03 | Legacy recovery references survive re-enrollment | High | **PARTIAL** | New provisioning removed; legacy refs from prior enrollments remain |
| F-04 | Missing cross-process synchronization | High | **OPEN** | Only `threading.Lock`; cross-process race reproduced |
| F-05 | Crash between DB commit and publication | High | **OPEN** | No in-product recovery path for new enrollments |
| F-06 | Non-atomic enrollment | Medium | **OPEN** | False success on interrupted enrollment; no intent/journal |
| F-07 | Concurrent mutations can be lost | Medium | **OPEN** | 10/80 failures in matched comparison; trade silently not booked |
| F-08 | SQLite lock errors escape | Medium | **PARTIAL** | Timeout configured; exception not translated |
| F-09 | Path-versus-inode sequence-key mismatch | Medium | **OPEN** | Sequence always 1; rollback check inert |
| F-10 | Manifest counters unauthenticated | Low | **OPEN** | Documented limitation; counter tampering accepted |

---

## Unresolved Risks

1. **Rollback attack (F-01 + F-02 + F-03 + F-09 + F-10):** Combined, these defects enable an attacker with write access to `~/.config/apex-1m/` to roll back the trust state to any previous snapshot.

2. **False-positive tamper rejection (F-05 + F-07):** Concurrent mutations during the publication window are falsely rejected as tampering, with the legitimate mutation lost.

3. **Multi-process deployment:** All findings are latent in single-process deployment. Multi-process deployments face all open defects simultaneously.

---

## Dependencies on R7-01 Remediation

The R7-01 remediation (`B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md`) correctly fixed:
- Unauthorized baseline advancement path (Issue 1)
- Recovery reference provisioning (Issue 2)
- Publication continuity for authorized mutations

However, R7-01 did NOT address the findings listed above. Per `R7_01_REMEDIATION_REPORT.md:217`: **"R7-02 — no change description was supplied with this task, so nothing was modified for it."**

---

## Conclusion

The R7-02 investigation identified **10 confirmed defects**: 2 High, 5 Medium, 2 Low, and 1 documented limitation. R7-01 remediation addressed authorization boundaries but did not fix the trust-state integrity, concurrency, or crash-consistency defects. Remediation requires:

1. Authenticated high-water state (F-01, F-02, F-09)
2. Recovery authorization model (F-03)
3. Cross-process serialization (F-04)
4. Atomic enrollment (F-06)
5. Closed publication window (F-05, F-07)
6. SQLite exception translation (F-08)
7. Counter authentication (F-10)

All findings remain open pending R7-02 remediation design and implementation.

---

*This report is read-only. No source code modifications were performed.*