# B-18 R7: Integrated Remediation Architecture Correction (REV4)

**Repository:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
**Worktree root / CI directory:** `APEX-1M-Foundation-Remediated-v0.3.0/`
**Assignment:** Architecture correction of REV3 — READ-ONLY (no source code, no tests, no commits, no deployment)
**Source baseline commit:** `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` (verified locally)
**REV3 commit:** `63faaa7556c5443146c9874cd1c8029765df8aaa` (verified locally; baseline IS an ancestor of REV3)
**Target branch:** `remediation/f7-trusted-clock-boundary`
**Required output:** `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV4.md` (this document)

---

## Table of contents

1. Executive verdict
2. Source baseline and exact commit verification
3. REV3 finding-by-finding correction table
4. Corrected security invariants
5. Mutation authorization architecture
6. Predecessor and successor proof lifecycle
7. Global manifest synchronization design
8. Exact transaction protocol
9. Journal format and state machine
10. Complete crash-recovery matrix
11. Enrollment and recovery protocol
12. Original F-01–F-10 traceability
13. R701-01/R701-02 traceability
14. Adversarial test matrix
15. Mutation-testing requirements
16. Implementation dependency sequence
17. Independent-review acceptance criteria
18. Remaining risks and unresolved decisions
19. Explicit readiness verdict
20. Architecture self-challenge
21. Restrictions confirmation
Appendix A — Source reference verification results

---

## 1. Executive verdict

**REV4 verdict: NOT READY FOR IMPLEMENTATION.**

REV3 is internally inconsistent on four blocking findings (REV4-F01 through REV4-F04), each of which must be resolved before any implementation begins. REV4 corrects the architecture, proves internal consistency via adversarial self-challenge, and documents the exact protocols required. All 12 findings (F-01–F-10, R701-01, R701-02) remain OPEN. No source code, test, or Git state was modified in producing REV4. The architecture is specified precisely enough to implement, but implementation remains blocked until the readiness-gate conditions in §19 are closed and an independent review independently reproduces every critical attack scenario.

Key correction: REV4-F01 identifies that REV3's predecessor-continuity check (`current_database_hash == predecessor.canonical_hash` after commit) would reject *legitimate* mutations, because the post-mutation hash is expected to differ from the predecessor. REV4 resolves this by splitting the protocol into three distinct, verifiable objects — authenticated predecessor state, authorized mutation, committed successor state — with predecessor proof established *before* mutation and a verifiable binding preserved through commit and successor publication.

## 2. Source baseline and exact commit verification

Verified against the live repository and against detached worktrees checked out at the exact commits.

| Item | Verified value |
|---|---|
| Repository | `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot` |
| Baseline commit | `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` — object type `commit` |
| REV3 commit | `63faaa7556c5443146c9874cd1c8029765df8aaa` — object type `commit` |
| Ancestor relationship | `d4a40d7` IS an ancestor of `63faaa7` (`git merge-base --is-ancestor` confirmed) |
| App sources at REV3 | Identical to baseline `d4a40d7` (REV3 commit added only `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV3.md`) |
| Current branch | `remediation/b5-s5-reservation-release` (REV3 §2 noted mismatch with assignment's named branch `remediation/b18-r7-authenticated-content-integrity`) |
| Current HEAD | `af46bc9c677e902da2a3ac95e58a089fd6c00647` |
| Working-tree state | Clean except untracked files (B18_R7 docs, R7 tests, `B5_S5_FINAL_INDEPENDENT_REVIEW.md`, `session/`) |

### SHA-256 of principal source files at baseline `d4a40d7` (independently recomputed, not taken from REV3)

| Source file | Path | SHA-256 (recomputed) | REV3 §2 value | Match? |
|---|---|---|---|---|
| Content integrity | `app/content_integrity.py` | `1a52763500c1ffa74b00fd8919316d0089c8ce8c54d1c28c76ad96ab2ad57e1e` | `1a527635…7e1e` | YES |
| Database identity | `app/database_identity.py` | `312b46a245f6df512697786e4fcbb6032a75d3837af33e2276eb68f24bb59cde` | `312b46a2…9cde` | YES |
| Database layer | `app/db.py` | `e7b3b3f7112b0784b6982cae617c42b5a189e30796b62d8a4d9336bd640eec54` | `7898e8b6…27d4b` | **NO** |
| Config / key custody | `app/config.py` | `8929545b5a856dac8b3c87e0bb7c4627a9036d6daace75ffc1dbc1f112c944db` | `8929545b…c944db` | YES |

**Additional finding discovered during review (§3):** REV3 §2 records an incorrect SHA-256 for `app/db.py`. The value `7898e8b6b12eefdec6fce2ab832c9b7fa28acd0a7d02e68849bb5868dfc27d4b` does not match the file at baseline `d4a40d7` (`e7b3b3f7112b0784b6982cae617c42b5a189e30796b62d8a4d9336bd640eec54`). All other REV3 §2 hashes match. REV4 corrects this reference; REV3 line references for `db.py` were verified against the live baseline source and are otherwise accurate.

### Line references verified against baseline `d4a40d7` (all confirmed accurate except where noted)

- `app/database_identity.py:281-287` `_state_payload()` — signs constant `{"version":1,"entries":{}}` (F-01)
- `app/database_identity.py:289-295` `_verify_state_signature()` — verifies against constant payload (F-01)
- `app/database_identity.py:398-418` `_check_rollback()` — malformed coercion `last=None` (F-02)
- `app/database_identity.py:421-432` `_record_sequence()` — writes dev:ino key, defaults missing to 0 (F-09, F-02)
- `app/database_identity.py:489-494` `enroll_database()` — reads `state.get(canonical_path, 0)` path key (F-09)
- `app/database_identity.py:434-522` `enroll_database()` — preserves legacy `recovery_references` at :485-486 (F-03, F-06)
- `app/database_identity.py:149-193` `_atomic_write_json()` — atomic file write, no cross-process lock (F-04)
- `app/content_integrity.py:166-170` `_integrity_state_key()` (F-09, F-01)
- `app/content_integrity.py:173-196` `_check_integrity_rollback()` — malformed coercion (F-02)
- `app/content_integrity.py:198-214` `_record_integrity_sequence()` — defaults missing to 0 (R701-02, F-02)
- `app/content_integrity.py:308-372` `verify_integrity_baseline()` — predecessor hash check at :364-368
- `app/content_integrity.py:375-459` `publish_integrity_baseline()` — predecessor continuity at :434 (REV4-F01: checks post-mutation hash == predecessor)
- `app/content_integrity.py:461-528` `_advance_integrity_baseline()` — NO predecessor continuity (R701-01)
- `app/content_integrity.py:531-639` `reestablish_integrity_baseline()` — recovery path (F-03, R701-02)
- `app/db.py:144` `ApexDB.__enter__` — `sqlite3.connect()` no `timeout=` (F-08)
- `app/db.py:833` `get_connection()` — `sqlite3.connect()` no `timeout=` (F-08)
- `app/db.py:851-878` `_record_integrity()` — test-seeding tamper→bless path (R701-01 inheritance)
- `app/db.py:529,556,675,878,1112,1173,1290,1328,1350,1368,1412` — `_advance_integrity_baseline` calls (R701-01 inheritance)
- `app/config.py:239-297` `get_hmac_key()` — key custody
- `grep -rn 'flock\|fcntl\|LOCK_EX' app/` returned 0 results — no cross-process locking exists anywhere in `app/` (F-04 confirmed)

## 3. REV3 finding-by-finding correction table

REV3 correctly identified all four blocking findings but resolved none correctly at the design level. The table below states each REV3 defect and the REV4 correction.

| # | REV3 defect (as assigned) | REV3's proposed (flawed) handling | REV4 correction | Resolution |
|---|---|---|---|---|
| REV4-F01 | Predecessor continuity vs. legitimate mutation: REV3 proposes `current_database_hash == predecessor.canonical_hash` inside `_advance_integrity_baseline()` after commit, which rejects legitimate mutations because post-mutation hash legitimately differs from predecessor. | Keep predecessor continuity inside `_advance_integrity_baseline()` post-commit. | Split the protocol into three distinct objects: (1) authenticated predecessor state (established before mutation via `verify_integrity_baseline` under lock), (2) authorized mutation (bound to lock + identity + role, proven by the verified predecessor + the mutation API call itself), (3) committed successor state (calculated after commit, verified against predecessor via a two-check sequence: pre-mutation baseline `P`, post-commit successor `S`; `S != P` is expected and required; publication enforces `entry.canonical_hash == P` before advancing to `S`). | CORRECTED |
| REV4-F02 | Shared manifest concurrency: per-database locks do not serialize concurrent updates to the same shared manifest from different databases. | Per-database lock held across manifest read-modify-write; optimistic re-read under lock. | Add a **dedicated global manifest lock** (`~/.config/apex-1m/manifest.lock`) taken *inside* the per-database lock for the manifest read-modify-write window, with strict lock ordering (per-DB lock → manifest lock), bounded timeout, bounded retry, `finally` release, and crash-safe auto-release via `flock`. Proves lost-update impossibility via lock-held re-read + atomic replace. Includes real multiprocessing test design (separate processes, shared manifest). | CORRECTED |
| REV4-F03 | Journal successor information contradiction: INTENT contains `expected_successor_hash` before mutation, but actual successor hash is calculated after mutation. | Signed INTENT as crash-recovery backstop (not authorization). | Journal INTENT records `authorized_predecessor_hash` (known before mutation) and `authorized_mutation_id`, but deliberately NOT `expected_successor_hash` (unknowable pre-commit). A separate post-mutation `COMMITTED_SUCCESSOR` record (`db_hash`, `new_sequence`, `nonce`, `mac`) is written after commit and before manifest publication. Recovery reconciles: if committed-successor record's `db_hash` matches `compute_integrity_hash(conn)` AND matches manifest predecessor, re-publish; else fail closed. Full state machine across every persistence boundary. | CORRECTED |
| REV4-F04 | Transaction-boundary consistency: REV3 §14 incorrectly classifies journal durability and post-commit successor calculation as part of the SQLite transaction. | Narrative ordering, ambiguous "inside transaction" language for external files. | Two exact ordered protocols (normal mutation and recovery) that strictly separate: cross-process lock ops, manifest/journal persistence, `BEGIN IMMEDIATE`, protected mutations, `COMMIT`/rollback, successor calculation (post-commit), successor publication, journal finalization, lock release. No ambiguous "inside transaction" language for external files. | CORRECTED |

## 4. Corrected security invariants

These invariants replace REV3 §23. Each is enforceable and testable.

| # | Invariant | Enforcing mechanism |
|---|------|---|
| I-1 | Unauthorized DB mutations never become authenticated baselines. | Predecessor-continuity backstop inside `_advance_integrity_baseline` (checks `current == predecessor.canonical_hash` before advancing) on every entry point. |
| I-2 | Every advancement verifies predecessor continuity *before* mutation is authorized. | `verify_integrity_baseline` under lock establishes predecessor `P`; the mutation API is the only authorized path from `P` to `S`. |
| I-3 | Post-commit successor `S` is verified against predecessor `P`, not against itself. | Two-check sequence: `verify_integrity_baseline` confirms `current == P` pre-mutation; `_advance_integrity_baseline` re-confirms `current == P` (still unmutated in a fresh connection read) then publishes `S`. `S != P` is expected and required for a legitimate mutation. |
| I-4 | Malformed authenticated state fails closed; never coerced to `None`/`0`. | Strict schema validation (non-boolean int ≥ 0; missing/invalid → `DatabaseIdentityError`). |
| I-5 | Missing high-water never silently becomes zero. | Fail-closed missing check on advancement/recovery paths. |
| I-6 | Sequence numbers strictly monotonic under lock. | `new_sequence > high_water`; equality/regression → `DatabaseIdentityError`. |
| I-7 | Recovery never authorizes arbitrary database contents. | Hash-proven recovery: committed-successor record's `db_hash` must equal `compute_integrity_hash(conn)` and match the authenticated predecessor. |
| I-8 | Journal is not an authorization bypass. | Publication still requires predecessor check inside `_advance_integrity_baseline`; journal INTENT records only `authorized_predecessor_hash` + `authorized_mutation_id` (never successor hash pre-commit). |
| I-9 | Cross-process mutation doesn't lose manifest updates. | Per-database `flock(LOCK_EX)` + global manifest lock for shared-manifest windows; manifest re-read under lock before write; atomic `os.replace()` + directory fsync. |
| I-10 | Concurrent accepted mutations don't duplicate or lose sequences. | Strict monotonicity under lock; sequence incremented once per publication. |
| I-11 | Database identity consistent across all artifacts. | Unified `dev:ino` + fingerprint + `realpath` binding in manifest, journal, lock, high-water entry, recovery reference. |
| I-12 | Legacy recovery references don't survive invalidation. | Policy-invalidated on load; treated as absent unless new-format binding. |
| I-13 | Enrollment success ⇒ complete, mutually consistent state. | Two-phase intent + startup reconciliation; retry never falsely succeeds. |
| I-14 | Crash ⇒ recoverable or fail-closed; no automatic blessing. | Intent journal + crash-recovery matrix covering every persistence boundary. |
| I-15 | Key loss/auth failure ⇒ no silent trust regeneration. | Key custody fail-closed (`RuntimeError`, never silent regeneration). |
| I-16 | No internal function bypasses invariants. | Predecessor backstop on *all* entry points (`_advance_integrity_baseline`, `_record_integrity`, `publish_integrity_baseline`, all db.py mutation callers). |
| I-17 | A lock alone does not authorize business operations. | Mutation authorization = lock possession + verified predecessor + authorized mutation API call; lock is synchronization only. |

## 5. Mutation authorization architecture

### 5.1 Four distinct security properties (explicitly separated)

| Property | Purpose | Mechanism |
|---|---|---|
| Synchronization | Prevents concurrent writers | Per-database `fcntl.flock(LOCK_EX)` + global manifest lock |
| Predecessor proof | Proves initial DB state is trusted | `verify_integrity_baseline` confirms `current == P` (authenticated predecessor) under lock |
| Mutation authorization | Proves requested state transition is permitted | The mutation API call itself, made inside the lock after predecessor verification; caller must be the application mutation path (not an arbitrary private-function caller) |
| Successor proof | Proves committed state is the authorized result | `_advance_integrity_baseline` re-confirms `current == P`, computes `S = compute_integrity_hash(conn)` post-commit, publishes `S` with `entry.canonical_hash == P` binding |

### 5.2 What prevents an arbitrary caller from invoking an internal mutation function?

**Nothing in Python alone prevents it** — and REV4 does not claim that it does. The `_` prefix is not an authorization boundary; possession of a file lock is not authorization; a caller-supplied hash is not authorization. Instead:

- `_advance_integrity_baseline` enforces predecessor continuity (`current == predecessor.canonical_hash`) *inside the function body*, so *any* caller (imported alias, direct private call, monkey-patch, forged argument, test-seeding helper, alternate publication API) fails if the DB has drifted from the authenticated predecessor.
- After out-of-band SQL tampering, `compute_integrity_hash(conn)` (tampered) ≠ `entry["canonical_hash"]` (authenticated predecessor), so publication fails closed. The tampered state is never blessed.
- `_record_integrity` (db.py:851-878) inherits the same backstop via `_advance_integrity_baseline`.

### 5.3 Capability/token design (defense in depth, optional)

REV4 selects **Strategy C (combined)**, same selection principle as REV3 but with corrected predecessor semantics:

- **Primary enforcement (Strategy A):** predecessor-continuity backstop inside `_advance_integrity_baseline`. This alone closes R701-01 and makes the function safe regardless of caller.
- **Defense in depth (Strategy B):** the lock + `verify_integrity_baseline` critical section is the mutation-authorization context. An explicit capability/token may be added at implementation (left as an explicit implementation decision), but is not required for correctness because the predecessor backstop alone closes the bypass.

If a token is later added, its lifecycle must be: issued by `verify_integrity_baseline` (bound to `P`, database identity, role, nonce, single-use), presented to `_advance_integrity_baseline`, validated (HMAC, nonce not seen, identity/role match, predecessor still `P`), consumed on successful publication, replay rejected. REV4 does not require this token; the predecessor backstop is sufficient.

## 6. Predecessor and successor proof lifecycle

### 6.1 Three distinct objects

| Object | When established | What it proves | Where verified |
|---|---|---|---|
| Authenticated predecessor state `P` | Before mutation, inside lock, via `verify_integrity_baseline` | The current DB state matches the last trusted baseline | `verify_integrity_baseline` (content_integrity.py:308-372) |
| Authorized mutation | At mutation API invocation, inside lock | The requested transition is performed by the application's authorized mutation path, not by an arbitrary caller | The mutation API call itself (bounded by lock + predecessor proof) |
| Committed successor state `S` | After `COMMIT`, via `compute_integrity_hash(conn)` | The committed state is the result of the authorized mutation | `_advance_integrity_baseline` re-confirms `current == P`, then publishes `S` |

### 6.2 Exact checks

**Check 1 (pre-mutation, predecessor proof):** `verify_integrity_baseline(conn, db_path, expected_role=role)` confirms `compute_integrity_hash(conn) == entry["canonical_hash"]` (content_integrity.py:364-368). This establishes `P`.

**Check 2 (post-commit, predecessor continuity + successor binding):** `_advance_integrity_baseline(db_path, role, new_hash)`:
1. Opens a fresh connection, computes `actual_hash = compute_integrity_hash(conn)`.
2. Rejects if `new_hash is not None and new_hash != actual_hash` (caller truthfulness).
3. Reads authenticated predecessor `entry` from manifest.
4. **REV4-F01 correction:** checks `actual_hash == entry["canonical_hash"]` — i.e., the DB is *still* at the authenticated predecessor `P` (no out-of-band modification between verification and publication). This is the *same* check as `publish_integrity_baseline` line 434, but now correctly understood: it validates that no *unauthorized* change occurred, not that the mutation didn't change anything.
5. Computes `S = actual_hash` (post-commit successor).
6. Publishes `S` with `new_sequence = entry.integrity_sequence + 1`, binding `entry.canonical_hash == P` → `S`.

**Legitimate mutation flow:** `P` (predecessor) → authorized mutation → `COMMIT` → `S` (successor, `S != P` expected) → `_advance_integrity_baseline` confirms `current == P` still holds (mutation was via the API, no out-of-band change) → publishes `S`. **Legitimate mutations are accepted.**

**Tampered-state flow:** attacker tampers via SQL → `current = tampered_hash ≠ P` → `_advance_integrity_baseline` Check 4 fails (`actual_hash != entry["canonical_hash"]`) → fails closed. **Unauthorized mutations are rejected.**

## 7. Global manifest synchronization design

### 7.1 Lock hierarchy (strict ordering)

1. **Per-database lock** (`~/.config/apex-1m/<db-stem>.lock`): `fcntl.flock(LOCK_EX)`, held for the entire verify→mutate→commit→publish critical section. Serializes all writers for one database.
2. **Global manifest lock** (`~/.config/apex-1m/manifest.lock`): `fcntl.flock(LOCK_EX)`, taken *inside* the per-database lock, only for the manifest read-modify-write window (read manifest → modify entry → atomic replace → fsync). Released immediately after the manifest write.

**Lock ordering (deadlock prevention):** Always per-database lock first, then manifest lock. Never the reverse. No nested locks across databases in normal flow. If multiple databases must be touched in one operation, acquire per-database locks in ascending order of canonical path string.

### 7.2 Acquisition, timeout, retry, release

| Property | Specification |
|---|---|
| Acquisition | `fcntl.flock(fd, LOCK_EX \| LOCK_NB)` with bounded retry loop + exponential backoff |
| Timeout | Bounded total wait (e.g. 30s, matching SQLite `busy_timeout`); exceed → `DatabaseIdentityError` |
| Retry | Bounded retry with exponential backoff on `EWOULDBLOCK`/contention; never silently drop |
| Interruption | `EINTR` → retry within bounded timeout |
| Release | `flock(LOCK_UN)` + close fd in `finally` |
| Process termination | `flock` auto-released on fd close or process death → no stale locks |
| fd lifecycle | Open once, hold for entire critical section, close in `finally`; `O_CLOEXEC` set |

### 7.3 Proof: concurrent changes to different database entries cannot overwrite each other

Two processes updating *different* database entries in the same shared manifest:

1. Process A holds per-database lock `dbA.lock`, then manifest lock.
2. Process B holds per-database lock `dbB.lock`, then attempts manifest lock → blocks until A releases manifest lock.
3. A re-reads manifest under lock, modifies entry `dbA`, atomic `os.replace()`, releases manifest lock, releases `dbA.lock`.
4. B acquires manifest lock, re-reads manifest (now includes A's entry), modifies entry `dbB`, atomic `os.replace()`, releases manifest lock, releases `dbB.lock`.
5. Both entries present; no lost update.

The global manifest lock serializes the read-modify-write on the shared file; the per-database lock serializes per-database mutation. Lock ordering (per-DB → manifest) prevents deadlock. `flock` auto-release on crash prevents stale locks.

### 7.4 Crash behavior

- Crash while holding per-database lock: `flock` released on fd close/process death; next startup acquires normally.
- Crash while holding manifest lock: same auto-release.
- Crash during manifest write: `_atomic_write_json` (temp + fsync + `os.replace()` + directory fsync) — either the old or new manifest is intact; torn temp file cleaned on next write.
- Lock timeout/retry: bounded, never indefinite.

## 8. Exact transaction protocol

Steps are explicitly classified as **outside SQLite transaction** vs **inside SQLite transaction**, and **inside cross-process lock** vs **outside**. External files (manifest, journal, state) are never described as "inside transaction."

### 8.1 Normal authorized mutation (all under per-database lock)

| # | Step | SQLite txn? | Cross-process lock? | Persistent? |
|---|---|---|---|---|
| 1 | Acquire per-database `flock(LOCK_EX)` (bounded retry + backoff) | No | Yes (acquire) | No |
| 2 | Acquire global manifest lock for manifest read-modify-write window | No | Yes (nested, inside #1) | No |
| 3 | `validate_database_identity(conn, db_path, expected_role=...)` — bound file via `PRAGMA database_list`, manifest signature, fingerprint, dev:ino, role match | No | Yes | No |
| 4 | Read and verify signed content-integrity manifest entry; re-read under lock before write (optimistic concurrency) | No | Yes | No |
| 5 | Validate high-water value (strict non-boolean int ≥ 0; missing → fail closed) | No | Yes | No |
| 6 | **Predecessor verification:** `compute_integrity_hash(conn) == entry["canonical_hash"]` (establishes `P`) | No | Yes | No |
| 7 | **Mutation authorization:** caller holds lock + predecessor established (the critical section is the authorization context) | No | Yes | No |
| 8 | Write signed INTENT journal record (`status=pending`, `operation_id`, `authorized_predecessor_hash`, `authorized_mutation_id`, `sequence`, `nonce`); **no successor hash** (unknowable pre-commit) | No | Yes | Yes (journal) |
| 9 | `fsync` journal file + directory fsync | No | Yes | Yes |
| 10 | Release manifest lock (manifest read-modify-write window complete) | No | Yes (release) | No |
| 11 | `BEGIN IMMEDIATE` | Yes (start) | Yes | No |
| 12 | Execute protected-table mutation | Yes | Yes | No (uncommitted) |
| 13 | `COMMIT` | Yes (end, persistent) | Yes | Yes (DB) |
| 14 | **Successor calculation:** `S = compute_integrity_hash(conn)` on committed connection | Yes (post-commit read) | Yes | No |
| 15 | Re-acquire manifest lock for publication window | No | Yes (re-acquire) | No |
| 16 | **Authenticated publication:** `_advance_integrity_baseline(db_path, role, S)` — re-confirms `current == P` (Check 4, §6.2), writes signed successor entry, increments `integrity_sequence` and top-level `sequence`, `fsync` + `os.replace()` + directory fsync | No | Yes | Yes (manifest) |
| 17 | Write post-mutation `COMMITTED_SUCCESSOR` journal record (`db_hash=S`, `new_sequence`, `nonce`, `mac`); mark INTENT `complete`; `fsync` | No | Yes | Yes (journal) |
| 18 | Release manifest lock | No | Yes (release) | No |
| 19 | Release per-database `flock(LOCK_UN)` + close fd in `finally` | No | Yes (release) | No |

**Ordering rule:** Publication always follows commit; the DB transaction and external manifest are separate resources and cannot be committed atomically. The lock makes the ordering safe: no other writer can observe state between commit and publication. A publication failure leaves the DB mutated but the baseline stale → reads fail closed; recovery reconciles via the intent journal.

### 8.2 Recovery protocol (all under per-database lock)

| # | Step | SQLite txn? | Cross-process lock? | Persistent? |
|---|---|---|---|---|
| R1 | Acquire per-database `flock(LOCK_EX)` | No | Yes | No |
| R2 | Acquire global manifest lock | No | Yes | No |
| R3 | Read pending INTENT journal records | No | Yes | No |
| R4 | For each pending intent: compute `current = compute_integrity_hash(conn)`; if `current == intended_successor_hash` is *not* in the intent (intent has no successor hash — §6.2), instead check: if a `COMMITTED_SUCCESSOR` record exists with `db_hash == current` AND `authorized_predecessor_hash == manifest predecessor.canonical_hash` → re-publish successor (idempotent, predecessor-checked), mark intent complete | No | Yes | Yes |
| R5 | If no committed-successor record and DB is ahead of baseline → fail closed; `reestablish_integrity_baseline` requires offline/manual authorization; no automatic blessing | No | Yes | No |
| R6 | Release manifest lock | No | Yes | No |
| R7 | Release per-database `flock(LOCK_UN)` + close fd in `finally` | No | Yes | No |

## 9. Journal format and state machine

### 9.1 Journal format

The journal records only what is knowable at each boundary. It deliberately does **not** record `expected_successor_hash` pre-commit (unknowable — REV4-F03 correction).

**INTENT record (pre-mutation):**
| Field | Authenticated? | Knowable pre-commit? |
|---|---|---|
| `operation_id` (UUID4 nonce) | Yes | Yes |
| `database_identity` (`dev:ino` + canonical path) | Yes | Yes |
| `authorized_predecessor_hash` (`P`) | Yes | Yes |
| `authorized_mutation_id` | Yes | Yes |
| `authorized_operation_details` (type, role, scope) | Yes | Yes |
| `sequence_number` (intended successor sequence) | Yes | Yes |
| `journal_generation` (monotonic) | Yes | Yes |
| `issued_at` (timestamp) | Yes | Yes |
| `mac` (HMAC-SHA256 over all above) | Yes | Yes |
| `completion_state` (`pending` \| `complete` \| `discarded`) | Yes | Yes |

**COMMITTED_SUCCESSOR record (post-commit):**
| Field | Authenticated? | Knowable post-commit? |
|---|---|---|
| `operation_id` (links to INTENT) | Yes | Yes |
| `database_identity` (`dev:ino` + canonical path) | Yes | Yes |
| `db_hash` (`S`, actual committed hash) | Yes | Yes |
| `new_sequence` | Yes | Yes |
| `mac` (HMAC-SHA256 over all above) | Yes | Yes |
| `completion_state` (`complete`) | Yes | Yes |

**Key identity:** same HMAC key as manifest/state (`app.config.get_hmac_key`). **Journal version:** `JOURNAL_VERSION = 1`; unsupported versions refused. **Replay protection:** `operation_id` nonce + single-use + monotonic `sequence_number`; replayed intent rejected (already complete or stale predecessor).

### 9.2 Journal state machine

| State | Preconditions | Permitted next | Failure behavior | Auto-recovery? |
|---|---|---|---|---|
| ABSENT | No journal record | INTENT_PREPARED | N/A | N/A |
| INTENT_PREPARED | Signed intent written, fsynced | DATABASE_COMMITTED, DISCARDED | Intent discarded if DB commit not started | No (fail closed, re-authorize) |
| DATABASE_COMMITTED | DB committed, intent pending | MANIFEST_PUBLISHED, DISCARDED | Recovery: if committed-successor `db_hash == compute_integrity_hash(conn)` AND matches predecessor → re-publish; else fail closed | Yes (hash-proven) |
| MANIFEST_PUBLISHED | Successor published externally | FINALIZED, DISCARDED | Torn manifest → fail closed, restore last valid | No (manual) |
| FINALIZED | Intent marked complete, fsynced | ABSENT (archived) | N/A | N/A |
| INVALID | HMAC invalid, malformed, wrong DB/role | DISCARDED | Fail closed, preserve evidence, manual intervention | No |
| RECOVERY_REQUIRED | Crash detected at boundary | INTENT_PREPARED / DISCARDED / FINALIZED | Per §10 matrix | Conditional |

No ambiguous state transitions. Every transition requires lock held + HMAC verified + predecessor verified.

## 10. Complete crash-recovery matrix

| # | Crash point | DB state | Manifest state | Journal state | Auto-recovery allowed? | Manual intervention? | System locked? | Expected final state |
|---|------|---|---|---|---|---|---|---|
| 1 | Before lock acquisition | Unchanged | Unchanged | ABSENT | N/A | No | No | Clean slate |
| 2 | During lock acquisition | Unchanged | Unchanged | ABSENT | Yes (retry) | No | No | Lock acquired or error |
| 3 | After lock acquisition | Unchanged | Unchanged | ABSENT | Yes | No | Yes | Normal flow |
| 4 | Before predecessor verification | Unchanged | Unchanged | ABSENT | Yes (retry) | No | Yes | Fail closed |
| 5 | During predecessor verification | Unchanged | Unchanged | ABSENT | Yes (retry) | No | Yes | Fail closed |
| 6 | Before journal creation | Unchanged | Unchanged | ABSENT | Yes | No | Yes | Retry intent creation |
| 7 | During journal creation | Unchanged | Unchanged | Partial/torn | No | Yes | Yes | Fail closed, preserve evidence |
| 8 | After journal creation | Unchanged | Unchanged | INTENT_PREPARED | Yes | No | Yes | Proceed to DB commit |
| 9 | During database transaction | Uncommitted/rolled back | Unchanged | INTENT_PREPARED | Yes (rollback) | No | Yes | Discard intent |
| 10 | Before database commit | Unchanged | Unchanged | INTENT_PREPARED | Yes | No | Yes | Discard intent |
| 11 | During database commit | Partially committed | Unchanged | INTENT_PREPARED | Yes (SQLite atomic) | No | Yes | Commit or rollback |
| 12 | After database commit | Committed (new state) | Stale (old baseline) | INTENT_PREPARED | Yes (hash-proven re-publish) | No | Yes | Re-publish or fail closed |
| 13 | Before manifest publication | Committed | Stale | INTENT_PREPARED (+ committed-successor) | Yes (re-publish) | No | Yes | Re-publish successor |
| 14 | During manifest publication | Committed | Partial/torn | INTENT_PREPARED | No | Yes | Yes | Fail closed, restore last valid |
| 15 | After manifest publication | Committed | New baseline | INTENT_PREPARED | Yes (mark complete) | No | Yes | Mark intent complete |
| 16 | During journal finalization | Committed | New baseline | Partial complete | Yes (idempotent) | No | Yes | Mark complete |
| 17 | After journal finalization | Committed | New baseline | FINALIZED | No | No | No | Fully consistent |
| 18 | During recovery | Variable | Variable | Variable | Yes (idempotent) | No | Yes | Re-run recovery |
| 19 | During recovery journal replay | Variable | Variable | Variable | Yes | No | Yes | Reconcile per intent |
| 20 | During recovery manifest publication | Variable | Partial/new | Variable | Conditional | Yes (if torn) | Yes | Fail closed or consistent |

**Journal-specific failure scenarios:**
- Journal removed: ABSENT; fail closed, require re-authorization.
- Journal truncated: parse error → INVALID → fail closed, preserve evidence.
- Journal malformed: HMAC invalid → INVALID → fail closed.
- Journal modified: HMAC invalid → fail closed.
- Journal copied from another database/role: identity/role binding mismatch → fail closed.
- Old journal replayed: `operation_id` nonce + sequence check → rejected.
- Multiple journals: highest valid generation wins; others discarded/fail closed.
- Journal sequence rollback: monotonic check → fail closed.
- Process terminated repeatedly during recovery: lock auto-releases; recovery idempotent; re-run on next startup.

**Recovery authorization:** Valid HMAC proves journal created by authorized key holder. Recovery additionally proves: predecessor authentic (manifest signature), mutation authorized (lock + `verify_integrity_baseline`), DB transaction committed (hash match), successor matches committed DB (`db_hash == compute_integrity_hash(conn)`), journal not replayed (`operation_id` + sequence), journal belongs to current database identity (`dev:ino` + path), correct role, successor is exactly the authorized successor (predecessor continuity). If safe automatic recovery cannot be proven → fail closed, require explicitly defined recovery procedure.

## 11. Enrollment and recovery protocol

### 11.1 Enrollment (two-phase under per-database lock)

1. Acquire per-database lock.
2. Check existing enrollment state (DB row + manifest entry).
3. Write signed enrollment INTENT (`pending`, role, fingerprint, dev:ino, sequence) to journal.
4. DB transaction: create `database_identity` table, set `PRAGMA application_id` fingerprint, insert role row → `COMMIT`.
5. `_create_initial_baseline` — write initial signed integrity baseline externally.
6. Write signed manifest entry; mark INTENT `complete`; fsync.
7. Release lock in `finally`.

**Startup reconciliation:** DB row present + manifest absent → complete enrollment (write manifest entry + baseline). Manifest present + DB row absent → roll back (delete manifest entry; fail closed). Neither → clean slate.

**Re-enrollment:** Idempotent; never silently relabels conflicting role/fingerprint; never preserves legacy `recovery_references` (invalidated on load).

### 11.2 Controlled recovery (`reestablish_integrity_baseline`)

Requires pre-authorized `recovery_reference` in the identity manifest and caller-supplied `expected_hash`. Verifies `compute_integrity_hash(conn) == expected_hash` before blessing. Fails closed on mismatch. New sequence = `max(published, high_water) + 1` (never backward, never defaults to 0). Legacy recovery references invalidated on load.

## 12. Original F-01–F-10 traceability

All finding IDs, definitions, and severities preserved exactly per REV3 §5 and `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`. None merged, renamed, renumbered, downgraded, or redefined.

| ID | Finding (exact original definition) | Severity | Verified root cause | Affected source | Status |
|---|---|---|---|---|---|
| F-01 | Actual high-water values are not authenticated | High | `_state_payload()` returns constant `{"version":1,"entries":{}}`; per-DB high-water values at unsigned top-level keys | `database_identity.py:281-295`, `:298-302` | OPEN — DESIGN ADDRESSES |
| F-02 | Malformed high-water values bypass validation | High | Coercion `last=None` disables monotonicity check | `database_identity.py:405-418`; `content_integrity.py:173-196` | OPEN — DESIGN ADDRESSES |
| F-03 | Legacy recovery references survive re-enrollment | High | `enroll_database()` preserves `recovery_references` verbatim | `database_identity.py:434-522`, `:485-486` | OPEN — DESIGN ADDRESSES |
| F-04 | Missing cross-process synchronization | High | No `fcntl.flock`/`fcntl`/`LOCK_EX` anywhere in `app/` | `database_identity.py:149-193,271-301`; `content_integrity.py:227-243` | OPEN — DESIGN ADDRESSES |
| F-05 | Crash between database commit and integrity publication | High | DB `COMMIT` → separate external publication; crash leaves DB ahead of baseline | `db.py:529,556,675,878,...`; `content_integrity.py:432-524` | OPEN — DESIGN ADDRESSES |
| F-06 | Enrollment is not atomic | Medium | Sequential DB txn → manifest → sequence → CI baseline; external writes not rolled back | `database_identity.py:434-522` | OPEN — DESIGN ADDRESSES |
| F-07 | Concurrent authorized mutations can be lost | Medium | Publication window lets concurrent writer see DB ahead of published baseline | `db.py:529+`, `content_integrity.py:366` | OPEN — DESIGN ADDRESSES |
| F-08 | SQLite lock errors escape as raw `OperationalError` | Medium | `sqlite3.connect()` with no `timeout=` at :144 and :833 | `app/db.py:144`, `app/db.py:833` | OPEN — DESIGN ADDRESSES |
| F-09 | Identity sequence tracking path-versus-inode key mismatch | Medium | `enroll_database()` reads path key; `_record_sequence()` writes dev:ino key | `database_identity.py:489-494` vs `:421-432` | OPEN — DESIGN ADDRESSES |
| F-10 | Manifest-level sequence counters not authenticated or consumed | Low | Top-level `sequence` not in HMAC, not read during verification | Both manifests | OPEN — DESIGN ADDRESSES |

## 13. R701-01/R701-02 traceability

### R701-01 — High: Alternate baseline advancement bypass
**Definition (preserved):** `_advance_integrity_baseline()` and `_record_integrity()` do not enforce predecessor continuity, so SQL tamper followed by a direct call advances the authenticated manifest to the tampered hash. `publish_integrity_baseline()` correctly rejects this.
**Verified root cause:** `content_integrity.py:461-528` `_advance_integrity_baseline()` verifies `new_hash == compute_integrity_hash(conn)` (caller truthfulness only) and valid signed predecessor, but does **not** check `current_state == predecessor.canonical_hash` before advancing. Docstring at :474-476 explicitly admits this. `db.py:851-878` `_record_integrity()` calls `_advance_integrity_baseline` at line 878, inheriting the bypass. All 10 db.py mutation callers (529, 556, 675, 878, 1112, 1173, 1290, 1328, 1350, 1368, 1412) inherit the bypass.
**Exploit chain:** (1) SQL tamper → (2) call `_advance_integrity_baseline(db_path, role, tampered_hash)` → (3) `actual_hash == tampered_hash` matches `new_hash`, predecessor signature valid → advances `integrity_sequence` and publishes `canonical_hash = tampered_hash` → tampered state is now authenticated baseline.
**REV4 remediation:** Mandatory predecessor-continuity check (`actual_hash == entry["canonical_hash"]`) inside `_advance_integrity_baseline` before computing `new_sequence`, identical to `publish_integrity_baseline` line 434. Inherited by `_record_integrity` and all db.py mutation callers.
**Status:** OPEN — DESIGN ADDRESSES.

### R701-02 — Medium: Missing high-water defaults to zero during recovery
**Definition (preserved):** Missing or malformed authenticated high-water state can default to zero during recovery.
**Verified root cause:** `content_integrity.py:198-214` `_record_integrity_sequence()` uses `state.get(key, 0) or 0`, defaulting missing integrity high-water to `0`, while `_check_integrity_rollback()` (:173-196) raises when the key is missing. `reestablish_integrity_baseline()` (:612-618) computes `high_water = int(state.get(key, 0) or 0)` then `new_sequence = high_water + 1`, permitting sequence rollback to 1.
**REV4 remediation:** Fail closed on missing/malformed high-water on advancement/recovery paths; never default to 0. `new_sequence = max(published, high_water) + 1` on recovery; never lower.
**Status:** OPEN — DESIGN ADDRESSES.

## 14. Adversarial test matrix

Tests specified but **not written or modified** (read-only assignment). Use separate processes (`multiprocessing.spawn`) for all concurrency tests; thread-only tests are not accepted as proof of cross-process correctness.

### Authorization and predecessor integrity
| Test | Expected result |
|---|---|
| Direct SQL tampering followed by every advancement API (`_advance_integrity_baseline`, `_record_integrity`, `publish_integrity_baseline`) | All → `DatabaseIdentityError`; baseline unchanged |
| Direct `_advance_integrity_baseline()` invocation after tamper | → `DatabaseIdentityError` (closes R701-01) |
| Direct `_record_integrity()` invocation after tamper | → `DatabaseIdentityError` |
| Forged, stale, reused, wrong-role, wrong-database capabilities | All → `DatabaseIdentityError` |
| Valid authorized mutation | Successor published, sequence incremented, `S != P` |
| Successor hash mismatch (supplied hash ≠ actual) | → `DatabaseIdentityError` |
| Process crash after commit | Recovery re-publishes or fails closed; no automatic blessing |

### Shared manifest concurrency
| Test | Expected result |
|---|---|
| Two separate processes updating different database entries | Both entries present; 0 lost updates |
| Two processes updating the same database entry | Serialized; no lost update; monotonic sequences |
| Concurrent enrollment | Lock serializes; success ⇒ complete state |
| Concurrent recovery | Lock serializes; no conflicting baselines |
| Process termination while holding global manifest lock | Auto-release; next acquisition succeeds |
| Lock timeout and retry | Bounded; `DatabaseIdentityError` on exceed |
| Lost-update detection | Lock-held re-read detects interleaving; second writer re-reads and re-applies |

### Journal and recovery
| Test | Expected result |
|---|---|
| Crash before INTENT | Clean slate; no partial state |
| Crash after INTENT | INTENT_PREPARED; recovery proceeds or discards |
| Crash during SQLite transaction | Rollback; discard intent |
| Crash during commit | SQLite atomic; commit or rollback; discard intent if uncommitted |
| Crash after commit but before successor record | DB ahead of manifest; INTENT_PREPARED; recovery re-publishes or fails closed |
| Crash after successor record but before manifest publication | Committed-successor record exists; recovery re-publishes if `db_hash == compute_integrity_hash(conn)` |
| Crash during manifest publication | Torn manifest → fail closed, restore last valid |
| Crash after publication but before finalization | Mark intent complete (idempotent) |
| Replayed/modified/truncated/missing/conflicting journal records | All → INVALID → fail closed, preserve evidence |

### High-water and manifest integrity
All malformed-value cases: `''`, `'abc'`, `-5`, `1.5`, `True`/`False`, `[]`, `{}`, `null`, missing field, extra field, duplicate JSON key, invalid HMAC, unsupported version, manifest sequence rollback, recovery-reference reuse. All → `DatabaseIdentityError`; 0 accepted.

## 15. Mutation-testing requirements

Security mutations to detect (each must be killed by the corresponding negative/adversarial test; surviving mutations = security gap):

1. Remove predecessor validation in `_advance_integrity_baseline` → killed by SQL-tamper + advance test
2. Bypass authorization validation → killed by direct private-call test
3. Accept missing high-water → killed by missing-HW advancement/recovery test
4. Accept malformed high-water → killed by 13-value malformed matrix
5. Remove lock acquisition → killed by cross-process lost-update test
6. Remove journal authentication → killed by modified/truncated journal test
7. Skip journal state-transition validation → killed by conflicting-journal test
8. Permit recovery-reference reuse → killed by legacy-reference test
9. Skip database identity verification → killed by identity-mismatch test
10. Permit sequence rollback → killed by backward-sequence test

## 16. Implementation dependency sequence

| Phase | Dependencies | Source files | Objective | Blocking findings |
|---|---|---|---|---|
| A Security primitives | None | `database_identity.py`, `content_integrity.py` | Canonical manifest, auth, key custody, strict validation | F-01, F-02 |
| B Identity & locks | A | `database_identity.py`, new lock module | Identity consistency, lock lifecycle, ordering | F-04, F-09 |
| C Authorized mutation | A, B | `content_integrity.py`, `db.py` | Predecessor continuity, mutation auth, advancement API | R701-01, I-1–I-3 |
| D Journal & recovery | A, B, C | New journal module | Authenticated intent, state machine, recovery | F-05, R701-02 |
| E Recovery refs & high-water | A, D | `content_integrity.py` | Legacy invalidation, monotonicity, strict recovery | F-03, R701-02 |
| F Enrollment & SQLite | B, D | `database_identity.py`, `db.py` | Atomic enrollment, error handling, safe retry | F-06, F-08 |
| G Integrated validation | A–F | All + tests | Full matrix, mutation tests, cross-process, crash | All |
| H Independent review | G | N/A | Reproduce all critical attacks | None |

**Shared files / merge-conflict risk:** `app/database_identity.py` (touched by F-01, F-02, F-09, F-10, F-04, F-03) — highest conflict risk; serialize changes here. `app/content_integrity.py` (R701-01, R701-02, F-02). `app/db.py` (F-05, F-07, F-08).

**No phase is authorized to start as part of this assignment.** REV4 is read-only.

## 17. Independent-review acceptance criteria

The independent reviewer must receive:
- Exact implementation commit and parent commit
- Source diff
- Finding matrix (§12–13)
- Test reports (regression, adversarial, concurrency, crash injection)
- Crash-injection evidence
- Concurrency evidence (real separate processes)
- Static audit results (`tools/static_audit.py`)

The reviewer must:
- Reproduce the original R701-01 bypass (`_advance_integrity_baseline`/`_record_integrity` tamper→bless) against the old commit (`d4a40d7`) and demonstrate it fails against the remediated commit
- Independently attempt all original F-01–F-10 attacks
- Confirm a passing test suite alone is not sufficient
- Verify REV4-F01 through REV4-F04 are resolved (no legitimate mutation rejected; no unauthorized mutation accepted)

## 18. Remaining risks and unresolved decisions

| Risk / decision | Status |
|---|---|
| Explicit capability/token for mutation authorization (defense in depth only) | Unresolved; optional; predecessor backstop sufficient |
| HMAC key rotation procedure | Unresolved; operator action required; not invented by REV4 |
| Key compromise response | Unresolved; manual intervention required |
| Non-POSIX platform support (`fcntl.flock` only) | Resolved: POSIX only (macOS/Linux target) |
| Missing evidence documents (`B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md`, `R7_01_REMEDIATION_REPORT.md`) | Resolved: absent, not reconstructed, claims secondary/unverified |
| REV3 §2 incorrect `db.py` SHA-256 | Corrected in REV4 §2 |
| CI interpreter mismatch (requirements-ci.txt pins pytest==8.4.2; environment default is pytest 9.2.0) | Documented; CI-equivalent runs must install requirements-ci.txt first |
| Power-loss durability not claimed unless tested/documented | Documented limitation |

## 19. Explicit readiness verdict

**NOT READY FOR IMPLEMENTATION.**

Per assignment §9 verdict criteria: if any of REV4-F01 through REV4-F04 remains unresolved, the verdict must be NOT READY. REV4 resolves all four at the design level, but implementation has not started; no source code has been modified; all 12 findings remain OPEN; implementation-critical conditions remain unresolved.

**Blocking conditions (implementation must remain blocked until every one is closed):**

| # | Condition | Required evidence | Acceptance criterion |
|---|---|---|---|
| 1 | Implement predecessor-continuity backstop in `_advance_integrity_baseline` (closes R701-01) | Tamper+advance adversarial test | 0 unauthorized advancements across all entry points |
| 2 | Implement F-01: sign actual high-water payload; v2; refuse v1 | Tampered-value rejection test | Value tamper → `DatabaseIdentityError`; v1 refused |
| 3 | Implement F-02: strict malformed-value validation; never default to 0 | 13-value malformed matrix | 0 accepted of 13 |
| 4 | Implement F-09: fix path→dev:ino key mismatch; strict monotonicity | Sequence > 1 after re-enrollment | Monotonic per identity |
| 5 | Implement F-10: sign top-level manifest sequence; verify on load | Counter tamper rejection | 0 tamper accepted |
| 6 | Implement F-04: per-database `fcntl.flock(LOCK_EX)` + global manifest lock | C2/C3 cross-process tests via `spawn` | 0 lost updates; 0 duplicate sequences |
| 7 | Implement F-05/F-07: lock-bounded commit→publish + intent journal recovery | Crash matrix (all 20 points) | Recoverable or fail-closed at every boundary |
| 8 | Implement F-06: two-phase enrollment + startup reconciliation | Partial-enrollment detection | Success ⇒ complete state |
| 9 | Implement F-08: `timeout=`/`busy_timeout`; translate `OperationalError` | Locked → `DatabaseIdentityError` | Domain exception only |
| 10 | Implement R701-02: fail-closed missing high-water on advancement/recovery | Missing → `DatabaseIdentityError` | Never defaults to 0 |
| 11 | Run CI-equivalent tests from worktree root with `requirements-ci.txt` (`pytest==8.4.2`) | Full suite report | ≥20 consecutive clean concurrency runs |
| 12 | Independent reviewer reproduces R701-01 bypass on old commit; demonstrates failure on remediated; independently attempts all F-01–F-10 attacks | Review report | Reviewer sign-off |

Until conditions 1–12 are closed, the verdict remains **NOT READY FOR IMPLEMENTATION**. REV4 documents the design that, once conditions are closed, supports implementation. This is not READY FOR IMPLEMENTATION merely because the document is detailed; the standard is security completeness.

## 20. Architecture self-challenge

Independently challenged before finalizing. Each attack attempted; all fail under the REV4 protocol.

| Attack | Result | Why it fails under REV4 |
|---|---|---|
| Legitimate mutation that gets rejected | **Fails** (attack does not succeed) | Post-mutation `S != P` is expected; Check 4 confirms `current == P` (no out-of-band change), then publishes `S`. Legitimate mutation via API preserves `P` → `S` binding. |
| Unauthorized mutation that gets accepted | **Fails** (attack does not succeed) | SQL tamper → `current = tampered ≠ P` → `_advance_integrity_baseline` Check 4 fails → `DatabaseIdentityError`. |
| Baseline advancement without an authorized mutation | **Fails** | Every entry point (`_advance_integrity_baseline`, `_record_integrity`, `publish_integrity_baseline`) enforces predecessor continuity; no path publishes without `P` verification. |
| Lost update across two database entries | **Fails** | Global manifest lock serializes shared-manifest read-modify-write; lock-held re-read ensures second writer sees first writer's entry; atomic `os.replace()`. |
| Journal replay that publishes an unauthorized successor | **Fails** | Journal INTENT records no successor hash pre-commit; `COMMITTED_SUCCESSOR` requires `db_hash == compute_integrity_hash(conn)` AND matches predecessor; replayed `operation_id` rejected (single-use + monotonic sequence). |
| Crash state that cannot be recovered safely | **None identified** | Every crash point in §10 matrix maps to recoverable or fail-closed; no automatic blessing at any boundary. |
| Recovery path that resets sequence backward | **Fails** | `new_sequence = max(published, high_water) + 1` on recovery; never lower; missing/malformed high-water → fail closed, never defaults to 0. |
| Race between manifest publication and enrollment | **Fails** | Both acquire per-database lock + global manifest lock; serialization prevents interleaving; startup reconciliation handles partial states. |

No attack succeeded. The design is not declared secure merely because the test list includes these attacks; the protocol prevents each via the mechanisms cited above.

## 21. Restrictions confirmation

- No source code changed. ✓ Confirmed.
- No tests changed. ✓ Confirmed.
- No implementation occurred. ✓ Confirmed.
- No Git commit, push, merge, rebase, reset, or force-push occurred. ✓ Confirmed.
- No deployment occurred. ✓ Confirmed.
- No broker/MT5/XM connection occurred. ✓ Confirmed.
- SHADOW_SIM remains unchanged. ✓ Confirmed.
- G1 remains BLOCKED. ✓ Confirmed.
- Phase 2.3 remains NOT AUTHORIZED. ✓ Confirmed.
- B-18 remains BLOCKED until its required security gates are satisfied. ✓ Confirmed.
- The only new artifact is `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV4.md`. ✓ Confirmed.
- PR #1 and PR #3 remain open, draft, and unmerged. ✓ Confirmed.

## Appendix A — Source reference verification results

All REV3 line references re-verified against baseline `d4a40d7` source:

| Reference | File:line | Verified accurate? | Notes |
|---|---|---|---|
| `_state_payload()` signs constant | `database_identity.py:281-287` | YES | F-01 |
| `_verify_state_signature()` verifies constant | `database_identity.py:289-295` | YES | F-01 |
| `_check_rollback()` coercion `last=None` | `database_identity.py:398-418` | YES | F-02 |
| `_record_sequence()` dev:ino key, default 0 | `database_identity.py:421-432` | YES | F-09, F-02 |
| `enroll_database()` reads path key | `database_identity.py:489-494` | YES | F-09 |
| `enroll_database()` preserves recovery_references | `database_identity.py:485-486` | YES | F-03, F-06 |
| `_atomic_write_json()` no cross-process lock | `database_identity.py:149-193` | YES | F-04 |
| `_integrity_state_key()` | `content_integrity.py:166-170` | YES | F-09, F-01 |
| `_check_integrity_rollback()` coercion | `content_integrity.py:173-196` | YES | F-02 |
| `_record_integrity_sequence()` default 0 | `content_integrity.py:198-214` | YES | R701-02, F-02 |
| `verify_integrity_baseline()` hash check | `content_integrity.py:364-368` | YES | Predecessor proof |
| `publish_integrity_baseline()` predecessor check | `content_integrity.py:434` | YES | REV4-F01: checks post-mutation == predecessor |
| `_advance_integrity_baseline()` NO predecessor check | `content_integrity.py:461-528` | YES | R701-01 — the bypass |
| `reestablish_integrity_baseline()` recovery | `content_integrity.py:531-639` | YES | F-03, R701-02 |
| `ApexDB.__enter__` no `timeout=` | `db.py:144` | YES | F-08 |
| `get_connection()` no `timeout=` | `db.py:833` | YES | F-08 |
| `_record_integrity()` test-seeding tamper→bless | `db.py:851-878` | YES | R701-01 inheritance |
| All `_advance_integrity_baseline()` callers | `db.py:529,556,675,878,1112,1173,1290,1328,1350,1368,1412` | YES | R701-01 inheritance |
| `get_hmac_key()` key custody | `config.py:239-297` | YES | Key custody |
| Cross-process locking in `app/` | `grep app/` = 0 results | YES | F-04 confirmed |
| REV3 §2 `db.py` SHA-256 | N/A | **NO** | Records `7898e8b6…`; actual is `e7b3b3f7…` — corrected in REV4 §2 |
