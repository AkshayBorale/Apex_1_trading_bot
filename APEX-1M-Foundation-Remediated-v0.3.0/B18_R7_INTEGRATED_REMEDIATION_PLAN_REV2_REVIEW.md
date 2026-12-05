# B-18 R7 — REV2 Independent Architecture Security Review & Finalization

**Assignment:** Independent security architecture review of `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2.md`  
**Mode:** Read-only investigation, adversarial design review, architecture finalization  
**Implementation authorization:** NOT GRANTED  
**Primary deliverable:** this document (architecture review only; no source modified)

---

## 1. Source evidence inspection

Every document listed in section 2 of the assignment was checked for existence before being treated as authoritative.

| Document | Expected path | Present on disk? | SHA-256 / notes |
|---|---|---|---|
| R7-02 investigation | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md` | YES | `0e8003d82e584e84d5dec247a838f28e2b2ab624e0cb2ff4ffeef7f0b8f52ccc` — matches the authoritative SHA-256 given in REV2 §1 and the corrected traceability document §5 |
| REV2 plan (under review) | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2.md` | YES | `c44af15eb329fa2c9262d39c9f9bbca4ce989967c905a59aeb3c3a131619847b`; 311 lines; inspected in full (lines 1–311) |
| Corrected finding traceability | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_CORRECTED_FINDING_TRACEABILITY.md` | YES | `814364fb1f4028781a250de8cc2191daaad56965006dc6b37931c212b9ba8481` |
| R7-01 remediation report | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md` | YES | `efaf13877f16320081e8e2d363deaacc0d2973f12c388def33dad59ef229d50e` |
| Original R7-01 plan | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_INTEGRATED_REMEDIATION_PLAN.md` | YES | `f142ceedf5c5a77f4a5d91698f8459ba80dc249433b27c44a6351f1ff6078c6a` |
| Additional code-path investigation | `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` | **NO** | Referenced by `B18_R7_CORRECTED_FINDING_TRACEABILITY.md` and REV2 §2/§9; not present on disk at the expected path. Claims treated as secondary and unverified, per the assignment instruction. |
| R7-01 remediation report | `R7_01_REMEDIATION_REPORT.md` | **NO** | Not present on disk. Treated as absent; no contents fabricated. |

**Source commits (verified present in local git):**
- R7-01 implementation commit `82c916d17f55d821e86c636277cc79c1fd03000a` — object exists.
- R7-01 report commit `0d56cec6aa8096b86f487b1882800b1bae149838` — "B-18 R7 remediation report: authenticated publication continuity and fail-closed recovery" — object exists.
- HEAD of the reviewed branch `remediation/b18-r7-authenticated-content-integrity`: `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` — object exists.
- R6 baseline: `434ac232988a14631f24dcee6deb11747e242262`.

**Worktree:** CI directory / worktree root is `APEX-1M-Foundation-Remediated-v0.3.0/` (confirmed). The app source inspected live on disk:
- `app/content_integrity.py` (649 lines) — `_advance_integrity_baseline` (461–528), `publish_integrity_baseline` (375–459), `_record_integrity_sequence` (198–214), `_check_integrity_rollback` (173–196), `_find_entry` (217–235).
- `app/database_identity.py` (649 lines) — `_state_payload` (281–287), `_verify_state_signature` (289–295), `_write_state` (298–302), `_record_sequence` (421–431), `_check_rollback` (398–418), `enroll_database` (434–522), `validate_database_identity` (551–636), `_atomic_write_json` (149–193), `_read_json_file` (195–226), manifest/state readers.
- `app/db.py` (1515 lines) — `ApexDB.__enter__` (136–159), `get_connection` (833–841), `_record_integrity` (876–903).
- No `fcntl.flock`, `LOCK_EX`, or `fcntl` usage exists anywhere under `app/` (search returned 0 results).

**Absences recorded, not substituted:** `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` and `R7_01_REMEDIATION_REPORT.md` are unavailable; their claims are not used as authoritative evidence. REV2 already makes the same treatment for the additional-code-path document (§2 source note, §9 unresolved question 1).

---

## 2. Review of the existing REV2 plan

REV2 was inspected section by section (lines 1–311). Classification of each major design decision:

| REV2 area | Classification | Assessment |
|---|---|---|
| §1–2 Purpose/scope, baseline state | Correct and sufficiently specified | Accurately describes R7-01 state and the confirmed `_advance_integrity_baseline` bypass. Correctly notes `_advance_integrity_baseline` and `_record_integrity` lack predecessor continuity while `publish_integrity_baseline` has it. |
| §3 Mandatory requirement — predecessor continuity | Correct and sufficiently specified | Non-negotiable requirement; correctly identifies that function privacy (`_` prefix) is not an authorization boundary. |
| §4 Baseline-advancement call graph | Correct but incomplete | Lists the right entry points (`publish_integrity_baseline`, `_advance_integrity_baseline`, `_record_integrity`, db.py mutation call sites) and correctly marks the two internal ones VULNERABLE. Does not enumerate imported aliases, recovery APIs, or test-seeding helpers as separate rows, though the text covers `_record_integrity` as the test-seeding helper. |
| §5 Architecture options | Correct and sufficiently specified | Option C recommended; Option B correctly rejected (violates baseline-outside-DB boundary); Option A's journal correctly relegated to crash backstop, not authorization. Correctly notes the lock alone does NOT close the bypass — predecessor-continuity backstop inside `_advance_integrity_baseline` is mandatory. |
| §6.1 Authenticated manifest / high-water structure | Correct but incomplete | Correctly identifies `_state_payload` signing a constant (F-01), the missing-high-water default-to-0 inconsistency (R701-02), malformed-value coercion (F-02), and signing the manifest top-level `sequence` (F-10). Does not fully specify canonical serialization, HMAC algorithm, key identity/ownership, role binding, manifest generation, replay protection, durable fsync beyond `_atomic_write_json`, or exact validation behavior for empty strings / booleans / floats / lists / dicts / duplicate identities / stale generations / rollback / unsupported versions. |
| §6.2 Cross-process locking | Correct but incomplete | Correctly recommends `fcntl.flock(LOCK_EX)` per database, automatic release on fd close / process death, shared-vs-exclusive distinction, busy_timeout combination. Does not specify lock-file location, stable lock-file identity, acquisition order, timeout/retry values, lock-file replacement behavior, database rename/replacement while lock held, symlink handling (beyond `_read_json_file` O_NOFOLLOW for identity files), or a comparison with a concrete alternative mechanism. |
| §6.3 Recovery-reference replay prevention | Correct but incomplete | Correctly keeps legacy references invalidated and fail-closed; notes no operator-approval mechanism exists. Does not fully specify single-use enforcement, nonce generation, scope binding, expiration, atomic consumption, cross-process replay protection. Correctly does NOT invent an operator-approval mechanism. |
| §6.4 Transaction / publication ordering | Correct but incomplete | Correctly orders verify→mutate→commit→publish under the lock with predecessor backstop at step 5. Does not explicitly state which steps are inside vs outside the SQLite transaction, nor an exact numbered sequence including intent durability and durable completion. |
| §6.5 Crash recovery | Correct but incomplete | Correctly defines 5 crash boundaries and recovery actions, with fail-closed for the pre-R7-01 wedge. Does not cover all 8 sub-states the assignment demands (e.g., journal record modified/removed, process terminated during recovery, journal replay attempted). |
| §6.6 Atomic enrollment / re-enrollment | Correct but incomplete | Correctly describes two-phase intent and startup reconciliation states. Does not cover process death during enrollment, conflicting identity, or explicit "retry must not report success while baseline missing" beyond "leaves no partial, falsely-successful state." |
| §6.7 SQLite contention | Correct but incomplete | Correctly identifies missing `timeout=` at `db.py:144` and `:833`, raw `OperationalError` escape, WAL + `synchronous=FULL`, retry with backoff, translation to `DatabaseIdentityError`. Does not specify `BEGIN IMMEDIATE`, retry limit, backoff curve, cancellation, idempotency, or operation preservation. |
| §6.8 Database identity / sequence monotonicity | Correct but incomplete | Correctly identifies the path-key vs dev:ino mismatch (`enroll_database` reads `state.get(canonical_path, ...)` at :491 while `_record_sequence` writes dev:ino key at :424), strict monotonicity, identity bound to fingerprint + dev:ino. Does not cover symlink, hard link, device change, path normalization, database copy, or identity re-enrollment explicitly. |
| §7 F-01–F-10 + R7-01 mapping | Correct and sufficiently specified | Original F-01–F-10 IDs preserved exactly with original definitions and severities; R701-01 and R701-02 added as separate findings. All rows marked DESIGN ADDRESSES — OPEN (not "fixed"). |
| §8 Test plan | Correct but incomplete | Covers regression, adversarial tamper-per-API, concurrency (C2/C3), crash injection. Does not cover the full matrix the assignment demands (forged HMAC, missing HMAC, whole-file rollback, truncated file, partial replacement, lock holder killed, waiting process killed, lock-file replacement, database replacement while lock held, concurrent recovery, per-step crash injection after every durable step, duplicate operation ID, etc.). |
| §9 Unresolved questions | Correct and sufficiently specified | Five questions listed; accurate (missing doc, lock granularity, operator-approval, mutation authorization token, CI-equivalent test execution). |
| §10 Readiness verdict | Correct | Verdict: BLOCKED; implementation not started; bypass not fixed in code; all findings OPEN pending implementation and independent review. |

**Confirmed design defects in REV2** (defects *in the plan itself*, not just in source):
1. **Manifest format under-specified** (§6.1): no canonical serialization, HMAC algorithm, key identity/ownership, role binding, manifest generation, replay protection, durable fsync contract, or exhaustive invalid-value validation behavior (empty strings, booleans, floats, lists, dicts, duplicate identities, stale generations, rollback attempts, unsupported versions). Freebuff could not implement the manifest securely from REV2 alone without inventing security semantics.
2. **Cross-process locking under-specified** (§6.2): no lock-file location, stable lock identity, acquisition order, timeout/retry, lock-file replacement, DB rename/replacement while lock held, symlink handling, or comparison with a concrete supported alternative to `fcntl.flock`.
3. **Crash-recovery matrix incomplete** (§6.5): covers 5 states; omits journal-record-modified/removed, process-terminated-during-recovery, journal-replay-attempted, and the "prove committed state corresponds to authorized intent" requirement.
4. **No exact numbered transaction sequence** (§6.4): ordering is described narratively, not as an exact numbered sequence with in/out-of-transaction boundaries and same-lock scope.
5. **Mutation authorization context unresolved** (§9 q4): whether to add an explicit token/context in addition to the predecessor-continuity backstop is left open; the backstop alone closes the bypass but defense-in-depth is unspecified.
6. **Missing source document** (§9 q1): `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` is not on disk; its cited claims (C2 reproduction, lock-escape reproduction) cannot be verified.

None of these make the recommended architecture (Option C) technically incorrect; they make it **insufficiently specified to implement without invention**. This drives the final verdict.

---

## 3. Corrected architecture

The architecture below adopts REV2's Option C as the selected publication protocol and closes the specification gaps identified above. It is implementation-ready in the sense that every mechanism is precisely defined; implementation remains not started and all findings remain OPEN.

### 3.1 Selected publication protocol: Option C (lock + signed intent journal + predecessor-continuity backstop)

**Selected:** Cross-process `fcntl.flock(LOCK_EX)` critical section per database around `verify → mutate → commit → publish`, with a signed INTENT journal as the crash-recovery backstop, and a mandatory predecessor-continuity backstop on every baseline-advancement entry point.

**Rationale:**
- Preserves the R7 authenticity baseline boundary (baseline stored OUTSIDE the SQLite database, HMAC-signed via `app.config` key custody). Option B is rejected because staging the successor inside the DB lets an attacker who controls the DB file forge a staged successor — R7-01 explicitly removed this trust.
- Option A's signed journal alone does not close the tamper→bless bypass: a tampered hash written as `intended_new_hash` into a signed intent would still be published unless the publication step re-checks predecessor continuity. The journal is retained strictly as the crash backstop, not as an authorization control.
- The cross-process lock serializes writers (F-07), prevents read/write interleaving (F-04), and bounds the commit→publication crash window (F-05). `fcntl.flock` releases automatically on fd close / process death, so no stale locks after crash.
- `fcntl.flock` alone does NOT close the bypass: a direct call to `_advance_integrity_baseline` or `_record_integrity` outside the lock (or after SQL tamper) would still bless tamper. Therefore predecessor-continuity enforcement **inside** `_advance_integrity_baseline` is mandatory, and the lock provides serialization so legitimate callers cannot interleave.

### 3.2 Manifest and high-water format (F-01, F-02, F-10)

**Canonical serialization:** UTF-8 JSON, `sort_keys=True`, separators `(",", ":")`, `allow_nan=False`, trailing newline, written via temp file + fsync + `os.replace()` + directory fsync (reusing `_atomic_write_json`).

**Versioning:** Identity state format `version: 2`; integrity manifest `INTEGRITY_MANIFEST_VERSION = 2`. `version: 1` state files are refused (fail closed, require offline regeneration). Unsupported manifest versions refused.

**HMAC algorithm:** Existing approved key custody (`app.config.get_hmac_key` / `sign_payload` / `verify_hmac`). Key never stored in SQLite. Key ownership: the application process identity that enrolled the database; no operator-approval mechanism invented (none exists).

**Per-database high-water values:** Signed as part of the actual state payload. `_state_payload()` returns the ACTUAL per-database payload `{"version": 2, "entries": {<dev:ino key>: <value>, ...}}` with the `"sig"` key excluded from the signed payload. The MAC authenticates the actual security-relevant values, not a constant payload.

**Top-level sequence counters:** Manifest top-level `sequence` included in the HMAC-signed payload; verified on manifest load (F-10).

**Database identity binding:** Entry bound to `(path, role, fingerprint, dev, ino, sequence, canonical_hash, registered_at, updated_at)` with per-entry signature. `_find_entry` primary key canonical real path; fallback `(dev, ino)` for hardlink aliases; copied file (new inode) not found → fail closed.

**Role binding:** `role` field in each entry; `validate_database_identity` requires exact `expected_role` match.

**Manifest generation:** Incremented top-level `sequence` on each publication; entry `integrity_sequence` incremented per database.

**Predecessor reference:** Each publication verified against the authenticated predecessor baseline's `canonical_hash` before advancing (predecessor continuity).

**Replay protection:** Monotonic `integrity_sequence` per database (`new_sequence > high_water`; equality or regression → `DatabaseIdentityError`). Manifest top-level `sequence` monotonic. Intent nonces single-use.

**Atomic file replacement:** `os.replace()` of fsync'd temp file + directory fsync (already in `_atomic_write_json`).

**Durable filesystem synchronization:** `os.fsync(fd)` on the temp file, `os.chmod(0o600)`, `os.replace()`, then `os.fsync(directory_fd)` (already in `_atomic_write_json`; apply identically to integrity manifest writes).

**Exact validation behavior (fail closed, never coerce to zero):**
- Missing value (key absent) on advancement/publication path → `DatabaseIdentityError` (never default to 0).
- Empty string `''` → `DatabaseIdentityError`.
- Negative integer → `DatabaseIdentityError`.
- Boolean `True`/`False` → `DatabaseIdentityError` (bool is subclass of int; check `isinstance(x, bool)` first).
- Float `1.5` → `DatabaseIdentityError`.
- List `[]` → `DatabaseIdentityError`.
- Dict `{}` → `DatabaseIdentityError`.
- Unexpected types → `DatabaseIdentityError`.
- Duplicate identities → `DatabaseIdentityError`.
- Stale generations (sequence <= high-water) → `DatabaseIdentityError`.
- Rollback attempts → `DatabaseIdentityError`.
- Unsupported versions → `DatabaseIdentityError`.

### 3.3 Cross-process locking (F-04, F-07)

**Mechanism:** `fcntl.flock(LOCK_EX)` on a dedicated lock file per database: `~/.config/apex-1m/<db-stem>.lock`. Single directory lock is an acceptable simpler variant with larger blast radius (single-host SHADOW_SIM makes either acceptable — this is decision #2 in §9).

**Lock-file location:** `~/.config/apex-1m/<db-stem>.lock`, same directory as manifests (already fsync-hardened by `_atomic_write_json` / `_read_json_file`).

**Stable lock-file identity:** Lock file created once at enrollment and never replaced while held; path derived from canonical database path so it is stable across restarts.

**Lock ownership:** The process/thread (fd) that acquires `LOCK_EX` owns the critical section for one database.

**Shared vs exclusive:** `LOCK_EX` for writers (mutations, enrollment, recovery); `LOCK_SH` (or short exclusive) for reads that gate a mutation (`verify_integrity_baseline`). Simplest correct option: reuse the same exclusive lock for the read-verify that gates a mutation.

**Acquisition order:** Lock acquired before `verify_integrity_baseline`, held through `COMMIT → _advance_integrity_baseline` publication, released in `finally`. Global order: database-identity lock then content-integrity lock (same lock file per database avoids ordering issues).

**Timeout:** `flock(LOCK_EX | LOCK_NB)` with bounded retry loop + backoff; total wait bounded by SQLite `busy_timeout` (e.g. 30s). Exceeding timeout → `DatabaseIdentityError`.

**Retry behavior:** Bounded retry with exponential backoff on `EWOULDBLOCK`/contention; never silently drop an authorized operation.

**Release behavior:** `flock(LOCK_UN)` + close fd in `finally`.

**Process termination:** `flock` released automatically on fd close or process death → no stale locks.

**Lock-file replacement:** Lock file is never replaced while held; replacement only at enrollment/recovery under the same lock.

**Database replacement while lock held:** `validate_database_identity` checks fingerprint + dev:ino on each validation; replacement detected → fail closed. The lock protects the critical section but does not protect a DB replaced out from under it — identity re-validation on every entry is the control.

**Symlink behavior:** `_read_json_file` uses `O_NOFOLLOW` and rejects non-regular files / symlinks for identity files. Lock file itself is a regular file created with `O_EXCL`.

**Filesystem assumptions:** Local POSIX filesystem with `fcntl.flock` advisory locks and `os.replace()` atomic rename (macOS HFS+/APFS satisfied; SHADOW_SIM single-host).

**Multiple independent processes:** Serialized by the lock; tested with independent processes (`multiprocessing.spawn`).

**Concurrent enrollment / recovery:** Both acquire the same per-database lock; serialized.

**Alternative compared:** `multiprocessing.Lock` was considered and rejected — no reliable shared lifecycle across independently started processes (it is in-process only). `fcntl.flock` is the only mechanism supported by the actual runtime (CPython on macOS, local filesystem) and deployment constraints (single-host SHADOW_SIM).

### 3.4 Signed INTENT journal (crash-recovery backstop, not authorization)

**Journal record fields:** `{operation_id (UUID4), database_identity (dev:ino + path), authenticated_predecessor_hash, intended_mutation_id, authorized_operation_details, expected_successor_hash, sequence_number, journal_generation, mac (HMAC), completion_state ("pending"|"complete"|"discarded"), issued_at}`.

**The journal does NOT authorize publication:** publication still requires predecessor-continuity check inside `_advance_integrity_baseline`. The journal is strictly a crash-recovery backstop.

**Recovery states and actions:**

| # | State | Recovery action |
|---|---|---|
| 1 | Intent written (pending), DB transaction not started | Discard intent; no DB effect; fail closed; require re-authorization |
| 2 | DB transaction started, rolled back | Discard intent; DB unchanged; fail closed |
| 3 | DB committed, publication not started | On next startup/verify: compute DB hash; if == intended_successor_hash, re-publish successor (idempotent, predecessor-checked) and mark intent complete; else fail closed, preserve evidence |
| 4 | Manifest publication partially completed | Detect torn/truncated manifest (validation fails) → fail closed; restore from last valid manifest; do not auto-bless |
| 5 | Manifest published, completion marker not written | Mark intent complete idempotently; no duplicate baseline (publication already idempotent via predecessor check) |
| 6 | Process terminated during recovery | Lock auto-released on fd close; recovery is idempotent; re-run recovery on next startup |
| 7 | Journal replay attempted | Nonce + single-use + operation_id; replayed intent rejected (already complete or stale predecessor) |
| 8 | Journal record modified or removed | HMAC invalid → fail closed; preserve evidence; require manual intervention |

**Critical requirement honored:** Recovery never trusts arbitrary current database content and blesses it as the intended successor. It proves the committed state corresponds to the previously authenticated and authorized intent (hash match), else fails closed and preserves evidence.

### 3.5 Database commit and integrity publication (F-05)

| Approach | Atomicity | Durability | Crash behavior | Concurrent writers | Replay resistance | Boundary preservation | DB replacement | Recovery complexity | Operational risk |
|---|---|---|---|---|---|---|---|---|---|
| A. External signed WAL journal | Two-phase (DB + journal) | Journal fsync | Recoverable via intent | Needs separate lock | Nonce + sequence | Preserved | Journal must follow DB | High | Medium |
| B. DB-backed staging | Single DB txn | DB durable | Stage replay | DB locks help | Weak (stage inside DB) | **Violated** (baseline inside DB) | N/A | Low | High (boundary violation) |
| C. Lock + intent journal (SELECTED) | Bounded by lock | Manifest fsync + dir fsync | Commit→publish window bounded; intent reconciles | Lock serializes | Nonce + sequence + predecessor | Preserved | Identity re-validated | Medium | Low |

**Justification for C:** Only C preserves the baseline-outside-DB boundary while serializing concurrent writers and bounding the crash window. A DB transaction cannot atomically commit an external file (explicitly not assumed). `os.replace()` alone is not complete crash durability without directory fsync (included via `_atomic_write_json`).

### 3.6 Mutation authorization (F-07, R701-01)

Legitimate mutation obtains authority through one coherent critical section under the cross-process lock:

1. `verify_integrity_baseline` establishes the authenticated predecessor (manifest signature, fingerprint, dev:ino, anti-rollback sequence, role match).
2. Caller holds the cross-process lock for the entire verify→mutate→commit→publish sequence.
3. Mutation executes inside `BEGIN IMMEDIATE` → `COMMIT`.
4. `_advance_integrity_baseline` publishes the successor **with predecessor-continuity backstop** (`current_state == predecessor.canonical_hash`) before advancing.

**Avoids both extremes:**
- Does not trust any caller that supplies a new hash: `_advance_integrity_baseline` re-verifies `new_hash == compute_integrity_hash(conn)` AND predecessor continuity.
- Does not make legitimate application mutations impossible: the mutation API establishes the predecessor and holds the lock, so publication succeeds.

**Capability model (defense in depth, optional per §9 q4):** The mutation API may issue an implicit authorization context (established predecessor + lock ownership) presented to `_advance_integrity_baseline`. Scope: single database, single operation, bounded validity (the critical section), single-use (consumed by the publication), replay rejected (predecessor mismatch → fail closed). The predecessor-continuity backstop alone closes the bypass; the token is defense in depth and is left as an explicit implementation decision.

**Failure handling:** Any validation failure → `DatabaseIdentityError`, baseline and high-water preserved, reads fail closed, lock released in `finally`.

### 3.7 Recovery references (F-03)

- Legacy reference invalidation: any pre-existing `recovery_references` list treated as unauthorized unless it carries the new-format binding; legacy references issued before R7 are not honored for `reestablish_integrity_baseline`.
- Re-enrollment: idempotent; never preserves legacy `recovery_references` (invalidated on manifest load per §6.3 of REV2 / corrected traceability).
- Single-use enforcement: any future recovery reference must be a single-use nonce bound to `(database identity, expected_sequence, expected_hash, issued_at)` and recorded as consumed (signed) in the manifest after one successful recovery. Reuse of a consumed reference fails closed.
- Nonce generation: CSPRNG (`secrets`).
- Scope binding: bound to database identity (dev:ino + path) + expected sequence + expected hash.
- Expiration: references carry `issued_at`; expired references rejected (implementation decision on TTL).
- Atomic consumption: reference marked consumed (signed manifest write) under the same cross-process lock as the recovery.
- Cross-process replay protection: lock serializes recovery; nonce single-use.
- Missing high-water behavior: fail closed (`DatabaseIdentityError`).
- Malformed high-water behavior: fail closed (strict validation per §3.2).
- **No operator-approval mechanism invented:** recovery is offline/manual; `reestablish_integrity_baseline` fails closed for every reference. An explicitly unavailable recovery mechanism is safer than a falsely claimed recovery guarantee.

### 3.8 Enrollment and re-enrollment (F-06)

**Recoverable enrollment state machine (two-phase under cross-process lock):**
1. Write signed enrollment INTENT to manifest/journal (status=`pending`, role, fingerprint, dev:ino, sequence).
2. DB transaction: create `database_identity` table, write fingerprint (`PRAGMA application_id`), insert role row → `COMMIT`.
3. `_create_initial_baseline` — write initial signed integrity baseline externally.
4. Write signed manifest entry; mark enrollment INTENT complete.

**Startup reconciliation of pending enrollment intents:**
- DB identity row present, manifest entry absent → complete enrollment (write manifest entry + baseline).
- Manifest entry present, DB row absent → roll back (delete manifest entry; fail closed).
- Neither present → clean slate.

**Re-enrollment:** idempotent; never silently relabels a conflicting role or fingerprint; never preserves legacy `recovery_references`.
**Process death during enrollment:** intent remains pending; reconciliation on next startup resolves.
**Missing manifest / missing high-water:** fail closed; retry must not report successful enrollment while the trusted baseline is missing.
**Conflicting identity:** fingerprint/dev:ino mismatch → `DatabaseIdentityError`.
**Retry after failure:** idempotent; no partial falsely-successful state.

### 3.9 SQLite contention (F-08)

- `timeout=` (e.g. 30s) and `PRAGMA busy_timeout` on every connection: `ApexDB.__enter__` (`db.py:144`) and `get_connection` (`db.py:833`) currently call `sqlite3.connect()` with no timeout — must add.
- `BEGIN IMMEDIATE` for writer transactions to serialize early and surface contention deterministically.
- Translate `sqlite3.OperationalError` containing "database is locked" / busy into `DatabaseIdentityError`.
- Bounded retry with backoff for transient contention; retry limit defined at implementation.
- Error translation: domain-appropriate exception instead of raw SQLite error.
- Cancellation: in-flight operation either commits fully or rolls back; no partial publication.
- Idempotency: operation ID + predecessor check make re-execution safe.
- Operation preservation: never silently drop an authorized operation because SQLite returned `database is locked`.

### 3.10 Database identity and sequence monotonicity (F-09)

**One canonical identity key:** `f"{dev}:{ino}"` via `_state_key(canonical_path, identity)` (database_identity.py:386–395). Every reader and writer must use it consistently:
- `enroll_database` (:491) must read `state.get(_state_key(canonical_path, identity), ...)` instead of `state.get(canonical_path, ...)`.
- `_check_rollback` must read the dev:ino key, never the path key.
- `_record_sequence` already writes the dev:ino key (:424).

**Covered cases:**
- File rename: canonical path via `os.path.realpath`; dev:ino unchanged → same identity.
- File replacement: new inode → dev:ino changes → identity mismatch → fail closed (fingerprint also differs).
- Inode change: detected via dev:ino → fail closed.
- Symlink: `os.path.realpath` resolves; `_read_json_file` rejects symlinks via `O_NOFOLLOW`.
- Hard link: shared inode → shared high-water state (intended).
- Device change: dev differs → identity mismatch → fail closed.
- Path normalization: `os.path.realpath` canonicalizes before any key construction.
- Database copy: new inode/path → not found → fail closed as unregistered.
- Sequence rollback: `new_sequence > high_water` enforced; equality/regression → `DatabaseIdentityError`.
- Identity re-enrollment: strict monotonicity for same authenticated identity; genuinely new identity starts at sequence 1 with fresh baseline.

Acceptance condition: strict monotonicity for the same authenticated database identity, with explicit fail-closed behavior for a genuinely new identity.

### 3.11 Migration and backward compatibility

- Version detection: read `version` field of state/manifest; `version: 1` refused (fail closed).
- Migration eligibility: none automatic; v1 state/manifest cannot be safely reinterpreted as v2.
- Authentication requirements: v1 signatures are over a constant payload (F-01) and carry no authenticated high-water values — cannot be trusted; offline regeneration required.
- Legacy recovery-reference treatment: invalidated; not honored.
- Missing high-water handling: fail closed (`DatabaseIdentityError`).
- Rollback protection: monotonic sequence enforced on v2.
- Migration interruption: no partial migration; v1 files left untouched; manual intervention required.
- Retry: idempotent; no falsely-successful migration.
- Manual intervention: if an existing manifest cannot be safely migrated, explicit fail-closed handling with operator restoration.

---

## 4. Required transaction protocol

### 4.1 Normal authorized mutation (exact numbered sequence)

Steps 1–7 and 13–16 occur **outside** the SQLite transaction but **inside** the cross-process lock. Steps 8–12 occur **inside** the SQLite transaction (`BEGIN IMMEDIATE` → `COMMIT`). Steps 1–16 all remain under the same cross-process lock.

1. **Lock acquisition:** Acquire `fcntl.flock(LOCK_EX)` on the per-database lock file (bounded retry + backoff; timeout → `DatabaseIdentityError`).
2. **Database identity verification:** `validate_database_identity(conn, db_path, expected_role=...)` — bound file via `PRAGMA database_list`, manifest signature, fingerprint, dev:ino, anti-rollback, role match.
3. **Manifest authentication:** Read and verify the signed content-integrity manifest entry for the database (per-entry HMAC, top-level sequence).
4. **High-water validation:** Read signed state file; validate the per-database high-water value (strict non-boolean int >= 0; missing → fail closed).
5. **Predecessor verification:** Confirm current database state matches the authenticated predecessor baseline's `canonical_hash` (`compute_integrity_hash(conn)` == entry `canonical_hash`).
6. **Mutation authorization:** Confirm the caller holds the lock and the predecessor is established (the critical section itself is the authorization context).
7. **Intent creation:** Write signed INTENT record (status=`pending`, operation_id, predecessor hash, intended successor hash, sequence, nonce) to the external journal.
8. **Intent durability:** `fsync` journal file + directory fsync (outside SQLite transaction, inside lock).
9. **Database transaction start:** `BEGIN IMMEDIATE`.
10. **Database mutation:** Execute protected-table mutation.
11. **Database commit:** `COMMIT` (inside SQLite transaction).
12. **Successor calculation:** `compute_integrity_hash(conn)` on the committed connection.
13. **Authenticated publication:** `_advance_integrity_baseline(db_path, role, new_hash)` — re-verifies predecessor continuity (`current == predecessor.canonical_hash`), signature, fingerprint, dev:ino; writes signed successor manifest entry; increments `integrity_sequence` and top-level `sequence`; `fsync` + `os.replace()` + directory fsync.
14. **Journal completion:** Mark INTENT `complete` (or delete); fsync.
15. **Durable completion:** Directory fsync after journal completion write.
16. **Lock release:** `flock(LOCK_UN)` + close fd in `finally`.

**Ordering rule:** Publication always follows commit; the DB transaction and external manifest are separate resources and cannot be committed atomically. The lock makes the ordering safe: no other writer can observe state between commit and publication. A publication failure leaves the DB mutated but the baseline stale → reads fail closed; recovery reconciles via the intent journal.

### 4.2 Enrollment protocol

1. Acquire per-database lock.
2. Check existing enrollment state (DB row + manifest entry).
3. Write signed enrollment INTENT (`pending`).
4. DB transaction: create `database_identity` table, set `PRAGMA application_id` fingerprint, insert role row → `COMMIT`.
5. `_create_initial_baseline` — write initial signed integrity baseline externally.
6. Write signed manifest entry; mark INTENT `complete`; fsync.
7. Release lock in `finally`.

**Startup reconciliation:** DB row present + manifest absent → complete enrollment; manifest present + DB row absent → roll back manifest entry, fail closed; neither → clean slate.

### 4.3 Recovery protocol

1. Acquire per-database lock.
2. Read pending INTENT journal records.
3. For each pending intent: compute current DB hash; if == intended_successor_hash → re-publish successor (idempotent, predecessor-checked), mark intent complete; else → discard intent, fail closed, preserve evidence.
4. No intent exists and DB is ahead of baseline (pre-R7-01 wedge) → fail closed; `reestablish_integrity_baseline` requires offline/manual authorization; no automatic blessing.
5. Release lock in `finally`.

---

## 5. Security invariants

1. **No unauthorized baseline advancement:** Every advancement entry point (`publish_integrity_baseline`, `_advance_integrity_baseline`, `_record_integrity`, all db.py mutation callers, imported aliases, test-seeding helpers, recovery APIs) enforces predecessor continuity (`current_state == predecessor.canonical_hash`) before advancing. Function visibility/naming is not an authorization boundary.
2. **MAC authenticates actual values:** The state/manifest HMAC signs the actual per-database high-water values and top-level sequence, never a constant payload.
3. **Never coerce invalid state to a safe default:** Missing, empty, negative, boolean, float, list, dict, or unexpected-typed high-water values → `DatabaseIdentityError`; never default to 0.
4. **Strict monotonicity:** `integrity_sequence` and manifest `sequence` strictly increase for the same authenticated database identity; equality or regression → `DatabaseIdentityError`.
5. **Baseline outside the DB:** The authenticated integrity baseline is stored externally and never recomputable/storable inside the SQLite file by an attacker who controls the DB.
6. **Commit-before-publication:** DB `COMMIT` always precedes external manifest publication; the two resources are not committed atomically; publication failure → fail closed.
7. **Cross-process serialization:** All mutations, enrollment, and recovery for a database are serialized by `fcntl.flock(LOCK_EX)`; `flock` auto-releases on process death.
8. **Recovery never blesses arbitrary content:** Recovery proves the committed state matches the authorized intent (hash match); else fail closed and preserve evidence.
9. **No silent operation loss:** `database is locked` is translated to `DatabaseIdentityError` with bounded retry; never silently dropped.
10. **Fail-closed recovery:** `reestablish_integrity_baseline` fails closed for every reference; no operator-approval mechanism invented; recovery is offline/manual.

---

## 6. Crash-recovery matrix (expanded from REV2 §6.5)

Covers all required states, including journal-record-modified/removed, process-terminated-during-recovery, and journal-replay-attempted (see §3.4 table). Each recovery action preserves evidence and fails closed when intent cannot be proven.

---

## 7. Cross-process locking design (expanded from REV2 §6.2)

See §3.3: lock-file location `~/.config/apex-1m/<db-stem>.lock`, stable identity, ownership, shared/exclusive, acquisition order, timeout, retry, release, process termination, lock-file replacement, DB replacement while lock held, symlink handling (`O_NOFOLLOW`), filesystem assumptions (macOS local), multiple independent processes, concurrent enrollment/recovery, `fcntl.flock` vs `multiprocessing.Lock` (latter rejected).

---

## 8. Mutation authorization design

See §3.6: capability issued implicitly by `verify_integrity_baseline` + lock ownership; scope single database/operation/critical section; predecessor binding; single-use; consumption by publication; replay rejection via predecessor mismatch; failure → `DatabaseIdentityError`; backstop alone closes the bypass, token is defense-in-depth (implementation decision).

---

## 9. Recovery and enrollment protocols

See §3.7 (recovery references) and §3.8 (enrollment/re-enrollment state machine + startup reconciliation).

---

## 10. Migration and compatibility plan

See §3.11: v1 refused, offline regeneration, no automatic migration, legacy references invalidated, missing high-water fail closed, rollback protection on v2, manual intervention when migration is unsafe.

---

## 11. F-01–F-10 traceability (original IDs preserved)

Original finding IDs, definitions, and severities preserved exactly; none renumbered, merged, or redefined. R7-01 findings added separately (R701-01, R701-02).

| ID | Original finding | Sev | Affected source | Root cause | Proposed change | Regression tests | Status |
|---|---|---|---|---|---|---|---|
| F-01 | Actual high-water values are not authenticated | High | `app/database_identity.py:281-295` `_state_payload`/`_verify_state_signature`/`_write_state` | Signature covers `{"version":1,"entries":{}}` constant; per-DB values at unsigned top-level keys | Sign actual payload; version 2; refuse v1 | `test_tampered_high_water_state_rejected` extended to value tampering; lowering high-water rejected | DESIGN ADDRESSES — OPEN |
| F-02 | Malformed high-water values bypass validation | High | `app/database_identity.py:412-415`; `app/content_integrity.py:208-211` | `except (TypeError, ValueError): last = None/0` disables validation | Strict non-boolean int >= 0; reject `''`/`'abc'`/`-5`/`[]`/`{}`/`True`/`1.5` | 13 malformed mutations: 13 accepted → 0 accepted | DESIGN ADDRESSES — OPEN |
| F-03 | Legacy recovery references survive re-enrollment | High | `app/database_identity.py:434-522`, `:485-486` | Re-enrollment preserves `recovery_references`; no invalidation | Invalidate legacy refs on load; nonce + single-use + consumed; no operator approval invented | `test_recovery_requires_independent_authorization`; every reference rejected | DESIGN ADDRESSES — OPEN |
| F-04 | Missing cross-process synchronization | High | `app/database_identity.py:149-193`; `app/content_integrity.py:227-243`; no `fcntl` in `app/` | Atomic single writes exist but no cross-process lock around read-modify-write | `fcntl.flock(LOCK_EX)` per database around critical section | C2/C3 concurrency tests; independent processes | DESIGN ADDRESSES — OPEN |
| F-05 | Crash between DB commit and integrity publication | High | `app/db.py:529+`; `app/content_integrity.py:432-524` | Separate COMMIT then external publication; crash wedges system | Lock-bounded window + signed intent journal reconciliation | Crash after commit before publication; recovery re-publishes or fails closed | DESIGN ADDRESSES — OPEN |
| F-06 | Enrollment is not atomic | Medium | `app/database_identity.py:434-522` | Sequential DB txn → manifest → sequence → baseline; no intent | Two-phase intent + startup reconciliation | Concurrent enrollment; process death during enrollment | DESIGN ADDRESSES — OPEN |
| F-07 | Concurrent authorized mutations can be lost | Medium | `app/db.py:529-539`; R7-only 16/80 vs 0/80 R6 | Writer interleaving; verify sees DB ahead of stale manifest | Lock serializes writers; verify→mutate→commit→publish in one critical section | C3 concurrent mutations; 0/80 failures target | DESIGN ADDRESSES — OPEN |
| F-08 | SQLite lock errors escape as raw exceptions | Medium | `app/db.py:144`; `:833` | `sqlite3.connect()` no `timeout=`; `OperationalError` escapes | `timeout=`/`busy_timeout`; translate to `DatabaseIdentityError`; bounded retry | `database is locked` → `DatabaseIdentityError`, not raw | DESIGN ADDRESSES — OPEN |
| F-09 | Path-versus-inode sequence-key mismatch | Medium | `app/database_identity.py:491` reads path key; `:424` writes dev:ino key | Enrollment reads path key (always 0 → sequence always 1); rollback check inert | Read dev:ino key everywhere; strict monotonicity | Sequence > 1 after re-enrollment; F-09 test that does not exist | DESIGN ADDRESSES — OPEN |
| F-10 | Manifest counters unauthenticated or unused | Low | Manifest top-level `sequence` unsigned/unread | Counter not in signed payload; not verified on load | Sign top-level `sequence`; verify on load | Manifest counter tampering rejected by signature | DESIGN ADDRESSES — OPEN |

**R7-01 additional findings (separate, not folded into F-01–F-10):**

| ID | Finding | Sev | Location (HEAD `d4a40d7`) | Design coverage | Status |
|---|---|---|---|---|---|
| R701-01 | Alternate advancement-path integrity bypass: `_advance_integrity_baseline()` and `_record_integrity()` do not enforce predecessor continuity, so SQL tamper + direct call advances the authenticated manifest to the tampered hash. `publish_integrity_baseline()` correctly rejects. | High | `app/content_integrity.py:461-528`; `app/db.py:876-903` (`_record_integrity` calls `_advance_integrity_baseline` at :903) | Mandatory predecessor-continuity backstop on every advancement entry point (§3, §4 step 13) | DESIGN ADDRESSES — OPEN |
| R701-02 | Missing-high-water default-to-zero inconsistency: `_record_integrity_sequence` defaults missing key to `0`, while `_check_integrity_rollback` raises when missing — permits rollback to 1. | Medium | `app/content_integrity.py:206-214` | Fail-closed on missing high-water on advancement path; never default to 0 (§3.2) | DESIGN ADDRESSES — OPEN |

**No finding disappears:** F-01–F-10 and R701-01/R701-02 all remain OPEN (design addresses, not implemented). `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` claims are unverified (file absent) and treated as secondary, per REV2 §9 q1.

---

## 12. Complete test matrix

### Advancement bypass (R701-01)
For every entry point (`publish_integrity_baseline`, `_advance_integrity_baseline`, `_record_integrity`, each db.py mutation wrapper, each imported alias, recovery APIs):
- SQL tamper → invoke API → assert `DatabaseIdentityError`, baseline + high-water preserved, reads fail closed.
- Forged capability, replayed capability, stale predecessor → fail closed.
- Legitimate authorized mutation → succeeds.

### Manifest
- Forged HMAC, missing HMAC, modified high-water, malformed values (`''`/`'abc'`/`-5`/`[]`/`{}`/`True`/`1.5`), old generation, whole-file rollback, truncated file, partial replacement → fail closed.

### Locking (independent processes)
- Two processes, three+ concurrent processes, lock holder killed, waiting process killed, lock timeout, lock-file replacement, database replacement while lock held, concurrent enrollment, concurrent recovery → correct serialization; no stale locks; fail closed on conflict.

### Crash injection
Terminate after every durable step (intent written, DB committed, publication written, journal completed, lock released). Verify: no unauthorized advancement, no lost legitimate mutation, no duplicate operation, no silent rollback, no unrecoverable state reported healthy, no automatic blessing of unknown DB content.

### SQLite
- Busy timeout, lock contention, retry, cancellation, concurrent reads/writes, duplicate operation ID, commit failure, publication failure after commit → correct behavior; `database is locked` → `DatabaseIdentityError`.

### Identity
- Rename, replacement, inode change, symlink, hard link, sequence monotonicity, re-enrollment → strict monotonicity for same identity; fail closed for new/replaced identity.

Each test: setup, attack/fault, expected result, required persisted state, security invariant, evidence artifact. Cross-process claims tested with independent processes (`multiprocessing.spawn`).

---

## 13. Implementation sequencing

**Serialized tasks:**
1. Add predecessor-continuity backstop to `_advance_integrity_baseline` (closes R701-01; blocks all publication paths).
2. Fix `_state_payload` to sign actual values + version 2 + refuse v1 (F-01).
3. Replace malformed-value coercion with strict validation (F-02, R701-02).
4. Fix `enroll_database` path-key → dev:ino key (F-09).
5. Add `fcntl.flock` cross-process lock + `timeout=`/`busy_timeout` + `BEGIN IMMEDIATE` (F-04, F-08).
6. Add signed INTENT journal + recovery reconciliation (F-05).
7. Enrollment two-phase + startup reconciliation (F-06).
8. Manifest top-level `sequence` signed + verified (F-10).
9. Legacy recovery-reference invalidation (F-03).

**Parallelizable:** Test matrix authoring (can proceed alongside #1–8), documentation of the manifest format and locking contract (can proceed after #1–2).

**Shared files / merge conflicts:** `app/database_identity.py` (touched by F-01, F-02, F-09, F-04, F-10, F-03) — highest conflict risk; serialize changes here. `app/content_integrity.py` (R701-01, R701-02, F-02). `app/db.py` (F-05, F-07, F-08).

**Integration checkpoints:** CI-equivalent test run from worktree root `APEX-1M-Foundation-Remediated-v0.3.0/` using `requirements-ci.txt` (`pytest==8.4.2`; environment default is pytest 9.2.0). `.github/workflows/offline-quality.yml` is the CI file. No GitHub API/network access for CI verification.

**Security review gates:** Independent reviewer reproduces the R701-01 bypass against the old commit and demonstrates failure against the remediated commit; independently attempts all F-01–F-10 attacks.

**Migration gate:** v1 manifests/state refused; offline regeneration; manual intervention if unsafe.

**Full-suite gate:** All regression + adversarial + crash-injection + concurrency tests green before any finding is considered closed.

---

## 14. Independent-review requirements

The independent reviewer (Hermes or another) must receive:
- Exact implementation commit and parent commit.
- Source diff.
- Finding matrix (§11).
- Test reports (regression, adversarial, concurrency, crash injection).
- Crash-injection evidence.
- Concurrency evidence.
- Migration evidence.
- Static audit results.

The reviewer must:
- Reproduce the original R7-01 bypass against the old commit (`82c916d` / HEAD `d4a40d7`) and demonstrate it fails against the remediated commit.
- Independently attempt all original F-01–F-10 attacks.
- Confirm a passing test suite alone is not sufficient.

---

## 15. Unresolved questions

1. `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` is not on disk. If recovered, re-verify its claims before treating as settled.
2. Lock granularity: per-database lock file vs single directory lock — decide at implementation (single-host SHADOW_SIM makes either acceptable).
3. Whether a future operator-approval mechanism will be added for recovery. Design deliberately does not invent one; if added, recovery references must be nonces bound to `(identity, expected_sequence, expected_hash)`, single-use/consumed.
4. Whether to add an explicit mutation-authorization token/context in addition to the predecessor-continuity backstop. Backstop alone closes the bypass; token is defense in depth.
5. CI-equivalent test execution not yet run (environment default pytest 9.2.0 vs CI pin `pytest==8.4.2`).

---

## 16. Final readiness verdict

**READY WITH CONDITIONS**

**Evidence:**
- The recommended architecture (Option C: cross-process `fcntl.flock` critical section + signed intent journal crash backstop + mandatory predecessor-continuity backstop on every advancement entry point) is technically sound and specified in detail in §3–§10. It closes the R701-01 bypass, preserves the baseline-outside-DB boundary, and addresses all F-01–F-10 plus R701-01/R701-02 at the design level.
- However, important design decisions remain unresolved (§15): manifest/HMAC/key/role/replay/fsync specification completeness (§6.1 of REV2), locking details (§6.2), crash-recovery matrix completeness (§6.5), exact numbered transaction sequence (§6.4), mutation-authorization token (§9 q4), and the missing source document (§9 q1). Per the assignment, unresolved decisions preclude READY FOR IMPLEMENTATION.
- Implementation has not started; no source code modified; all findings remain OPEN pending implementation and independent review (REV2 §10 confirms this).
- REV2's own verdict: BLOCKED. This review concurs that implementation is not ready until the conditions below are closed.

**Conditions to reach READY FOR IMPLEMENTATION:**
1. Close §15 unresolved questions 1–5 (lock granularity, mutation-authorization token stance, operator-approval stance, missing-doc recovery, CI-equivalent test execution).
2. Complete the under-specified manifest format, locking contract, crash-recovery matrix, and numbered transaction sequence exactly as specified in §3–§4 of this review (so Freebuff can implement without inventing security semantics).
3. Implement the predecessor-continuity backstop in `_advance_integrity_baseline` (and therefore `_record_integrity` and all mutation callers).
4. Implement F-01/F-02/F-09/F-10/F-04/F-08 fixes and R701-02 fail-closed missing high-water.
5. Run CI-equivalent tests from worktree root with `requirements-ci.txt` (`pytest==8.4.2`).
6. Independent reviewer reproduces the R701-01 bypass on the old commit and demonstrates failure on the remediated commit; independently attempts all F-01–F-10 attacks.
7. Full-suite gate green; migration gate (v1 refused, offline regeneration) confirmed.

Until these conditions are met, the verdict remains NOT READY FOR IMPLEMENTATION; this review documents the design that, once conditions are closed, supports implementation.

---

## 17. Execution restrictions confirmation

No source code was modified, no tests changed, no R7 remediation implemented, no implementation branches created, no commits/pushes/merges/deployments performed, no XM/MT5/broker connection, no VPS access, no live execution. SHADOW_SIM only. G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. PR #1 and PR #3 remain open, draft, and unmerged. B-18 remains BLOCKED pending B-17. This document is a separate planning artifact only; existing evidence documents were not modified.
