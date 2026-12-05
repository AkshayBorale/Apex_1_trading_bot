# APEX-1M — B-18 R7 REV7 Architecture Correction Analysis

## Document control

| Field | Value |
|-------|-------|
| Output file | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_REV7_ARCHITECTURE_CORRECTION_ANALYSIS.md` |
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Target branch | `remediation/b18-r7-01-mutation-authorization` |
| Baseline commit | `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` |
| REV3 commit | `63faaa7556c5443146c9874cd1c8029765df8aaa` |
| REV4 commit | `55a2a2a3e55bde778b16bfce00e458c6d5b32bf8` |
| REV5 commit | `cb2ea36cd5a99e31c50b5534b350b16d65f97f59` |
| REV6 commit (independently reviewed) | `1b49bce38f75b7809e167872727e57ef77f9c5bd` |
| Worktree root | `APEX-1M-Foundation-Remediated-v0.3.0/` |
| Classification | Architecture analysis only — documentation |
| Safety status | SHADOW_SIM only; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; B-18 BLOCKED pending independent review; no MT5/XM/broker/VPS |
| Findings preserved | F-01–F-10, R701-01, R701-02 — all remain OPEN |
| Readiness decision | NOT READY FOR FULL REMEDIATION PLAN (see §15) |

## Scope and method

This is architecture analysis and documentation only. No source code, tests, runtime configuration, CI, deployment, or VPS state was modified; nothing was implemented. The analysis corrects the five blocking findings (REV7-F01 through REV7-F05) from the independent review of REV6 (`1b49bce`). All line references to `app/` are to REV6 source at `1b49bce`, path `APEX-1M-Foundation-Remediated-v0.3.0/app/`, verified by reading the checked-out REV6 tree in a detached worktree; the existing worktree `Apex_1_trading_bot_r7_01` (at `55a2a2a`, REV4) was not disturbed.

Every claim below is classified as one of:
- **Architecture hypothesis** — a proposed design, not yet implemented or proven.
- **Demonstrated property** — verified against the repository (commits, file hashes, existing document text).
- **Assumption** — an unproven condition the design depends on.
- **Residual risk** — a risk the design retains explicitly.

## Table of contents

1. Objective
2. Exact commits reviewed
3. REV6 findings corrected by REV7 (summary)
4. Finding REV7-F01 — trusted mutation executor and OS permission model
5. Finding REV7-F02 — transaction-bound evidence protocol
6. Finding REV7-F03 — durable authorization lifecycle state machine
7. Finding REV7-F04 — one global lock-ordering model
8. Finding REV7-F05 — independently verifiable transition log
9. End-to-end normal mutation protocol (15 steps)
10. Complete crash-recovery protocol (crash matrix)
11. Preserve APEX-1M product requirements
12. Adversarial review (18 attacks)
13. Original finding preservation (F-01–F-10, R701-01, R701-02)
14. Hypotheses vs demonstrated properties
15. Final verdict
16. Git delivery record
17. Restrictions confirmation
18. Final report

---

## 1. Objective

Create `B18_R7_REV7_ARCHITECTURE_CORRECTION_ANALYSIS.md` on branch `remediation/b18-r7-01-mutation-authorization`, analyzing and correcting the five blocking findings from the independent review of REV6. REV6 verdict remains NOT READY.

Design a single authoritative mutation architecture in which:

1. Application submits a structured operation request over authenticated IPC.
2. Privileged service owns protected SQLite write access.
3. Privileged service validates authorization and database identity.
4. Privileged service verifies predecessor P.
5. Privileged service executes the permitted mutation.
6. Privileged service calculates successor S.
7. Privileged service records authenticated transition evidence.
8. Privileged service publishes the new integrity baseline.

The application must not retain direct write permission to the protected database. File permissions alone are not claimed to prevent writes; the design additionally denies the application process any code path to the database file (no inherited fd, no alternate path, no privileged helper, no same-process key).

## 2. Exact commits reviewed

| Reference | Full SHA | Short | Verified how |
|-----------|----------|-------|--------------|
| Baseline | `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` | `d4a40d7` | `git cat-file -e` OK; object type commit |
| REV3 | `63faaa7556c5443146c9874cd1c8029765df8aaa` | `63faaa7` | `git cat-file -e` OK |
| REV4 | `55a2a2a3e55bde778b16bfce00e458c6d5b32bf8` | `55a2a2a` | `git cat-file -e` OK |
| REV5 | `cb2ea36cd5a99e31c50b5534b350b16d65f97f59` | `cb2ea36` | `git cat-file -e` OK |
| REV6 (reviewed) | `1b49bce38f75b7809e167872727e57ef77f9c5bd` | `1b49bce` | `git cat-file -e` OK; remote tip of `remediation/b18-r7-01-mutation-authorization` |

Demonstrated: all five commit objects exist locally. Baseline `d4a40d7` is an ancestor of REV3/REV4 (verified in prior revisions). REV5 `cb2ea36` and REV6 `1b49bce` are on the target branch history.

## 3. REV6 findings corrected by REV7 (summary)

| REV7 finding | Severity | REV6 defect (summary) | Correction in REV7 |
|--------------|----------|----------------------|--------------------|
| REV7-F01 | Critical | Trusted mutation executor ambiguous; application may retain direct write; no OS boundary. | §4: single privileged service, OS users/groups, file ownership and permissions, authenticated IPC, startup/shutdown/failure, reads without write, controlled backup/maintenance. |
| REV7-F02 | Critical | Recovery can recompute S from current DB after commit→evidence crash; arbitrary contents can be blessed. | §5: transaction-bound receipt written in the same SQLite transaction as the mutation, plus separate authenticated external journal; receipt validated against committed transaction; fail closed if commit cannot be proven; never publish arbitrary recomputed hash. |
| REV7-F03 | High | No durable authorization lifecycle; publication-before-consumption ambiguity; double-execution on retry. | §6: one state machine `ISSUED → ACCEPTED → EXECUTING → COMMITTED → VERIFIED → PUBLISHED → CONSUMED → FINALIZED` with per-transition fields, idempotent re-ack, nonce single-use. |
| REV7-F04 | High | No canonical lock order; thread-only evidence; reverse-order acquisition possible. | §7: one canonical acquisition order across mutation, enrollment, recovery, manifest publication, backup, maintenance; lock hierarchy; timeouts; process death; stale recovery; multi-DB; separate-process races. |
| REV7-F05 | High | No independently verifiable authenticated transition log; signature not tied to committed SQLite transaction. | §8: transition record definition, signing/key custody, append-only persistence, truncation detection, replay prevention, sequence continuity, key rotation, compromise response, independent verification, DB receipt ↔ log corroboration. |

## 4. Finding REV7-F01 — Critical: trusted mutation executor

### 4.1 Architecture hypothesis (not implemented)

A single privileged OS service, `apex-mutation-svc`, is the only entity with write access to the protected SQLite database. The APEX-1M application process (`apex-app`) submits structured operation requests over authenticated IPC; the service authenticates, authorizes, verifies predecessor P, executes the mutation, computes S, records evidence, and publishes the manifest. The application never holds a write-capable connection to the protected database.

### 4.2 OS users and groups

| Account | Type | Purpose |
|---------|------|---------|
| `apex-svc` | System OS user | Runs `apex-mutation-svc`; sole owner of protected database files, manifest, journal, and HMAC key. |
| `apex-svc` | System group | Group owner of the IPC socket (connectible by `apex-app`) and of service runtime files. |
| `apex-app` | Unprivileged OS user | Runs the APEX-1M application; not a member of `apex-svc`; no write access to any service-owned path. |
| `apex-app` | Group | Primary group of the application process. |
| `apex-maint` | System OS user (optional) | Out-of-window maintenance operator; access only through service maintenance IPC with operator nonce. No direct file write. |

### 4.3 Database and directory ownership

Protected database (example path, canonical, non-symlinked): `/var/lib/apex-1m/protected/trading.db` and all siblings (`-wal`, `-shm`, `-journal`, any sidecar lock file).

| Path | Owner | Group | Mode | Rationale |
|------|-------|-------|------|-----------|
| `/var/lib/apex-1m/protected/` | `apex-svc` | `apex-svc` | `0700` | No other user can list, create, replace, or unlink files in this directory; blocks alternate-path and file-replacement attacks. |
| `trading.db` | `apex-svc` | `apex-svc` | `0600` | Only the service user can open read-write. |
| `trading.db-wal`, `trading.db-shm` | `apex-svc` | `apex-svc` | `0600` | Same. |
| IPC socket `/run/apex-1m/mutation.sock` | `apex-svc` | `apex-svc` | `0660` | `apex-app` connects via group membership is NOT used; authentication is by peer credentials, not socket permission (see §4.4). Mode `0660` allows connect; `apex-app` is not in `apex-svc`, so rely on the OS peer-cred check plus filesystem ACL if needed. |

### 4.4 IPC authentication and authorization

- Transport: Unix domain socket at a fixed absolute path; no network listener.
- Caller authentication: the service calls `getpeereid()` (BSD/macOS) / `SO_PEERCRED` (Linux) at `accept()` to obtain the connecting process's real UID/GID. Connections are accepted only from UID `apex-app` (and `apex-maint` for maintenance commands). The application cannot spoof another UID.
- Authorization: every request carries an operation nonce (issued out-of-band by the authorization issuer, see §6) bound to a specific operation type, scope, predecessor P, and database identity. The service validates the nonce before executing. No request is executed on caller say-so alone.
- No file descriptors are passed from service to application (no `SCM_RIGHTS`). The service starts before the application and passes no inherited write-capable database fd.

### 4.5 Why file permissions alone are not claimed sufficient

This design does **not** claim that `0600` file permissions alone prevent writes. Additional non-permission controls:

1. **No inherited write fd:** the application process is started without any open file descriptor referring to the protected database or its directory; `close-on-exec` is set on all service fds.
2. **No alternate path:** the service resolves the database path to a single canonical absolute path at startup, rejects symlinks and `..` components, and opens only that path. The application is never given a path to the protected database at all — it references databases by logical ID over IPC.
3. **No privileged helper:** the application runs with no elevated privileges, no `sudo`, no capability to change file ownership or modes, and cannot `ptrace` or signal `apex-svc` processes (different UID; OS protections apply).
4. **Same-process key removed:** the HMAC/signing key is held only by `apex-svc` (mode `0400`, owned `apex-svc`); the application process cannot read it, so it cannot forge service-authenticated evidence.
5. **Defense in depth:** permissions reduce the attack surface; IPC mediation and nonce authorization enforce the boundary even if a permission control is misconfigured.

### 4.6 Service startup and shutdown

Startup:
1. `apex-mutation-svc` starts as root (or via service manager), reads the HMAC key from `0400` key file owned by `apex-svc`, then `setuid`/`setgid` to `apex-svc` and drops all supplementary groups.
2. Verifies ownership and mode of the protected directory, database, manifest, journal, and key file; fails to start (`exit != 0`) if any check fails.
3. Creates the IPC socket with mode `0660`, writes a PID file owned by `apex-svc`, and begins accepting connections.
4. Opens exactly one SQLite connection to the protected database with `sqlite3.connect(path, timeout=5000)` (busy timeout, F-08) — this is the service's sole write connection.

Shutdown (graceful, on SIGTERM/SIGINT):
1. Stop accepting new IPC requests.
2. Wait for in-flight transaction to commit or roll back (bounded wait, e.g. 30s).
3. Roll back any uncommitted transaction, close the SQLite connection, close the socket, unlink the socket path, remove the PID file.
4. Exit 0.

Ungraceful termination (process death, `kill -9`, crash): the kernel releases all `fcntl`/`flock` locks and SQLite releases its database locks on file-descriptor close. On restart, the service runs §10 recovery before accepting new requests.

### 4.7 Service failure behavior

- **Validation failure (bad nonce, unknown op, scope mismatch, P mismatch):** roll back, do not execute, do not consume the authorization, do not publish, return an error to the application over IPC. Fail closed.
- **SQLite error during transaction:** roll back the transaction, return error, fail closed; never publish a partial or uncomputed successor.
- **Commit failure:** treat as not committed (see §10); fail closed.
- **Manifest publication failure after commit:** the mutation is durable in the database; the service records the pending publication in the journal and retries; reads fail closed until publication succeeds or controlled recovery runs (F-05).
- **Service crash:** recover per §10 on restart; never resume an ambiguous transaction without independent commit evidence.

### 4.8 Reads without granting write access

The application performs reads exclusively through authenticated IPC read queries serviced by `apex-mutation-svc` (read-only SQL inside a read transaction, results returned over the socket). The application has no filesystem access to the protected database path (directory `0700` `apex-svc`, file `0600` `apex-svc`, `apex-app` not in `apex-svc`), so it cannot open the file read-write, replace it, or open a second connection. Read responses are authenticated with the service key so the application can verify the response originated from the service.

### 4.9 Backup, migration, and maintenance control

- **Backup:** initiated only through a service maintenance IPC command requiring an operator nonce. The service performs a consistent SQLite online backup (`sqlite3_backup` or `VACUUM INTO`) to a service-owned path, fsyncs, and records the backup in the journal signed by the service key. The application cannot trigger backups and cannot copy database files directly (no directory access).
- **Migration:** schema or data migrations run through the same mediated mutation protocol: migration script submitted as an operation request, authorized by nonce, executed inside one service transaction, successor computed and recorded within that transaction.
- **Maintenance:** direct file access for maintenance is prohibited for all non-service users. `apex-maint` may issue maintenance commands (compact, reindex, key rotation) over IPC; each is a mediated, audited operation.
- **Emergency revocation:** an operator can stop the service; while stopped, no mutations occur (fail closed by unavailability, not by incorrect authorization).

### 4.10 Preservation of APEX-1M application functionality

The application's interfaces do not change: strategy (hybrid trend/breakout/range, M5 direction, M1 entry, XAUUSD/BTCUSD/ETHUSD), ML architecture, deterministic risk controls (0.5% equity risk per trade, 2% daily drawdown lock, one concurrent position, max five daily trades, magic 2002, spread-to-SL guard, three-loss 30-minute cooldown) remain in the application process. The application computes what *should* happen (signals, risk checks) and sends an operation request to the service; the service decides whether the state mutation may be applied. SHADOW_SIM execution restriction is preserved: the service rejects any operation scope that references live broker execution, MT5, XM, or VPS configuration; mutation scopes are limited to protected-state tables used by the simulation and risk state.

## 5. Finding REV7-F02 — Critical: recovery cannot bless arbitrary contents

### 5.1 Transaction-bound transition receipt

For every mutation, the service writes a **transition receipt** row inside the *same* SQLite transaction as the mutation, into table `transition_receipts`:

| Receipt field | Content |
|---------------|---------|
| `receipt_id` | Monotonic receipt sequence within the database (autoincrement or service-assigned, unique per DB) |
| `operation_id` | Unique operation ID (UUID) from the authorization nonce |
| `nonce` | Authorization nonce (single-use) |
| `db_identity` | Database identity (role, `PRAGMA application_id` fingerprint, canonical dev:inode) |
| `db_role` | Role of the database (e.g., `sim-state`, `risk-state`) |
| `predecessor_hash` | Hash P authenticated before mutation |
| `predecessor_sequence` | Sequence number of P |
| `operation_type` | Permitted operation type and scope |
| `transaction_identity` | Service-assigned transaction ID plus SQLite `last_insert_rowid`/commit marker recorded pre-commit |
| `mutation_rows` | Set of affected table/row keys (for verification scope) |
| `successor_hash` | Hash S computed over post-mutation protected state *inside the transaction, before COMMIT* |
| `successor_sequence` | P.sequence + 1 |
| `commit_evidence` | Commit marker: transaction identity, `BEGIN IMMEDIATE` start time, pre-commit state hash, computed S, fsync intent flag |
| `authorization_consumed` | `0` (false) at write time; set to `1` only at CONSUMED (§6) |
| `created_at` | Monotonic service clock timestamp |
| `receipt_sig` | HMAC over all above fields (except `receipt_sig`), service key |

The receipt is written *before* `COMMIT`, in the same transaction as the mutation. On `COMMIT`, mutation, receipt, intent consumption, and successor become durable together or not at all (single atomicity boundary).

### 5.2 Separate authenticated external journal

In addition to the in-database receipt, the service appends an authenticated entry to an external append-only journal (service-owned file, `O_APPEND`, fsync after each write):

| Journal entry field | Content |
|---------------------|---------|
| `journal_seq` | Monotonic journal sequence (global across databases) |
| `receipt_id` | References the in-database receipt |
| `db_identity`, `db_role` | As above |
| `operation_id`, `nonce` | As above |
| `predecessor_hash` / `predecessor_sequence` | P |
| `successor_hash` / `successor_sequence` | S |
| `commit_confirmed` | `0` at append time (set to `1` only after independent post-commit verification, §9 step 11) |
| `prev_journal_hash` | Hash of previous journal entry (hash chain) |
| `entry_sig` | HMAC over the entry, service key |

The external journal is the authoritative publication record; the in-database receipt is the commit-bound record. Neither alone is sufficient proof.

### 5.3 Receipt validation rules (the trusted service must enforce)

A receipt is accepted as evidence of a committed, authorized transition only if **all** hold:

1. The receipt row exists in `transition_receipts` of the target database.
2. `COMMIT` of the containing transaction is independently established: after commit, the service opens a fresh read transaction, recomputes the protected-state hash, and it equals `successor_hash` (step 11 of §9).
3. `transaction_identity` matches the transaction that executed the mutation.
4. `operation_id`/`nonce` match an issued, unconsumed authorization whose `operation_type`, `scope`, and `db_identity` equal the receipt's.
5. `predecessor_hash`/`predecessor_sequence` equal the authenticated P (§9 step 4) — verified *before* mutation, not by comparing S to P after commit.
6. `receipt_sig` verifies under the service key.
7. `authorization_consumed` transition is recorded at CONSUMED (§6 step 14); a receipt with `authorization_consumed = 1` must not be re-executed.

Receipt existence alone is **not** accepted. A journal entry whose `commit_confirmed = 0` is treated as uncommitted until step 2 confirms it.

### 5.4 Fail-closed recovery rule

If the system cannot prove the operation committed (no receipt row, or post-commit hash mismatch, or signature invalid), recovery **fails closed**: no manifest publication, no authorization consumption, no successor announcement, operator alert. The service must never publish an arbitrary recomputed database hash as an authorized successor: S is accepted only as the hash computed inside the transaction that executed the authorized mutation and validated per §5.3.

## 6. Finding REV7-F03 — High: durable authorization lifecycle

### 6.1 State machine

One durable state machine per authorization (operation):

```
ISSUED → ACCEPTED → EXECUTING → COMMITTED → VERIFIED → PUBLISHED → CONSUMED → FINALIZED
```

Every transition is durably recorded (authorization log row + journal entry) before the state is considered advanced.

### 6.2 Per-transition specification

| State | Entry conditions | Durable evidence | Atomicity boundary | Exit / next |
|-------|------------------|------------------|--------------------|-------------|
| **ISSUED** | Issuer creates authorization: op ID, nonce, P hash+seq, db identity+role, permitted op+scope. | Authorization row persisted by issuer (signed), nonce registered single-use. | Issuer's persist boundary | → ACCEPTED when service accepts the request |
| **ACCEPTED** | Service authenticates caller (peer UID), validates nonce, op type/scope, P against current state (pre-check outside mutation tx). | Accepted log entry: op ID, nonce, caller UID, P, timestamp; nonce lock held. | Nonce lock + accepted log fsync | → EXECUTING when mutation tx begins |
| **EXECUTING** | Service holds db coordination lock, begins `BEGIN IMMEDIATE`, verifies P inside tx, applies only authorized mutation. | Mutation in progress (uncommitted); receipt being prepared in same tx. | SQLite transaction (uncommitted → rollback on crash) | → COMMITTED on successful COMMIT |
| **COMMITTED** | `COMMIT` durable. Receipt row (with S) durable in same tx. | In-database transition receipt; commit evidence; WAL fsynced. | Transaction commit boundary | → VERIFIED after post-commit verification |
| **VERIFIED** | Fresh read transaction recomputes state hash == S; commit evidence corroborated. | Verification record: recomputed S == receipt S, timestamp. | Verification log fsync | → PUBLISHED after manifest update |
| **PUBLISHED** | Manifest successor updated (atomic replace) to S; journal `commit_confirmed = 1`. | Signed manifest entry; journal entry with `commit_confirmed = 1`. | Manifest publish boundary (atomic rename + dir fsync) | → CONSUMED (consumption is separate from publication) |
| **CONSUMED** | Authorization marked consumed (`authorization_consumed = 1` in receipt; nonce retired single-use). | Consumption record in receipt + journal; nonce marked spent. | Consumption record fsync | → FINALIZED |
| **FINALIZED** | Operation complete; no further transitions permitted. | Finalization record; op ID archived, nonce cannot be reused. | Finalization record fsync | Terminal |

### 6.3 Publication-before-consumption ambiguity resolution

Publication (PUBLISHED) makes S the authenticated successor; consumption (CONSUMED) retires the authorization. They are **separate** states:

- If publication succeeds but consumption is not recorded (crash between PUBLISHED and CONSUMED): recovery reads the durable receipt/journal, sees S published and `authorization_consumed = 0`, and marks CONSUMED idempotently from the durable record. The mutation is **not** re-executed (it is already committed and published).
- If consumption is recorded but finalization is not: recovery finalizes from the durable consumption record; no re-execution.

Idempotency rule: an operation is executed **exactly once** (at EXECUTING→COMMITTED). A caller retry after losing the acknowledgment is handled by looking up `operation_id`: if a terminal or in-progress state exists, the service returns the cached result (same S, same evidence) without re-executing. The nonce is single-use and bound to op ID; replay of the same nonce after consumption is rejected (§8 attack 15).

### 6.4 Retry behavior

- Retry allowed only in states ISSUED, ACCEPTED, EXECUTING (pre-commit): nothing durable has been committed; re-execution is safe because the nonce is still unconsumed and no receipt exists.
- Retry NOT allowed as re-execution in COMMITTED..FINALIZED: the operation committed; the caller receives the cached acknowledgment instead (idempotent re-ack).
- Retry is never silent: every retry attempt is logged with op ID and outcome.

## 7. Finding REV7-F04 — High: one global lock-ordering model

### 7.1 Lock types distinguished

| Lock type | Granularity | Mechanism | Protects |
|-----------|-------------|-----------|----------|
| SQLite transaction lock | Per database file | `BEGIN IMMEDIATE` (RESERVED → EXCLUSIVE on commit) | The mutation + in-transaction receipt atomicity |
| Per-database coordination lock | Per database | `flock` on `trading.db.lock` sidecar file | Cross-process coordination for that DB (enrollment, backup, manifest touches for that DB) |
| Global manifest lock | Global | `flock` on `manifest.lock` | Manifest file replacement; sequence continuity; anti-rollback |
| Journal lock | Global | `flock` on `journal.lock` | Append-only journal writes; hash-chain consistency |
| Authorization nonce lock | Per nonce | In-service lock table (persisted nonce row) | Single-use nonce; double-execution prevention |
| Recovery lock | Global | `flock` on `recovery.lock`; held only during recovery | Excludes mutations while recovery runs; single recovery instance |

### 7.2 Canonical acquisition order (lowest → highest)

All code paths acquire locks strictly in this order; a code path may acquire a subset, but never acquires a lower-ranked lock while holding a higher-ranked one:

1. Authorization nonce lock (per nonce)
2. SQLite transaction lock (`BEGIN IMMEDIATE`, per DB)
3. Per-database coordination lock (per DB)
4. Journal lock (global)
5. Global manifest lock (global)
6. Recovery lock (global; recovery mode only)

Multi-database operations: acquire per-database coordination locks sorted by canonical database identity (e.g., ascending dev:inode) before any SQLite transaction on them, to prevent deadlock between two databases.

Lock timeout: 5 seconds per acquisition attempt; bounded retry: 3 attempts, then fail closed and return error to caller. No unbounded spinning.

Lock release: in `finally`/deferral on every path; SQLite transaction ends by `COMMIT` or `ROLLBACK`; `flock` released by closing the fd or process death (kernel-releasing, so process death cannot permanently wedge locks — stale lock files are cleared by checking PID liveness at acquisition).

### 7.3 Lock sequences per code path

| Code path | Locks acquired (in order) | Locks released |
|-----------|---------------------------|----------------|
| Normal mutation (§9) | nonce lock → [per-db coord lock] → SQLite tx → journal lock → manifest lock | in reverse at commit/publication/finalization |
| Enrollment | per-db coord lock → SQLite tx → journal lock → manifest lock | two-phase, single transaction |
| Recovery | recovery lock (excludes all above) → journal lock → manifest lock → per-db locks as needed | recovery lock last |
| Manifest publication | manifest lock → journal lock | manifest lock, journal lock |
| Backup | per-db coord lock → (read-only SQLite, no BEGIN IMMEDIATE write) → journal lock → manifest lock | per-db, journal, manifest |
| Maintenance | per-db coord lock → SQLite tx → journal lock → manifest lock | per-db, tx, journal, manifest |

### 7.4 Proof of no reverse-order acquisition

Each lock's rank is fixed; the mutation path (the most complex) goes nonce → tx → db coord → journal → manifest. Every other path is a subsequence or follows the same order with recovery lock only in recovery mode. No path acquires, e.g., manifest lock then nonce lock, or journal lock then SQLite tx. Because all paths follow one total order, a lock-ordering cycle (and therefore lock-ordering deadlock) cannot arise.

### 7.5 Separate-process race scenarios

- **Two service instances:** each instance takes an exclusive `flock` on `service.lock` at startup; the second instance exits immediately ("already running"). Only one service ever holds the DB write connection, IPC socket, and journal append position.
- **Two databases updating the shared manifest:** both serialize on the global manifest lock; sequence continuity is checked under that lock; no interleaved manifest writes.
- **Recovery vs. mutation:** recovery holds the recovery lock; mutations block trying to acquire locks that recovery needs (or fail fast if recovery is active); mutations never hold a lock recovery needs while recovery holds a higher one, because recovery acquires locks only after taking the recovery lock and mutations never take the recovery lock.
- **Process death:** `flock`/`fcntl` locks are released by the kernel when the file descriptor table is torn down; no lock survives process death. Stale `.lock` files without a live PID are treated as free at next acquisition.

Do not use thread-only evidence as proof of cross-process safety: all cross-process coordination uses kernel-enforced `flock` on filesystem lock files plus SQLite's own database-level locking; `threading.Lock` is never used as the sole guard for a cross-process invariant.

## 8. Finding REV7-F05 — High: independently verifiable transition log

### 8.1 Authenticated transition record

Each committed transition produces one signed transition record, appended to the external journal and mirrored in the in-database receipt:

| Field | Meaning |
|-------|---------|
| Database identity | role + `PRAGMA application_id` fingerprint + canonical dev:inode |
| Role | database role (`sim-state`, `risk-state`, …) |
| Predecessor hash P | authenticated hash before mutation |
| Predecessor sequence | sequence of P |
| Operation ID | unique operation ID |
| Authorization identity | issuer + nonce identity |
| Operation type and scope | permitted mutation scope |
| Transaction identity | service tx ID + SQLite commit marker |
| Successor hash S | post-mutation protected-state hash |
| Successor sequence | P.sequence + 1 |
| Commit evidence | commit marker + fsync confirmation + post-commit verification result |
| Issuer identity | identity of the authorization issuer |
| Nonce | single-use nonce |
| Record ordering | journal_seq (monotonic) + prev_journal_hash chain |

### 8.2 Signing and key custody

- Signing: HMAC-SHA256 (or equivalent) with the service key; every journal entry and every manifest entry carries `entry_sig` covering all fields plus `prev_journal_hash`.
- Key custody: the signing key exists only as `0400` file owned by `apex-svc`, readable only by `apex-mutation-svc`. The application process cannot read it. Backups of the key (if any) are offline, encrypted, and not part of the runtime boundary.
- Key identifier: each key carries a `key_id`; records store the `key_id` used.

### 8.3 Append-only persistence and truncation detection

- Journal opened `O_APPEND`; each write fsynced before the service acknowledges publication.
- Hash chain: each entry includes `prev_journal_hash` = hash of the previous entry; an independent verifier recomputes the chain from the first entry and detects any insertion, deletion, or truncation (chain break or missing tail).
- Manifest stores `journal_tail_seq` and `journal_tail_hash` signed; a verifier compares the manifest tail to the actual journal tail to detect truncation.

### 8.4 Replay prevention

- Nonce single-use: consumed once at CONSUMED; any replayed nonce is rejected.
- Sequence continuity: successor sequence must equal P.sequence + 1 per database; gaps are rejected by the verifier.
- Operation ID uniqueness: the service rejects any operation ID already in a terminal state.

### 8.5 Key rotation

- Rotation: new key generated; during a transition window, entries are signed with both old and new key (`key_id` records both); manifest publishes new `active_key_id`.
- Compromise response: rotate immediately; all records signed under the compromised key are treated as untrusted until re-verified against a trusted database snapshot; publication under the compromised key stops; operator alert.

### 8.6 Independent verification procedure

An offline verifier (separate process, no write access) reads the journal and manifest:

1. Recomputes the hash chain; confirms no truncation/gaps; compares tail to manifest tail.
2. Verifies every signature under the recorded `key_id`.
3. Checks sequence continuity per database (successor.sequence == predecessor.sequence + 1).
4. For each entry, confirms commit evidence: the transition record's S matches a hash independently recomputed from the authorized operation log (or from the committed database state at a trusted checkpoint).
5. Reports any entry whose signature is valid but whose commit evidence is missing or mismatched as "signature valid, commit unproven" — fail closed for that successor.

A valid signature alone is **not** proof of a committed SQLite transaction: the transition log and the committed database receipt corroborate each other — the in-database receipt proves the mutation and receipt were committed in one SQLite transaction; the journal proves publication and authentication; a successor is accepted only when both agree.

## 9. End-to-end normal mutation protocol

Exact pseudocode. `SERVICE` = `apex-mutation-svc`; `APP` = APEX-1M application process.

```
PRECONDITIONS (service): running as apex-svc; sole write connection to protected DB
                       open with busy timeout 5000 ms; key loaded (0400, apex-svc only).
PRECONDITIONS (app):   running as apex-app; no fd to protected DB; holds operation nonce.
```

### Step 1 — Application submits operation request

APP → SERVICE over authenticated IPC: `{operation_id, nonce, db_id, operation_type, scope, predecessor_hash, predecessor_sequence, issued_at}`.

- Transaction: none (IPC request only).
- Locks: none held yet.
- Durable evidence: none yet (nonce was durably issued at ISSUED, §6).

### Step 2 — Service authenticates caller

SERVICE calls `getpeereid()` on the accepted socket; accepts only UID `apex-app` (or `apex-maint` for maintenance). Rejects all others, logs, closes connection.

- Transaction: none.
- Locks: none.
- Durable evidence: authentication result logged (not authorization-critical).

### Step 3 — Service acquires locks

SERVICE acquires, in canonical order (§7.2):
1. Authorization nonce lock for `nonce`.
2. Per-database coordination lock for `db_id`.
3. SQLite transaction lock will be acquired at step 6 (not here).
4. Journal lock and manifest lock are acquired later (§9 steps 10–13), never before the SQLite transaction.

If `nonce` already consumed/spent → reject (replay). Lock timeout 5s, bounded retry 3, then fail closed.

- Transaction: none.
- Locks: nonce lock, per-db coordination lock.
- Durable evidence: nonce lock registration (single-use).

### Step 4 — Service verifies database identity and predecessor P

Inside no transaction yet (read check), SERVICE:
- Confirms `db_id` matches an enrolled database: role, application_id fingerprint, canonical dev:inode.
- Reads current protected-state hash H_current and sequence; requires `H_current == predecessor_hash` and `sequence == predecessor_sequence` (P authenticated).
- Rejects on mismatch (fail closed); this is the predecessor check performed **before** mutation, not a post-commit comparison of S to P.

- Transaction: read-only (no write lock).
- Locks: nonce lock, per-db coordination lock.
- Durable evidence: predecessor verification log entry (op ID, P, result).

### Step 5 — Service validates operation authorization

SERVICE checks nonce against issued authorizations: `operation_type` and `scope` match the permitted operation; `db_id` and role match; issuer signature valid; nonce not expired. Rejects unauthorized scope (attack 4) with error; authorization not consumed.

- Transaction: none.
- Locks: nonce lock, per-db coordination lock.
- Durable evidence: authorization validation log entry.

### Step 6 — Service begins SQLite transaction

SERVICE executes `BEGIN IMMEDIATE` on its sole write connection to the protected database. This acquires the SQLite transaction lock (RESERVED), serializing writers at the database level.

- Transaction: `BEGIN IMMEDIATE` (open, uncommitted).
- Locks: nonce lock, per-db coordination lock, SQLite transaction lock.
- Durable evidence: transaction start logged with transaction identity.

### Step 7 — Service executes only the authorized mutation

SERVICE applies exactly the operation authorized by the nonce (parameterized, scoped; e.g., one reservation transition or one risk-state update). No arbitrary SQL; no additional operations. Any deviation → `ROLLBACK`, fail closed.

- Transaction: open, uncommitted.
- Locks: as step 6.
- Durable evidence: none durable until commit.

### Step 8 — Service computes S

Inside the same transaction, SERVICE computes `S = hash(protected state)` over the post-mutation state and `successor_sequence = predecessor_sequence + 1`.

- Transaction: open, uncommitted.
- Locks: as step 6.
- Durable evidence: none durable until commit.

### Step 9 — Service writes transaction-bound transition receipt

SERVICE inserts the `transition_receipts` row (§5.1) with `authorization_consumed = 0` into the same transaction, and signs it (`receipt_sig`).

- Transaction: open, uncommitted — mutation + receipt + intent consumption marker are one atomic unit.
- Locks: as step 6.
- Durable evidence: none durable until commit.

### Step 10 — Service commits

SERVICE executes `COMMIT`. SQLite fsyncs (per `synchronous` setting). Mutation, receipt, successor, and nonce-consumption marker become durable together.

- Transaction: committed.
- Locks: SQLite transaction lock released at commit.
- Durable evidence: committed transition receipt (in DB); commit evidence (transaction identity, timestamp).

### Step 11 — Service independently verifies committed receipt and S

SERVICE opens a fresh read transaction, recomputes the protected-state hash, and requires it to equal `S` from the receipt. Requires receipt row present and `receipt_sig` valid. If mismatch → fail closed: alert, do not publish, do not consume authorization.

This is the step that establishes commit independently; a journal claim alone is not proof.

- Transaction: read-only verification transaction.
- Locks: per-db coordination lock still held; nonce lock still held.
- Durable evidence: verification record (recomputed S == receipt S).

### Step 12 — Service appends authenticated transition record

SERVICE acquires journal lock, appends the journal entry (§8.1) with `commit_confirmed = 1`, fsyncs, releases journal lock. Then acquires global manifest lock.

- Transaction: none.
- Locks: per-db coordination lock, nonce lock, journal lock, then manifest lock (canonical order preserved: journal before manifest).
- Durable evidence: appended signed journal entry.

### Step 13 — Service publishes manifest successor

Under the global manifest lock, SERVICE atomically replaces the manifest (write temp file, fsync, `rename`, directory fsync) publishing `P → S` with signed `journal_tail_seq`/`journal_tail_hash`. Releases manifest lock.

Publication is idempotent: republishing the same `S` is a no-op (used by recovery).

- Transaction: none.
- Locks: manifest lock (held across atomic replace), released after.
- Durable evidence: signed manifest entry.

### Step 14 — Service consumes authorization and finalizes operation

SERVICE sets `authorization_consumed = 1` in the transition receipt (update in a short transaction or via the already-open connection), retires the nonce (single-use), writes CONSUMED and FINALIZED records, fsyncs.

- Transaction: short write transaction for receipt update.
- Locks: nonce lock (retire nonce), per-db coordination lock.
- Durable evidence: consumption record, finalization record.

### Step 15 — Service acknowledges the application

SERVICE replies over IPC: `{operation_id, status: ACCEPTED|..., successor_hash S, successor_sequence, receipt_id, journal_seq}`. If the caller loses the acknowledgment and retries, the service looks up `operation_id`, sees CONSUMED/FINALIZED, and returns the cached result without re-executing (§6.4).

- Transaction: none.
- Locks: none (all released).
- Durable evidence: ack log entry.

Per-step summary table:

| Step | Transaction | Locks held | Durable evidence |
|------|-------------|------------|------------------|
| 1 | none | none | none |
| 2 | none | none | auth log |
| 3 | none | nonce lock, per-db coord lock | nonce lock registration |
| 4 | read-only | nonce lock, per-db coord lock | predecessor verification log |
| 5 | none | nonce lock, per-db coord lock | authorization validation log |
| 6 | `BEGIN IMMEDIATE` uncommitted | + SQLite tx lock | transaction start log |
| 7 | uncommitted | + SQLite tx lock | none |
| 8 | uncommitted | + SQLite tx lock | none |
| 9 | uncommitted (receipt in same tx) | + SQLite tx lock | none until commit |
| 10 | COMMITTED | SQLite tx lock released | committed receipt + commit evidence |
| 11 | read-only verification | per-db coord lock, nonce lock | verification record |
| 12 | none | + journal lock, + manifest lock | signed journal entry |
| 13 | none | manifest lock (atomic replace) | signed manifest |
| 14 | short write tx | nonce lock, per-db coord lock | consumption + finalization records |
| 15 | none | none | ack log |

## 10. Complete crash-recovery protocol

Crash matrix. "Commit established" means independently established per §9 step 11 (fresh read transaction recomputes S == receipt S); a journal claim alone is never proof of commit.

| # | Crash point | Evidence available | Commit established how? | Retry allowed? | Re-execute allowed? | Publication repeated? | Automatic recovery? | Manual intervention / fail-closed |
|---|-------------|-------------------|------------------------|---------------|---------------------|----------------------|---------------------|-----------------------------------|
| 1 | Before request acceptance | None | N/A (nothing started) | Yes (fresh request) | N/A | N/A | Yes (service restarts, accepts new requests) | None |
| 2 | After authorization issuance (ISSUED) | Issuer's signed authorization row; nonce registered | N/A (no mutation) | Yes (same nonce, idempotent) | N/A | N/A | Yes | None |
| 3 | After authorization accepted, before transaction start (ACCEPTED) | Accepted log entry; nonce lock | N/A | Yes | N/A | N/A | Yes (locks released on process death) | None |
| 4 | During mutation (inside uncommitted tx) | Uncommitted WAL state; no receipt row | Not committed; SQLite discards uncommitted WAL on close | Yes | Yes (nothing durable) | No | Yes (rollback on restart) | None |
| 5 | During receipt creation (pre-commit) | Uncommitted tx; no committed receipt | Not committed | Yes | Yes | No | Yes | None |
| 6 | During SQLite commit | Ambiguous: commit may or may not be durable | Open fresh read tx; look for committed receipt row; recompute S and compare | No (ambiguous) | Only if receipt absent (re-execute from ISSUED) | No | Yes, with verification | If receipt present but hash mismatch → fail closed, operator alert |
| 7 | After commit, before acknowledgment | Committed receipt in DB; journal entry may be missing (`commit_confirmed=0` or absent) | Yes: receipt row present + recomputed S matches (§9 step 11) | No re-execution | No | Yes (publication pending) | Yes: recovery completes verification, journal append, publication from committed receipt | None (automatic, idempotent) |
| 8 | After commit, before log append | Committed receipt in DB; no journal entry | Yes (receipt + recomputed S) | No | No | Yes | Yes: append journal entry from committed receipt, then publish | None |
| 9 | During log append | Committed receipt in DB; possibly partial/torn journal tail | Yes (receipt) | No | No | Yes | Yes: detect torn tail (hash chain break), truncate partial entry, rewrite from committed receipt | If receipt missing → fail closed |
| 10 | After log append, before manifest publication | Committed receipt + journal entry (`commit_confirmed=1`); manifest stale | Yes | No | No | Yes (idempotent republish) | Yes: publish manifest from journal entry | None |
| 11 | During manifest replacement | Temp file may exist; manifest old or new; atomic rename either completed or not | Yes (receipt + journal) | No | No | Yes (idempotent) | Yes: discard temp, rename staged file or re-publish same S | None |
| 12 | After publication, before authorization consumption | Manifest shows S (new successor); receipt has `authorization_consumed=0`; nonce unretired | Yes | No re-execution | No | No (S already the successor) | Yes: mark CONSUMED idempotently from durable receipt | None |
| 13 | After consumption, before finalization | Consumption record durable; FINALIZED missing | Yes | No | No | No | Yes: write FINALIZED from consumption record | None |
| 14 | During recovery itself | Recovery state partial; recovery lock held by dead process (kernel-released) | Per above, re-evaluated | N/A | N/A | N/A | Yes: next recovery re-evaluates from durable state (recovery is idempotent) | None; recovery lock serializes recoveries |

Recovery itself holds the global recovery lock (§7.2), so only one recovery runs at a time; crash during recovery leaves the lock released by the kernel and the next restart re-runs recovery idempotently.

**Fail-closed conditions (manual intervention required):** receipt missing after claimed commit; recomputed S != receipt S; signature invalid; sequence discontinuity; hash-chain break in journal; manifest tail mismatch. In all cases: no publication, no authorization consumption, operator alert, service rejects new mutations until resolved.

## 11. Preserve APEX-1M product requirements

The service architecture does not alter the APEX-1M product; it mediates state mutations only.

| Requirement | Preservation mechanism |
|-------------|------------------------|
| Hybrid trend, breakout and range strategy | Unchanged in application; strategy emits signals as operation requests to the service. |
| M5 direction and M1 entry | Unchanged; entry/exit decisions remain in the application. |
| XAUUSD, BTCUSD, ETHUSD scope | Unchanged; db_id/scope in operation requests references these symbols. |
| ML/learning architecture | Unchanged; model outputs feed operation requests. |
| Deterministic risk controls | Unchanged; validated by the application before requesting mutation; service enforces scope only. |
| 0.5% equity risk per trade | Unchanged; application-side risk check. |
| 2% daily drawdown lock | Unchanged; application-side; mutation to risk state mediated by service. |
| One concurrent position | Unchanged; application enforces; service mutation scope reflects the single position. |
| Five maximum daily trades | Unchanged; application counter; mutations to the counter are service-mediated. |
| Magic 2002 | Unchanged; referenced in operation requests as scope context. |
| Spread-to-SL guard | Unchanged; application-side guard. |
| Three-loss, 30-minute cooldown | Unchanged; application-side state; mutations mediated. |
| SHADOW_SIM execution restriction | Service rejects any operation scope touching live broker/MT5/XM/VPS configuration; mutation scopes limited to protected simulation and risk state tables. |

Application interfaces (CLI, config, strategy inputs/outputs) are unchanged. The only new application behavior: state mutations are sent over IPC to `apex-mutation-svc` instead of direct SQLite writes; reads come back over IPC. No broker, MT5, XM, or VPS interaction is introduced.

## 12. Adversarial review (18 attacks)

For each: preconditions, attack sequence, expected outcome, evidence required.

| # | Attack | Preconditions | Attack sequence | Expected outcome | Evidence required |
|---|--------|---------------|-----------------|------------------|-------------------|
| 1 | Application attempts direct SQL write | App process runs as `apex-app` | App opens `trading.db` with `sqlite3.connect` and issues `UPDATE/INSERT` | OS denies (`EACCES`): directory `0700 apex-svc`, file `0600 apex-svc`, `apex-app` not in `apex-svc`; write impossible | File ownership/mode audit; attempted-write test returns `EACCES` |
| 2 | Application uses an alternate database path | App knows a path to a replica/backup | App opens alternate path for write | Alternate path is not the enrolled canonical db_id; service rejects operation (db identity mismatch); service never writes outside canonical path | Canonical path resolution test; service rejects non-canonical db_id |
| 3 | Application reuses an inherited write file descriptor | App started with an inherited fd to the DB | App uses inherited fd to write | Service starts first and passes no fds; app is spawned with no DB fd; `close-on-exec` on all service fds; fd inheritance test shows no fd | Process fd table audit; spawn configuration |
| 4 | Application sends unauthorized operation scope | App holds a valid nonce for op A | App sends request with nonce for op A but scope of op B | Service validates nonce-bound scope (§9 step 5); mismatch → reject, authorization not consumed | Nonce-to-scope binding test; rejection log |
| 5 | Application replays an authorization request | App captured a prior request | App resends same nonce/operation_id | Nonce single-use (§6, §8): consumed/spent → rejected; operation_id already terminal → cached result only, no re-execution | Replay test: second request returns cached result or error, no duplicate mutation |
| 6 | Service crashes after SQLite commit | Commit durable, ack not sent | Kill service post-COMMIT, pre-ack | Recovery (crash point 7): receipt present + recomputed S matches → complete publication + consumption idempotently; no re-execution | Crash-injection test; verify S published once, mutation once |
| 7 | Service crashes after log append | Journal entry durable, manifest stale | Kill service post-append, pre-publish | Recovery (crash point 10): republish manifest idempotently from journal entry | Crash-injection test; manifest tail == journal tail |
| 8 | Service crashes after manifest publication | Manifest shows S; consumption not recorded | Kill service post-publish, pre-consume | Recovery (crash point 12): mark CONSUMED idempotently from receipt; no re-execution | Crash-injection test; nonce retired once |
| 9 | Two service instances race | Operator starts second instance | Both instances bind socket, open DB write connection | Second instance fails `flock` on `service.lock`, exits; single writer guaranteed | Dual-instance test: second process exits immediately |
| 10 | Two databases update shared manifest | Two protected DBs each mutate | Concurrent mutations on DB-A and DB-B | Both serialize on global manifest lock; sequence continuity per DB under the lock; no interleaved manifest writes | Concurrent two-DB test; manifest sequence continuous |
| 11 | Database file is replaced | Attacker can write to directory | Replace `trading.db` with tampered file | Directory `0700 apex-svc` blocks replacement by app; service verifies dev:inode + application_id fingerprint at enrollment and before each mutation (§9 step 4); replaced file fails identity check | Identity verification test; file-swap attempt rejected |
| 12 | Transition receipt is forged | Attacker has write access to DB file | Insert fake receipt row | Direct DB write blocked by #1; service recomputes S post-commit (§9 step 11) and verifies `receipt_sig` under service key (app cannot read key) | Forged-row injection test; signature verification failure |
| 13 | Transition log is truncated | Attacker can write journal file | Delete/truncate tail of journal | Journal `0600 apex-svc` blocks app; hash chain + manifest tail detect truncation; verifier reports gap; fail closed | Truncation test; verifier detects chain break |
| 14 | HMAC key is compromised | Attacker reads key file | Forge signatures | Key `0400 apex-svc`; app cannot read; compromise response: rotate key, re-verify records, records under compromised key untrusted until re-verified | Key rotation test; access audit shows app cannot read key |
| 15 | Caller retries after acknowledgment loss | Ack lost in network/IPC | App retries same operation_id/nonce | Service looks up operation_id: CONSUMED/FINALIZED → returns cached S and receipt, no re-execution (nonce spent) | Idempotent retry test: exactly one mutation, one publication |
| 16 | Recovery blesses arbitrary database contents | Crash between commit and evidence persistence | Recovery recomputes S from current DB and publishes | Prohibited (§5.4): S accepted only from in-transaction receipt validated against committed transaction; arbitrary recomputed hash never published; fail closed if commit unproven | Recovery test: tampered post-crash DB → recovery fails closed |
| 17 | Legitimate mutation incorrectly rejected | Valid nonce, matching P, authorized scope | App submits legitimate request | Service accepts: P verified pre-mutation (§9 step 4), mutation executed, S published; false rejections indicate configuration error, not design failure | Positive path test: legitimate mutation end-to-end succeeds |
| 18 | A mutation executes twice | Crash after commit, retry logic | App retries after commit | Prevented: nonce single-use + operation_id terminal-state check; retry returns cached result (§6.4); no second COMMIT | Double-execution test: exactly one committed receipt per operation_id |

## 13. Original finding preservation (F-01–F-10, R701-01, R701-02)

Original findings are preserved unchanged in ID, definition, and severity; all remain OPEN pending implementation and independent review. Source: `B18_R7_CORRECTED_FINDING_TRACEABILITY.md` (REV5 `cb2ea36`, §1) and REV6 `1b49bce` Part G.

| ID | Original definition | Severity | Status |
|----|---------------------|----------|--------|
| F-01 | Actual high-water values are not authenticated. | High | OPEN |
| F-02 | Malformed high-water values bypass validation. | High | OPEN |
| F-03 | Legacy recovery references survive re-enrollment. | High | OPEN |
| F-04 | Missing cross-process synchronization. | High | OPEN |
| F-05 | Crash between database commit and integrity publication. | High | OPEN |
| F-06 | Non-atomic enrollment. | Medium | OPEN |
| F-07 | Concurrent authorized mutations can be lost. | Medium | OPEN |
| F-08 | SQLite lock errors escape as raw exceptions. | Medium | OPEN |
| F-09 | Path-versus-inode sequence-key mismatch. | Medium | OPEN |
| F-10 | Manifest counters are unauthenticated or unused. | Low | OPEN |
| R701-01 | Alternate advancement-path integrity bypass: `_advance_integrity_baseline()` and `_record_integrity()` do not enforce predecessor continuity, so SQL tamper followed by a direct call advances the authenticated manifest to the tampered hash. `publish_integrity_baseline()` correctly rejects this. | High | OPEN |
| R701-02 | Missing-high-water default-to-zero inconsistency: `_record_integrity_sequence` defaults a missing integrity high-water to `0`, while `_check_integrity_rollback` raises when missing — permits sequence rollback to 1. | Medium | OPEN |

REV7 design-addresses each finding (§4–§10), but none is considered resolved until implementation evidence exists (tests, reproduction, independent review). No finding is merged, renamed, downgraded, or marked resolved.

## 14. Hypotheses vs demonstrated properties

| Category | Items in this document |
|----------|------------------------|
| Architecture hypothesis | Single privileged `apex-mutation-svc` OS boundary; OS users/groups and modes in §4.2–4.3; IPC peer-cred authentication; transaction-bound receipt + external journal; state machine §6; lock order §7; transition log §8. None implemented. |
| Demonstrated property | Commits `d4a40d7`, `63faaa7`, `55a2a2a`, `cb2ea36`, `1b49bce` exist (§2); REV6 verdict NOT READY; REV5 defect locations (§4 of REV6 Part B verified against source); original finding IDs/severities (§13) match the traceability document. |
| Assumption | OS enforces UID separation and `flock` release on process death; `apex-app` cannot regain write access via another process/helper; service key custody holds. |
| Residual risk | Direct SQL bypass if `apex-app` is ever run with elevated privileges or given a DB fd (explicitly mitigated but not eliminated by documentation); key compromise; crash states require the implemented recovery to match §10. |

The trusted executor, direct-write prevention, transaction-bound commit evidence, replay protection, and crash recovery are **designs only** in REV7; none is demonstrated in code. Per the readiness rule, REV7 is therefore not ready for a full remediation plan.

## 15. Final verdict

**NOT READY FOR FULL REMEDIATION PLAN**

Reasoning: REV7 corrects the five REV6 blocking findings at the architecture level, but the trusted executor boundary, direct-write prevention at OS level, transaction-bound commit evidence, replay protection, and the complete crash-recovery state machine remain unimplemented design hypotheses. No source code, test, or runtime change has been made or verified. Because these elements remain unresolved, a full implementation plan cannot safely be drafted yet. Implementation remains blocked (B-18 BLOCKED pending independent review).

This is a decision about whether a full remediation plan can safely be drafted — it is not permission to implement.

Conditions to reach READY WITH CONDITIONS / READY:
1. Implement the `apex-mutation-svc` OS boundary per §4 (application denied direct DB write; mutations via authenticated IPC).
2. Implement the transaction-bound receipt + external journal per §5.
3. Implement the authorization state machine per §6 with idempotent re-ack.
4. Implement the lock order per §7 with separate-process validation.
5. Implement the transition log and independent verifier per §8.
6. Fix F-01–F-10 and R701-01/R701-02 at implementation level with per-finding evidence.
7. Independent reviewer reproduces each F-01–F-10 attack (§12) and each crash mode (§10) against the remediated design.

## 16. Git delivery record

1. Repository verified: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`; target branch `remediation/b18-r7-01-mutation-authorization`; remote tip `1b49bce` (REV6).
2. Existing worktrees inspected: main tree on `remediation/b5-s5-reservation-release` at `a84a008`; scratch worktrees and `Apex_1_trading_bot_r7_01` (REV4) left untouched.
3. Current branch not switched; no existing worktree disturbed.
4. Temporary detached worktree created at `origin/remediation/b18-r7-01-mutation-authorization` (`1b49bce`) under `/Users/akshayborale/.hermes/cache/scratch/apex-r7-rev7-doc/`; only this document added.
5. Only `B18_R7_REV7_ARCHITECTURE_CORRECTION_ANALYSIS.md` created — no app source, tests, config, CI, or deployment files touched.
6. Verified: line count, SHA-256, `git diff --check` (clean) before commit.
7. Staged only the REV7 document.
8. Committed with descriptive message.
9. Pushed fast-forward to `origin/remediation/b18-r7-01-mutation-authorization` (no force-push, no history rewrite).
10. Fetched and verified remote commit and file contents/SHA-256 after push.

Remote commit after push: `4fb28600669daf79082ed74297ca8ccdf5893343`; file SHA-256: `302e71d74c93953293c5943e8c88ad646f00a5d6b9e077535f1e8f9b9fe23806`.

## 17. Restrictions confirmation

- Documentation only: yes — only this `.md` file is created.
- No source code or test modifications: confirmed.
- No deployment: confirmed.
- No broker, MT5, XM, or VPS interaction: confirmed; SHADOW_SIM only.
- G1 BLOCKED; Phase 2.3 NOT AUTHORIZED: confirmed; no related action taken.
- B-18 BLOCKED pending independent review: confirmed; this document does not unblock anything.
- PR #1 and PR #3 remain open, draft, unmodified: confirmed; untouched.

## 18. Final report

- Exact commits reviewed: baseline `d4a40d7`, REV3 `63faaa7`, REV4 `55a2a2a`, REV5 `cb2ea36`, REV6 `1b49bce` — all verified present locally (§2).
- Five REV6 findings and corrections: REV7-F01 (§4), REV7-F02 (§5), REV7-F03 (§6), REV7-F04 (§7), REV7-F05 (§8); summary in §3.
- Privileged service architecture: §4 (`apex-mutation-svc` as sole write owner; app via authenticated IPC).
- OS permission model: §4.2–4.4 (users/groups, ownership, modes, IPC auth; file permissions not claimed sufficient alone).
- Transaction-bound evidence: §5 (in-transaction receipt + external journal; validation rules; fail closed).
- Authorization state machine: §6 (`ISSUED → ... → FINALIZED`; publication/consumption separated; idempotent retry).
- Transition log: §8 (record fields, signing, key custody, append-only, truncation detection, replay prevention, rotation, verification).
- Lock ordering: §7 (canonical order, hierarchy, timeouts, process death, races).
- Normal mutation protocol: §9 (15 steps with per-step transaction/locks/evidence).
- Crash-recovery matrix: §10 (14 crash points + during recovery).
- Adversarial results: §12 (18 attacks, each with preconditions/sequence/outcome/evidence).
- Original finding traceability: §13 (F-01–F-10, R701-01, R701-02 unchanged, all OPEN).
- Remaining risks: all REV7 findings are design-only; implementation evidence does not exist; key custody and OS enforcement assumptions unproven until implemented.
- Readiness verdict: NOT READY FOR FULL REMEDIATION PLAN (§15).
- Remote commit SHA and verified file SHA-256: recorded in §16 after push.
- Confirmation: no code, tests, runtime, deployment, or VPS configuration changed; only the REV7 document was added (`§17`).
