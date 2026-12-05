# B-18 R7: Integrated Remediation Architecture — Plan (REV2)

**Repository:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
**Worktree root / CI directory:** `APEX-1M-Foundation-Remediated-v0.3.0/`
**Branch:** `remediation/b18-r7-authenticated-content-integrity`
**Implementation commit:** `82c916d17f55d821e86c636277cc79c1fd03000a` (R7-01)
**Report commit:** `0d56cec6aa8096b86f487b1882800b1bae149838`
**HEAD (independently re-reviewed):** `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead`
**R6 baseline:** `434ac232988a14631f24dcee6deb11747e242262`
**Authoritative finding IDs:** original R7-02 `B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md` lines 29-40 (reconciled in `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`)
**Verified SHA-256 of R7-02 report:** `0e8003d82e584e84d5dec247a838f28e2b2ab624e0cb2ff4ffeef7f0b8f52ccc`

---

## 1. Purpose, scope, and constraints

This document is **architecture planning only**. It compares candidate remediation architectures for the B-18 R7 trust-state integrity, concurrency, and crash-consistency findings, and defines the design that the implementation should follow. It is not an implementation, and it contains no code changes, commits, pushes, merges, or deployments.

**New security input (REV2):** An independent review of exact HEAD `d4a40d7` confirmed a HIGH-severity integrity-bypass defect in the R7-01 implementation itself:
- `app/content_integrity.py::_advance_integrity_baseline()` does **not** enforce predecessor continuity. Direct invocation after SQL tampering advanced the authenticated manifest to the tampered hash.
- `app/db.py::_record_integrity()` calls `_advance_integrity_baseline(db_path, role, new_hash)` at line 903, inheriting the same bypass. Its docstring describes it as a helper "retained for test seeding paths" where tests write protected state directly via SQL and then re-baseline — i.e., a direct tamper → bless path.
- Public `publish_integrity_baseline()` **does** enforce predecessor continuity (content_integrity.py:434) and rejected the same tampering.

This means R7-01's "fixed" publication continuity is only half-applied: the public entry point is protected, but the internal/authorized advancement entry points are not. REV2 treats this as a mandatory security requirement and redesigns accordingly.

**Constraints observed:**
- No source-code modification, commit, push, merge, or deployment in this task.
- Findings are **not** marked fixed merely because a proposed design addresses them; every finding remains OPEN pending implementation and independent review.
- No existing security control is weakened; no APEX-1M functionality is reduced.
- SHADOW_SIM only. G1 remains BLOCKED. Phase 2.3 is NOT AUTHORIZED. No broker/MT5/XM connection, no live execution, no VPS modification.
- PR #1 and PR #3 remain open, draft, and unmerged.
- B-18 remains BLOCKED pending B-17 (production broker-date authenticity). Production date advancement must remain fail-closed.

**Source note:** `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` is referenced by `B18_R7_CORRECTED_FINDING_TRACEABILITY.md` but is **not present on disk** at the expected path; its claims could not be independently verified and are treated as secondary. All other findings below are verified against source at HEAD `d4a40d7`.

---

## 2. Current state baseline — what R7-01 did, and the confirmed bypass

**R7-01 (commit `82c916d`) correctly addressed part of the authorization boundary:**
- `publish_integrity_baseline` now enforces predecessor continuity — current DB state must match the authenticated predecessor baseline's `canonical_hash` before a successor is published; out-of-band tampering fails closed.
- Added `_advance_integrity_baseline` as the authorized post-mutation publication path.
- Removed recovery-reference provisioning from `init_db()`/`enroll_database()`; `reestablish_integrity_baseline()` fails closed ("not authorized") for every reference.
- Commit-before-publication ordering preserved and reviewed across all mutation callers.

**Confirmed HIGH-severity bypass (REV2, HEAD `d4a40d7`):**
`_advance_integrity_baseline()` verifies caller truthfulness (`new_hash` == `compute_integrity_hash(conn)`), a valid signed predecessor entry, fingerprint, and dev:ino — but it does **not** check that the current state matches the predecessor baseline's `canonical_hash`. After out-of-band SQL tampering:
1. Attacker tampers protected tables directly via SQL.
2. Attacker calls `_advance_integrity_baseline(db_path, role, <tampered hash>)`.
3. `actual_hash` == tampered hash (matches `new_hash`), predecessor entry signature valid, fingerprint/dev:ino bind → function advances `integrity_sequence` and publishes `canonical_hash = <tampered hash>`.
4. The tampered state is now the authenticated baseline. `publish_integrity_baseline` would have rejected this (predecessor-continuity check at line 434), but `_advance_integrity_baseline` blesses it.

`_record_integrity()` (db.py:876-903) calls `_advance_integrity_baseline(db_path, role, new_hash)` at line 903, so it inherits the bypass. Its test-seeding purpose (SQL writes → re-baseline) makes it a direct tamper→bless entry point.

**Conclusion:** R7-01's predecessor-continuity fix is incomplete. The bypass must be closed before the R7-02 design can be considered sound, because Option C (and any architecture) relies on `_advance_integrity_baseline` being a trustworthy publication path.

---

## 3. Mandatory security requirement — predecessor continuity on every advancement entry point

**Requirement (REV2, non-negotiable):** Every baseline-advancement entry point must enforce predecessor continuity before advancing the authenticated manifest. Before writing a successor `canonical_hash`, the function must verify that the current database state equals the authenticated predecessor baseline's `canonical_hash`. If the DB has drifted from the predecessor (out-of-band tamper, partial mutation, or any unauthorized change), publication fails closed and the old trusted baseline + high-water are preserved.

This is the same check already present in `publish_integrity_baseline` (content_integrity.py:434). It must be added to `_advance_integrity_baseline` and therefore inherited by `_record_integrity` and every db.py mutation-API caller.

### 3.1 Legitimate mutation authorization must be bound to publication — function privacy is not authorization

`_advance_integrity_baseline` is "private" only by Python naming convention (leading underscore). That is **not** an authorization boundary: any code in the same process, any test, and any compromised module can import and call it directly. REV2 requires that legitimate mutation authorization be bound to publication through one or both of:

1. **Predecessor-continuity backstop (primary):** `_advance_integrity_baseline` enforces `current_state == predecessor.canonical_hash` before advancing, identical to `publish_integrity_baseline`. This makes the function safe regardless of who calls it.
2. **Mutation authorization context (defense in depth):** The mutation API establishes the predecessor via `verify_integrity_baseline` before mutating. The cross-process lock (§4.2) serializes verify→mutate→commit→publish so no interleaved writer can observe state between commit and publication. `_advance_integrity_baseline` is only reached from within that serialized critical section, so the caller has provably established the predecessor.

Both controls together ensure that SQL tampering followed by a direct call to any advancement API cannot bless the tamper: the predecessor-continuity check in step 1 detects the drift and fails closed.

---

## 4. Baseline-advancement call graph (all entry points)

All functions that can write a successor to the external authenticated manifest. Each must enforce predecessor continuity (§3).

| Entry point | File:line | Calls | Predecessor continuity? | Status |
|---|---|---|---|---|
| `publish_integrity_baseline(db_path, role, new_hash)` | `app/content_integrity.py:375` | None (public) | **Yes** (line 434) | Protected |
| `_advance_integrity_baseline(db_path, role, new_hash)` | `app/content_integrity.py:461` | None (internal, callable) | **No** — **BYPASS** | VULNERABLE |
| `_record_integrity(conn)` | `app/db.py:876` | `_advance_integrity_baseline` (line 903) | Inherits bypass | VULNERABLE |
| db.py mutation-API call sites (record_executed_trade, record_closed_trade_outcome, reserve_apex_position, transition_position_reservation, release_unsubmitted_reservation, release_reservation_after_reconciliation, reconcile_on_restart, insert_intent, `_update_daily_equity_only_core`, etc.) | `app/db.py:539, 581, 700, 1137, 1198, 1315, 1353, 1375, 1393, 1455` | `_advance_integrity_baseline` | Inherits bypass | VULNERABLE (rely on unverified `_advance_integrity_baseline`) |

All db.py mutation call sites precede `_advance_integrity_baseline` with `verify_integrity_baseline` within a `BEGIN IMMEDIATE` transaction, so they are legitimate *in normal flow*. However, they delegate the actual publication to `_advance_integrity_baseline`, which lacks the predecessor-continuity backstop. A caller that reaches any of these after out-of-band SQL tamper can bless the tamper. Fixing `_advance_integrity_baseline` closes the bypass for all call sites at once.

---

## 5. Architecture options compared (reassessed against the bypass attack)

Three architectures. Each is re-evaluated against: the baseline-outside-DB authenticity boundary, cross-process safety, crash recovery at commit/publication, **and** the new bypass attack (tamper → advance API → bless tampered hash).

### Option A — Authenticated integrity-manifest write-ahead journal

**Mechanism.** Before any mutation, the caller writes a signed write-ahead INTENT record to the external manifest/journal: `{database, predecessor_hash, intended_new_hash, integrity_sequence, nonce, issued_at, status:"pending"}`, HMAC-signed. DB transaction commits, then publication writes the successor baseline and marks the intent complete. On recovery, a pending intent is reconciled: if DB hash == intended_new_hash, re-publish (idempotent, predecessor-checked) and mark complete; if DB hash differs (crash mid-mutation / rollback), discard the intent and fail closed.

| Strength | Weakness |
|---|---|
| Closes the F-05 commit/publication window explicitly; recovery can resume or abort an in-flight publication | Adds a second external persistence resource (journal/manifest) that itself needs cross-process locking (F-04 not solved by the journal alone) |
| Every intent is signed and predecessor-chained, so a tampered or replayed intent is rejected | Higher complexity: two-phase commit across DB + journal + manifest, with crash states at each boundary |
| Intent nonce + sequence gives replay prevention and monotonicity | **Does NOT by itself close the bypass**: a tampered hash written as `intended_new_hash` into a signed intent would still be published as the successor unless the publication step re-checks predecessor continuity. Must be combined with §3. |

### Option B — Database-backed transactional staging/publication

**Mechanism.** The pending successor baseline is staged in a dedicated in-DB table inside the same SQLite transaction as the mutation. After `COMMIT`, a publication step reads the staged row and writes it to the external signed manifest. Recovery replays committed-but-unpublished stages on startup.

| Strength | Weakness |
|---|---|
| DB transaction atomicity covers mutation + staging in one unit (F-05/F-06 partially) | **Violates the R7 authenticity boundary**: the baseline/stage lives inside the database, so an attacker or process that controls the DB file can forge a staged successor. R7 deliberately moved the baseline OUTSIDE the DB (`app/db.py` header note) |
| Simple crash recovery: scan staged rows on startup | Cross-process manifest publication after commit still races (F-04/F-07) unless locked |
| | Requires trusting DB-internal state that R7-01 explicitly removed from the trust boundary |

### Option C (recommended, REV2) — Cross-process lock around verify→mutate→commit→publish, signed intent journal as crash-recovery backstop, predecessor continuity on every advancement entry point

**Mechanism.** A single cross-process (`fcntl.flock LOCK_EX`) lock guards the entire critical section per database: acquire lock → `verify_integrity_baseline` (establish predecessor) → `BEGIN IMMEDIATE` → mutate → `COMMIT` → `_advance_integrity_baseline` (publish successor, **with predecessor-continuity backstop per §3**) → release lock. A minimal signed INTENT record is written before commit so recovery can detect and reconcile a crash between commit and publication. Reads acquire a shared/short lock so they never observe a mid-publication state.

| Strength | Weakness |
|---|---|
| Serializes writers under one lock → no lost mutations (F-07), no read/write interleaving (F-04) | Lock is a serialization point; acceptable for single-host SHADOW_SIM deployments |
| Publication inside the lock immediately after commit → crash window minimized and bounded (F-05) | A crash after commit but before lock release leaves a detectable dirty state; intent journal is the recovery backstop |
| **Predecessor-continuity backstop on `_advance_integrity_baseline` closes the tamper→bless bypass (§3)** | Does not by itself fix high-water authentication (F-01/F-02), malformed values, sequence-key mismatch (F-09), or counter signing (F-10) — orthogonal fixes (§4.1, §4.7, §4.8) |
| Keeps the authenticated baseline outside the DB (preserves R7 boundary) | |
| `fcntl.flock` released automatically on process death / fd close → no stale locks | |

**Reassessment vs. bypass attack:** The cross-process lock alone does NOT close the bypass — a direct call to `_advance_integrity_baseline` outside the lock (or `_record_integrity` after SQL tamper) would still bless tamper. Therefore predecessor-continuity enforcement **inside** `_advance_integrity_baseline` is mandatory, and the lock provides serialization so legitimate callers cannot interleave. The intent journal is retained strictly as the crash-recovery backstop, not as an authorization control.

**Recommendation:** adopt Option C (REV2) with the mandatory predecessor-continuity backstop on every advancement entry point. Option B is rejected (reintroduces DB-internal baseline forgery). Option A's journal is reused only as the crash backstop and does not substitute for predecessor continuity.

---

## 6. Recommended design — definition (REV2)

### 6.1 Authenticated manifest and high-water structure (addresses F-01, F-02, F-10)

**High-water state (`database_identity_state.json`):**
- `_state_payload()` returns the ACTUAL per-database payload, not the constant: `{"version": 2, "entries": {<dev:ino key | integrity key>: <value>, ...}}` with the `"sig"` key excluded from the signed payload.
- Bump state format to `version: 2`; refuse to load `version: 1` files (fail closed, require offline regeneration) — invalidates any pre-existing unsigned high-water state.
- Each state entry recorded as `{dev:ino: {"sequence": N, "integrity_sequence": M, "updated_at": ts}}`.
- F-02: Replace the coercion `except (TypeError, ValueError): last = None/0` in `_check_rollback`, `_record_sequence`, `_record_integrity_sequence` (and equivalent in `content_integrity.py`) with strict validation: value must be a non-boolean integer >= 0; non-numeric, negative, boolean, float, list, and dict values raise `DatabaseIdentityError`.
- **Missing-high-water default-to-zero (REV2):** `_record_integrity_sequence` (content_integrity.py:206-214) defaults a missing key to `0` (`state.get(key, 0) or 0`), while `_check_integrity_rollback` raises when the key is missing. This inconsistency lets an advancement path roll the integrity sequence back to 1. Fix: treat a missing integrity high-water on the advancement/publication path as fail-closed (`DatabaseIdentityError`), consistent with `_check_integrity_rollback`; never default missing high-water to 0.

**Manifests (`database_identity_manifest.json`, `content_integrity_manifest.json`):**
- F-10: Include the top-level `sequence` counter in the HMAC-signed payload (sign `{"version", "sequence", "entries"}`); verify the signed counter during manifest load.
- Keep entries bound to `(path, role, fingerprint, dev, ino, sequence, canonical_hash, registered_at, updated_at)` with per-entry signatures.

### 6.2 Cross-process lock ownership and lifecycle (addresses F-04, F-07)

- Introduce a cross-process lock via `fcntl.flock(LOCK_EX)` on a dedicated lock file, e.g. `~/.config/apex-1m/<db-stem>.lock` (one per database; a single directory lock is an acceptable simpler variant with larger blast radius).
- **Ownership:** the process/thread that acquires `LOCK_EX` owns the critical section for one database. Lock is acquired before `verify_integrity_baseline` and held through `COMMIT` → `_advance_integrity_baseline` publication.
- **Lifecycle:** `flock(LOCK_EX, blocking with timeout)` → critical section → `flock(LOCK_UN)` + close fd in `finally`. Released automatically on fd close or process death → no stale locks after crash.
- **Read path:** `verify_integrity_baseline` acquires at least a shared/short-lived lock so reads never observe a baseline mid-publication; simplest correct option is to reuse the same exclusive lock for the read-verify that gates a mutation.
- **Contention:** combine with explicit SQLite `busy_timeout` (§4.7). `flock` blocks the caller; SQLite busy timeout handles intra-process WAL contention.
- **Does not close the bypass alone:** the lock serializes legitimate writers, but predecessor-continuity enforcement inside `_advance_integrity_baseline` (§3) is still required to block direct tamper→advance calls outside the lock.
- Scope: SHADOW_SIM single-host; multi-process deployment is the only mode where these defects are reachable.

### 6.3 Recovery-reference replay prevention (addresses F-03)

- R7-01 removed new provisioning: `enroll_database()` no longer writes `recovery_references`, and no independent operator-approval mechanism exists. Keep that.
- **Legacy invalidation:** on manifest load / `validate_database_identity`, treat any pre-existing `recovery_references` list as **unauthorized** unless it carries the new-format binding. Legacy references issued before R7 are not honored for `reestablish_integrity_baseline`.
- **New-format binding (defensive):** any future recovery reference must be a single-use nonce bound to `(database identity, expected_sequence, expected_hash, issued_at)` and recorded as consumed (signed) in the manifest after one successful recovery. Reuse of a consumed reference fails closed.
- `reestablish_integrity_baseline` continues to require `expected_hash` matching `compute_integrity_hash(conn)` and fails closed on mismatch; it remains not invokable by a caller-supplied authorization string. Recovery is offline/manual.

### 6.4 Database transaction and integrity-publication ordering (addresses F-05, F-07)

**Ordered critical section (all under the cross-process lock, with predecessor backstop per §3):**
1. Acquire `fcntl.flock(LOCK_EX)` for the database.
2. `verify_integrity_baseline(conn, db_path, expected_role=...)` — establishes the authenticated predecessor baseline and anti-rollback sequence.
3. Write signed INTENT record (status=`pending`, predecessor hash, intended new hash, sequence, nonce) to the external manifest/journal. ← write-ahead journal
4. `BEGIN IMMEDIATE` → mutate protected tables → `COMMIT`.
5. `_advance_integrity_baseline(db_path, role, compute_integrity_hash(conn))` — publish the signed successor externally; **re-verifies predecessor continuity** (`current == predecessor.canonical_hash`) before advancing (§3).
6. Mark the INTENT record `complete` (or delete it).
7. Release lock (`LOCK_UN` + close fd) in `finally`.

**Ordering rule:** publication **always follows** commit; the DB transaction and external manifest are separate resources and cannot be committed atomically (unchanged, per R7-01 Issue 3). The lock makes this ordering safe: no other writer can observe state between commit and publication. A publication failure leaves the DB mutated but the baseline stale → reads fail closed; recovery (§6.5) reconciles.

### 6.5 Crash recovery at every commit/publication boundary (addresses F-05)

The signed INTENT record (write-ahead journal) defines recovery at each boundary:

| Crash point | State on disk | Recovery action |
|---|---|---|
| Before INTENT written | Nothing changed | Clean slate; no action |
| After INTENT (pending), before DB commit | Manifest has pending intent; DB unchanged | Discard intent (no DB effect); fail closed, require re-enrollment/recovery |
| After DB commit, before publication | DB has new state; manifest baseline stale + pending intent | On next startup/verify: compute DB hash; if it == intended_new_hash, re-publish successor (idempotent, predecessor-checked per §3) and mark intent complete; else fail closed |
| After publication, before intent marked complete | DB + baseline consistent; intent still pending | Mark intent complete (idempotent) |
| After lock release | Fully consistent | No action |

If no intent exists and the DB is ahead of the baseline (the pre-R7-01 wedge), recovery fails closed: `reestablish_integrity_baseline` with offline/manual authorization; no in-product automatic blessing. This is the existing R7-01 fail-closed posture, preserved.

### 6.6 Atomic enrollment and re-enrollment (addresses F-06)

**Two-phase enrollment under the cross-process lock:**
1. Write signed enrollment INTENT to manifest/journal (status=`pending`, role, fingerprint, dev:ino, sequence).
2. DB transaction: create `database_identity` table, write fingerprint (`PRAGMA application_id`), insert role row → `COMMIT`.
3. `_create_initial_baseline` — write initial signed integrity baseline externally.
4. Write signed manifest entry; mark enrollment INTENT complete.

**Startup reconciliation of pending enrollment intents:**
- DB identity row present, manifest entry absent → complete enrollment (write manifest entry + baseline).
- Manifest entry present, DB row absent → roll back (delete manifest entry; fail closed).
- Neither present → clean slate.

**Re-enrollment:** idempotent; never silently relabels a conflicting role or fingerprint; never preserves legacy `recovery_references` (invalidated on load per §6.3). Enrollment failure at any step leaves no partial, falsely-successful state.

### 6.7 SQLite contention handling (addresses F-08)

- Set an explicit `timeout=` (e.g., 30s) and `PRAGMA busy_timeout` on every connection: `ApexDB.__enter__` (`app/db.py:143`) and `get_connection` (`app/db.py:833`) currently call `sqlite3.connect()` with no timeout.
- Translate `sqlite3.OperationalError` containing "database is locked" / busy into `DatabaseIdentityError` so callers handle a domain-appropriate exception instead of a raw SQLite error.
- Keep WAL mode (`PRAGMA journal_mode=WAL`) and `synchronous=FULL`; add bounded retry with backoff for transient contention.

### 6.8 Database identity and sequence monotonicity (addresses F-09)

- Fix key construction so reads and writes use the **same** dev:ino key: `_record_sequence` already writes `state[_state_key(...)]` (dev:ino); `enroll_database` (`app/database_identity.py:491`) must read `state.get(_state_key(canonical_path, identity), ...)` instead of `state.get(canonical_path, ...)`; `_check_rollback` likewise must read the dev:ino key, never the path key.
- Enforce strict monotonicity: `new_sequence > high_water`; equality or regression raises `DatabaseIdentityError`.
- Identity remains bound to `PRAGMA application_id` fingerprint + `(dev, ino)`, with the manifest as the authoritative source and the in-DB cross-check row as a non-contradicting cross-check. Path-alias/hardlink handled via dev:ino fallback (`_find_entry`).

---

## 7. F-01 through F-10 mapping (original finding IDs) plus R7-01 findings

Original F-01–F-10 IDs are preserved exactly as defined in the original R7-02 investigation (`B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md` lines 29-40) and reconciled in `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`. **Separate R7-01 findings** are added where the independent review of HEAD `d4a40d7` identified defects distinct from the R7-02 set. Status reflects **design coverage only**; no finding is marked fixed pending implementation and independent review.

### 7.1 Original R7-02 findings (F-01–F-10, preserved)

| ID | Finding (original definition) | Severity | Design coverage (Option C REV2) | Status |
|---|---|---|---|---|
| F-01 | Actual high-water values are not authenticated | High | Sign actual payload, version 2, refuse v1; fail-closed missing high-water (§6.1) | DESIGN ADDRESSES — OPEN |
| F-02 | Malformed high-water values bypass validation | High | Strict non-boolean int >= 0 validation; reject malformed (§6.1) | DESIGN ADDRESSES — OPEN |
| F-03 | Legacy recovery references survive re-enrollment | High | Invalidate legacy refs on load; nonce + single-use + consumed tracking (§6.3) | DESIGN ADDRESSES — OPEN |
| F-04 | Missing cross-process synchronization | High | `fcntl.flock(LOCK_EX)` per database around critical section (§6.2) | DESIGN ADDRESSES — OPEN |
| F-05 | Crash between DB commit and integrity publication | High | Lock-bounded window + signed intent journal reconciliation (§6.4, §6.5) | DESIGN ADDRESSES — OPEN |
| F-06 | Non-atomic enrollment | Medium | Two-phase intent + startup reconciliation (§6.6) | DESIGN ADDRESSES — OPEN |
| F-07 | Concurrent authorized mutations can be lost | Medium | Lock serializes writers; verify→mutate→commit→publish in one critical section (§6.2, §6.4) | DESIGN ADDRESSES — OPEN |
| F-08 | SQLite lock errors escape as raw exceptions | Medium | Explicit `timeout=`/`busy_timeout`; translate to `DatabaseIdentityError`; bounded retry (§6.7) | DESIGN ADDRESSES — OPEN |
| F-09 | Path-versus-inode sequence-key mismatch | Medium | Read dev:ino key everywhere enrollment/rollback read (§6.8); strict monotonicity | DESIGN ADDRESSES — OPEN |
| F-10 | Manifest counters unauthenticated or unused | Low | Sign top-level `sequence` in manifest payload; verify on load (§6.1) | DESIGN ADDRESSES — OPEN |

### 7.2 New R7-01 findings (separate from F-01–F-10)

| ID | Finding | Severity | Location (HEAD `d4a40d7`) | Design coverage | Status |
|---|---|---|---|---|---|
| R701-01 | **Alternate advancement-path integrity bypass:** `_advance_integrity_baseline()` and `_record_integrity()` do not enforce predecessor continuity, so SQL tamper followed by a direct call advances the authenticated manifest to the tampered hash. `publish_integrity_baseline()` correctly rejects this. | High | `app/content_integrity.py:461-528` (`_advance_integrity_baseline`); `app/db.py:876-903` (`_record_integrity`, calls `_advance_integrity_baseline` at line 903) | Mandatory predecessor-continuity backstop on every advancement entry point (§3, §6.4 step 5) | DESIGN ADDRESSES — OPEN |
| R701-02 | **Missing-high-water default-to-zero inconsistency:** `_record_integrity_sequence` defaults a missing integrity high-water to `0`, while `_check_integrity_rollback` raises when missing — permits sequence rollback to 1. | Medium | `app/content_integrity.py:206-214` | Fail-closed on missing high-water on advancement path; never default to 0 (§6.1) | DESIGN ADDRESSES — OPEN |

**Unresolved risks (carried forward):** combined rollback attack (F-01+F-02+F-03+F-09+F-10) and false-positive tamper rejection (F-05+F-07) are mitigated by the design but remain UNVERIFIED until implemented and tested. The R701-01 bypass means R7-01's "fixed" publication continuity is incomplete until the backstop is implemented. Privileged OS administrator / compromised application process remains out of scope (R7 honest limitation); the SQLite open-file TOCTOU window remains.

---

## 8. Test plan (REV2)

Tests verify the design; they do not remediate findings. All tests run SHADOW_SIM only.

### 8.1 Regression tests
- Existing R7 suites must remain green: `test_b18_r7_authenticated_content_integrity.py` (43 passed at R7-01) and `test_b18_r7_crash_consistency_adversarial.py` (32 passed at R7-01).
- New regression: v2 state payload signs actual high-water values; v1 state files refused; lowering high-water values rejected (`test_tampered_high_water_state_rejected` extended to value tampering).
- Malformed-value rejection matrix: `''`, `'abc'`, `-5`, `[]`, `{}`, `True`, `1.5` all raise `DatabaseIdentityError` (13 accepted on baseline → 0 accepted after fix).
- Missing high-water on advancement path fails closed (never defaults to 0) — addresses R701-02.
- Sequence advancement after re-enrollment: entry sequence > 1 (F-09 test that currently does not exist).
- Manifest top-level counter tampering rejected by signature verification (F-10).
- `test_protected_files_are_byte_identical` hash updates only for intentional, reviewed changes; not used to suppress failures.

### 8.2 Direct adversarial tests — tamper followed by each advancement API (R701-01)

For **each** baseline-advancement entry point (§4): `publish_integrity_baseline`, `_advance_integrity_baseline`, `_record_integrity`:
1. Tamper protected tables via direct SQL (bypass the application APIs).
2. Compute the tampered hash.
3. Invoke the advancement API with the tampered hash.
4. Assert: publication **fails closed** (raises `DatabaseIdentityError`), predecessor baseline and high-water preserved, subsequent reads fail closed.

Expected: `publish_integrity_baseline` already rejects (baseline behavior). `_advance_integrity_baseline` and `_record_integrity` must be fixed to also reject (REV2 requirement). This is the core adversarial coverage for R701-01.

### 8.3 Concurrency tests (cross-process, `multiprocessing.spawn`)
- C2 cross-process enrollment: two processes enrolling different databases → both manifest entries present (baseline: one lost). Previously reproduced as lost entry.
- C3 concurrent authorized mutations: two processes mutating the same database → both trades recorded, no `content-integrity check failed` false positives, no lost trades (baseline: 10/80 and 6/80 failures on R7 vs 0/80 on R6).
- Matched, order-controlled baseline comparison: 80 iterations per test per arm, R7-with-lock vs R6 baseline; target 0 failures on both arms for the concurrency tests.
- `test_concurrent_enrollment_fails_safely` and `test_r4_concurrent_role_initialization_fails_safely`: run under concurrency; `sqlite3.OperationalError: database is locked` must surface as `DatabaseIdentityError`, not escape raw (F-08).

### 8.4 Crash-injection tests
- Crash after DB commit, before publication: DB ahead of baseline → reads fail closed; recovery via intent journal re-publishes or fails closed.
- Crash after intent written, before DB commit: intent discarded; no partial state.
- Crash after publication, before intent marked complete: intent marked complete idempotently; no duplicate baseline.
- Torn manifest file, rollback-state tampering, high-water state unreadable → fail closed (`test_recovery_cannot_proceed_while_high_water_state_is_unreadable`).
- `test_recovery_requires_independent_authorization`: every recovery reference rejected; no caller-supplied authorization string succeeds (F-03, R701 legacy handling).

---

## 9. Unresolved questions

1. **`B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` is not on disk.** Its claims (cross-process enrollment reproduction C2, SQLite lock-escape reproduction, §5.2) are cited only via `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`. If the file is recovered, re-verify its F-01–F-10 numbering against the authoritative mapping before treating its findings as settled.
2. **Lock granularity:** per-database lock file vs single directory lock — trade-off between concurrency and implementation complexity; decide at implementation time (single-host SHADOW_SIM makes either acceptable).
3. **Whether a future independent operator-approval mechanism will be added for recovery.** The design deliberately does not invent one (R7 constraint); if one is added later, recovery references must be nonces bound to `(identity, expected_sequence, expected_hash)` and single-use/consumed.
4. **Mutation authorization context:** whether to add an explicit token/context issued by `verify_integrity_baseline` and presented to `_advance_integrity_baseline`, in addition to the predecessor-continuity backstop. The backstop alone closes the bypass; the token is defense in depth.
5. **CI-equivalent test execution:** run from worktree root `APEX-1M-Foundation-Remediated-v0.3.0/` using `requirements-ci.txt` (`pytest==8.4.2`); the environment default is pytest 9.2.0. No GitHub API/network access for CI verification; `.github/workflows/offline-quality.yml` is the CI file.

---

## 10. Readiness verdict (REV2, re-evaluated)

**Architecture: complete (REV2).** Option C (REV2) — cross-process `fcntl.flock` critical section around verify→mutate→commit→publish, signed intent journal as crash-recovery backstop, **plus mandatory predecessor-continuity backstop on every baseline-advancement entry point** — is the recommended design. It closes the R701-01 bypass that the original R7-01 fix left open, preserves the R7 baseline-outside-DB authenticity boundary, reuses the R7-01 primitives, and addresses all ten findings F-01–F-10 plus the new R7-01 findings R701-01/R701-02 at the design level.

**Implementation: not started.** No code changes have been made for R7-02, and critically, **no code change has been made to close the R701-01 bypass** in `_advance_integrity_baseline`/`_record_integrity`. All findings remain OPEN pending implementation and independent review.

**Overall B-18 R7 readiness: BLOCKED (more severely than before REV2).**
- B-18 R7-01 (authenticated content integrity) is **implemented and committed** (`82c916d`) but now confirmed to contain a HIGH-severity bypass (R701-01) in `_advance_integrity_baseline`/`_record_integrity`. R7-01's publication-continuity fix is incomplete until the predecessor-continuity backstop is added to every advancement entry point.
- B-18 R7-02 (this integrated remediation) is a design only; not implemented, not tested against the design, not independently reviewed.
- B-18 remains BLOCKED pending B-17 (production broker-date authenticity); production date advancement remains fail-closed.
- G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only.

**Deliverable path:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2.md`
