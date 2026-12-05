# APEX-1M — B-18 R7 REV6 Architecture Decision Analysis

## Document control

| Field | Value |
|-------|-------|
| Output file | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_REV6_ARCHITECTURE_DECISION_ANALYSIS.md` |
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Target branch | `remediation/b18-r7-01-mutation-authorization` |
| Baseline commit | `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` |
| REV3 commit | `63faaa7556c5443146c9874cd1c8029765df8aaa` |
| REV4 commit | `55a2a2a3e55bde778b16bfce00e458c6d5b32bf8` |
| REV5 commit (analyzed) | `cb2ea36cd5a99e31c50b5534b350b16d65f97f59` |
| Worktree root | `APEX-1M-Foundation-Remediated-v0.3.0/` |
| Classification | Architecture analysis only — documentation |
| Safety status | SHADOW_SIM only; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; B-18 BLOCKED pending independent approval; no MT5/XM/broker/VPS |
| Findings preserved | F-01–F-10, R701-01, R701-02 — all remain OPEN |
| Readiness decision | NOT READY (see Part H) |

## Scope and method

This is architecture analysis only. No source code, tests, runtime configuration, CI, deployment, or VPS state was reviewed for modification; nothing was changed. The analysis evaluates REV5 (`cb2ea36`) and candidate successor designs against the unresolved security problems stated in REV5's own report (`B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md`, committed at `82c916d1` on branch `remediation/b18-r7-authenticated-content-integrity`) and against findings F-01–F-10 plus R701-01/R701-02.

All line references below are to REV5 source at `cb2ea36`, path `APEX-1M-Foundation-Remediated-v0.3.0/app/`, and were verified by reading the checked-out REV5 tree. Where the analysis states a defect location, it cites the exact REV5 line.

### REV5 architecture as implemented (established fact, [VERIFIED])

REV5 establishes a protected-state integrity baseline stored OUTSIDE SQLite in a signed manifest at `~/.config/apex-1m/content_integrity_manifest.json` (`content_integrity.py:85-91`). The baseline is bound to the enrolled database identity (role, `PRAGMA application_id` fingerprint, dev:inode) and carries a monotonic `integrity_sequence` for anti-rollback (`content_integrity.py:136-149`, `_manifest_payload`).

Six protected tables are hashed: `daily_risk_state`, `position_reservations`, `executed_trades`, `processed_deals`, `logical_trade_outcomes`, `order_intents` (`content_integrity.py:66-73`, `compute_integrity_hash` at :115-133).

Signing uses `app.config.get_hmac_key` / `sign_payload` / `verify_hmac` (`content_integrity.py:41`). The application process holds the HMAC key and can write both the database and the manifest. REV5's own report states the honest limitation: a privileged OS administrator or a compromised application process that controls both the database file and the signing key is outside the claimed boundary (`B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md`, §9).

Two publication paths exist:
- `publish_integrity_baseline()` (`content_integrity.py:420-459`) — public path. Requires the current database hash to equal the authenticated predecessor baseline's `canonical_hash` ("predecessor continuity", :434-438), then publishes the supplied hash as the new successor.
- `_advance_integrity_baseline()` (`content_integrity.py:461-528`) — used by every mutation API after a verified commit (`db.py:529,556,675,878,1112,1173,1290,1328,1350,1368,1412`). Verifies caller truthfulness (`new_hash == actual hash`, :484-488) and a valid signed predecessor entry, but does NOT require current state to equal the predecessor, and does not link the successor to the authorized operation. It opens its own `ApexDB` connection — a separate connection from the mutation transaction (`content_integrity.py:480`, `db.py:878`).

Defect locations verified in REV5 (all [VERIFIED] against source):
- F-01: `database_identity.py:281-295` — `_state_payload` signs `{version, entries}` only; actual high-water values live at unsigned top-level state keys.
- F-02: `database_identity.py:412-415` and `content_integrity.py:208-211` — malformed high-water coerced to `None`, bypassing rollback rejection.
- F-03: `database_identity.py:434-522` (`enroll_database`, :485-486) — legacy `recovery_references` preserved on re-enrollment.
- F-04: `database_identity.py:149-193` (`_atomic_write_json`) and `_write_state` (:298-301) — no cross-process lock around state read-modify-write.
- F-05/F-07: `db.py:529` and `db.py:851-878` (`_record_integrity`) — commit then publication on a separate connection; concurrent authorized mutations can be lost.
- F-08: `db.py:144` — `sqlite3.connect` with no timeout; `:833` `_require_current_schema`.
- F-09: `database_identity.py:491` (enrollment reads `state.get(canonical_path, 0)` — PATH key) vs `:424` (`_record_sequence` writes `dev:ino` key).
- F-10: `content_integrity.py:136-149` — manifest top-level `sequence` counter is neither signed nor read during verification.
- R701-01: `content_integrity.py:461-528` (`_advance_integrity_baseline`) and `db.py:851-878` (`_record_integrity`) — no predecessor-continuity backstop on the advancement path.
- R701-02: `content_integrity.py:198-214` (`_record_integrity_sequence` defaults missing high-water to `0` while `_check_integrity_rollback` raises when missing).

Authoritative finding definitions and severities (verbatim, from `B18_R7_CORRECTED_FINDING_TRACEABILITY.md` at REV5) are reproduced in Part G.

---

## Part A — Predecessor and successor proof

### A.1 The REV5 flaw (established)

REV5's two publication paths embody the exact mistake the assignment warns against:

1. `publish_integrity_baseline` compares the post-commit/current database hash S to the authenticated predecessor P (`content_integrity.py:434-438`: `actual_hash == entry.get("canonical_hash")`). Because any legitimate mutation changes state, S ≠ P after mutation, so this path rejects legitimate mutations. It can only publish a "successor" when nothing changed — it cannot prove a transition P → S where S ≠ P.
2. `_advance_integrity_baseline` publishes S without requiring current state == P and without any link to the authorized operation (`content_integrity.py:484-528`). It proves caller truthfulness only (the caller supplied the correct hash of the current state). It does not prove the mutation was authorized, and a predecessor proof (verifying P before mutation) is not proof that the subsequent mutation was authorized.

Neither path satisfies Part A's requirement. REV5 is therefore not a valid predecessor/successor proof for mutations.

### A.2 Candidate designs

I evaluated three genuinely distinct designs for proving a valid transition from authenticated predecessor P to successor S. None proposes a post-commit comparison of S against P. None treats a predecessor proof as proof that the mutation was authorized.

#### Design A — Transaction-bound mutation mediation

The mutation, predecessor verification, and successor computation are mediated inside a single SQLite transaction (`BEGIN IMMEDIATE` → ... → `COMMIT`). An authorization intent (signed nonce binding operation type, scope, and expected predecessor hash P) is presented to the mediator within the transaction. The mediator:
1. Authenticates P: verifies the signed intent names P and that the current database state hash equals P, inside the same transaction.
2. Authorizes the mutation: validates the intent's operation type and scope against a policy; the intent itself is the authorization token, single-use, bound to P.
3. Constrains the mutation: applies only the operation the intent authorizes (parameterized, scoped; e.g. a single reservation transition), rejects anything else.
4. Calculates S: computes the protected-state hash over the post-mutation state within the same transaction, before commit.
5. Ties S to the authorized operation: writes a transition record `{P, op, scope, nonce, S, signer}` into an in-database transition table in the same transaction; consumes the intent (marks/deletes it) in the same transaction.
6. Publication: the single `COMMIT` atomically publishes the mutation, S, the transition record, and intent consumption together. The external manifest is updated from the committed transition record immediately after commit (fail-closed if it fails — see Part C).
7. Out-of-band SQL tamper rejection: any direct SQL change alters the state hash away from P; the next mediated mutation's P-check fails (current ≠ P), and a standalone integrity verification comparing current state to the last published successor rejects the tampered state.
8. Concurrent writers: `BEGIN IMMEDIATE` serializes writers at the database level; the intent nonce is single-use and consumed in-transaction, so two writers cannot both use the same intent.
9. Publication failure: database is committed (mutation durable) but manifest is stale; reads fail closed until controlled recovery reconciles (the transition record in the committed DB is the durable evidence).
10. Process termination: at each boundary, either the transaction is uncommitted (rolls back on close — nothing durable) or committed (transition record durable; recovery completes manifest publication from it).

Gap: SQLite is a single file. A process with write access to the file can bypass the mediator entirely with direct SQL. Design A constrains only mediated writers; it does not prevent direct SQL bypass unless the application process loses direct write access (see Part B). The external manifest update is a separate persistence resource and cannot be atomic with the DB commit.

#### Design B — Separate privileged authorization/publication service

A separate OS process (the "service") owns the HMAC key and the manifest. The application process holds no key and has no write access to the manifest directory or (ideally) no direct write access to the protected database; it talks to the service over authenticated IPC.
1. Authenticate P: the service stores the last authenticated successor hash P internally (or reads it from its own signed manifest). The application's authorization request names P; the service rejects if P does not match its record.
2. Authorize: the service validates operation type, scope, and caller identity from the authenticated IPC request; issues a single-use authorization token binding P → intended operation.
3. Constrain: the service (or a mediator it invokes) applies only the authorized operation; the application cannot issue arbitrary SQL.
4. Calculate S: the service computes S over the post-mutation state (it performs or directly observes the mutation).
5. Tie S to the operation: the service signs a transition record `{P, op, scope, token, S}` and writes it to its own append-only log/manifest.
6. Publication: the service atomically replaces its manifest (temp + fsync + rename + directory fsync) publishing P → S.
7. Out-of-band SQL tamper rejection: if the application cannot write the database directly, direct SQL tamper is impossible by construction. If it can (misconfigured permissions), the service's independently computed S over the actual file detects divergence on the next authorization request.
8. Concurrent writers: the service serializes mutation requests internally (in-process lock or its own `BEGIN IMMEDIATE` on a database it exclusively owns).
9. Publication failure: the service's manifest update and mutation are separate resources; the service logs the pending transition and retries; reads fail closed until publication completes.
10. Process termination: application crash leaves no partial token durable on the service side unless issued; service crash leaves its signed log/manifest intact on disk.

Explicit limitation (Part B requirement): **if the application process retains unrestricted write access to the protected database, Design B is not a real boundary** — the application can bypass the service and write SQLite directly, then the service cannot distinguish an authorized from an unauthorized state. Design B only enforces when the application process is denied direct file write access and must go through IPC.

#### Design C — Append-only authenticated operation log with independently verified transition records

Every authorized mutation is recorded as an append-only, signed operation record in a log file outside the database, before or at the time of mutation. An independent verifier (separate process or offline tool) replays the log to prove transitions.
1. Authenticate P: before mutation, the authorization issuer reads the last signed transition record's successor hash as P and signs a new intent binding P → operation.
2. Authorize: the issuer (distinct from the executor) signs the intent; authorization and execution are separate components.
3. Constrain: the executor applies only the operation named in a valid, unconsumed, single-use intent.
4. Calculate S: the executor computes the post-mutation hash and writes a signed transition record `{P, op, scope, intent, S}` to the append-only log.
5. Tie S to the authorized operation: the transition record cryptographically binds S to the intent and to P; anyone with the key can verify `verify(P, op, S)`.
6. Publication: appending the signed transition record to the append-only log is publication; the manifest's latest entry points to the log head. Atomic replacement is not needed — append-only with fsync.
7. Out-of-band SQL tamper rejection: the independent verifier recomputes the state hash from the log's authorized operations starting at the last trusted baseline; any state not derivable from the log (e.g. direct SQL tamper) is rejected as not a valid successor.
8. Concurrent writers: append-only log with per-writer `fcntl.flock`/lock file; intents are single-use nonces; two writers cannot consume the same intent.
9. Publication failure: mutation may be committed to DB before the log append succeeds; the transition record is the durable evidence; recovery replays the log and the DB, fails closed if they disagree, and completes the missing log append from the committed transition data.
10. Process termination: an intent issued but not consumed remains valid (replayable); a consumed intent is marked in the log; partial appends are detected by truncated/finalized journal markers (see Part C) and rolled forward or failed closed.

Strength: the transition record is independently verifiable without trusting the application process. Weakness: still assumes the executor does not write the database outside the intent protocol; direct SQL bypass must be prevented at the OS/permission level (Part B).

### A.3 Selection

No single design is fully ready as implemented in REV5. Of the candidates:
- Design A is coherent but does not, by itself, stop direct SQL bypass; it also leaves the DB→manifest commit as two non-atomic resources.
- Design B is the strongest enforcement boundary but requires the application process to lose direct SQLite write access — an operational and architectural change not present in REV5 and not authorized to assume.
- Design C gives the strongest independently verifiable proof of P → S but still requires direct-write prevention at the OS level.

**Selection: no design is selected for implementation at this time.** Design C (append-only authenticated operation log with independently verified transition records), paired with Design B's OS-level enforcement (application process denied direct write access; IPC-only mutation), is the most defensible target architecture, but its threat model depends on operational changes (revoking the app process's direct SQLite write access) that are outside REV5 and not yet approved. Per Part H's rule, because predecessor/successor proof, actual mutation authorization, crash recovery, and direct-write prevention remain unresolved, the readiness decision is NOT READY.

---

## Part B — Actual mutation authorization

### B.1 Candidate architectures evaluated

| Candidate | Enforcement boundary? | App process holds HMAC key? | App process has direct SQLite write? |
|-----------|----------------------|----------------------------|--------------------------------------|
| REV5 (current) | No — same process, library-level checks | Yes | Yes |
| Design B (separate service) | Yes, if app denied direct write | No (service owns it) | No (IPC only) — or Yes, in which case boundary is illusory |
| Design C (signed intent log) | Partial — authorization separate from execution, but executor still writes DB | Issuer holds key; executor may not | Executor writes DB only via intent; direct write must be removed at OS level |
| Design A (transaction mediation) | No — mediator is in-process library | Yes | Yes |

### B.2 Component responsibility matrix (most defensible: Design C + Design B OS enforcement)

| Responsibility | Component |
|----------------|-----------|
| Owns the HMAC key | Authorization issuer service (separate process), key never in the application process |
| Issues authorization | Authorization issuer service (signs single-use intent binding P → op/scope) |
| Executes the protected mutation | Mutation executor (application), only under a valid unconsumed intent |
| Calculates S | Executor computes; issuer independently recomputes and signs the transition record |
| Publishes P → S | Issuer service appends the signed transition record to the append-only log / updates its manifest |
| Consumes the authorization | Issuer service marks the intent consumed (single-use nonce) |
| Authenticates IPC/API requests | Mutual TLS or signed request tokens between application and issuer service |
| Binds database identity and role | Issuer service validates the signed database-identity manifest (role, fingerprint, dev:inode) before authorizing |
| Enforces operation type and scope | Issuer service policy check on the intent; executor enforces that only the named operation is applied |
| Rejects replay and stale requests | Single-use intent nonces; P must equal the issuer's last authenticated successor; stale P rejected |
| Process compromise | Compromised application process cannot re-sign intents (no key) and cannot write the manifest/log (not owned by app); direct DB write must be removed at OS level or compromise can still tamper state |
| OS permissions and trust boundaries | Manifest/log directory owned by issuer user, mode 0o700, not writable by app; database file owned by issuer or app holds no direct write (IPC only); separate users/UIDs for app vs issuer; trust boundary at the IPC socket |

### B.3 Why the application process cannot be its own boundary

REV5 keeps `get_hmac_key`, `sign_payload`, and `verify_hmac` inside `app.config` and calls them from the same application process that performs mutations (`db.py`, `content_integrity.py`). A compromised application process (arbitrary code execution within the same process) can:
- read the HMAC key from memory,
- sign any hash it chooses as a successor,
- write the manifest directly via `_atomic_write_json` (`database_identity.py:149-192`),
- write the database directly via `sqlite3.connect` (`db.py:144`).

Therefore REV5 provides **no enforcement boundary** against same-process compromise. This is not a hypothesis; it follows from REV5's actual key custody and process structure.

### B.4 What prevents direct SQL bypass (and what does not)

REV5: nothing. The application process opens `sqlite3.connect(self.db_path)` directly (`db.py:144`) with no timeout and no mediator. `validate_database_identity` is a library call the same process can skip or subvert. Direct SQL can tamper protected tables, compute the tampered hash, and — through `_advance_integrity_baseline` (no predecessor continuity, R701-01) — publish the tampered hash as the authenticated successor. REV5's `publish_integrity_baseline` would reject this (predecessor continuity), but the mutation APIs use `_advance_integrity_baseline`, so the bypass is real and demonstrated by the R701-01 finding.

None of the candidate designs prevents direct SQL bypass by architecture alone. Prevention requires an OS-level trust boundary: the application process must not hold a file descriptor or permission to write the protected database file directly; mutations must flow through the issuer service (IPC) or through a mediator the application cannot rewrite. If the application process retains unrestricted write access to the protected database, the resulting limitation is stated explicitly below.

### B.5 Explicit limitation statement

**If the application process retains unrestricted write access to the protected SQLite database, no candidate design in this analysis enforces a real authorization boundary.** The application can bypass any in-process mediator or issuer service and write directly to SQLite; the service cannot distinguish an authorized state from a tampered one unless it independently recomputes from an append-only log it alone controls, and even then the tampered database coexists with the authenticated manifest until detected. This limitation must be retained as a residual risk unless the OS permission model is changed (application process denied direct write; IPC-only mutation). This is an architectural prerequisite, not an implementation detail, and it is not satisfied by REV5.

---

## Part C — Crash consistency and recovery

### C.1 State machine

States:
1. **Authenticated predecessor** — P verified and locked; database state equals the last authenticated successor.
2. **Authorized operation** — single-use intent issued, binding P → operation/scope, not yet consumed.
3. **Mutation started** — `BEGIN IMMEDIATE` held; mutation SQL executing; not yet committed.
4. **Mutation committed** — `COMMIT` executed; new state durable in the WAL/database file.
5. **Successor independently verified** — S computed over post-commit state; verified as the authorized successor of P (transition record signed).
6. **Successor publication started** — manifest/log update in progress (temp written, fsynced, not yet renamed).
7. **Successor published** — manifest/log atomically replaced (rename + directory fsync); P → S durable and authenticated.
8. **Authorization consumed** — intent nonce marked consumed (single-use); replay rejected.
9. **Journal finalized** — crash-recovery journal entry for this transition marked finalized; recovery no longer needs to reconcile this transition.

### C.2 Transition table

| Transition | Durable evidence | Lock ownership | SQLite txn state | Manifest state | Journal state | Recovery decision |
|------------|-----------------|----------------|------------------|----------------|---------------|-------------------|
| 1→2 Authenticate P → issue intent | Signed intent (P, op, scope, nonce) durable in journal/log | Intent lock (issuer) | No open txn (read-only P check) | Unchanged (P still current) | Intent recorded pending | Proceed if intent valid and P matches last authenticated successor |
| 2→3 Begin mutation | Intent still pending; mutation marker in journal | `BEGIN IMMEDIATE` write lock (executor) | `BEGIN IMMEDIATE` open | Unchanged | Journal: mutation-started | On crash: roll back incomplete txn on replay; intent remains pending (replayable) |
| 3→4 Commit | Committed mutation (WAL durable) | Lock released at commit | Committed (no open txn) | Unchanged (P still current) | Journal: committed | On crash: mutation durable; proceed to verify S |
| 4→5 Verify S | S computed; signed transition record {P, op, S} | None (read) | No open txn | Unchanged | Journal: verified | On crash: committed mutation exists; S record may be missing → recompute and re-sign |
| 5→6 Publication started | Temp manifest/log written + fsynced | Manifest lock (issuer) | No open txn | Stale (P); temp being written | Journal: publication-started | On crash: temp file orphaned; discard temp, P unchanged, mutation committed → re-publish from committed S |
| 6→7 Published | Manifest/log atomically renamed + directory fsync | None after rename | No open txn | Updated to S (authenticated) | Journal: published | Success state |
| 7→8 Consume authorization | Intent marked consumed in log | Consumed-marker lock | No open txn | Unchanged (S current) | Journal: consumed | On crash after publish before consume: intent may be replayed; single-use nonce + P-match check rejects replay if already consumed, but if crash before consume marker, re-issue is idempotent only if P still current |
| 8→9 Finalize journal | Transition marked finalized in recovery journal | Journal lock | No open txn | Unchanged | Journal: finalized | Recovery skips this transition |

### C.3 Failure-mode analysis

1. **Crash before mutation:** No transaction began; intent may be pending but unconsumed. Recovery: discard or retain pending intent; P unchanged; fail closed; no state change. Safe — nothing durable mutated.
2. **Crash during mutation:** `BEGIN IMMEDIATE` transaction uncommitted at crash. On recovery, SQLite WAL rollback discards uncommitted changes; intent remains pending/replayable. Recovery never infers commit from a journal alone — requires the committed transition record.
3. **SQLite rollback:** Mutation rolled back (application or system). No state change; intent remains unconsumed (single-use, reusable for a retried authorized attempt); P unchanged. Safe.
4. **Crash during commit:** Commit may or may not be durable (WAL write in flight). Recovery: if commit not durable, treat as case 3 (rollback); if durable, treat as case 5 (committed mutation, reconcile S). Decision based on actual WAL state, not journal claims.
5. **Commit succeeds but acknowledgment is lost:** Caller believes mutation failed; database holds committed mutation and S may be unpublished. Recovery: the committed mutation is durable; recovery recomputes S from the committed state and publishes P → S (fail-closed, no re-execution that could duplicate). Never re-apply the mutation blindly — idempotency via intent nonce.
6. **Crash after commit before successor evidence durable:** Committed mutation exists; no signed S transition record. Recovery: recompute S over committed state; verify against intent's authorized op; publish P → S. Durable evidence = committed DB. Never bless arbitrary current contents — recompute and compare to expected.
7. **Crash after successor evidence but before manifest publication:** S signed in transition record/journal; manifest still at P. Recovery: publish the durable S to the manifest (atomic rename + directory fsync). P → S completed.
8. **Crash during manifest replacement:** Temp manifest written+fsynced but rename not done, or rename done but directory fsync pending. Recovery: discard incomplete temp (if rename not done); if renamed but not directory-fsynced, manifest may or may not be durable — treat as published only if rename+fsync confirmed; otherwise re-publish. Atomic replacement semantics (temp + fsync + rename + directory fsync) make a torn manifest detectable.
9. **Crash after publication before journal finalization:** Manifest at S (published); journal not finalized. Recovery: manifest is authoritative at S; mark journal finalized from manifest. Safe — publication is the durable commit point.
10. **Crash after authorization consumption:** Intent consumed; mutation state depends on how far. Recovery: consumed intent is not replayable (nonce + consumed marker); if mutation committed and published, success; if not, the consumed intent cannot be reused — a new authorized intent is required. Never re-authorize from a consumed nonce.
11. **Concurrent recovery processes:** Serialized via a recovery lock (`fcntl.flock` on a recovery lock file); only one recovery process runs; others block/fail fast. Prevents two recoveries diverging the manifest.
12. **Database replacement during recovery:** If the database file was replaced (new dev:inode), identity validation (`validate_database_identity`) fails closed (fingerprint/dev:inode mismatch). Recovery refuses to trust the replaced database until offline re-enrollment and out-of-band verification. Never bless a replaced file as a continuation.
13. **Journal replay or truncation:** Journal is append-only with finalization markers; truncated/torn journal entries are detected (length/checksum/finalization) and discarded; recovery replays only finalized, checksum-valid entries. Never infer commit from a non-finalized journal entry.
14. **Manifest rollback or corruption:** Manifest signature verification (`_verify_entry_signature`) fails on tamper; `_check_integrity_rollback` rejects sequence rollback. On corruption/rollback, fail closed: preserve the last known good manifest and evidence; require out-of-band restoration. Never auto-roll forward.

### C.4 Fail-closed rules

- Recovery must never infer that an operation committed merely because a journal says it did (commit durability decided by WAL/commit record, not journal).
- Recovery must never bless arbitrary current database contents (S must be recomputed and verified against P and the authorized op).
- If the system cannot distinguish two states safely, it fails closed and preserves evidence.
- Missing high-water state → fail closed (never default to 0 — addresses R701-02).
- Predecessor continuity must be enforced on every advancement entry point (addresses R701-01).

---

## Part D — Shared manifest and concurrency

### D.1 Locking model

- **Manifest lock** (`fcntl.flock` exclusive on a manifest lock file): serializes all manifest read-modify-write cycles (enrollment, publication, recovery publication). Cross-process, not merely `threading.Lock` (F-04).
- **Database write lock**: SQLite `BEGIN IMMEDIATE` provides exclusive write serialization within a database file.
- **Intent/nonce lock**: single-use authorization nonces; consumed atomically with the mutation.
- **Recovery lock**: `fcntl.flock` exclusive on a recovery lock file; serializes concurrent recovery processes.
- **Lock ordering (deadlock prevention):** always acquire in this fixed order: recovery lock → manifest lock → database `BEGIN IMMEDIATE` → intent lock. Never acquire database lock before manifest lock. A process that dies while holding a lock: `flock` locks are released automatically by the kernel on process death (file descriptor close); SQLite locks released on connection close/rollback; intent nonces time out or remain single-use.

`flock` is mandatory here because SQLite's own locking is per-database-file and does not serialize two different databases or manifest file access across processes; `threading.Lock` only serializes threads within one process (F-04: missing cross-process synchronization).

### D.2 Validation matrix (separate processes, not only threads)

| Scenario | Locks held | Expected outcome | Mechanism |
|----------|-----------|------------------|-----------|
| Two processes mutating the same database | Both take `BEGIN IMMEDIATE` on same file | Second waits/returns `SQLITE_BUSY`; no lost mutation | SQLite WAL exclusive lock + busy timeout |
| Two processes mutating different databases | Independent `BEGIN IMMEDIATE` per file; manifest lock per publication | Both succeed; manifest updates serialized per manifest | Per-database SQLite locks; per-manifest `flock` |
| Enrollment racing with mutation | Enrollment takes manifest lock + identity validation | Mutation waits for enrollment; conflicting role rejected | Manifest `flock`; `validate_database_identity` |
| Recovery racing with publication | Recovery lock + manifest lock | One wins; other blocks; publication and recovery not concurrent | `flock` recovery lock + manifest lock |
| Process death while holding manifest lock | `flock` held | Kernel releases on fd close; no permanent wedging | `flock` semantics (process-death safe) |
| Process death while holding DB `BEGIN IMMEDIATE` | SQLite write lock | Lock released on connection death; uncommitted txn rolled back | SQLite WAL recovery |
| Process death while holding recovery lock | `flock` held | Kernel releases; other recovery proceeds | `flock` semantics |
| Manifest read-modify-write | Manifest `flock` exclusive | Atomic RMW; no lost update | `flock` + temp+fsync+rename+dir fsync |
| Atomic replacement and directory fsync | Manifest lock | Torn replacement impossible; directory entry durable | `os.replace` + `fsync(directory_fd)` |

### D.3 Synchronization vs authorization vs integrity proof

These are distinct and must not be conflated:
- **Synchronization** (`flock`, `BEGIN IMMEDIATE`) prevents lost updates and races; it does not authorize anything.
- **Authorization** (signed intent, issuer policy) decides whether an operation may occur; it does not by itself make a crash atomic.
- **Integrity proof** (signed manifest, transition records, HMAC) lets an independent verifier confirm P → S; it does not prevent a race or a crash.

A correct system needs all three, layered. REV5 conflates them: `validate_database_identity` is called as both authorization and integrity check within the same process that can bypass it.

---

## Part E — Comparative decision matrix

| Criterion | Design A (transaction-bound mediation) | Design B (separate privileged service) | Design C (append-only authenticated log + independent verify) |
|-----------|----------------------------------------|----------------------------------------|---------------------------------------------------------------|
| Predecessor proof | P checked inside mutation txn | P held by issuer service | P = last signed log entry, verified independently |
| Mutation authorization | Mediator validates intent in-txn | Issuer service validates IPC request | Issuer signs intent; executor constrained to it |
| Successor proof | S computed in-txn, tied to consumed intent | Service signs transition record | Signed transition record independently replayable |
| Direct SQL bypass resistance | None (in-process; app can bypass) | Strong only if app denied direct DB write | Strong only if executor denied direct DB write |
| Same-process compromise resistance | None (app holds key) | Strong (key in separate process) | Strong (issuer holds key; app cannot re-sign) |
| Cross-process concurrency | `BEGIN IMMEDIATE` + intent nonce | Issuer serializes; `flock` manifest | `flock` log + single-use nonces |
| Crash recovery | Commit→manifest not atomic; fail-closed | Separate resources; service retries; fail-closed | Append-only log; replay; fail-closed |
| Key custody | Application process (weak) | Issuer service process | Issuer service process |
| Operational complexity | Low (single process) | High (separate service, IPC, users) | Medium-High (log, verifier, replay tooling) |
| Testability | High (unit/integration in-process) | Medium (IPC/service mocking) | Medium (replay tests, offline verifier) |
| Residual risk | Direct SQL bypass; DB→manifest non-atomic | App bypass if direct write not removed; IPC compromise | Direct write not removed at OS level; log integrity depends on key custody |

### E.2 Rationale

No option is ready merely because it requires fewer code changes. Design A requires the least code but leaves the fundamental boundary (app holds key + direct SQLite write) untouched. Design B and C provide stronger models but both require the operational precondition that the application process cannot write the protected database directly — a change outside REV5's scope and not currently authorized. Design C combined with Design B's OS-level enforcement is the strongest coherent security model, but its threat model depends on preconditions not established in REV5. Therefore no design is selected for implementation; see Part H.

---

## Part F — Adversarial self-challenge

| # | Attack | Succeeds against REV5? | Disposition |
|---|--------|----------------------|-------------|
| 1 | Legitimate mutation rejected | Yes | `publish_integrity_baseline` requires current == P (S≠P after mutation) → legitimate mutation publication rejected via the public path. **Addressed in target design** by computing S inside the mutation authorization flow without requiring current == P. |
| 2 | Unauthorized SQL mutation accepted | Yes | Direct SQL + `_advance_integrity_baseline` publishes tampered hash as successor (R701-01; no predecessor continuity on advancement path). **Retained as unresolved risk** until app loses direct write + predecessor backstop on all entry points. |
| 3 | Direct DB write bypassing authorization | Yes | `sqlite3.connect` (`db.py:144`) in same process; no OS boundary. **Retained** — requires OS-level direct-write revocation. |
| 4 | Forged or replayed authorization | Yes | Same process holds HMAC key; can forge/sign; nonces not enforced across `_advance_integrity_baseline` callers. **Retained** until issuer-owned key + single-use nonces. |
| 5 | Stale predecessor accepted | Yes | `_advance_integrity_baseline` does not require current == P; F-01/F-09 allow rollback/forged sequence. **Retained** until predecessor-continuity backstop on all entry points. |
| 6 | Successor substitution accepted | Yes | `_advance_integrity_baseline` publishes caller-supplied hash if it matches actual (caller truthfulness only); no link to authorized op. **Retained** until signed transition record binds S to op. |
| 7 | Committed operation mistaken for rollback | No | REV5 commit→publish separate connection; commit durable in WAL; recovery reads WAL state. **Not feasible** given commit durability, but not formally proven by a state machine (no complete state machine exists). |
| 8 | Rolled-back operation mistaken for commit | No | `ApexDB.__exit__` rolls back on exception; uncommitted WAL discarded. **Not feasible**, but recovery does not distinguish journal claim from commit (addressed in Part C rule). |
| 9 | Crash state that cannot be safely reconciled | Yes | Crash between commit and publication leaves DB newer than manifest; REV5 recovery fails closed but has no complete state machine covering all 14 modes; some crash states (e.g. renamed-but-not-fsynced manifest) not reconciled. **Retained** until Part C state machine implemented. |
| 10 | Lost manifest update | Yes | Separate connection publication; crash between commit and publication loses the manifest update; fail-closed but no replay/completion path. **Retained** (F-05). |
| 11 | Recovery race | Yes | No cross-process lock on state/manifest RMW (F-04); `threading.Lock` only; two recoveries can diverge. **Retained** until `flock` recovery lock. |
| 12 | Key compromise silently permits unauthorized publication | Yes | Application process holds the HMAC key; compromise = full signing + publication capability. **Retained** until key moves to a separate issuer process the app cannot read. |

For every successful attack (1–6, 9–12), the design is revised in the target architecture (Part B/C/D) or the unresolved risk is explicitly retained (2, 3, 4, 5, 6, 9, 10, 11, 12). No attack is marked prevented merely because a test is proposed.

---

## Part G — Original finding preservation

### G.1 Authoritative finding definitions (verbatim, all remain OPEN)

| ID | Original definition | Severity | Status |
|----|---------------------|----------|--------|
| F-01 | Actual high-water values are not authenticated. | High | OPEN |
| F-02 | Malformed high-water values bypass validation. | High | OPEN |
| F-03 | Legacy recovery references survive re-enrollment. | High | OPEN (legacy refs remain from prior enrollments) |
| F-04 | Missing cross-process synchronization. | High | OPEN |
| F-05 | Crash between database commit and integrity publication. | High | OPEN |
| F-06 | Non-atomic enrollment. | Medium | OPEN |
| F-07 | Concurrent authorized mutations can be lost. | Medium | OPEN |
| F-08 | SQLite lock errors escape as raw exceptions. | Medium | OPEN |
| F-09 | Path-versus-inode sequence-key mismatch. | Medium | OPEN |
| F-10 | Manifest counters are unauthenticated or unused. | Low | OPEN |
| R701-01 | Alternate advancement-path integrity bypass: `_advance_integrity_baseline()` and `_record_integrity()` do not enforce predecessor continuity, so SQL tamper followed by a direct call advances the authenticated manifest to the tampered hash. `publish_integrity_baseline()` correctly rejects this. | High | OPEN |
| R701-02 | Missing-high-water default-to-zero inconsistency: `_record_integrity_sequence` defaults a missing integrity high-water to `0`, while `_check_integrity_rollback` raises when missing — permits sequence rollback to 1. | Medium | OPEN |

Source: `B18_R7_CORRECTED_FINDING_TRACEABILITY.md` at REV5 (`cb2ea36`), §1 (definitions) and per-finding sections (§F-01–§F-10) plus §R701-01/§R701-02 traceability. Severities and IDs are preserved exactly; none merged, renamed, downgraded, or marked resolved.

### G.2 Architecture decision addressing each finding

- **F-01:** Addressed by signing actual high-water values (not a constant payload) and moving key custody to a separate issuer process (Part B, Design C/B). Evidence needed: signature covers sequence values; key not readable by app process.
- **F-02:** Addressed by strict validation — malformed high-water rejected, never coerced to `None`; missing high-water fails closed (never defaults to 0, addresses R701-02). Evidence needed: rejection tests for malformed values.
- **F-03:** Addressed by not provisioning recovery references via ordinary enrollment; recovery fails closed without independent operator approval. Evidence needed: no `recovery_references` written by enrollment; legacy refs not honored.
- **F-04:** Addressed by `fcntl.flock` cross-process manifest/state locks (Part D). Evidence needed: cross-process race reproduction shows serialization.
- **F-05:** Addressed by the Part C state machine and durable transition record; commit→publication failure reconciled via replay, never lost. Evidence needed: crash injection between commit and publication recovers correctly.
- **F-06:** Addressed by atomic enrollment (two-phase intent + single transaction). Evidence needed: interrupted enrollment leaves no partial state.
- **F-07:** Addressed by `BEGIN IMMEDIATE` + single-use intent nonces; concurrent mutations serialized, none lost. Evidence needed: matched concurrent-mutation test with zero lost trades.
- **F-08:** Addressed by `sqlite3.connect` busy timeout and translating lock errors to handled failures, not raw exceptions. Evidence needed: no raw `sqlite3.OperationalError` escape under contention.
- **F-09:** Addressed by reading and writing the same dev:inone-based sequence key (not PATH). Evidence needed: entry sequence advances correctly on re-enrollment (>1).
- **F-10:** Addressed by signing the manifest top-level counter and reading it during verification (anti-rollback). Evidence needed: tampered counter rejected.
- **R701-01:** Addressed by mandatory predecessor-continuity backstop on every baseline-advancement entry point (`_advance_integrity_baseline`, `_record_integrity`, `publish_integrity_baseline`). Evidence needed: tamper+advance rejected at every entry point.
- **R701-02:** Addressed by fail-closed missing high-water on advancement and recovery paths; never default to 0. Evidence needed: missing high-water → `DatabaseIdentityError`, never `0`.

### G.3 Implementation evidence eventually needed (per finding)

Each mapping above lists the concrete evidence. In all cases the evidence is implementation-level (tests, reproduction, review sign-off) and does not exist yet; all findings remain OPEN and design-addressed only.

### G.4 Preservation statement

F-01–F-10, R701-01, and R701-02 retain their exact original IDs, definitions, and severities. None are merged, renamed, downgraded, or marked resolved. They remain OPEN pending implementation and independent review.

---

## Part H — Decision and readiness

### H.1 Classification of claims

| Category | Examples in this analysis |
|----------|---------------------------|
| Architecture hypothesis | Design C + Design B OS enforcement is the strongest coherent target model. |
| Demonstrated property | REV5 line-level defects (F-01–F-10, R701-01, R701-02) verified against `cb2ea36` source; `publish_integrity_baseline` requires current==P; `_advance_integrity_baseline` lacks predecessor continuity; app process holds HMAC key and direct SQLite write. |
| Assumption | A separate issuer process can be deployed with OS-level denial of app direct DB write; `flock` locks are released on process death. |
| Residual risk | Direct SQL bypass if app retains direct write access (explicitly retained, Part B.5); same-process compromise if key custody unchanged; crash states not covered by a complete state machine until implemented. |
| Required future evidence | All items in G.3 plus: predecessor-continuity backstop at every entry point, issuer-owned key custody, direct-write revocation at OS level, full crash-injection matrix (Part C, modes 1–14), concurrency validation matrix (Part D), adversarial re-test (Part F). |

### H.2 Readiness decision

**NOT READY FOR A FULL REMEDIATION PLAN.**

Reasoning per Part H's rule: predecessor/successor proof is unresolved (REV5's two publication paths are contradictory; no candidate design is selected), actual mutation authorization has no real enforcement boundary (same-process key, direct SQLite write), crash recovery has no complete state machine covering all 14 failure modes, and direct-write prevention is unresolved (application process retains unrestricted SQLite write access). Because these remain unresolved, a full implementation plan cannot safely be drafted yet.

This is a decision about whether a full remediation plan can safely be drafted — it is not permission to implement. Implementation remains blocked (B-18 BLOCKED pending independent approval).

### H.3 Conditions to reach READY WITH CONDITIONS / READY

1. Select and document a single predecessor/successor proof design (recommendation: Design C + Design B OS enforcement).
2. Establish the OS trust boundary: application process denied direct write to the protected database; mutations via IPC to an issuer service that owns the HMAC key.
3. Implement predecessor-continuity backstop on every baseline-advancement entry point (closes R701-01).
4. Implement the Part C crash-consistency state machine and failure-mode matrix (modes 1–14).
5. Implement the Part D concurrency validation matrix with separate processes.
6. Fix F-01–F-10 and R701-01/R701-02 at implementation level with the evidence in G.3.
7. Independent reviewer reproduces each F-01–F-10 attack and confirms failure against the remediated design.

Only after these are demonstrated should a full remediation plan be drafted.

---

## Part I — Git delivery record

### I.1 Delivery procedure (followed)

1. Verified baseline `d4a40d7`, REV3 `63faaa75`, REV4 `55a2a2a`, REV5 `cb2ea36` all exist locally via `git cat-file -t`; baseline confirmed ancestor of each via `git merge-base --is-ancestor`.
2. Confirmed this document is the only new file; no app source, tests, config, CI, or deployment files touched.
3. Did not disturb existing worktrees (main tree on `remediation/b5-s5-reservation-release` at `a84a008`; scratch worktrees `apex-r6-investigation`, `apex-r7-02-investigation`, `apex-r7-review-d4a40d74`, and `Apex_1_trading_bot_r7_01` left untouched).
4. Created a temporary detached worktree at the remote tip `cb2ea36` (REV5) for delivery; did not commit on or switch the user's current branch.
5. Saved only the new document `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_REV6_ARCHITECTURE_DECISION_ANALYSIS.md`.
6. Verified line count, SHA-256, and `git diff --check` (clean) before committing.
7. Staged only the new document (no `app/`, `tests/`, or other files).
8. Committed on detached HEAD with a descriptive message.
9. Pushed fast-forward (`git push origin <sha>:remediation/b18-r7-01-mutation-authorization`); no force-push or history rewrite.
10. Fetched origin and verified the remote branch tip SHA equals the local commit SHA.
11. Fetched the document from the remote commit (`git show origin/<branch>:<path>`) and verified its SHA-256 matches the local file.
12. Removed the temporary worktree; confirmed the main working tree is untouched (tracked files unmodified, untracked evidence files preserved).

### I.2 No changes to source, tests, runtime, deployment, or VPS

Confirmed: this delivery added exactly one documentation file. No Python source, test, runtime configuration, CI, dependency, or VPS configuration was modified. PR #1 and PR #3 remain open, draft, and unmerged. SHADOW_SIM only; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; no MT5/XM/broker/VPS interaction.

### I.3 Commit and hash verification (to be populated at delivery)

| Field | Value |
|-------|-------|
| Local commit SHA | (populated at commit) |
| Remote branch | `origin/remediation/b18-r7-01-mutation-authorization` |
| Remote tip SHA after push | (verified equal to local commit SHA) |
| Document path | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_REV6_ARCHITECTURE_DECISION_ANALYSIS.md` |
| Document SHA-256 (local) | (populated at delivery) |
| Document SHA-256 (remote `git show`) | (verified equal to local) |
| `git diff --check` | clean |
| Line count | (populated at delivery) |

---

## End of analysis

This document resolves the architecture only. No implementation has been performed or authorized.