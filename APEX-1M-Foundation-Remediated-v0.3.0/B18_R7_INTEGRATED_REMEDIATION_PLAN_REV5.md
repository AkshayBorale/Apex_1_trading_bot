# B-18 R7: Integrated Remediation Architecture Correction (REV5)

**Repository:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
**Worktree root / CI directory:** `APEX-1M-Foundation-Remediated-v0.3.0/`
**Assignment:** Architecture correction of REV4 — READ-ONLY (no source code, no tests, no commits, no deployment)
**Source baseline commit:** `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` (verified locally)
**REV3 commit:** `63faaa7556c5443146c9874cd1c8029765df8aaa` (verified locally; baseline IS an ancestor of REV3)
**REV4 commit:** `55a2a2a3e55bde778b16bfce00e458c6d5b32bf8` (verified locally; target-branch head)
**REV4 SHA-256:** `660a6aacc1363e3e5a7d11b47d1a3c8e2828715ceaa98b6313cc8ac00ab3de33` (verified against committed object and working-tree file)
**Target branch:** `remediation/b18-r7-01-mutation-authorization` (tracks `origin/remediation/b18-r7-01-mutation-authorization`)
**Required output:** `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV5.md` (this document)

---

## Table of contents

1. Executive verdict
2. Source baseline and exact commit verification
3. REV4 defects and their actual corrections (the four critical corrections)
4. Mutation authorization architecture
5. Predecessor and successor lifecycle
6. Journal and crash-consistency redesign
7. Global manifest concurrency design
8. Exact persistence-boundary protocols (normal / enrollment / recovery)
9. Original finding traceability (F-01–F-10, R701-01, R701-02)
10. Required adversarial scenarios
11. Architecture self-challenge
12. Independent verdict
13. Restrictions confirmation
14. Git delivery record
Appendix A — Source reference verification results

---

## 1. Executive verdict

**REV5 verdict: NOT READY FOR IMPLEMENTATION.**

REV5 corrects four critical architectural defects in REV4 at the design level:

1. **Predecessor vs. successor** — REV4's post-commit check `actual_hash == entry["canonical_hash"]` wrongly rejects legitimate mutations (S ≠ P is expected). REV5 separates authenticated predecessor P (pre-mutation) from committed successor S (post-commit) and defines publication as an authenticated P→S binding.
2. **Mutation authorization** — REV4 treats lock possession + predecessor verification + mutation API invocation as sufficient authorization. REV5 defines an enforceable single-use capability and explicitly states the limitation that Python-level capabilities cannot provide a real security boundary against same-process arbitrary code execution, proposing a stronger architecture instead of claiming false security.
3. **Journal and crash consistency** — REV4's candidate sequence (persist prepared successor before SQLite commit) is unsafe because a journal record is not proof of commit. REV5 requires recovery to establish committed state from independently verifiable evidence and never bless arbitrary database contents.
4. **Global manifest concurrency** — REV4's per-database lock + global manifest lock is corrected with strict lock ordering, bounded timeout/retry, process-termination release, and separate-process test scenarios.

All 12 findings (F-01–F-10, R701-01, R701-02) remain OPEN. REV5 is a design document; no source code, test, or Git state was modified in producing it. Per §12, if any critical authorization, predecessor/successor, crash-recovery, or concurrency issue remains unresolved, the verdict must be NOT READY FOR IMPLEMENTATION. Critical conditions (Python security-boundary limitation, journal commit-vs-preparation ordering, implementation, independent verification) remain open.

**This document must be independently reviewable from GitHub before any implementation decision.**

---

## 2. Source baseline and exact commit verification

Verified against the live repository and against detached worktrees checked out at the exact commits.

| Item | Verified value |
|---|---|
| Repository | `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot` |
| Baseline commit | `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` — object type `commit` |
| REV3 commit | `63faaa7556c5443146c9874cd1c8029765df8aaa` — object type `commit` |
| REV4 commit | `55a2a2a3e55bde778b16bfce00e458c6d5b32bf8` — object type `commit` |
| Ancestor relationship | `d4a40d7` IS an ancestor of `63faaa7` (`git merge-base --is-ancestor` confirmed) |
| App sources at REV3/REV4 | Identical to baseline `d4a40d7` (REV3/REV4 commits added only documentation; `git diff d4a40d7 63faaa7 -- app/` and `git diff 63faaa7 55a2a2a -- app/` are empty) |
| Working-tree state (current branch) | Clean except untracked files (B18_R7 docs, R7 tests, `session/`) — unrelated evidence preserved |
| Current HEAD | `a84a008` on `remediation/b5-s5-reservation-release` |

### SHA-256 of principal source files at baseline `d4a40d7` (independently recomputed)

| Source file | Path | SHA-256 (recomputed) |
|---|---|---|
| Content integrity | `app/content_integrity.py` | `1a52763500c1ffa74b00fd8919316d0089c8ce8c54d1c28c76ad96ab2ad57e1e` |
| Database identity | `app/database_identity.py` | `312b46a245f6df512697786e4fcbb6032a75d3837af33e2276eb68f24bb59cde` |
| Database layer | `app/db.py` | `e7b3b3f7112b0784b6982cae617c42b5a189e30796b62d8a4d9336bd640eec54` |
| Config / key custody | `app/config.py` | `8929545b5a856dac8b3c87e0bb7c4627a9036d6daace75ffc1dbc1f112c944db` |

**Note:** REV3 §2 recorded an incorrect SHA-256 for `app/db.py` (`7898e8b6…27d4b`); REV4 corrected it to `e7b3b3f7…ec54`. REV5 uses the verified value.

### Line references verified against baseline `d4a40d7` source (all confirmed accurate)

- `app/database_identity.py:281-287` `_state_payload()` — signs constant `{"version":1,"entries":{}}` (F-01)
- `app/database_identity.py:289-295` `_verify_state_signature()` — verifies against constant payload (F-01)
- `app/database_identity.py:298-302` `_write_state()` — signs the constant (F-01)
- `app/database_identity.py:398-418` `_check_rollback()` — malformed coercion `last = None` (F-02)
- `app/database_identity.py:421-432` `_record_sequence()` — writes dev:ino key, defaults missing to 0 (F-09, F-02)
- `app/database_identity.py:489-494` `enroll_database()` — reads `state.get(canonical_path, 0)` path key (F-09)
- `app/database_identity.py:485-486` `enroll_database()` — preserves legacy `recovery_references` (F-03, F-06)
- `app/database_identity.py:149-193` `_atomic_write_json()` — atomic file write, no cross-process lock (F-04)
- `app/content_integrity.py:166-170` `_integrity_state_key()` (F-09, F-01)
- `app/content_integrity.py:173-196` `_check_integrity_rollback()` — malformed coercion (F-02)
- `app/content_integrity.py:198-214` `_record_integrity_sequence()` — defaults missing to 0 (R701-02, F-02)
- `app/content_integrity.py:308-372` `verify_integrity_baseline()` — predecessor hash check at :364-368
- `app/content_integrity.py:375-459` `publish_integrity_baseline()` — predecessor continuity at :434 (REV4-F01 subject)
- `app/content_integrity.py:461-528` `_advance_integrity_baseline()` — NO predecessor continuity (R701-01)
- `app/content_integrity.py:531-639` `reestablish_integrity_baseline()` — recovery path (F-03, R701-02)
- `app/db.py:144` `ApexDB.__enter__` — `sqlite3.connect()` no `timeout=` (F-08)
- `app/db.py:833` `get_connection()` — `sqlite3.connect()` no `timeout=` (F-08)
- `app/db.py:851-878` `_record_integrity()` — test-seeding tamper→bless path (R701-01 inheritance)
- `app/db.py:529,556,675,878,1112,1173,1290,1328,1350,1368,1412` — `_advance_integrity_baseline` callers (R701-01 inheritance)
- `app/config.py:239-297` `get_hmac_key()` — key custody
- `grep -rn 'flock\|fcntl\|LOCK_EX' app/` returned 0 results — no cross-process locking anywhere in `app/` (F-04 confirmed)

All advancement callers verified: every `_advance_integrity_baseline` call site inherits the R701-01 bypass because the function itself lacks predecessor continuity.

---

## 3. REV4 defects and their actual corrections

REV4 is internally inconsistent on four blocking findings. Each defect, its actual correction, and why REV4 failed:

### Defect 1 — Predecessor vs. successor (REV4 §6.2, REV4-F01)

**REV4 defect:** REV4 requires `actual_hash == entry["canonical_hash"]` inside `_advance_integrity_baseline()` *after* the database mutation has committed. That comparison rejects legitimate mutations because:
- P = authenticated predecessor hash (the trusted baseline before mutation).
- S = committed successor hash (the hash after a legitimate mutation).
- A legitimate state-changing mutation necessarily produces S ≠ P.

Requiring post-commit `actual_hash == predecessor.canonical_hash` means any legitimate mutation is rejected as "predecessor continuity failed."

**REV5 correction:** Define four distinct objects with exact timing:
1. **Authenticated predecessor P** — calculated *before* mutation, under lock, via `verify_integrity_baseline` (`compute_integrity_hash(conn) == entry["canonical_hash"]`). This is the trust anchor.
2. **Authorized operation** — the mutation API invocation, bound to P, database identity, role, operation type/scope, and a single-use capability.
3. **Committed successor S** — calculated *after* SQLite `COMMIT`, via `compute_integrity_hash(conn)` on the committed connection. S ≠ P is expected and required for a legitimate mutation.
4. **Authenticated publication of S as successor of P** — `_advance_integrity_baseline` re-confirms the DB is *still* at P (`current == entry["canonical_hash"]`, i.e. no out-of-band modification between verification and publication), then publishes S binding `entry.canonical_hash == P → S`. It does NOT require S == P.

The check `actual_hash == entry["canonical_hash"]` is correct as a *pre-publication no-out-of-band-change guard* (confirming current state is still P), but it must never be interpreted as requiring S == P. REV4 conflated these two meanings.

### Defect 2 — Mutation authorization (REV4 §5)

**REV4 defect:** REV4 treats lock possession, predecessor verification, and invocation of a mutation API as sufficient authorization. That is not sufficient: a caller could acquire the DB lock, verify the predecessor, execute an unauthorized SQL mutation, and invoke a baseline-advancement function. Lock is synchronization, not authorization.

**REV5 correction:** Define an enforceable authorization mechanism: an explicit single-use capability (or equivalent). See §4 for the full binding requirements, issuer, validators, forgery/reuse prevention, private-call rejection, alternate-import/test-seeding/forged-argument handling, and the explicit Python same-process limitation with a stronger-architecture proposal.

### Defect 3 — Journal and crash consistency (REV4 §3)

**REV4 defect:** REV4's candidate sequence persists a "prepared successor" (with successor hash) *before* SQLite commit. This is unsafe: a journal record is not proof that a database transaction committed. Recovery must establish committed state from independently verifiable evidence, never bless arbitrary current database contents.

**REV5 correction:** 
- A journal INTENT record must NOT contain a successor hash (unknowable pre-commit — REV4-F03 correction). It records only the authenticated predecessor P and operation identity.
- After commit, S is computed and a separate authenticated `COMMITTED_SUCCESSOR` record (`db_hash = S`) is written.
- Recovery reconciles: if `COMMITTED_SUCCESSOR.db_hash == compute_integrity_hash(conn)` AND matches the authenticated predecessor, re-publish (idempotent, predecessor-checked); otherwise fail closed. Never bless arbitrary DB contents.

See §6 for the full crash matrix.

### Defect 4 — Global manifest concurrency (REV4 §7)

**REV4 defect:** REV4's per-database lock plus global manifest lock lacks proof of: same-DB writer serialization, no lost manifest updates across different DBs, deadlock-free lock ordering, bounded timeout/retry, process-termination release, identical sync rules for recovery/enrollment, and correct manifest-replace/directory-fsync ordering.

**REV5 correction:** §7 provides proofs and separate-process test scenarios for each property.

---

## 4. Mutation authorization architecture

### 4.1 What authorization must prevent

Lock possession + predecessor verification + mutation API call is NOT sufficient authorization. The following must all be rejected:
- A caller who acquires the DB lock, verifies predecessor P, executes unauthorized SQL, then invokes a baseline-advancement function.
- Direct private-function calls (`_advance_integrity_baseline`, `_record_integrity`, `publish_integrity_baseline`) bypassing the authorized mutation path.
- Alternate imports, caller-supplied hashes, test-seeding helpers, forged arguments.

### 4.2 Capability binding requirements (mandatory fields)

A mutation authorization capability MUST cryptographically bind all of the following:

| Binding | Purpose |
|---|---|
| Canonical database identity | `dev:ino` + canonical path + fingerprint; prevents wrong-database use |
| Database role | `PRODUCTION` / `SHADOW_SIM`; prevents cross-role use |
| Authenticated predecessor hash P | Binds the capability to a specific trusted baseline state |
| Predecessor integrity sequence | Binds to the exact high-water sequence; prevents stale replay |
| Authorized operation type and scope | e.g. `record_executed_trade` / `release_reservation` with table/scope |
| Unique operation ID | UUID4 nonce; single-use identity |
| Cryptographically secure nonce | `os.urandom`-based; unguessable |
| Issuance and expiration rules | `issued_at`, `expires_at`; expired capabilities rejected |
| Transaction identity or equivalent transaction-bound evidence | Binds to the specific SQLite transaction / `BEGIN IMMEDIATE` |
| Committed successor hash S | Filled in post-commit; publication requires S match |
| Single-use consumption and replay prevention | Consumed on successful publication; replay rejected |

### 4.3 Who can issue the authorization

The authorization is issued by the **predecessor-verification step** (`verify_integrity_baseline`) inside the per-database lock, after it confirms `current == P`. Only this step, which holds the lock and has authenticated P, may issue a capability. The issuer is the same process holding the DB lock; there is no remote authorization service in the current threat model.

### 4.4 Which functions can validate it

- `_advance_integrity_baseline` — validates and consumes the capability before publishing S.
- `publish_integrity_baseline` — validates predecessor continuity independently (does not require a capability; its own backstop).
- Recovery path — validates any persisted capability/intent against the same bindings before re-publishing.

No other function may advance a baseline.

### 4.5 How it cannot be forged or reused

- **Forging:** The capability is HMAC-SHA256 signed with the key from `app.config.get_hmac_key()` (32-byte key, mode 0600, fail-closed on loss/compromise). Without the key, a valid MAC cannot be produced.
- **Reuse:** Each capability has a unique operation ID (nonce) and is single-use. Consumption is recorded (journal intent marked `complete`, or a consumed-nonce store). Replay of a consumed operation ID is rejected.
- **Staleness:** Bound to predecessor P and integrity sequence; if the DB has advanced, P no longer matches → rejected.
- **Wrong DB/role:** Identity and role bindings checked on validation; mismatch → rejected.
- **Expiration:** `expires_at` enforced; expired → rejected.

### 4.6 How direct private-function calls are rejected

The `_` prefix is NOT an authorization boundary. Python alone cannot prevent direct calls to `_advance_integrity_baseline` etc. within the same process. Therefore:
- Every baseline-advancement entry point enforces predecessor continuity (`current == P`) inside the function body, so any caller (imported alias, direct private call, monkey-patch, forged argument, test-seeding helper, alternate publication API) fails if the DB has drifted from P.
- After out-of-band SQL tampering, `compute_integrity_hash(conn)` (tampered) ≠ `entry["canonical_hash"]` (authenticated predecessor) → `DatabaseIdentityError`. Tampered state is never blessed.
- `_record_integrity` (db.py:851-878) inherits the same backstop via `_advance_integrity_baseline`.

### 4.7 Alternate imports, caller-supplied hashes, test-seeding helpers, forged arguments

- **Alternate imports:** All entry points route through `_advance_integrity_baseline` or `publish_integrity_baseline`, both with predecessor continuity. No import path bypasses.
- **Caller-supplied hashes:** `new_hash` must match `compute_integrity_hash(conn)` AND predecessor continuity must hold. A caller-supplied hash of tampered state fails predecessor continuity.
- **Test-seeding helpers:** Same backstop applies; `_record_integrity` docstring describing it as "retained for test seeding paths" does not exempt it.
- **Forged arguments:** Forged `new_hash`, role, or identity fail HMAC / predecessor-continuity / identity binding checks.

### 4.8 Python same-process limitation (critical — must not claim false security)

**Python-level capabilities cannot provide the required security boundary against arbitrary code execution inside the same Python process.** An attacker who controls the process can:
- Read the HMAC key from memory.
- Monkey-patch or replace validation functions.
- Forge capabilities, nonces, and signatures.
- Call private functions directly.

Therefore REV5 does NOT claim that a Python capability alone is a security boundary. The honest position:

> If Python-level capabilities cannot provide the required security boundary, state that limitation and propose a stronger architecture rather than claiming false security.

**Stronger architecture proposal:** Move authorization out of the application process:
1. A separate, minimally-privileged **authorization service** (separate OS process, possibly separate user) holds the HMAC key and issues/consumes capabilities via an IPC boundary (Unix socket with `SO_PEERCRED`, or a CLI with capability tokens).
2. The application process holds only a short-lived, single-use capability token (opaque to it) and presents it; the authorization service validates and consumes it.
3. Baseline publication is performed by the authorization service or requires its countersignature, so the application process alone cannot forge a valid successor publication.
4. This provides a real OS-level security boundary: same-process code execution in the app cannot forge the service's signatures without compromising the service process.

Until such a boundary exists, the claimed security is limited to: (a) protection against database-level and application-level tampering by callers who do *not* control the process, and (b) defense-in-depth within the process. This limitation is documented as a remaining risk (§12).

---

## 5. Predecessor and successor lifecycle

### 5.1 Three distinct objects (and one authenticated publication)

| Object | When established | What it proves | Where verified |
|---|---|---|---|
| Authenticated predecessor state P | Before mutation, inside per-database lock, via `verify_integrity_baseline` | The current DB state matches the last trusted baseline | `verify_integrity_baseline` (content_integrity.py:308-372) |
| Authorized operation | At mutation API invocation, inside lock, via capability | The requested transition is permitted and bound to P | Capability validation in `_advance_integrity_baseline` |
| Committed successor state S | After `COMMIT`, via `compute_integrity_hash(conn)` | The committed state is the result of the authorized mutation | `_advance_integrity_baseline` post-commit |
| Authenticated publication of S as successor of P | After commit, inside lock | S is the authorized successor of P (P→S binding) | `_advance_integrity_baseline` predecessor-continuity guard + signed manifest write |

### 5.2 Exact checks

**Check 1 (pre-mutation, predecessor proof):** `verify_integrity_baseline(conn, db_path, expected_role=role)` confirms `compute_integrity_hash(conn) == entry["canonical_hash"]` (content_integrity.py:364-368). This establishes P under lock.

**Check 2 (post-commit, predecessor continuity + successor binding):** `_advance_integrity_baseline(db_path, role, S)`:
1. Opens a fresh connection, computes `actual_hash = compute_integrity_hash(conn)`.
2. Rejects if `S is not None and S != actual_hash` (caller truthfulness).
3. Reads authenticated predecessor `entry` from manifest.
4. **Corrected guard:** checks `actual_hash == entry["canonical_hash"]` — i.e. the DB is *still* at the authenticated predecessor P (no out-of-band modification between verification and publication). This confirms no unauthorized change occurred; it does NOT require S == P.
5. Computes `S = actual_hash` (post-commit successor).
6. Publishes S with `new_sequence = entry.integrity_sequence + 1`, binding `entry.canonical_hash == P → S`.

**Legitimate mutation flow:** P → authorized mutation → COMMIT → S (S ≠ P expected) → `_advance_integrity_baseline` confirms `current == P` still holds (no out-of-band change) → publishes S. **Legitimate mutations accepted.**

**Tampered-state flow:** attacker tampers via SQL → `current = tampered_hash ≠ P` → `_advance_integrity_baseline` guard fails → `DatabaseIdentityError`. **Unauthorized mutations rejected.**

### 5.3 State-transition table

| From | To | Trigger | Guard | Result |
|---|---|---|---|---|
| baseline(P) | baseline(P) | verify_integrity_baseline | `current == P` | P authenticated; no state change |
| baseline(P) | in-flight(op) | mutation API + capability | capability valid, bound to P/op/Scope | operation authorized |
| in-flight(op) | committed(S) | SQLite COMMIT | mutation executed within transaction | S computed post-commit |
| committed(S) | baseline(S) | `_advance_integrity_baseline` | `current == P` (no OOB change) + capability consumed | S published as successor of P |
| baseline(P) | baseline(P) | rejection path | any guard fails | `DatabaseIdentityError`; baseline unchanged |

---

## 6. Journal and crash-consistency redesign

### 6.1 Is the candidate sequence safe?

REV4 candidate sequence (persist prepared successor before SQLite commit) is **NOT adopted**. A journal record is not proof that a database transaction committed. Persisting a successor hash before commit creates a record that may never correspond to a committed state (commit could fail/rollback), and recovery that trusts the journal would bless uncommitted or rolled-back state.

### 6.2 Corrected protocol

The journal records only what is knowable at each boundary. It deliberately does **not** record `expected_successor_hash` pre-commit (unknowable).

**INTENT record (pre-mutation, authenticated):**
| Field | Knowable pre-commit? |
|---|---|
| `operation_id` (UUID4 nonce) | Yes |
| `database_identity` (`dev:ino` + canonical path) | Yes |
| `authenticated_predecessor_hash` (P) | Yes |
| `authorized_mutation_id` | Yes |
| `authorized_operation_details` (type, role, scope) | Yes |
| `sequence_number` (intended successor sequence) | Yes |
| `journal_generation` (monotonic) | Yes |
| `issued_at` (timestamp) | Yes |
| `mac` (HMAC-SHA256) | Yes |
| `completion_state` (`pending` \| `complete` \| `discarded`) | Yes |
| `expected_successor_hash` (S) | **NO** — deliberately absent (unknowable pre-commit) |

**COMMITTED_SUCCESSOR record (post-commit, authenticated):**
| Field | Knowable post-commit? |
|---|---|
| `operation_id` (links to INTENT) | Yes |
| `database_identity` (`dev:ino` + canonical path) | Yes |
| `db_hash` (S, actual committed hash) | Yes |
| `new_sequence` | Yes |
| `mac` (HMAC-SHA256) | Yes |
| `completion_state` (`complete`) | Yes |

### 6.3 Crash analysis for every persistence boundary

| Crash point | DB state | Manifest state | Journal state | Recovery behavior |
|---|---|---|---|---|
| Before lock acquisition | Unchanged | Unchanged | ABSENT | Clean slate; retry |
| During lock acquisition | Unchanged | Unchanged | ABSENT | Retry (bounded); `flock` auto-releases on death |
| After lock acquisition | Unchanged | Unchanged | ABSENT | Proceed |
| Before/during predecessor verification | Unchanged | Unchanged | ABSENT | Fail closed; retry |
| Before journal creation | Unchanged | Unchanged | ABSENT | Retry intent creation |
| During journal creation | Unchanged | Unchanged | Partial/torn | Fail closed; preserve evidence (HMAC invalid) |
| After journal creation | Unchanged | Unchanged | INTENT_PREPARED | Proceed to DB commit |
| During database transaction | Uncommitted/rolled back | Unchanged | INTENT_PREPARED | Rollback; discard intent |
| Before database commit | Unchanged | Unchanged | INTENT_PREPARED | Discard intent |
| During database commit | Partially committed | Unchanged | INTENT_PREPARED | SQLite atomic → commit or rollback |
| After database commit | Committed (new state) | Stale (old baseline) | INTENT_PREPARED | Recovery: re-publish or fail closed |
| Before manifest publication | Committed | Stale | INTENT_PREPARED (+ committed-successor) | Re-publish successor |
| During manifest publication | Committed | Partial/torn | INTENT_PREPARED | Fail closed; restore last valid |
| After manifest publication | Committed | New baseline | INTENT_PREPARED | Mark intent complete |
| During journal finalization | Committed | New baseline | Partial complete | Idempotent; mark complete |
| After journal finalization | Committed | New baseline | FINALIZED | Fully consistent |
| During recovery | Variable | Variable | Variable | Idempotent; re-run |

**Recovery authorization:** Valid HMAC proves journal created by authorized key holder. Recovery additionally proves: predecessor authentic (manifest signature), mutation authorized (lock + verify_integrity_baseline), DB transaction committed (`db_hash == compute_integrity_hash(conn)`), successor matches committed DB, journal not replayed (`operation_id` + sequence), journal belongs to current DB identity (`dev:ino` + path), correct role. If safe automatic recovery cannot be proven → fail closed, require explicitly defined recovery procedure.

### 6.4 Key principle

**A journal record is not proof that a database transaction committed. Recovery must establish committed state from independently verifiable evidence. Never automatically bless arbitrary current database contents.**

---

## 7. Global manifest concurrency design

### 7.1 Lock hierarchy (strict ordering)

1. **Per-database lock** (`~/.config/apex-1m/<db-stem>.lock`): `fcntl.flock(LOCK_EX)`, held for the entire verify→mutate→commit→publish critical section. Serializes all writers for one database.
2. **Global manifest lock** (`~/.config/apex-1m/manifest.lock`): `fcntl.flock(LOCK_EX)`, taken *inside* the per-database lock, only for the manifest read-modify-write window (read manifest → modify entry → atomic replace → fsync). Released immediately after the manifest write.

**Lock ordering (deadlock prevention):** Always per-database lock first, then manifest lock. Never the reverse. If multiple databases must be touched in one operation, acquire per-database locks in ascending order of canonical path string.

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

### 7.3 Proofs

**Same-database concurrent writers serialize:** All writers for one database acquire the same per-database `flock(LOCK_EX)`. Kernel grants the lock to one holder at a time; others block. → serialized.

**Different-database writers cannot lose manifest updates:** Two processes updating different DB entries in the same shared manifest: each holds its own per-DB lock, then contends for the single global manifest lock. The global manifest lock serializes the read-modify-write on the shared file. Process A re-reads manifest under lock, modifies entry `dbA`, atomic `os.replace()`, releases manifest lock. Process B acquires manifest lock, re-reads (now includes A's entry), modifies `dbB`, atomic `os.replace()`. Both entries present; no lost update.

**Lock ordering cannot deadlock:** Single consistent order (per-DB → manifest); no reverse nesting; bounded timeout; `flock` auto-release on process death.

**Lock timeout and retry are bounded:** Exponential backoff with a hard total cap; exceed → `DatabaseIdentityError`, never indefinite.

**Process termination releases locks:** `flock` is tied to an open file descriptor; released on `close()` or process death (kernel-enforced). No stale locks after crash.

**Recovery and enrollment use the same synchronization rules:** Both acquire per-database lock + global manifest lock under the same ordering; both re-read manifest under lock before writing.

**Manifest replacement and directory fsake correctly ordered:** `_atomic_write_json` writes temp → fsync(file) → `os.replace()` → fsync(directory). The directory fsync after `os.replace()` guarantees the rename is durable. Torn temp files are cleaned on the next write.

### 7.4 Separate-process test scenarios (not thread-only)

Required (specified, not written):
- C2: Two `multiprocessing.spawn` processes enrolling different databases sharing one manifest → both entries present; 0 lost updates.
- C3: Two processes performing concurrent authorized mutations on the same database → serialized; 0 lost updates; monotonic sequences.
- Lock-holder-killed: process terminated while holding global manifest lock → next acquisition succeeds (auto-release).
- Waiting-process-killed: blocked process killed → no lingering contention.
- Lock-timeout: bounded wait exceeded → `DatabaseIdentityError`.

---

## 8. Exact persistence-boundary protocols

### 8.1 Normal authorized mutation (all under per-database lock)

| # | Step | SQLite txn | Per-DB lock | Global manifest lock | Durable persistence |
|---|---|---|---|---|---|
| 1 | Acquire per-database `flock(LOCK_EX)` | No | Held (acquire) | — | No |
| 2 | Acquire global manifest lock for manifest read-modify-write | No | Held | Held (acquire) | No |
| 3 | `validate_database_identity` (bound file, fingerprint, dev:ino, role) | No | Held | Held | No |
| 4 | Read + verify signed content-integrity manifest entry; re-read under lock | No | Held | Held | No |
| 5 | Validate high-water value (strict; missing → fail closed) | No | Held | Held | No |
| 6 | Predecessor verification: `compute_integrity_hash(conn) == P` | No | Held | Held | No |
| 7 | Mutation authorization: validate + issue single-use capability bound to P/op/S | No | Held | Held | No |
| 8 | Write signed INTENT journal (`pending`, P, op identity; **no S**) | No | Held | Held | Yes (journal) |
| 9 | fsync journal + directory fsync | No | Held | Held | Yes (journal) |
| 10 | Release global manifest lock | No | Held | Released | No |
| 11 | `BEGIN IMMEDIATE` | Yes (start) | Held | — | No |
| 12 | Execute authorized mutation | Yes | Held | — | No (uncommitted) |
| 13 | `COMMIT` | Yes (end) | Held | — | Yes (DB) |
| 14 | Successor calculation: `S = compute_integrity_hash(conn)` (post-commit read) | Yes (post-commit) | Held | — | No |
| 15 | Re-acquire global manifest lock for publication | No | Held | Held (re-acquire) | No |
| 16 | Authenticated publication: `_advance_integrity_baseline` — re-confirms `current == P`, writes signed successor entry, increments sequence, fsync + os.replace + dir fsync | No | Held | Held | Yes (manifest) |
| 17 | Write `COMMITTED_SUCCESSOR` journal (`db_hash=S`); mark INTENT `complete`; fsync | No | Held | Held | Yes (journal) |
| 18 | Release global manifest lock | No | Held | Released | No |
| 19 | Release per-database `flock(LOCK_UN)` + close fd in `finally` | No | Released | — | No |

**Ordering rule:** Publication always follows commit. DB transaction and external manifest are separate resources and cannot be committed atomically. The lock makes ordering safe: no other writer observes state between commit and publication. A publication failure leaves DB mutated but baseline stale → reads fail closed; recovery reconciles via intent journal.

### 8.2 Enrollment protocol (two-phase under per-database lock)

1. Acquire per-database lock.
2. Check existing enrollment state (DB row + manifest entry).
3. Write signed enrollment INTENT (`pending`, role, fingerprint, dev:ino, sequence) to journal.
4. DB transaction: create `database_identity` table, set `PRAGMA application_id` fingerprint, insert role row → `COMMIT`.
5. `_create_initial_baseline` — write initial signed integrity baseline externally.
6. Write signed manifest entry; mark INTENT `complete`; fsync.
7. Release lock in `finally`.

**Startup reconciliation:** DB row present + manifest absent → complete enrollment (write manifest entry + baseline). Manifest present + DB row absent → roll back (delete manifest entry; fail closed). Neither → clean slate.

**Re-enrollment:** Idempotent; never silently relabels conflicting role/fingerprint; legacy `recovery_references` invalidated on load.

### 8.3 Recovery protocol

1. Acquire per-database lock.
2. Read pending INTENT journal records.
3. For each pending intent: compute `current = compute_integrity_hash(conn)`; if a `COMMITTED_SUCCESSOR` record exists with `db_hash == current` AND `authenticated_predecessor_hash == manifest predecessor.canonical_hash` → re-publish successor (idempotent, predecessor-checked), mark intent complete; else → discard intent, fail closed, preserve evidence.
4. No intent exists and DB is ahead of baseline → fail closed; `reestablish_integrity_baseline` requires offline/manual authorization; no automatic blessing.
5. Release lock in `finally`.

---

## 9. Original finding traceability

Finding IDs, definitions, and severities preserved exactly per `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`. None merged, renamed, renumbered, downgraded, or marked resolved merely because REV5 proposes a design. All findings remain OPEN until implementation and independent verification.

| ID | Finding (exact original definition) | Sev | Verified root cause | Affected source | REV4's attempted remediation | Why REV4 failed | REV5 proposed correction | Adversarial evidence required | Status |
|---|---|---|---|---|---|---|---|---|---|
| F-01 | Actual high-water values are not authenticated | High | `_state_payload()` returns constant `{"version":1,"entries":{}}`; per-DB high-water at unsigned top-level keys | `database_identity.py:281-295`, `:298-302` | Sign actual payload; v2; refuse v1 | Design only; not implemented | `_state_payload()` signs actual per-DB values; version 2; v1 refused | Tampered-value rejection test; v1 refused | OPEN |
| F-02 | Malformed high-water values bypass validation | High | Coercion `last = None` disables monotonicity check | `database_identity.py:405-418`; `content_integrity.py:173-196` | Strict validation; never default to 0 | Design only | Replace coercion with `DatabaseIdentityError`; 13-value matrix | 0 accepted of 13 malformed values | OPEN |
| F-03 | Legacy recovery references survive re-enrollment | High | `enroll_database()` preserves `recovery_references` verbatim | `database_identity.py:434-522`, `:485-486` | Invalidate legacy refs; nonce + single-use | Design only | Legacy refs policy-invalidated on load; new-format binding | Legacy ref + tampered hash → recovery rejected | OPEN |
| F-04 | Missing cross-process synchronization | High | No `fcntl.flock`/`LOCK_EX` anywhere in `app/` | `database_identity.py:149-193`; `grep app/ = 0` | Per-DB `flock` + manifest lock | Design only | `flock(LOCK_EX)` per DB + global manifest lock | C2/C3 cross-process via `spawn`; 0 lost updates | OPEN |
| F-05 | Crash between DB commit and integrity publication | High | DB `COMMIT` → separate external publication; crash leaves DB ahead of baseline | `db.py:529+`, `content_integrity.py:432-524` | Lock-bounded window + intent journal | Design only | Intent journal + hash-proven recovery; fail closed at boundary | Crash matrix all 20 points; recoverable or fail-closed | OPEN |
| F-06 | Enrollment is not atomic | Medium | Sequential DB txn → manifest → sequence → CI baseline; not rolled back | `database_identity.py:434-522` | Two-phase intent + reconciliation | Design only | Two-phase enrollment; startup reconciliation | Partial-enrollment detection; success ⇒ complete | OPEN |
| F-07 | Concurrent authorized mutations can be lost | Medium | Publication window lets concurrent writer see DB ahead of published baseline | `db.py:529+`, `content_integrity.py:366` | Hold publication under mutation lock | Design only | Per-DB lock serializes verify→mutate→commit→publish | C3 cross-process; 0 lost updates | OPEN |
| F-08 | SQLite lock errors escape as raw `OperationalError` | Medium | `sqlite3.connect()` no `timeout=` at :144 and :833 | `app/db.py:144`, `app/db.py:833` | Add `timeout=`/`busy_timeout`; translate | Design only | Explicit `timeout=`; translate locked/busy to `DatabaseIdentityError` | Locked → `DatabaseIdentityError` only | OPEN |
| F-09 | Identity sequence tracking path-versus-inode key mismatch | Medium | `enroll_database()` reads path key; `_record_sequence()` writes dev:ino key | `database_identity.py:489-494` vs `:421-432` | Fix key construction; strict monotonicity | Design only | Read same dev:ino key everywhere; `new > high_water` | Sequence > 1 after re-enrollment; monotonic | OPEN |
| F-10 | Manifest-level sequence counters not authenticated or consumed | Low | Top-level `sequence` not in HMAC, not read on verification | Both manifests | Sign top-level counter; verify on load | Design only | Sign `sequence` in payload; verify on manifest load | Counter tamper rejection; 0 tamper accepted | OPEN |
| R701-01 | Alternate baseline advancement bypass | High | `_advance_integrity_baseline()` no predecessor continuity; SQL tamper + direct call blesses tampered hash | `content_integrity.py:461-528`; `db.py:851-878` | Predecessor-continuity backstop inside `_advance_integrity_baseline` | Design only | Mandatory predecessor-continuity check (`current == P`) on every entry point | SQL tamper + every advancement API → `DatabaseIdentityError` | OPEN |
| R701-02 | Missing high-water defaults to zero during recovery | Medium | `state.get(key, 0) or 0` defaults missing integrity high-water to 0 | `content_integrity.py:206-214`; `:612-618` | Fail closed on missing; never default to 0 | Design only | Missing/malformed high-water → `DatabaseIdentityError`; `new_sequence = max(published, high_water) + 1` | Missing → `DatabaseIdentityError`; never 0 | OPEN |

**R701-01 / R701-02** are kept separate from F-01–F-10 per assignment; their meanings and severities preserved exactly.

---

## 10. Required adversarial scenarios

For each: preconditions, exact attempted sequence, expected rejection/recovery behavior, evidence required.

| # | Scenario | Expected behavior |
|---|---|---|
| 1 | Direct SQL tamper followed by `_advance_integrity_baseline` | `DatabaseIdentityError`; baseline unchanged (closes R701-01) |
| 2 | Direct SQL tamper followed by `_record_integrity` | `DatabaseIdentityError`; inherits `_advance_integrity_baseline` backstop |
| 3 | Valid predecessor verification followed by unauthorized SQL | Unauthorized SQL not part of authorized operation → capability not issued for it → publication rejected |
| 4 | Forged authorization capability | Invalid HMAC → `DatabaseIdentityError` |
| 5 | Replayed authorization capability | Single-use nonce + consumed-nonce check → replay rejected |
| 6 | Wrong database or role | Identity/role binding mismatch → `DatabaseIdentityError` |
| 7 | Stale predecessor | P no longer matches current DB → predecessor-continuity guard fails |
| 8 | Successor hash substitution | `S != compute_integrity_hash(conn)` → caller-truthfulness check fails |
| 9 | Mutation outside authorized operation scope | Capability bound to op type/scope; out-of-scope mutation has no valid capability |
| 10 | Process crash at every persistence boundary | Per §6.3 matrix; recoverable or fail-closed; no automatic blessing |
| 11 | Journal record replay or truncation | Replayed `operation_id` rejected (single-use + sequence); truncated → parse error → INVALID → fail closed |
| 12 | Two processes updating different manifest entries | Both entries present; 0 lost updates (global manifest lock serializes) |
| 13 | Two processes updating the same database | Serialized by per-DB lock; no lost update; monotonic sequences |
| 14 | Enrollment racing with mutation | Both serialize on per-DB lock + manifest lock; no interleaving |
| 15 | Recovery racing with mutation | Both serialize on same lock; recovery waits; no conflicting baselines |
| 16 | Missing or malformed high-water values | `DatabaseIdentityError`; never defaults to 0 |
| 17 | Database file replacement or inode change | dev:ino mismatch → identity mismatch → fail closed |
| 18 | HMAC key loss or compromise | Fail closed (`RuntimeError` on missing/malformed key); never silent regeneration |
| 19 | Internal/private function invocation bypass | Predecessor-continuity backstop inside every entry point catches all callers |
| 20 | Valid mutation incorrectly rejected | Legitimate mutation: S ≠ P expected; guard confirms `current == P` (no OOB change) then publishes S → accepted |

---

## 11. Architecture self-challenge

Attempted to construct each failure; all fail under the REV5 protocol:

| Challenge | Result | Why it fails |
|---|---|---|
| Legitimate mutation rejected by protocol | **Fails** (challenge does not succeed) | S ≠ P is expected; guard confirms `current == P` (no OOB change), then publishes S |
| Unauthorized mutation accepted by protocol | **Fails** | SQL tamper → `current = tampered ≠ P` → `_advance_integrity_baseline` guard fails → `DatabaseIdentityError` |
| Bypass of authorization | **Fails** (within Python) | Every entry point enforces predecessor continuity; however same-process arbitrary code execution can bypass (documented limitation §4.8) |
| Crash state with ambiguous commit outcome | **Fails** | Recovery establishes committed state from `db_hash == compute_integrity_hash(conn)`; never trusts journal alone |
| Journal replay advancing baseline incorrectly | **Fails** | Journal INTENT has no successor hash; `COMMITTED_SUCCESSOR` requires hash match + predecessor match; replayed `operation_id` rejected |
| Lost manifest update | **Fails** | Global manifest lock serializes read-modify-write; lock-held re-read; atomic `os.replace()` |
| Recovery sequence rollback | **Fails** | `new_sequence = max(published, high_water) + 1`; never lower; missing/malformed → fail closed |

**No challenge succeeded.** The design is not declared secure merely because challenges are listed; the protocol prevents each via the mechanisms cited. The Python same-process limitation (§4.8) remains an honest, unresolved gap requiring a stronger architecture.

---

## 12. Independent verdict

**Verdict: NOT READY FOR IMPLEMENTATION.**

Per §9 verdict criteria: critical authorization, predecessor/successor, crash-recovery, and concurrency issues remain at the design level; none are implemented or independently verified. The Python same-process security-boundary limitation (§4.8) is unresolved and cannot be claimed closed without a stronger architecture.

Clearly separated:

- **Design proposal:** REV5 document (this file). Complete specification of the four corrections, authorization capability, predecessor/successor lifecycle, journal protocol, concurrency design, persistence-boundary protocols, traceability, adversarial scenarios.
- **Demonstrated correctness:** None yet. Source verified at baseline; design is internally consistent per self-challenge, but no implementation, tests, or adversarial execution exist.
- **Implementation outstanding:** All 12 findings (F-01–F-10, R701-01, R701-02); predecessor-continuity backstop; capability mechanism; journal; locks; SQLite timeout/translation.
- **Independent verification outstanding:** Reviewer must reproduce all critical attacks, confirm REV4 defects corrected, verify remote artifact hash.

Do not authorize implementation through wording such as "architecture complete" or "ready to proceed." Critical conditions remain open.

---

## 13. Restrictions confirmation

- No source code changed. ✓ Confirmed.
- No tests changed. ✓ Confirmed.
- No implementation occurred. ✓ Confirmed.
- No Git commit/push/merge/rebase/reset/force-push occurred (delivery pending §14). ✓ Confirmed.
- No deployment occurred. ✓ Confirmed.
- No broker/MT5/XM connection occurred. ✓ Confirmed.
- SHADOW_SIM remains unchanged. ✓ Confirmed.
- G1 remains BLOCKED. ✓ Confirmed.
- Phase 2.3 remains NOT AUTHORIZED. ✓ Confirmed.
- B-18 remains BLOCKED pending independent approval. ✓ Confirmed.
- PR #1 and PR #3 remain open, draft, and unmerged. ✓ Confirmed.
- The only new artifact is `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV5.md`. ✓ Confirmed.
- No B-5 files mixed into the B-18 branch. ✓ Confirmed.
- Existing worktrees (incl. `Apex_1_trading_bot_r7_01`) undisturbed. ✓ Confirmed.

---

## 14. Git delivery record

To be completed upon delivery (per §11 mandatory steps):

| Step | Requirement | Status |
|---|---|---|
| 1 | Save REV5 in correct repository directory (`APEX-1M-Foundation-Remediated-v0.3.0/`) | Pending |
| 2 | Verify document line count and SHA-256 | Pending |
| 3 | Run `git diff --check` | Pending |
| 4 | Confirm no source code or test files modified | Pending |
| 5 | Verify target branch and upstream | Pending |
| 6 | Preserve unrelated worktree modifications and untracked evidence | Pending |
| 7 | Do not disturb/overwrite existing worktree with implementation changes | Pending |
| 8 | Stage only the new REV5 document | Pending |
| 9 | Commit with descriptive message | Pending |
| 10 | Push to `origin/remediation/b18-r7-01-mutation-authorization` | Pending |
| 11 | Fetch origin and verify remote commit | Pending |
| 12 | Fetch REV5 file from remote commit and verify contents/hash | Pending |
| 13 | Never force-push or rewrite history | Pending |

---

## Appendix A — Source reference verification results

All line references re-verified against baseline `d4a40d7` source (content_integrity.py, database_identity.py, db.py, config.py extracted to scratch for inspection). Source identical across `d4a40d7`, `63faaa7`, and `55a2a2a` (REV3/REV4 added documentation only). Confirmed:
- `_advance_integrity_baseline()` (content_integrity.py:461-528) has NO predecessor-continuity check → R701-01 bypass confirmed.
- `publish_integrity_baseline()` (content_integrity.py:434) has the predecessor-continuity check.
- `verify_integrity_baseline()` (content_integrity.py:364-368) establishes predecessor P.
- `_state_payload()` (database_identity.py:281-287) signs constant → F-01 confirmed.
- `_record_sequence()` (database_identity.py:421-432) writes dev:ino key; `enroll_database()` (database_identity.py:489-494) reads path key → F-09 confirmed.
- `enroll_database()` (database_identity.py:485-486) preserves `recovery_references` → F-03 confirmed.
- `_check_rollback()` / `_record_integrity_sequence()` coerce malformed to None/0 → F-02 / R701-02 confirmed.
- `sqlite3.connect()` no `timeout=` at db.py:144 and db.py:833 → F-08 confirmed.
- No cross-process locking in `app/` → F-04 confirmed.
- All 10 `_advance_integrity_baseline` callers in db.py inherit R701-01 bypass.

**REV4 SHA-256 verified:** working-tree file and committed object both hash to `660a6aacc1363e3e5a7d11b47d1a3c8e2828715ceaa98b6313cc8ac00ab3de33`, matching the value cited in the assignment.
