# B-18 R7: Integrated Remediation Architecture — Plan

**Repository:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
**Worktree root / CI directory:** `APEX-1M-Foundation-Remediated-v0.3.0/`
**Branch:** `remediation/b18-r7-authenticated-content-integrity`
**Implementation commit:** `82c916d17f55d821e86c636277cc79c1fd03000a` (R7-01)
**Report commit:** `0d56cec6aa8096b86f487b1882800b1bae149838`
**HEAD:** `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead`
**R6 baseline:** `434ac232988a14631f24dcee6deb11747e242262`
**Authoritative finding IDs:** original R7-02 `B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md` lines 29-40 (reconciled in `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`)
**Verified SHA-256 of R7-02 report:** `0e8003d82e584e84d5dec247a838f28e2b2ab624e0cb2ff4ffeef7f0b8f52ccc`

---

## 1. Purpose, scope, and constraints

This document is **architecture planning only**. It compares candidate remediation architectures for the B-18 R7 trust-state integrity, concurrency, and crash-consistency findings, and defines the design that the implementation should follow. It is not an implementation, and it contains no code changes, commits, pushes, merges, or deployments.

**Constraints observed:**
- No source-code modification, commit, push, merge, or deployment in this task.
- Findings are **not** marked fixed merely because a proposed design addresses them; every finding remains OPEN pending implementation and independent review.
- No existing security control is weakened; no APEX-1M functionality is reduced.
- SHADOW_SIM only. G1 remains BLOCKED. Phase 2.3 is NOT AUTHORIZED. No broker/MT5/XM connection, no live execution, no VPS modification.
- PR #1 and PR #3 remain open, draft, and unmerged.
- B-18 remains BLOCKED pending B-17 (production broker-date authenticity). Production date advancement must remain fail-closed.

**Source note:** `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` is referenced by `B18_R7_CORRECTED_FINDING_TRACEABILITY.md` but is **not present on disk** at the expected path; its claims could not be independently verified and are treated as secondary. All other findings below are verified against source at HEAD `d4a40d7`.

---

## 2. Current state baseline (what R7-01 did and what remains)

R7-01 (commit `82c916d`) correctly addressed the authorization boundary:
- `publish_integrity_baseline` now enforces **predecessor continuity** — the current DB state must match the authenticated predecessor baseline's `canonical_hash` before a successor is published; out-of-band tampering fails closed and the old baseline/high-water are preserved.
- Added `_advance_integrity_baseline` as the authorized post-mutation publication path (mutation API establishes the predecessor via `verify_integrity_baseline` before mutating).
- Removed recovery-reference provisioning from `init_db()`/`enroll_database()`; `reestablish_integrity_baseline()` fails closed ("not authorized") for every reference — recovery requires offline/manual restoration.
- Commit-before-publication ordering preserved and reviewed across all mutation callers.

**What R7-01 explicitly did NOT address (per `B18_R7_CORRECTED_FINDING_TRACEABILITY.md` §11):** R7-02 supplied no change description, so none of the trust-state integrity, concurrency, or crash-consistency findings were modified. The full F-01–F-10 set remains open (see §8). Verified defect locations at HEAD:

| Finding | Verified location (HEAD `d4a40d7`) | Defect |
|---|---|---|
| F-01 | `app/database_identity.py:281-295` `_state_payload`/`_verify_state_signature` | Signature covers `{"version":1,"entries":{}}` constant; actual per-DB high-water values live at unsigned top-level state keys |
| F-02 | `app/database_identity.py:412-415`; `app/content_integrity.py:208-211` | `except (TypeError, ValueError): last = None`/`0` — malformed high-water values bypass the monotonicity check |
| F-03 | `app/database_identity.py:434-522`, `:485-486` | Re-enrollment preserves legacy `recovery_references`; new provisioning removed but legacy refs remain exploitable |
| F-04 | `app/database_identity.py:149-193` (`_atomic_write_json`), `:271-301` (`_write_state`); `app/content_integrity.py:227-243`; in-process `threading.Lock()` only | Atomic single writes exist, but no cross-process lock around read-modify-write trust-state operations |
| F-05 | `app/db.py:529+`; `app/content_integrity.py:432-524` | DB `COMMIT` then external manifest publication in a separate connection — crash in the window wedges the system |
| F-06 | `app/database_identity.py:434-522` `enroll_database` | Sequential DB txn → manifest → sequence → baseline; no intent/journal, interrupted enrollment leaves false success |
| F-07 | `app/db.py:529-539`; R7-02 §5.4 (10/80 concurrent failures R7 vs 0/80 R6) | Writer A commits + publishes; Writer B's `verify_integrity_baseline` sees DB ahead of stale manifest → false-positive tamper rejection, trade lost |
| F-08 | `app/db.py:144` `__enter__`; `:833` `get_connection` | `sqlite3.connect()` with no `timeout=`; `sqlite3.OperationalError: database is locked` escapes raw |
| F-09 | `app/database_identity.py:491` reads `state.get(canonical_path, ...)`; `:424` `_record_sequence` writes dev:ino key | Enrollment reads path key (never written, always 0 → sequence always 1); rollback check inert |
| F-10 | `json/manifest.py` top-level `sequence` (documented limitation) | Manifest counter unsigned and unread during verification; tampering accepted |

---

## 3. Architecture options compared

Three architectures are compared. Each is evaluated against the findings it addresses, the authenticity boundary (baseline stored **outside** the database, HMAC-signed via `app.config` key custody), cross-process safety, and crash recovery at the commit/publication boundary.

### Option A — Authenticated integrity-manifest write-ahead journal

**Mechanism.** Before any mutation, the caller writes a signed write-ahead INTENT record to the external integrity manifest (or a companion journal file): `{database, predecessor_hash, intended_new_hash, integrity_sequence, nonce, issued_at, status:"pending"}`, HMAC-signed. The DB transaction commits, then publication writes the successor baseline and marks the intent complete. On recovery, a pending intent is reconciled: if DB hash == intended_new_hash, re-publish (idempotent, predecessor-checked) and mark complete; if DB hash differs (crash mid-mutation / rollback), discard the intent and fail closed.

| Strength | Weakness |
|---|---|
| Closes the F-05 commit/publication window explicitly; recovery can resume or abort an in-flight publication | Adds a second external persistence resource (journal/manifest) that itself needs cross-process locking (F-04 not solved by the journal alone) |
| Every intent is signed and predecessor-chained, so a tampered or replayed intent is rejected (authentic manifest) | Higher complexity: two-phase commit across DB + journal + manifest, with crash states at each boundary |
| Intent nonce + sequence gives replay prevention and monotonicity | Still needs a cross-process lock to serialize concurrent writers (F-07) |

### Option B — Database-backed transactional staging/publication

**Mechanism.** The pending successor baseline is staged in a dedicated in-DB table inside the same SQLite transaction as the mutation. After `COMMIT`, a publication step reads the staged row and writes it to the external signed manifest. Recovery replays committed-but-unpublished stages on startup.

| Strength | Weakness |
|---|---|
| DB transaction atomicity covers mutation + staging in one unit (F-05/F-06 partially) | **Violates the R7 authenticity boundary**: the baseline/stage lives inside the database, so an attacker or process that controls the DB file can forge a staged successor. R7 deliberately moved the baseline OUTSIDE the DB (`app/db.py` header note) so DB-level tampering cannot recompute a matching baseline |
| Simple crash recovery: scan staged rows on startup | Cross-process manifest publication after commit still races (F-04/F-07) unless locked |
| | Requires trusting DB-internal state that R7-01 explicitly removed from the trust boundary |

### Option C (recommended) — Cross-process lock around a verify→mutate→commit→publish critical section, with a signed intent journal as the crash-recovery backstop

**Mechanism.** A single cross-process (`fcntl.flock LOCK_EX`) lock guards the entire critical section per database: acquire lock → `verify_integrity_baseline` (predecessor) → `BEGIN IMMEDIATE` → mutate → `COMMIT` → `_advance_integrity_baseline` (publish successor) → release lock. A minimal signed INTENT record is written before commit so recovery can detect and reconcile a crash between commit and publication. Reads acquire a shared/short lock so they never observe a mid-publication state. This builds directly on the R7-01 primitives (`_advance_integrity_baseline`, predecessor continuity, fail-closed recovery) and keeps the baseline outside the DB.

| Strength | Weakness |
|---|---|
| Serializes writers under one lock → no lost mutations (F-07), no read/write interleaving (F-04) | Lock is a serialization point; acceptable for single-host SHADOW_SIM deployments (multi-process is already the only deployment where these defects manifest) |
| Publication happens inside the lock immediately after commit → crash window minimized and bounded (F-05) | A crash after commit but before lock release still leaves a detectable dirty state; the intent journal is the recovery backstop |
| Keeps the authenticated baseline outside the database (preserves R7 boundary) | Does not by itself fix high-water authentication (F-01/F-02), malformed values, sequence-key mismatch (F-09), or counter signing (F-10) — those are separate, orthogonal fixes defined in §5 |
| `fcntl.flock` is released automatically on process death / fd close → no stale lock, no orphaned critical section | None material |

### Comparison summary

| Dimension | Option A: signed WAL journal | Option B: DB-backed staging | Option C: lock + intent journal (recommended) |
|---|---|---|---|
| Preserves baseline-outside-DB boundary | Yes | **No** (stage inside DB) | Yes |
| F-05 crash window (commit→publish) | Journal-backed recovery | Staged row replay | Lock-bounded window + intent recovery |
| F-07 lost concurrent mutations | Needs separate lock | DB txn helps, manifest write still races | **Lock serializes writers** |
| F-04 cross-process sync | Journal itself needs locking | Partial (DB locks, manifest doesn't) | **`fcntl.flock` explicit** |
| Complexity | High | High | Medium (builds on R7-01) |
| Reuse of R7-01 primitives | Partial | Low | **High** |

**Recommendation:** adopt Option C as the core architecture, using Option A's signed intent journal strictly as the crash-recovery backstop at the commit/publication boundary. Option B is rejected because it reintroduces DB-internal baseline forgery, contradicting the R7 design principle verified in `app/db.py` header notes.

---

## 4. Recommended design — definition

### 4.1 Authenticated manifest and high-water structure (addresses F-01, F-02, F-10)

**High-water state (`database_identity_state.json`):**
- `_state_payload()` returns the ACTUAL per-database payload, not the constant: `{"version": 2, "entries": {<dev:ino key | integrity key>: <value>, ...}}` with the `"sig"` key excluded from the signed payload.
- Bump state format to `version: 2`; refuse to load `version: 1` files (fail closed, require offline regeneration) — this also invalidates any pre-existing unsigned high-water state.
- Each state entry recorded as `{dev:ino: {"sequence": N, "integrity_sequence": M, "updated_at": ts}}`.
- F-02: Replace the coercion `except (TypeError, ValueError): last = None/0` in `_check_rollback`, `_record_sequence`, `_record_integrity_sequence` (and equivalent in `content_integrity.py`) with strict validation: value must be a non-boolean integer >= 0; non-numeric, negative, boolean, float, list, and dict values raise `DatabaseIdentityError`.

**Manifests (`database_identity_manifest.json`, `content_integrity_manifest.json`):**
- F-10: Include the top-level `sequence` counter in the HMAC-signed payload (sign `{"version", "sequence", "entries"}`), so counter tampering invalidates the signature. Verify the signed counter during manifest load.
- Keep entries bound to `(path, role, fingerprint, dev, ino, sequence, canonical_hash, registered_at, updated_at)` with per-entry signatures.

### 4.2 Cross-process lock ownership and lifecycle (addresses F-04, F-07)

- Introduce a cross-process lock via `fcntl.flock(LOCK_EX)` on a dedicated lock file, e.g. `~/.config/apex-1m/<db-stem>.lock` (one per database; a single directory lock is an acceptable simpler variant with larger blast radius).
- **Ownership:** the process/thread that acquires `LOCK_EX` owns the critical section for one database. Lock is acquired before `verify_integrity_baseline` and held through `COMMIT` → `_advance_integrity_baseline` publication.
- **Lifecycle:** `flock(LOCK_EX, blocking with timeout)` → critical section → `flock(LOCK_UN)` + close fd in `finally`. Because `flock` is released automatically when the file descriptor closes or the process dies, there are no stale locks after a crash.
- **Read path:** `verify_integrity_baseline` acquires at least a shared/short-lived lock so reads never observe a baseline mid-publication; simplest correct option is to reuse the same exclusive lock for the read-verify that gates a mutation.
- **Contention:** combine with an explicit SQLite `busy_timeout` (see §4.7). `flock` blocks the caller; SQLite busy timeout handles intra-process WAL contention.
- Scope: SHADOW_SIM single-host; multi-process deployment is the only mode where these defects are reachable, which is exactly where the lock applies.

### 4.3 Recovery-reference replay prevention (addresses F-03)

- R7-01 removed new provisioning: `enroll_database()` no longer writes `recovery_references`, and no independent operator-approval mechanism exists. Keep that.
- **Legacy invalidation:** on manifest load / `validate_database_identity`, treat any pre-existing `recovery_references` list as **unauthorized** unless it carries the new-format binding (see below). Legacy references issued before R7 are not honored for `reestablish_integrity_baseline`.
- **New-format binding (defensive, should an approval mechanism ever be added):** any future recovery reference must be a single-use nonce bound to `(database identity, expected_sequence, expected_hash, issued_at)` and recorded as consumed (signed) in the manifest after one successful recovery. Reuse of a consumed reference fails closed.
- `reestablish_integrity_baseline` continues to require `expected_hash` matching `compute_integrity_hash(conn)` and fails closed on mismatch; it remains not invokable by a caller-supplied authorization string. Recovery is offline/manual.

### 4.4 Database transaction and integrity-publication ordering (addresses F-05, F-07)

**Ordered critical section (all under the cross-process lock):**
1. Acquire `fcntl.flock(LOCK_EX)` for the database.
2. `verify_integrity_baseline(conn, db_path, expected_role=...)` — establishes the authenticated predecessor baseline and anti-rollback sequence.
3. Write signed INTENT record (status=`pending`, predecessor hash, intended new hash, sequence, nonce) to the external manifest/journal. ← write-ahead journal
4. `BEGIN IMMEDIATE` → mutate protected tables → `COMMIT`.
5. `_advance_integrity_baseline(db_path, role, compute_integrity_hash(conn))` — publish the signed successor externally (predecessor continuity re-verified inside this call).
6. Mark the INTENT record `complete` (or delete it).
7. Release lock (`LOCK_UN` + close fd) in `finally`.

**Ordering rule:** publication **always follows** commit; the DB transaction and external manifest are separate resources and cannot be committed atomically (unchanged, per R7-01 Issue 3). The lock makes this ordering safe: no other writer can observe state between commit and publication. A publication failure leaves the DB mutated but the baseline stale → reads fail closed (current R7 behavior preserved); recovery (§4.5) reconciles.

### 4.5 Crash recovery at every commit/publication boundary (addresses F-05)

The signed INTENT record (write-ahead journal) defines recovery at each boundary:

| Crash point | State on disk | Recovery action |
|---|---|---|
| Before INTENT written | Nothing changed | Clean slate; no action |
| After INTENT (pending), before DB commit | Manifest has pending intent; DB unchanged | Discard intent (no DB effect); fail closed, require re-enrollment/recovery |
| After DB commit, before publication | DB has new state; manifest baseline stale + pending intent | On next startup/verify: compute DB hash; if it == intended_new_hash, re-publish successor (idempotent, predecessor-checked) and mark intent complete; else fail closed |
| After publication, before intent marked complete | DB + baseline consistent; intent still pending | Mark intent complete (idempotent) |
| After lock release | Fully consistent | No action |

If no intent exists and the DB is ahead of the baseline (the pre-R7-01 wedge), recovery fails closed: `reestablish_integrity_baseline` with offline/manual authorization; no in-product automatic blessing. This is the existing R7-01 fail-closed posture, preserved.

### 4.6 Atomic enrollment and re-enrollment (addresses F-06)

**Two-phase enrollment under the cross-process lock:**
1. Write signed enrollment INTENT to manifest/journal (status=`pending`, role, fingerprint, dev:ino, sequence).
2. DB transaction: create `database_identity` table, write fingerprint (`PRAGMA application_id`), insert role row → `COMMIT`.
3. `_create_initial_baseline` — write initial signed integrity baseline externally.
4. Write signed manifest entry; mark enrollment INTENT complete.

**Startup reconciliation of pending enrollment intents:**
- DB identity row present, manifest entry absent → complete enrollment (write manifest entry + baseline).
- Manifest entry present, DB row absent → roll back (delete manifest entry; fail closed).
- Neither present → clean slate.

**Re-enrollment:** idempotent; never silently relabels a conflicting role or fingerprint; never preserves legacy `recovery_references` (they are invalidated on load per §4.3). Enrollment failure at any step leaves no partial, falsely-successful state.

### 4.7 SQLite contention handling (addresses F-08)

- Set an explicit `timeout=` (e.g., 30s) and `PRAGMA busy_timeout` on every connection: `ApexDB.__enter__` (`app/db.py:143`) and `get_connection` (`app/db.py:833`) currently call `sqlite3.connect()` with no timeout.
- Translate `sqlite3.OperationalError` containing "database is locked" / busy into `DatabaseIdentityError` so callers handle a domain-appropriate exception instead of a raw SQLite error.
- Keep WAL mode (`PRAGMA journal_mode=WAL`) and `synchronous=FULL`; add bounded retry with backoff for transient contention.

### 4.8 Database identity and sequence monotonicity (addresses F-09)

- Fix key construction so reads and writes use the **same** dev:ino key: `_record_sequence` already writes `state[_state_key(...)]` (dev:ino); `enroll_database` (`app/database_identity.py:491`) must read `state.get(_state_key(canonical_path, identity), ...)` instead of `state.get(canonical_path, ...)`; `_check_rollback` likewise must read the dev:ino key, never the path key.
- Enforce strict monotonicity: `new_sequence > high_water`; equality or regression raises `DatabaseIdentityError`.
- Identity remains bound to `PRAGMA application_id` fingerprint + `(dev, ino)`, with the manifest as the authoritative source and the in-DB cross-check row as a non-contradicting cross-check. Path-alias/hardlink handled via dev:ino fallback (`_find_entry`).

---

## 5. F-01 through F-10 mapping (original finding IDs)

Finding IDs are preserved exactly as defined in the original R7-02 investigation (`B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md` lines 29-40) and reconciled in `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`. Status reflects **design coverage only**; no finding is marked fixed pending implementation and independent review.

| ID | Finding (original definition) | Severity | Design coverage (Option C) | Status |
|---|---|---|---|---|
| F-01 | Actual high-water values are not authenticated | High | Sign actual payload, version 2, refuse v1 (§4.1) | DESIGN ADDRESSES — OPEN |
| F-02 | Malformed high-water values bypass validation | High | Strict non-boolean int >= 0 validation; reject malformed (§4.1) | DESIGN ADDRESSES — OPEN |
| F-03 | Legacy recovery references survive re-enrollment | High | Invalidate legacy refs on load; nonce + single-use + consumed tracking (§4.3) | DESIGN ADDRESSES — OPEN |
| F-04 | Missing cross-process synchronization | High | `fcntl.flock(LOCK_EX)` per database around critical section (§4.2) | DESIGN ADDRESSES — OPEN |
| F-05 | Crash between DB commit and integrity publication | High | Lock-bounded window + signed intent journal reconciliation (§4.4, §4.5) | DESIGN ADDRESSES — OPEN |
| F-06 | Non-atomic enrollment | Medium | Two-phase intent + startup reconciliation (§4.6) | DESIGN ADDRESSES — OPEN |
| F-07 | Concurrent authorized mutations can be lost | Medium | Lock serializes writers; verify→mutate→commit→publish in one critical section (§4.2, §4.4) | DESIGN ADDRESSES — OPEN |
| F-08 | SQLite lock errors escape as raw exceptions | Medium | Explicit `timeout=`/`busy_timeout`; translate to `DatabaseIdentityError`; bounded retry (§4.7) | DESIGN ADDRESSES — OPEN |
| F-09 | Path-versus-inode sequence-key mismatch | Medium | Read dev:ino key everywhere enrollment/rollback read (§4.8); strict monotonicity | DESIGN ADDRESSES — OPEN |
| F-10 | Manifest counters unauthenticated or unused | Low | Sign top-level `sequence` in manifest payload; verify on load (§4.1) | DESIGN ADDRESSES — OPEN |

**Unresolved risks (carried forward from R7-02):** combined rollback attack (F-01+F-02+F-03+F-09+F-10) and false-positive tamper rejection (F-05+F-07) are mitigated by the design but remain UNVERIFIED until implemented and tested. Privileged OS administrator / compromised application process remains out of scope (R7 honest limitation); the SQLite open-file TOCTOU window remains.

---

## 6. Test plan

Tests verify the design; they do not remediate findings. All tests run SHADOW_SIM only.

### 6.1 Regression tests
- Existing R7 suites must remain green: `test_b18_r7_authenticated_content_integrity.py` (43 passed at R7-01) and `test_b18_r7_crash_consistency_adversarial.py` (32 passed at R7-01).
- New regression: v2 state payload signs actual high-water values; v1 state files refused; lowering high-water values rejected (`test_tampered_high_water_state_rejected` extended to value tampering).
- Malformed-value rejection matrix: `''`, `'abc'`, `-5`, `[]`, `{}`, `True`, `1.5` all raise `DatabaseIdentityError` (13 accepted on baseline → 0 accepted after fix).
- Sequence advancement after re-enrollment: entry sequence > 1 (F-09 test that currently does not exist).
- Manifest top-level counter tampering rejected by signature verification (F-10).
- `test_protected_files_are_byte_identical` hash updates only for intentional, reviewed changes; not used to suppress failures.

### 6.2 Concurrency tests (cross-process, `multiprocessing.spawn`)
- C2 cross-process enrollment: two processes enrolling different databases → both manifest entries present (baseline: one lost). Previously reproduced as lost entry.
- C3 concurrent authorized mutations: two processes mutating the same database → both trades recorded, no `content-integrity check failed` false positives, no lost trades (baseline: 10/80 and 6/80 failures on R7 vs 0/80 on R6).
- Matched, order-controlled baseline comparison: 80 iterations per test per arm, R7-with-lock vs R6 baseline; target 0 failures on both arms for the concurrency tests.
- `test_concurrent_enrollment_fails_safely` and `test_r4_concurrent_role_initialization_fails_safely`: run under concurrency; `sqlite3.OperationalError: database is locked` must surface as `DatabaseIdentityError`, not escape raw (F-08).

### 6.3 Crash-injection tests
- Crash after DB commit, before publication: DB ahead of baseline → reads fail closed; recovery via intent journal re-publishes or fails closed.
- Crash after intent written, before DB commit: intent discarded; no partial state.
- Crash after publication, before intent marked complete: intent marked complete idempotently; no duplicate baseline.
- Torn manifest file, rollback-state tampering, high-water state unreadable → fail closed (`test_recovery_cannot_proceed_while_high_water_state_is_unreadable`).
- `test_recovery_requires_independent_authorization`: every recovery reference rejected; no caller-supplied authorization string succeeds.

---

## 7. Unresolved questions

1. **`B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` is not on disk.** Its claims (cross-process enrollment reproduction C2, SQLite lock-escape reproduction, §5.2) are cited only via `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`. If the file is recovered, re-verify its F-01–F-10 numbering against the authoritative mapping before treating its findings as settled.
2. **Lock granularity:** per-database lock file vs single directory lock — trade-off between concurrency and implementation complexity; decide at implementation time (single-host SHADOW_SIM makes either acceptable).
3. **Whether a future independent operator-approval mechanism will be added for recovery.** The design deliberately does not invent one (R7 constraint); if one is added later, recovery references must be nonces bound to `(identity, expected_sequence, expected_hash)` and single-use/consumed.
4. **CI-equivalent test execution:** run from worktree root `APEX-1M-Foundation-Remediated-v0.3.0/` using `requirements-ci.txt` (`pytest==8.4.2`); the environment default is pytest 9.2.0. No GitHub API/network access for CI verification; `.github/workflows/offline-quality.yml` is the CI file.

---

## 8. Readiness verdict

**Architecture: complete.** Option C (cross-process `fcntl.flock` critical section around verify→mutate→commit→publish, with a signed intent journal as the crash-recovery backstop) plus the orthogonal integrity fixes in §4.1, §4.7, §4.8 is the recommended design. It preserves the R7 baseline-outside-DB authenticity boundary, reuses the R7-01 primitives (predecessor continuity, `_advance_integrity_baseline`, fail-closed recovery), and addresses all ten findings F-01–F-10 at the design level.

**Implementation: not started.** No code changes have been made for R7-02. All findings remain OPEN pending implementation.

**Overall B-18 R7 readiness: BLOCKED.**
- B-18 R7-01 (authenticated content integrity) is implemented and committed (`82c916d`).
- B-18 R7-02 (this integrated remediation) is a design only; not implemented, not tested against the design, not independently reviewed.
- B-18 remains BLOCKED pending B-17 (production broker-date authenticity); production date advancement remains fail-closed.
- G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only.

**Deliverable path:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_INTEGRATED_REMEDIATION_PLAN.md`
