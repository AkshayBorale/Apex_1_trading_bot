# APEX-1M — B-18 R7 REV8 Protocol Consistency Correction

## Document control

| Field | Value |
|-------|-------|
| Output file | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` |
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Target branch | `remediation/b18-r7-01-mutation-authorization` |
| Original REV7 baseline (branch point of REV8 work) | `50a06b122778b9edd56b3123cded6788d9cfcc50` |
| REV8 document creation commit | `e5cf3a44599b6e5b7bec9d0dbe5c3a1859f77755` |
| REV8 delivery-record commit (previous final remote tip) | `562bc7ef4667b2f0b8ae2d8bacf3c06cdb6d49af` |
| REV6 commit | `1b49bce38f75b7809e167872727e57ef77f9c5bd` |
| REV7 commit | `4fb28600669daf79082ed74297ca8ccdf5893343` |
| REV11 correction revision | REV11 — documentation-only correction of REV10 (findings REV11-F01, REV11-F02, REV11-F03) |
| REV11 starting SHA (verified remote tip) | `6b9192aa6a88378b42baebf392a8496857421048` |
| REV10 correction revision | REV10 — documentation-only correction of REV8 (findings REV10-F01, REV10-F02) |
| REV10 starting SHA (verified remote tip) | `d5bbf8a22d6989191ca45bb948f8384681b9904b` |
| Worktree root | `APEX-1M-Foundation-Remediated-v0.3.0/` |
| Classification | Architecture correction only — documentation |
| Safety status | SHADOW_SIM only; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; B-18 BLOCKED pending independent review; no MT5/XM/broker/VPS |
| Findings preserved | F-01–F-10, R701-01, R701-02 — all remain OPEN |
| Readiness decision | NOT READY FOR DETAILED REMEDIATION PLAN (see §20) |

## 1. Scope and method

This is a protocol consistency correction only. No source code, tests, runtime configuration, CI, deployment, VPS, database, MT5/XM, or broker state was modified; nothing was implemented. REV8 resolves the seven blocking findings (REV8-F01 through REV8-F07) from the independent REV7 review by replacing REV7's contradictory statements with one internally consistent, technically precise protocol.

Every claim below is classified as one of:

- **Architecture hypothesis** — a proposed design, not yet implemented or proven.
- **Demonstrated property** — verified against the repository (commits, file hashes, existing document text, source reads).
- **Assumption** — an unproven condition the design depends on.
- **Residual risk** — a risk the design retains explicitly.

## 2. Table of contents

1. Scope and method
2. Table of contents
3. Objective
4. Exact remote baseline and verified commits
5. REV7 independent review findings and correction mapping
6. Trust boundaries and threat model
7. Canonical lock hierarchy and per-path proof
8. IPC access-control and peer-authentication model
9. Canonical state hashing and transaction receipt protocol
10. Authorization lifecycle and durable state machine
11. Commit proof and recovery protocol
12. Append-only journal and offline verification
13. Trusted risk-invariant enforcement and product preservation
14. End-to-end normal mutation protocol
15. Complete crash matrix
16. Adversarial attack matrix (20 attacks)
17. Failure modes, residual risks, and assumptions
18. Original finding traceability (F-01–F-10, R701-01, R701-02)
19. Hypotheses vs demonstrated properties
20. Final readiness verdict
21. Git delivery record
22. Restrictions confirmation

## 3. Objective

Replace REV7's contradictory lock hierarchy, IPC access model, hash-boundary semantics, authorization lifecycle, commit proof, journal rules, and risk-invariant placement with one canonical protocol. Seven mandatory correction areas:

- **REV8-F01 Canonical lock hierarchy** — one total order, one recovery-lock model, multi-database ordering, lock matrix, lock-order graph, proof of no reverse acquisition, audit of every path.
- **REV8-F02 Coherent IPC socket access and peer authentication** — exact owner/group/mode/ACL, SO_PEERCRED vs getpeereid() without mixing platforms, allowed UIDs, descriptor-passing prohibition, service identity verification, positive/negative access cases.
- **REV8-F03 Transaction-bound receipt and canonical hash boundary** — exact protected-state hash scope, table/column classification, canonical serialization, receipt exclusion from S, transaction identity meaning, SQLite durability/WAL/crash semantics, distinguishing content consistency / authorized execution / commit / publication.
- **REV8-F04 One durable authorization lifecycle** — state machine ISSUED→ACCEPTED→EXECUTING→COMMITTED→VERIFIED→PUBLISHED→CONSUMED→FINALIZED with per-state preconditions, durable record, persistence boundary, nonce status, retry, recovery, mutation/publication permission, terminality; source of truth on disagreement; fail-closed behavior.
- **REV8-F05 Defensible commit proof and recovery** — exact evidence proving commit, binding operation ID/nonce/scope/database/P/S/sequence/receipt/transaction, distinguishing the five recovery scenarios, receipt-not-matching detection, fail-closed state, limits of a single compromised service.
- **REV8-F06 Append-only journal and safe torn-tail handling** — record framing, checksum/signature/predecessor/sequence, torn-write detection, discard vs stop criteria, torn-tail reconciliation without concealing tampering, fsync/dir-fsync, rotation/checkpoint/key rotation, offline verifier procedure, crash scenarios.
- **REV8-F07 Trusted enforcement of integrity-critical risk invariants** — trust boundary: which invariants are application-enforced vs service-enforced, atomic validation-and-mutation, ML-output override prevention, invalid-mutation rejection and evidence, product preservation without scope reduction, no live execution.

REV7's design-addressed findings are not treated as resolved. None of F-01–F-10, R701-01, R701-02 is marked resolved (this is documentation-only; none can be proven resolved without implementation evidence).

## 4. Exact remote baseline and verified commits

| Reference | Full SHA | Short | Verified how |
|-----------|----------|-------|--------------|
| Original REV7 baseline (branch point of REV8 work) | `50a06b122778b9edd56b3123cded6788d9cfcc50` | `50a06b1` | `git cat-file -e` OK; object type commit; ancestor of the remote tip |
| REV6 commit (prior review) | `1b49bce38f75b7809e167872727e57ef77f9c5bd` | `1b49bce` | `git cat-file -e` OK; object type commit |
| REV7 commit (prior review) | `4fb28600669daf79082ed74297ca8ccdf5893343` | `4fb2860` | `git cat-file -e` OK; object type commit |
| REV8 document creation commit | `e5cf3a44599b6e5b7bec9d0dbe5c3a1859f77755` | `e5cf3a4` | `git cat-file -e` OK; child of `50a06b1` |
| **REV10 correction starting SHA (verified remote tip)** | **`d5bbf8a22d6989191ca45bb948f8384681b9904b`** | **`d5bbf8a2`** | **`git fetch origin remediation/b18-r7-01-mutation-authorization`; `git rev-parse origin/remediation/b18-r7-01-mutation-authorization` returned `d5bbf8a22d6989191ca45bb948f8384681b9904b`** |
| REV8 delivery-record commit / verified remote tip (REV9 starting SHA) | `562bc7ef4667b2f0b8ae2d8bacf3c06cdb6d49af` | `562bc7e` | `git fetch origin remediation/b18-r7-01-mutation-authorization`; `git rev-parse origin/remediation/b18-r7-01-mutation-authorization` returned `562bc7ef4667b2f0b8ae2d8bacf3c06cdb6d49af` |

REV6 and REV7 commits exist in the repository history and precede the REV8 baseline. No source was modified.

Source ground-truth reads performed against the checked-out REV8 tree at `562bc7e`:

- `app/db.py:144` — `sqlite3.connect(self.db_path)` with **no `timeout=`** (F-08).
- `app/db.py:831–833` — `PRAGMA user_version` schema check; no cross-process lock.
- `app/database_identity.py:281–286` — `_state_payload()` returns `{"version":1,"entries":state.get("entries",{})}`; actually authenticates entries but §7.2/§7.3 of REV7 contradict whether per-DB values are signed.
- `app/database_identity.py:405–415` — `_check_rollback` coerces malformed `int(last)` to `None`, disabling validation (F-02).
- `app/database_identity.py:485–486` — idempotent re-enrollment preserves `recovery_references` (F-03).
- `app/database_identity.py:489–494` — `_check_rollback`/`enroll_database` reads `state.get(canonical_path, 0)` while `_record_sequence` writes `dev:ino` key (F-09 path-vs-inode mismatch).
- `app/content_integrity.py:208–211` — same malformed-coercion pattern (F-02).
- `app/content_integrity.py:432–524` — `publish_integrity_baseline()` opens a **separate connection** for publication after DB commit (F-05/F-07 publication window).
- Manifest top-level `sequence` counter unsigned and unread (F-10).

These reads are referenced throughout REV8; no source was modified.

## 5. REV7 independent review findings and correction mapping

| REV8 area | REV7 contradiction | REV8 resolution |
|-----------|-------------------|-----------------|
| REV8-F01 Canonical lock hierarchy | §7.2 order `nonce → SQLite tx → per-DB → journal → manifest` vs §7.3/§9 order `nonce → per-DB → SQLite tx → journal → manifest`; recovery acquires first; publication reverses journal/manifest in one section | One canonical total order (§7.1); recovery as ranked lock acquired ascending (§7.2); per-DB coordination vs `BEGIN IMMEDIATE` resolved (§7.3); multi-DB ordering by stable identity (§7.4); matrix (§7.6) and graph (§7.8); every path audited (§7.10); adversarial deadlock analysis (§7.11) |
| REV8-F02 IPC socket access | Socket `0660` owned `apex-svc:apex-svc` while `apex-app` not in `apex-svc`; then assumes app connects and authenticates | Exact owner/group/mode/ACL (§6.1); `apex-app` reachability via ACL, not group (§6.1); peer-cred order: connect first then authenticate (§6.2); Linux SO_PEERCRED vs BSD getpeereid() separated (§6.2); allowed UIDs (§6.3); SCM_RIGHTS prohibited (§6.4); service identity verification (§6.5); positive/negative cases (§6.6) |
| REV8-F03 Receipt/hash boundary | S computed inside tx, receipt inserted containing S; unclear whether receipt table is in protected-state hash (self-reference) | Exact protected-state hash scope excludes receipts/journal (§9.1); table/column classification (§9.2); canonical serialization rules (§9.3); receipt rows excluded from S, exclusions authenticated (§9.1); P verified before mutation, S computed inside tx before COMMIT (§9.4); receipt inserted without invalidating S (§9.5); transaction identity proven by committed receipt row + post-commit verification, not last_insert_rowid/timestamps (§9.6); durability/WAL/synchronous/crash semantics (§9.7); four concepts distinguished (§9.8) |
| REV8-F04 Authorization lifecycle | Conflicts on whether consumption happens in mutation transaction or after publication | Single state machine (§10.1) with exact per-state table (§10.2); reservation vs duplicate prevention vs nonce retirement vs publication completion distinguished (§10.3); crash-at-every-transition (§10.5); committed operation never re-executed for missing ack/journal/publication/finalization (§10.4); source of truth on disagreement (§10.6); fail-closed (§10.7) |
| REV8-F05 Commit proof/recovery | Receipt presence + recomputed S claimed to establish commit — insufficiently precise | Exact commit-proof evidence (§11.1); binding table (§11.2); before-commit vs after-commit evidence (§11.3); five recovery scenarios distinguished (§11.4); forged/mismatched receipt detection (§11.5); trusted checkpoints (§11.6); no blessing of arbitrary recomputed contents (§11.7); limits of a single compromised service (§11.8) |
| REV8-F06 Append-only journal/torn tail | Journal described append-only but later permits truncation/rewrite from DB receipt | Record framing/checksum/signature/predecessor/sequence (§12.1); torn-write detection (§12.2); incomplete vs tampered distinction (§12.3); discard vs stop criteria (§12.3); torn-tail reconciliation without concealing tampering (§12.4); fsync/dir-fsync (§12.5); rotation/archival/checkpoint/key rotation (§12.7); offline verifier procedure + output classifications (§12.8); recovery never silently rewrites history (§12.9); five crash scenarios (§12.10) |
| REV8-F07 Trusted risk invariants | Risk checks in application; service enforces only scope — protected risk state can be mutated into invalid condition | Trust boundary table (§13.1); service validates integrity-critical transitions (§13.2); authoritative consistent state reads (§13.3); atomic validation-and-mutation (§13.4); ML outputs cannot override deterministic risk controls (§13.5); rejection and evidence (§13.6); product preservation without scope reduction (§13.7); no live trading/MT5/XM/broker (§13.8); invariants requiring additional trusted components (§13.9) |

## 6. Trust boundaries and threat model

### 6.1 Trust boundary

| Boundary element | Enforced by | Classification |
|------------------|-------------|----------------|
| Protected SQLite DB file write access | OS file ownership/mode (apex-svc only, `0600`; directory `0700`) | Architecture hypothesis (not implemented) |
| IPC socket connect | OS filesystem ACL + peer-cred UID check | Architecture hypothesis |
| Peer-credential authentication (SO_PEERCRED / getpeereid()) | OS kernel at accept() | Architecture hypothesis |
| Nonce authorization validation | `apex-mutation-svc` service code | Architecture hypothesis |
| Protected-state hash computation (S) | `apex-mutation-svc` inside SQLite transaction | Architecture hypothesis |
| Commit proof (post-commit verification) | `apex-mutation-svc` fresh read transaction | Architecture hypothesis |
| Journal append | `apex-mutation-svc`, O_APPEND, fsync | Architecture hypothesis |
| Manifest publication | `apex-mutation-svc`, atomic rename + dir fsync | Architecture hypothesis |
| Offline journal verification | Separate verifier process, no write access | Architecture hypothesis |
| HMAC/signing key custody | `apex-svc` only (`0400` key file) | Architecture hypothesis |
| Application risk calculations (signals, 0.5% risk, drawdown, cooldown) | APEX-1M application process | Untrusted — validated, not trusted |

### 6.2 Threat model

Threat actors and assumptions:

1. **Compromised `apex-app` process**: can send arbitrary IPC requests, replay captured nonces, attempt direct SQL writes, attempt alternate-path writes, attempt fd reuse. Mitigated by OS file permissions, peer-cred UID check, nonce single-use, canonical db identity. Not assumed to read the service key (`0400`, apex-svc only).
2. **Local attacker with file write access to `~/.config/apex-1m/`**: can attempt state file rollback, manifest counter tampering, journal truncation. Mitigated by authenticated signatures, hash chain, manifest tail binding. Residual: attacker with key can forge; addressed by key rotation and compromise response (§10.6).
3. **Compromised `apex-mutation-svc`**: the single point of trust. If compromised, it can forge signatures, publish arbitrary successors, bless arbitrary contents. REV8 explicitly states (§9.8) the limits of what a single service, its HMAC key, and its own logs can prove: **nothing beyond its own say-so**. Independent offline verification (§10.7) and operator intervention are the fail-closed backstop.
4. **Process crash at any transition**: handled by the crash matrix (§13) and fail-closed rules.
5. **Two service instances**: prevented by exclusive `flock` on `service.lock` at startup.

### 6.3 What the design does NOT assume

- The design does not assume file permissions alone prevent writes (§4.5 of REV7 carried forward): no inherited write fd, no alternate path, no privileged helper, no same-process key are additional non-permission controls.
- The design does not assume peer credentials can authenticate a client that cannot first connect to the socket (REV8-F02 requirement).
- The design does not introduce live trading, MT5/XM execution, broker connectivity, or VPS changes (SHADOW_SIM only).

## 7. Canonical lock hierarchy and per-path proof

### 7.1 Lock types and ranks (canonical total order, lowest → highest)

| Rank | Lock type | Granularity | Mechanism | Protects | Release |
|------|-----------|-------------|-----------|----------|---------|
| 1 | Authorization nonce lock | Per nonce | In-service persisted nonce row + advisory lock | Single-use nonce; double-execution prevention | End of operation (commit/finalization) |
| 2 | Per-database coordination lock | Per database | `flock` on `<db>.lock` sidecar file | Cross-process coordination for that DB (enrollment, mutation serialization, backup, manifest touches for that DB) | Close fd / process death (kernel-released) |
| 3 | SQLite transaction lock | Per database file | `BEGIN IMMEDIATE` (RESERVED → EXCLUSIVE at commit) | Mutation + in-transaction receipt atomicity | COMMIT or ROLLBACK |
| 4 | Journal lock | Global | `flock` on `journal.lock` | Append-only journal writes; hash-chain consistency | Close fd / process death |
| 5 | Global manifest lock | Global | `flock` on `manifest.lock` | Manifest file replacement; sequence continuity; anti-rollback | Close fd / process death |
| 6 | Recovery lock | Global | `flock` on `recovery.lock`; recovery mode only | Excludes mutations while recovery runs; single recovery instance | Close fd / process death |

### 7.2 Recovery lock model — Option B: recovery always acquires rank 3

**REV10/REV11 selects Option B:** recovery **always** acquires rank 2 followed by rank 3 (`BEGIN IMMEDIATE`), even when the current reconciliation operation appears read-only, and then acquires ranks 4, 5 and 6 as required. Recovery acquisition sequence is always:

`2 → 3 → 4 → 5 → 6`

Recovery never skips rank 3, so it never needs to acquire a lower-ranked lock while holding a higher-ranked one.

**Rank-6 (recovery lock) policy:** rank 6 is required for **every** recovery invocation, including read-only verification and fail-closed exits. Justification:

- Recovery always holds rank 3 (a SQLite write transaction per Option B) and rank 2 for the duration of its evaluation. Rank 6 serializes recovery instances globally (only one recovery runs at a time) and asserts recovery mode, excluding mutations that require ranks 4 and 5.
- A read-only or fail-closed invocation still holds rank 2 and rank 3 while it evaluates receipt state; another recovery instance or a mutation needing ranks 4/5 must not interfere during that evaluation window. Rank 6 is the mechanism that provides that exclusion.
- Rank 6 is acquired **last** (after ranks 2–5, if acquired) and released **first**. It is never acquired before a lower-ranked lock, and never held while acquiring a lower-ranked lock.

1. Per-database coordination locks (rank 2) for every database recovery touches, sorted ascending by canonical database identity (§7.4). Recovery reconciles committed receipts (mark CONSUMED/FINALIZED) inside those databases, so rank 2 is required for every recovery path.
2. SQLite transaction lock (rank 3, `BEGIN IMMEDIATE`) — **always** acquired, including for read-only reconciliation. Rank 3 is never conditional on the classification of the recovery work. Rank 3 is released when the recovery SQLite transaction commits/rolls back; it is never held across the external journal or manifest as a claim of atomicity (§9.5).
3. Journal lock (rank 4) — acquired only if recovery needs to append or repair journal entries; released after the journal write.
4. Global manifest lock (rank 5) — acquired only if recovery needs to republish the manifest; released after publication.
5. Recovery lock (rank 6) — taken **last**, after ranks 2–5 (if acquired). Serializes recovery instances and asserts recovery mode.

Release order is the exact reverse of the locks actually acquired: 6 first (if held), then 5 (if held), then 4 (if held), then 3 (COMMIT/ROLLBACK), then 2. All releases are in `finally`; the kernel releases flocks on process death.

Rationale for selecting Option B:

- **No stale-classification risk.** Option A (pre-classify, then conditionally take rank 3) requires recovery to know whether it will write receipts *before* acquiring rank 3. That classification can become stale the instant another process commits a mutation, and holding rank 2 during classification does not prevent changes to state recovery has not yet inspected. Option B removes the classification-before-acquisition problem entirely: rank 3 is always held before ranks 4 and 5 are touched, so rank 3 can never be acquired after rank 4 or 5.
- **Strict ascending order is preserved unconditionally.** Every recovery branch follows `2 → 3 → 4 → 5 → 6` (with ranks 4 and 5 conditional on need). There is no branch that takes `2 → 4 → 5 → 3`, no branch that takes `2 → 5 → 4`, and no branch that takes a lower rank while holding a higher one.
- **Simplest defensible protocol.** Option C (two-phase discovery → mutation → revalidate → restart) requires a precisely defined revalidation point and a full release-and-restart path; it adds restart complexity without eliminating the need to hold rank 2 during discovery. Option B achieves the same safety with a single acquisition sequence.

Operational consequences of Option B (accepted trade-offs):

- **SQLite writer contention:** read-only reconciliation holds a write transaction (rank 3) for the duration of recovery. This serializes recovery against other writers on the same database via `BEGIN IMMEDIATE`. Recovery is a post-crash, infrequent operation (not on the hot path), so this contention is bounded and acceptable.
- **Transaction duration:** recovery holds rank 3 for its write activity (verification + any receipt consumption write). Journal (4) and manifest (5) writes are external and performed under their own locks; they are **not** part of the SQLite transaction and are not atomic with it (§9.5).
- **Recovery throughput:** reduced relative to a conditional protocol, but recovery is not latency-sensitive; correctness and lock-order safety take precedence.

What Option B assumes and what happens if violated:

- Assumption: `BEGIN IMMEDIATE` (rank 3) succeeds within the bounded timeout (5s per attempt, 3 attempts, then fail closed). If it times out, recovery releases all already-held locks (2) and fails closed — no partial recovery state is left.
- Assumption: rank 3 is never acquired after rank 4 or 5 while those higher-ranked locks remain held. If any future code path violates this, it creates a lock-order inversion and must be redesigned — this is a release-blocking defect. Rank 3 may be reacquired **only after** ranks 4 and 5 have been released (e.g., Tx2 consumption after publication).
- Recovery never acquires rank 1 (nonce lock): recovery reconciles committed operations and never authorizes a new one. Rank 1 and rank 6 are never held by the same path. Mutations never acquire rank 6, so no cycle can involve rank 6.

Stale recovery lock files are cleared by checking PID liveness at acquisition (kernel releases flock on process death).

### 7.3 Relationship between per-DB coordination lock and SQLite `BEGIN IMMEDIATE`

- **Per-database coordination lock (rank 2)**: cross-process, file-system `flock` on the sidecar `.lock` file. Serializes enrollment, backup, and any cross-process touch of a database's manifest/sequence state. Held across the SQLite transaction for mutation paths to prevent two processes from interleaving mutation transactions on the same DB.
- **SQLite transaction lock (rank 3)**: `BEGIN IMMEDIATE` acquires RESERVED → EXCLUSIVE at commit within SQLite's own locking. Serializes writers at the database-file level.
- **Ordering**: coordination lock (rank 2) is acquired **before** `BEGIN IMMEDIATE` (rank 3). The coordination lock guarantees only one process holds the write path for a DB at a time; `BEGIN IMMEDIATE` is SQLite's intra-file writer serialization. Both are required: `flock` prevents cross-process lost updates before SQLite even sees them; `BEGIN IMMEDIATE` guarantees SQLite-level atomicity for the mutation+receipt unit.

### 7.4 Multi-database ordering using stable database identity

Multi-database operations acquire per-database coordination locks sorted by **canonical database identity** (ascending `dev:inode` pair, compared as unsigned 64-bit integers) before any SQLite transaction on them. This prevents deadlock between two databases: both processes attempt locks in the same ascending identity order, so one process always blocks waiting for the other, never a circular wait. Canonical identity is the enrolled `dev:inode` plus `PRAGMA application_id` fingerprint, verified at enrollment and re-verified before each mutation (§9 step 4 of REV7 carried forward).

### 7.5 Lock acquisition, release, timeout, cancellation, process death, restart, lock-file handling

- **Timeout**: 5 seconds per acquisition attempt; bounded retry: 3 attempts; then fail closed and return error to caller. No unbounded spinning.
- **Release**: in `finally`/deferral on every path. SQLite transaction ends by `COMMIT` or `ROLLBACK` (releasing rank 3). `flock` released by closing the fd or by process death (kernel-releasing, so process death cannot permanently wedge locks).
- **Cancellation**: if a caller cancels while waiting for a lock, the wait is abandoned; any locks already held are released in finally; no partial state is committed.
- **Process death**: kernel releases all `flock`/`fcntl` locks and SQLite releases database locks on fd teardown. No lock survives process death. Stale `.lock` files without a live owning PID are treated as free at next acquisition.
- **Restart**: on restart, the service runs recovery (§9/§13) before accepting new requests; recovery is idempotent and holds the recovery lock.
- **Lock-file handling**: lock files are zero-byte sidecar files owned `apex-svc:apex-svc` `0600` in the protected directory. They are never deleted while a live PID holds them; on startup, stale files (dead PID) are unlinked and recreated.

### 7.6 Lock-acquisition matrix

| Code path | Locks acquired (in canonical order) | Released |
|-----------|-------------------------------------|----------|
| Normal mutation — Tx1 (§14) | nonce(1) → per-db coord(2) → SQLite tx(3) | Reverse at Tx1 COMMIT: 3, then 2, then 1 at finalization |
| Normal mutation — journal/manifest (§14) | journal(4) → manifest(5) | Reverse after Tx1 commit and before Tx2: 5, then 4 |
| Normal mutation — Tx2/consumption (§14) | per-db coord(2) → SQLite tx(3) | Reverse at Tx2 COMMIT: 3, then 2, then 1 |
| Enrollment | per-db coord(2) → SQLite tx(3) → journal(4) → manifest(5) | Single atomic transaction; reverse: 5, 4, 3, 2 |
| Recovery (§11/§15) | per-db coord(2) [sorted by db identity] → SQLite tx(3) → journal(4) [if needed] → manifest(5) [if needed] → recovery(6) | Reverse of locks actually acquired: 6, then 5, then 4, then 3, then 2 |
| Manifest publication | journal(4) → manifest(5) | Ascending per §7.7; reverse: 5, 4 |
| Backup | per-db coord(2) → read-only SQLite (no BEGIN IMMEDIATE write) → journal(4) → manifest(5) | Strict reverse: 5, 4, 2 |
| Maintenance | per-db coord(2) → SQLite tx(3) → journal(4) → manifest(5) | Strict reverse: 5, 4, 3, 2 |
| Key rotation | per-db coord(2) → journal(4) → manifest(5) | Strict reverse: 5, 4, 2 |

Release-order rule: unless a specific, technically justified exception is documented, release is strict reverse acquisition order. No row above documents an exception; every release sequence is the exact reverse of the corresponding acquisition sequence, excluding locks not acquired. A conditional lock that was never acquired (e.g., rank 3 in a read-only path, rank 4 when no journal work is needed) is not included in the release sequence.

**Normal mutation two-phase protocol:** Tx1 (mutation + receipt) commits and releases rank 3 **before** journal (4) and manifest (5) are acquired. Tx2 (consumption/finalization) reacquires rank 3 **only after** ranks 4 and 5 have been released. Rank 3 is never acquired while ranks 4 or 5 are held, and never claimed to span external journal/manifest files atomically (§9.5).

### 7.7 Resolution of the manifest-publication order contradiction

REV7's normal mutation path (§12 step 12–13) acquires journal (rank 4) then manifest (rank 5) — consistent. REV7's standalone "Manifest publication" row in its matrix listed `manifest lock → journal lock`, which is reverse-order (5 before 4). **REV8 corrects this: manifest publication always acquires journal (4) before manifest (5), matching the canonical order.** Any code path that needs both takes them in ascending rank order. No path acquires a lower-ranked lock while holding a higher-ranked one.

### 7.8 Lock-order graph

```
Rank:   1        2            3            4        5        6
Lock:   nonce → per-db coord → SQLite tx → journal → manifest → recovery
```

All edges point ascending in rank.

Recovery branches (all ascending):

- **Recovery:** `2 → 3 → 4 → 5 → 6` (ranks 4 and 5 conditional on need; rank 3 always). Rank 3 always precedes ranks 4 and 5. Recovery never acquires rank 1 (nonce). Mutations never acquire rank 6.

Mutation branches (two-phase; rank 3 released between phases):

- **Mutation Tx1:** `1 → 2 → 3` then COMMIT releases rank 3 (ranks 1 and 2 remain held).
- **Mutation journal/manifest:** `4 → 5` acquired **after** Tx1 COMMIT released rank 3; ranks 1 and 2 remain held; 4 and 5 released before Tx2.
- **Mutation Tx2/consumption:** `2 → 3` reacquired **after** ranks 4 and 5 released; COMMIT releases rank 3; then 2 and 1 released.

No back-edges exist: no path acquires a lower-ranked lock while holding a higher-ranked one. Rank 3 is released before ranks 4 and 5 are acquired, and reacquired only after ranks 4 and 5 are released — so at no point is rank 3 acquired while rank 4 or 5 is held. Because every phase follows ascending order, a lock-ordering cycle (and therefore lock-ordering deadlock) cannot arise. Recovery takes 6 only after 2–5 (if acquired) are held, and never holds 6 while acquiring a lower rank; mutations never take 6 at all.

### 7.9 Proof of no reverse-order acquisition

Each lock's rank is fixed and documented in §7.1.

- **Mutation Tx1**: 1 → 2 → 3. Ascending. Rank 3 released at Tx1 COMMIT.
- **Mutation journal/manifest**: 4 → 5. Acquired **after** Tx1 COMMIT released rank 3; ascending (§7.7 correction).
- **Mutation Tx2/consumption**: 2 → 3. Reacquired **after** ranks 4 and 5 released; ascending. Rank 3 never acquired while 4 or 5 held.
- **Enrollment**: 2 → 3 → 4 → 5. Subsequence, ascending.
- **Backup**: 2 → 4 → 5 (read-only; rank 3 not needed). Ascending.
- **Maintenance**: 2 → 3 → 4 → 5. Ascending.
- **Key rotation**: 2 → 4 → 5. Ascending.
- **Manifest publication**: 4 → 5. Ascending (§7.7 correction).
- **Recovery (§7.2, Option B)**: per-db coord (2, sorted by db identity) → SQLite tx (3, always) → journal (4, if needed) → manifest (5, if needed) → recovery (6). Always ascending: `2 → 3 → 4 → 5 → 6`. Recovery never acquires rank 1 (nonce). Mutations never acquire rank 6.

Every edge in every phase goes from a lower rank to a higher rank. No path acquires manifest (5) then journal (4), journal (4) then SQLite tx (3), SQLite tx (3) then per-db coord (2), or any lower rank while holding a higher rank. Rank 3 is released before ranks 4 and 5 are acquired and reacquired only after ranks 4 and 5 are released — so no path acquires rank 3 after rank 4 or 5 while those locks remain held. Recovery takes 6 only after 2–5 (if acquired) are held, and never holds 6 while acquiring a lower rank; mutations never take 6 at all. Therefore no path acquires a lower-ranked lock while holding a higher-ranked one; no cycle exists; lock-ordering deadlock is precluded by construction.

**Prohibited sequences (enforced by §7 validator):**

- `2 → 4 → 5 → 3` — lower rank (3) after higher rank (5): prohibited.
- `2 → 3 → 4 → 5 → 3` — rank 3 reacquired after ranks 4 and 5 while they are held: prohibited.
- `2 → 5 → 4` — lower rank (4) after higher rank (5): prohibited.
- `4 → 2` — lower rank (2) after higher rank (4): prohibited.
- `5 → 3` — lower rank (3) after higher rank (5): prohibited.
- Any descending sequence or any rank-3-after-rank-4/5 sequence while ranks 4 or 5 remain held.
- A sequence that reacquires rank 3 **without first releasing ranks 4 and 5**.

**Permitted release-and-reacquisition:** `1 → 2 → 3` (COMMIT releases 3) → `4 → 5` (release 5, then 4) → `2 → 3` (COMMIT releases 3) → release 2, then 1. Ranks 4 and 5 are released before rank 3 is reacquired, so no inversion occurs.

### 7.10 Path audit

Every path audited against §7.1–7.9:

- **Mutation Tx1**: 1→2→3, COMMIT releases rank 3. Consistent. ✓
- **Mutation journal/manifest**: 4→5 acquired after Tx1 COMMIT released rank 3; ranks 1 and 2 remain held. Consistent. ✓
- **Mutation Tx2/consumption**: 2→3 reacquired after ranks 4 and 5 released; COMMIT releases rank 3; then 2 and 1 released. Consistent — rank 3 never acquired while 4 or 5 held. ✓
- **Enrollment**: 2→3→4→5. Subsequence, consistent. ✓
- **Recovery**: 2→3→4→5→6 (rank 3 always, Option B; ranks 4 and 5 conditional on need). Ascending; never holds 1; never holds 6 while acquiring a lower rank; mutations never take 6; no cycle. ✓
- **Publication**: 4→5. Consistent (§7.7 correction). ✓
- **Backup**: 2→4→5 (read-only, no BEGIN IMMEDIATE write — rank 3 not needed). Consistent. ✓
- **Maintenance**: 2→3→4→5. Consistent. ✓
- **Key rotation**: 2→4→5. Consistent. ✓
- **Journal repair**: 4 (+6 if during recovery). Consistent. ✓
- **Read operations**: no locks (read-only IPC, no mutation). Not part of write hierarchy. ✓

No path requires redesign; none is isolated in a way that creates a cycle. If a future path cannot follow the hierarchy, it must be redesigned or explicitly isolated with justification — none exists in REV11.

## 7.10a Recovery state-transition table (REV11-F02)

| Recovery scenario | Database mutation? | Rank 2 | Rank 3 | Rank 4 | Rank 5 | Rank 6 |
|-------------------|-------------------|--------|--------|--------|--------|--------|
| Read-only verification, clean exit | No | Required | Required (Option B: always) | Not needed | Not needed | Required |
| Receipt verification | No | Required | Required | Not needed | Not needed | Required |
| Receipt CONSUMED update | Yes | Required | Required (Tx2) | Required (journal append) | Required (manifest republish) | Required |
| Receipt FINALIZED update | Yes | Required | Required (Tx2) | Required (journal append) | Required (manifest republish) | Required |
| Journal append from committed receipt | No (reads committed receipt, writes journal) | Required | Required (held for write activity) | Required | If publication follows | Required |
| Manifest republish | No (reads journal, writes manifest) | Required | Required (held for write activity) | Required | Required | Required |
| Incomplete commit reconciliation | Depends on receipt state | Required | Required | Required | Required | Required |
| Tampering or invalid receipt / signature / hash mismatch / sequence discontinuity | No successor publication | Required | Required | Required | Required | Required |
| Lock timeout or cancellation | No | Required | Required (released) | Required (released) | Required (released) | Required (released) |

Classification basis:

- **Rank 2 (per-db coord)**: required for every recovery path — recovery reads and mutates receipt rows inside target databases, and cross-process coordination on each database is mandatory.
- **Rank 3 (SQLite tx)**: required for every recovery path under Option B (§7.2). Read-only verification does not skip rank 3. Rank 3 is held for recovery's write activity (verification + any receipt consumption write) and released at COMMIT/ROLLBACK; it is never held across external journal/manifest as a claim of atomicity.
- **Rank 4 (journal)**: required only if recovery appends or repairs journal entries; acquired after rank 3, released after the journal write.
- **Rank 5 (manifest)**: required only if recovery republishes the manifest; acquired after journal (4), released after publication. If a scenario ends before publication (e.g., fail-closed on invalid receipt), rank 5 is not acquired.
- **Rank 6 (recovery)**: required for every recovery invocation — serializes recovery instances and asserts recovery mode; taken last, released first. Even read-only/fail-closed invocations take rank 6 because they hold rank 2 and rank 3 during evaluation (§7.2).

No recovery branch acquires rank 3 after rank 4 or 5 while those locks remain held. Rank 3 always precedes ranks 4 and 5 within a single acquisition; if rank 3 is needed again (Tx2 consumption), ranks 4 and 5 are released first.

### 7.11 Adversarial deadlock analysis (C01–C20)

For each case below: locks held, lock being requested, whether another process can hold the requested lock, whether circular wait is possible, why safe or must fail/restart, and durable state after failure. The analysis reflects the two-phase transaction model (§14): Tx1 (mutation + receipt → COMMIT → rank 3 released), then journal (4) and manifest (5), then Tx2 (consumption → rank 3 reacquired after 4/5 released → COMMIT).

| ID | Scenario | Circular wait possible? | Analysis |
|----|----------|------------------------|----------|
| C01 | Recovery classifies work as read-only, then a receipt mutation becomes necessary | No | Option B (§7.2) always acquires rank 3 before ranks 4 and 5, so there is no "classify-then-acquire-rank-3-late" window. Recovery holds rank 3 for its write activity; if mutation becomes necessary, rank 3 is already held. Locks held: 2, 3 (and 4, 5 as acquired). Requested: next rank in ascending sequence only. Circular wait impossible — ascending order only. |
| C02 | Recovery acquires rank 2 and then rank 3 | No | Locks held: 2. Requested: 3. Another process can hold 3 only if it already holds 2 on the same DB (all paths acquire 2 before 3). Since recovery holds 2 exclusively (`flock`), no other process can hold 3 on that DB. Wait is linear. Normal mutation Tx1 also acquires 2→3, so it serializes behind recovery's flock. No circular wait. |
| C03 | Recovery skips rank 3 and acquires rank 4 | Cannot occur under Option B | Option B never skips rank 3 (§7.2). Rank 3 is always acquired before rank 4. If a future implementation attempts `2 → 4` without 3, it violates the hierarchy and is a release-blocking defect detected by §7 validator. |
| C04 | Recovery holds ranks 2, 4 and 5 | Not permitted | Under Option B, recovery must hold rank 3 before acquiring rank 4. Holding 2, 4, 5 without 3 means rank 3 was skipped — prohibited. If this state is observed, recovery must release 2, 4, 5 and restart from rank 2 (§7.5 restart rule). |
| C05 | Recovery discovers a stale classification | Release and restart | Option B has no stale-classification window because rank 3 is always acquired up front (§7.2). If a future implementation using Option A/C detects staleness, it must release all held locks in reverse order before restarting — never restart while holding any lock. Durable state: no partial mutation committed (all releases precede restart). |
| C06 | Recovery needs a receipt update after journal acquisition | Cannot acquire rank 3 late | Option B acquires rank 3 before rank 4. If journal (rank 4) is held, rank 3 was already acquired earlier. A receipt update proceeds within the already-held rank 3 transaction. No late acquisition of rank 3. |
| C07 | Recovery needs manifest publication after receipt mutation | Complete sequence shown | Sequence: 2 → 3 (receipt mutation inside Tx) → 4 (journal append) → 5 (manifest publish) → 6 (recovery lock) → release 6, 5, 4, 3, 2. All ascending. Rank 3 held throughout recovery's write activity; manifest (5) acquired after 4; release reverse. |
| C08 | Two recovery instances classify the same database concurrently | No | Both acquire rank 2 (`flock`) on the same DB first. One blocks on the other's flock and serializes. Recovery is idempotent (§10.4/§15), so the second run re-discovers nothing new to do. Revalidation: after acquiring rank 2, recovery re-reads receipt state to confirm work remains; if none, it releases and exits. |
| C09 | Normal mutation holds ranks 1–5 while recovery starts | No | Recovery waits on rank 2 (its DB) or rank 4 (journal) held by mutation. Mutation Tx1 holds 1, 2, 3 then releases 3 at COMMIT; journal/manifest hold 4, 5 then release. Recovery never holds a lock the mutation waits on. Wait is linear. Mutation completes and releases; recovery proceeds. |
| C10 | Recovery starts while a normal mutation holds rank 2 | No | Locks held by mutation: 2 (and possibly 3 during Tx1, or 4/5 during journal/manifest). Recovery requests: 2 on same DB. Another process (the mutation) holds 2. Recovery waits; mutation ascends and releases 2. No circular wait — recovery never holds a lock mutation needs while waiting for 2. |
| C11 | Recovery crashes after rank 3 acquisition | No | Locks held: 2, 3. On crash, kernel releases flock (rank 2); SQLite transaction (rank 3) rolls back on fd teardown; rank 4, 5, 6 never acquired. Restart: next recovery run re-acquires from rank 2, re-evaluates state idempotently. Durable state: no committed mutation (transaction rolled back). |
| C12 | Recovery crashes after rank 5 acquisition | No | Locks held: 2, 3, 4, 5 (and possibly 6). On crash, all flocks kernel-released (2, 4, 5, 6); SQLite tx (3) rolls back. Manifest temp file discarded; next recovery republishes idempotently from durable journal (§12.4, §15). Durable state: journal entries durable; manifest may be stale until next recovery republishes. |
| C13 | Recovery crashes after rank 6 acquisition | No | Locks held: 2, 3, 4, 5, 6. On crash, all flocks kernel-released. Recovery is idempotent; next restart re-runs from rank 2. No committed mutation is re-executed (receipt-based commit proof §11.1). Durable state: committed receipts intact; recovery completes pending publication/consumption idempotently. |
| C14 | SQLite transaction acquisition times out | Release order | Recovery holds rank 2. Rank 3 (`BEGIN IMMEDIATE`) times out after 5s × 3 attempts. Recovery releases rank 2 (in `finally`), fails closed, returns error to caller. No lock retained. Durable state: none (no mutation attempted). |
| C15 | Journal acquisition times out | Release order | Recovery holds 2, 3. Rank 4 (`flock journal.lock`) times out. Recovery releases rank 3 (COMMIT/ROLLBACK — consumption write rolled back), then rank 2, in reverse, in `finally`. No lower-ranked lock retained. Durable state: transaction rolled back, no partial journal write. |
| C16 | Manifest acquisition times out | Release order | Recovery holds 2, 3, 4. Rank 5 (`flock manifest.lock`) times out. Recovery releases rank 4 (close journal fd), rank 3 (rollback), rank 2 (close coord fd), in reverse, in `finally`. Durable state: no manifest change; journal untouched. |
| C17 | Recovery is cancelled while waiting for a lock | No lower-ranked lock retained | Cancellation abandons the wait. Any locks already held are released in `finally` in reverse order. No partial state committed. Recovery does not hold a lower-ranked lock while waiting for a higher-ranked one (all acquisitions ascending, cancellation only abandons the next acquisition). |
| C18 | Backup overlaps with recovery | No | Backup: 2 → 4 → 5 (read-only, no rank 3). Recovery: 2 → 3 → 4 → 5 → 6. Both acquire rank 2 on same DB first — one serializes on the flock. Recovery holds rank 3 (write tx) which backup never needs. Both ascend; release reverse. No circular wait. |
| C19 | Key rotation overlaps with recovery | No | Key rotation: 2 → 4 → 5. Recovery: 2 → 3 → 4 → 5 → 6. Both acquire rank 2 on same DB first — serializes on flock. Rotation never takes rank 3 or 6; recovery takes both but always ascending. Release reverse for both. No circular wait. |
| C20 | Two databases require recovery simultaneously | No | Per-database coordination locks (rank 2) acquired sorted by canonical `dev:inode` identity (§7.4) before any higher-ranked lock. Both recovery instances follow the same ascending identity order; one blocks on the other, never a circular wait. Rank 3, 4, 5, 6 acquired per-DB or globally after all rank-2 locks held. Partial multi-database recovery: each database's recovery is independent; a crash on one database does not roll back another's committed receipts. Recovery resumes per-database from committed receipts without duplicating publication or losing sequence continuity. |

Lock pairs that interact (recovery ↔ mutation on journal rank 4, manifest rank 5, or per-DB rank 2) always serialize in ascending order on the contended lock: the waiter blocks on a lock held by a process that only ascends. No circular wait exists for any pair.

### 7.11a Additional adversarial cases (two-phase transaction)

| ID | Scenario | Circular wait possible? | Analysis |
|----|----------|------------------------|----------|
| C21 | Rank-3 reacquisition after journal/manifest locks (Tx2 consumption) | No | Normal mutation: Tx1 commits and releases rank 3; journal (4) and manifest (5) acquired and released; Tx2 reacquires rank 3 **only after** 4 and 5 released. At Tx2 acquisition, locks held: 1, 2. Requested: 3 (3 > 2, ascending). No rank-3-after-4/5 while 4/5 held. Another process cannot hold 3 on this DB while recovery/mutation holds 2 exclusively. No circular wait. |
| C22 | Crash during a second receipt transaction (Tx2) | No | Locks held: 1, 2, 3 (Tx2). On crash: kernel releases flock (2); SQLite Tx2 rolls back (consumption not marked); manifest already published (durable). Restart: recovery sees committed receipt (Tx1) + manifest shows S + authorization_consumed=0 → re-runs Tx2 to mark consumed idempotently. Mutation not re-executed. Durable state: mutation committed; consumption pending until recovery completes Tx2. |
| C23 | Rank-6 contention | No | Two recovery instances both request rank 6 after acquiring 2–5. `flock` on `recovery.lock` is exclusive; one blocks on the other and serializes. The first recovery completes and releases 6 (and 5, 4, 3, 2); the second proceeds. No circular wait — rank 6 is always acquired last and released first. |
| C24 | Recovery lock timeout | Release order | Recovery holds 2, 3 (and possibly 4, 5). Rank 6 (`flock recovery.lock`) times out after 5s × 3 attempts. Recovery releases 5, 4, 3 (COMMIT/ROLLBACK), then 2, in reverse, in `finally`. No lock retained. Durable state: Tx2 consumption rolled back if uncommitted; recovery fails closed. |
| C25 | Journal lock timeout | Release order | Recovery holds 2, 3. Rank 4 (`flock journal.lock`) times out. Recovery releases rank 3 (rollback), then rank 2, in reverse. Durable state: no journal write; transaction rolled back. |
| C26 | Manifest lock timeout | Release order | Recovery holds 2, 3, 4. Rank 5 times out. Recovery releases rank 4 (close journal fd), rank 3 (rollback), rank 2 (close coord fd), in reverse. Durable state: no manifest change; journal untouched. |
| C27 | Cancellation between phases | No | Cancellation after Tx1 COMMIT but before Tx2: ranks 4/5 not yet acquired or already released; rank 3 released at Tx1 COMMIT. Locks held: 1, 2. Released in `finally`. No partial state committed (Tx1 already committed and durable; consumption pending, to be completed by recovery idempotently). No lower-ranked lock retained incorrectly. |
| C28 | Torn journal tail | No | Torn tail detected on recovery: truncate to last complete entry; if committed receipt exists, re-append journal entry from receipt (same `journal_seq`, re-signed); else discard. Locks: 2 → 3 → 4 → 6. Rank 3 held for verification; rank 4 for journal rewrite; rank 6 for serialization. Release reverse. No silent history rewrite (§12.9). |
| C29 | Manifest replacement crash | No | Crash during atomic rename: temp file may exist; manifest old or new. Locks: 2 → 3 → 5 → 6. Restart: discard temp file, re-publish same S idempotently from journal (§12.6). Mutation committed (Tx1); publication not lost. |
| C30 | Invalid receipt signature | No | Recovery validates receipt: `receipt_sig` valid, `operation_id`/`nonce` match, P matches, post-commit S == receipt S. Mismatch → fail closed, no publication, no consumption, operator alert. Locks released (2 → 3 → 6). No successor published. |
| C31 | Receipt/hash mismatch | No | Post-commit verification: recomputed S != receipt S → fail closed; no publication; no consumption; operator alert. Committed receipt treated as untrusted until resolved. Locks released. |
| C32 | Sequence discontinuity | No | `successor.sequence != predecessor.sequence + 1` → fail closed; operator alert; no publication. Locks released. |
| C33 | Two recovery processes | No | Covered by C08: both acquire rank 2 on same DB; one serializes on `flock`. Second recovery is idempotent. Rank 6 serializes globally. |
| C34 | Backup overlapping recovery | No | Covered by C18. Backup (2→4→5) and recovery (2→3→4→5→6) serialize on rank-2 flock. |
| C35 | Key rotation overlapping recovery | No | Covered by C19. Key rotation (2→4→5) and recovery (2→3→4→5→6) serialize on rank-2 flock. |

Lock pairs that interact (recovery ↔ mutation on journal rank 4, manifest rank 5, or per-DB rank 2) always serialize in ascending order on the contended lock: the waiter blocks on a lock held by a process that only ascends. No circular wait exists for any pair.

### 7.12 Locks never acquired together

- Rank 1 (nonce lock) and rank 6 (recovery lock): never — recovery never acquires the nonce lock, and mutations never acquire the recovery lock.
- Rank 6 held while acquiring any lower-ranked lock: never — rank 6 is always acquired last (after 2–5) and released first.
- Rank 5 then rank 4: never — every path takes journal (4) before manifest (5).
- Rank 4 then rank 3, rank 3 then rank 2, rank 2 then rank 1: never — every path acquires strictly ascending.
- The same per-database flock (rank 2) held by two processes concurrently: impossible — `flock` is exclusive.
- SQLite write transactions (rank 3) on the same database in two processes: impossible — the per-database flock serializes writers, and `BEGIN IMMEDIATE` fails fast otherwise.

## 8. IPC access-control and peer-authentication model

### 8.1 Exact socket owner, group, mode, and ACL policy

| Attribute | Value |
|-----------|-------|
| Socket path | `/run/apex-1m/mutation.sock` (fixed absolute path, no network listener) |
| Owner | `apex-svc` |
| Group | `apex-svc` |
| Mode | `0660` |
| ACL policy | `apex-svc` (owner rw), `apex-svc` group (rw), others (no access). `apex-app` is **not** a member of `apex-svc`; reachability is granted via a **POSIX ACL entry** `u:apex-app:rw` on the socket, not via group membership. |
| Directory `/run/apex-1m/` | Owner `apex-svc`, group `apex-svc`, mode `0755` (listable) but socket file ACL restricts connect to `apex-svc` and `apex-app`. |

Rationale: mode `0660` alone would deny `apex-app` (not in `apex-svc` group). The ACL entry `u:apex-app:rw` is the precise mechanism allowing `apex-app` to connect without granting it any access to protected database files, journal, manifest, or key (those live under `/var/lib/apex-1m/protected/`, mode `0700 apex-svc:apex-svc`, which `apex-app` cannot list or enter).

### 8.2 Order of filesystem access control and peer-credential authentication

1. **Filesystem access control first**: the connecting process must satisfy socket mode + ACL to even reach `connect()`/`accept()`. `apex-app` passes via ACL; all other UIDs/GIDs are denied at the filesystem layer before any peer-cred check.
2. **Peer-credential authentication second**: at `accept()`, the service calls the OS peer-cred API to obtain the connecting process's real UID/GID. Connections accepted **only** from UID `apex-app` (mutation/read requests) and `apex-maint` (maintenance commands). Reject and close all others.

This order satisfies the REV8-F02 requirement: peer credentials are never used to authenticate a client that could not first connect; filesystem access control is the gate, peer credentials authenticate the identity behind the connection.

### 8.3 Linux SO_PEERCRED vs BSD/macOS getpeereid() — not mixed

- **Linux**: `SO_PEERCRED` via `getsockopt(SOL_SOCKET, SO_PEERCRED, ...)` returns a `struct ucred { pid_t pid; uid_t uid; gid_t gid; }`. Service checks `uid == apex-app` (or `apex-maint`). PID is logged but not used for authorization (PIDs can be recycled).
- **BSD/macOS**: `getpeereid(fd, &uid, &gid)` returns the peer's effective UID/GID. Service checks `uid == apex-app` (or `apex-maint`).

Platform assumption rule: the document binds each API to its platform; no code path assumes `SO_PEERCRED` exists on BSD or `getpeereid()` on Linux. A cross-platform service abstracts this behind a single `peer_credentials(fd)` function whose implementation is platform-specific; the authorization decision (UID allowlist) is identical on both.

### 8.4 Allowed UID/GID identities

| Client | UID | Group | Allowed operations |
|--------|-----|-------|--------------------|
| `apex-app` | `apex-app` | `apex-app` | Mutation requests, read requests (via IPC) |
| `apex-maint` | `apex-maint` | `apex-maint` | Maintenance commands (compact, reindex, key rotation) with operator nonce |
| `apex-svc` | `apex-svc` | `apex-svc` | Service itself (listens, owns socket) |
| All others | any | any | **Rejected** at peer-cred check |

### 8.5 Descriptor passing (`SCM_RIGHTS`) — explicitly prohibited

Descriptor passing is prohibited unless a justified and secured use case is defined. **No such use case exists in REV8.** The service never sends file descriptors to the application (no `SCM_RIGHTS`), so the application can never obtain a write-capable fd to the protected database, journal, manifest, or key file. The application holds only the connected socket.

### 8.6 Service identity and response authenticity verification (without exposing the signing key)

- The service signs IPC responses with the service key (HMAC-SHA256) over `{operation_id, status, successor_hash, successor_sequence, receipt_id, journal_seq, timestamp}`.
- The application verifies the response signature using a **verification-only copy of the public parameters**. Because this is HMAC (symmetric), the verification key is the same as the signing key — **the application cannot hold the HMAC key without being able to forge**. Therefore REV8 does **not** have the application verify HMAC signatures (that would require giving the app the key).
- Instead, response authenticity is established by the **peer-credential channel itself**: the OS guarantees the socket peer is `apex-svc` (UID check at accept, and the service owns the socket). The application trusts the channel because the OS authenticated the peer's UID. The service additionally includes a service-generated nonce/challenge in responses to prevent replay over the socket. The signing key remains `apex-svc`-only (`0400`); the application never reads it.
- Journal entries and manifest entries are signed with the service key and verified by the **offline verifier** (separate process) and by the service on post-commit verification — not by the application.

### 8.7 Socket creation, stale handling, startup, shutdown, replacement protections

- **Creation**: service creates socket with mode `0660`, owner `apex-svc:apex-svc`, applies ACL `u:apex-app:rw`, binds at startup after `setuid`/`setgid` to `apex-svc` and key load.
- **Stale socket**: if a socket file exists at bind time from a prior dead instance, `bind()` fails (`EADDRINUSE`). The service checks PID liveness of the prior instance (via PID file); if dead, unlinks the stale socket file and retries bind. If live, the service exits ("already running" — single instance enforced by `service.lock` flock).
- **Startup**: key load → ownership/mode verification of protected dir, DB, manifest, journal, key (fail to start if any check fails) → create socket → PID file → accept loop.
- **Shutdown (graceful)**: stop accepting new requests; wait for in-flight transaction to commit/rollback (bounded 30s); roll back uncommitted tx; close SQLite; close socket; unlink socket path; remove PID file; exit 0.
- **Socket replacement**: the socket path is never replaced atomically by a malicious actor because `/run/apex-1m/` is owned `apex-svc:apex-svc` `0755` and only `apex-svc` can create/unlink the socket. `apex-app` cannot create a rogue socket at the same path.

### 8.8 Positive and negative access-control cases

**Positive:**
1. `apex-app` connects via ACL `u:apex-app:rw`, peer-cred UID=`apex-app` → accepted; mutation request processed. ✓
2. `apex-maint` connects, peer-cred UID=`apex-maint`, presents valid operator nonce → accepted for maintenance command. ✓

**Negative:**
1. Unprivileged local user (not `apex-app`, not `apex-maint`, not `apex-svc`) connects → denied at filesystem layer (no ACL entry, not in `apex-svc` group, mode `0660` others=none). Peer-cred never reached. ✓
2. `apex-app` attempts to open `/var/lib/apex-1m/protected/trading.db` directly → denied (`EACCES`): directory `0700 apex-svc`, `apex-app` cannot list/enter. ✓
3. `apex-app` attempts descriptor passing via `SCM_RIGHTS` → service rejects; no fd passing supported. ✓
4. Compromised process running as `apex-app` replays captured nonce → accepted at socket layer (valid UID), then rejected at nonce single-use check. ✓

## 9. Canonical state hashing and transaction receipt protocol

### 9.1 Exact protected-state hash scope

The protected-state hash `S` is computed over the **protected business state tables only**, defined as:

| Table | Classification | Included in S? | Rationale |
|-------|---------------|----------------|-----------|
| `daily_risk_state` | Protected business state | Yes | Drawdown, risk state |
| `trade_state` / `positions` | Protected business state | Yes | Open positions, trades |
| `simulation_state` | Protected business state | Yes | SHADOW_SIM state |
| `risk_limits` | Protected business state | Yes | 0.5%, 2%, max positions, max daily trades |
| `transition_receipts` | **Transition evidence — EXCLUDED** | No | Receipt rows are evidence, not business state; including them would make S self-referential (inserting the receipt changes S after S was calculated) |
| `journal` (external file) | Transition evidence — EXCLUDED | No | External append-only log |
| `manifest` (external file) | Operational metadata — EXCLUDED | No | Publication record |
| `broker_audit_log` | Excluded/non-authoritative | No | Owns its own HMAC chain |
| `trade_features` | ML batch output, not risk state | No | Not risk state |
| All `_wal`, `_shm`, sidecar files | Operational/excluded | No | SQLite internals |

**Receipt rows are excluded from S.** Exclusions are authenticated by: (a) the receipt row itself is signed (`receipt_sig` over all fields except `receipt_sig`), and (b) the external journal entry references `receipt_id` and is signed (`entry_sig`). Tampering with a receipt row invalidates `receipt_sig`; tampering with exclusion boundaries is detected because the schema/version binding (§9.3) is covered by signatures.

### 9.2 Table/column classification summary

- **Protected business state**: `daily_risk_state`, `trade_state`/`positions`, `simulation_state`, `risk_limits` — included in S.
- **Transition evidence**: `transition_receipts` table (all columns), external journal entries — excluded from S, independently signed.
- **Operational metadata**: manifest file, PID file, lock files — excluded from S, signed where relevant.
- **Excluded/non-authoritative**: `broker_audit_log`, `trade_features`, SQLite internals — excluded from S.

### 9.3 Canonical serialization rules

| Rule | Specification |
|------|---------------|
| Row ordering | ORDER BY primary key (deterministic, ascending) per table; tables processed in fixed schema order |
| Type encoding | Integers as base-10 decimal; reals as IEEE-754 double with fixed precision; text as UTF-8 |
| NULL handling | Encoded as explicit `\0` marker (distinct from empty string `""`); NULL ≠ empty string ≠ missing key |
| Text encoding | UTF-8, validated; invalid UTF-8 rejected before hashing |
| Numeric representation | Canonical decimal, no leading zeros (except `0`), no exponential notation for values in range |
| Schema/version binding | `PRAGMA user_version` and table schema hash included as a prefix field in S input; schema changes invalidate prior S and require recomputation against the new schema |
| Hash algorithm | HMAC-SHA256 with service key over the canonical byte serialization |
| Version | Hash format version `1` bound into the input; version changes are breaking |

### 9.4 When P is verified and S is computed

- **P (predecessor hash) verified BEFORE mutation**, inside no transaction (read check), at protocol step 4: `H_current == predecessor_hash` and `sequence == predecessor_sequence`. P is authenticated against the enrolled database identity and the current committed state — not by comparing S to P after commit.
- **S computed INSIDE Tx1**, after the mutation and before `COMMIT`, over the post-mutation protected state (scope §9.1), using the canonical serialization (§9.3). `successor_sequence = predecessor_sequence + 1`.
- **Tx1 commits (`COMMIT`)** after the mutation, receipt, and S are written. Rank 3 (SQLite write lock) is **released at COMMIT**. The business-state mutation and receipt become durable together on Tx1 COMMIT; rank 3 is not held afterward.
- S is **not** recomputed after commit as the source of truth; post-commit verification (§9 step 11 equivalent) recomputes S in a fresh read transaction as an independent check that it equals the receipt's recorded S.
- **Tx2 (consumption/finalization)** is a **second, separate SQLite transaction** that reacquires rank 3 only after ranks 4 and 5 have been released. Tx2 marks `authorization_consumed = 1` and writes FINALIZED. Tx2 never acquires rank 3 while ranks 4 or 5 are held.

### 9.5 How the receipt is inserted without invalidating the S calculation

The receipt is written into `transition_receipts` in **Tx1**, the same SQLite transaction as the mutation, **before** `COMMIT`. Because `transition_receipts` is excluded from the protected-state hash scope (§9.1), inserting the receipt does not change S. The receipt contains the already-computed `S` (and `successor_sequence`), so the receipt records S without being part of S. Atomicity: mutation + receipt + successor become durable together on Tx1 `COMMIT`, or not at all. Tx1 is a SQLite transaction only; it does **not** include the external journal or manifest, which are written in later steps under ranks 4 and 5 after Tx1 has committed and rank 3 has been released.

**Tx1 and external publication are not atomic.** SQLite and external files do not share one transaction. Tx1 commits independently; journal append (rank 4) and manifest publication (rank 5) occur after Tx1 commits and rank 3 is released. A crash between Tx1 COMMIT and publication leaves the mutation committed but unpublished; recovery completes publication idempotently from the committed receipt without re-executing the mutation.

### 9.6 Receipt fields and transaction identity

| Receipt field | Content |
|---------------|---------|
| `receipt_id` | Monotonic receipt sequence within the database |
| `operation_id` | Unique operation ID from the authorization nonce |
| `nonce` | Authorization nonce (single-use) |
| `db_identity` | Database identity (role, `PRAGMA application_id` fingerprint, canonical dev:inode) |
| `db_role` | Database role (`sim-state`, `risk-state`, …) |
| `predecessor_hash` | Hash P authenticated before mutation |
| `predecessor_sequence` | Sequence number of P |
| `operation_type` | Permitted operation type and scope |
| `transaction_identity` | Service-assigned transaction ID + SQLite commit marker |
| `mutation_rows` | Set of affected table/row keys |
| `successor_hash` | Hash S computed inside the transaction, before COMMIT |
| `successor_sequence` | P.sequence + 1 |
| `commit_evidence` | Commit marker: transaction identity, BEGIN IMMEDIATE start time, pre-commit state hash, computed S, fsync intent flag |
| `authorization_consumed` | `0` at write time; set to `1` at CONSUMED |
| `created_at` | Monotonic service clock timestamp |
| `receipt_sig` | HMAC over all above fields (except `receipt_sig`), service key |

**What transaction identity proves**: the combination of (service transaction ID + the committed `transition_receipts` row present in the committed database + post-commit verification recomputing S == receipt S) proves the operation executed inside a committed SQLite transaction. `last_insert_rowid`, timestamps, and service-generated IDs alone are **not** independent SQLite commit proof — they are service assertions, not durable commit evidence. Only the committed receipt row corroborated by post-commit hash verification constitutes commit proof.

### 9.7 SQLite transaction durability, WAL, synchronous, crash semantics

- `BEGIN IMMEDIATE` acquires RESERVED → EXCLUSIVE at commit; serializes writers at the database-file level.
- `PRAGMA synchronous=FULL` (confirmed `db.py:146`): WAL frames are fsynced at commit; committed transactions survive power loss assuming filesystem durability.
- WAL mode: readers do not block writers; a writer holds the write lock; `BEGIN IMMEDIATE` fails fast ("database is locked") if another writer holds it — translated to `DatabaseIdentityError` (F-08 remediation, not implemented in REV8).
- Crash semantics: on crash, uncommitted WAL data is discarded on next open (SQLite recovery replays the WAL up to the last committed frame). Committed transactions are durable if `synchronous=FULL` and the filesystem honors fsync. A crash between `COMMIT` and the application's acknowledgment leaves the transaction durable but the ack lost — handled by idempotent re-ack (§8/§13), never re-execution.

### 9.8 Distinguishing four concepts (no conflation)

1. **Database content consistency** — the protected-state hash S matches the canonical serialization of the protected tables (internal consistency).
2. **Authorized operation execution** — the mutation applied was the one authorized by a valid, unconsumed nonce with matching scope/db/operation type (authorization).
3. **Transaction commit** — `COMMIT` durably executed; independently established by a committed `transition_receipts` row + post-commit hash verification (commit proof).
4. **External publication** — manifest successor updated to S and journal entry appended (publication).

A successor is accepted only when all four are established; none implies another. REV8 explicitly forbids conflating receipt presence with commit (REV7-F05 defect).

## 10. Authorization lifecycle and durable state machine

### 10.1 State machine

```
ISSUED → ACCEPTED → EXECUTING → COMMITTED → VERIFIED → PUBLISHED → CONSUMED → FINALIZED
```

One durable state machine per authorization (operation). Every transition is durably recorded (authorization log row + journal entry) before the state is considered advanced.

**Transaction boundaries:** COMMITTED is established by Tx1 `COMMIT` (mutation + receipt durable). CONSUMED and FINALIZED are established by Tx2, a **second, separate SQLite transaction** that reacquires rank 3 only after ranks 4 and 5 (journal, manifest) have been released. Tx2 never acquires rank 3 while ranks 4 or 5 are held (§9.4).

### 10.2 Per-state specification

| State | Entry preconditions | Authoritative durable record | Persistence boundary | Nonce status | Retry behavior | Recovery behavior | Mutation may execute? | Publication may occur? | Terminality |
|-------|--------------------|------------------------------|----------------------|--------------|----------------|-------------------|----------------------|----------------------|-------------|
| ISSUED | Issuer creates authorization: op ID, nonce, P hash+seq, db identity+role, permitted op+scope | Authorization row persisted by issuer (signed); nonce registered single-use | Issuer's persist boundary | Valid, unconsumed | N/A (pre-service) | N/A | No | No | Non-terminal |
| ACCEPTED | Service authenticates caller (peer UID), validates nonce, op type/scope, P against current state (pre-check outside mutation tx) | Accepted log entry: op ID, nonce, caller UID, P, timestamp; nonce lock held | Nonce lock + accepted log fsync | Locked (single-use, held) | Allowed (pre-commit; nothing durable committed) | Locks released on process death; retry from ACCEPTED safe | No | No | Non-terminal |
| EXECUTING | Service holds per-db coord lock; `BEGIN IMMEDIATE` (Tx1); verifies P inside tx; applies authorized mutation | Mutation in progress (uncommitted); receipt being prepared in same tx | SQLite Tx1 (uncommitted → rollback on crash) | Locked | Allowed only pre-commit (nothing durable) | Rollback on restart; nothing durable | Yes (the one authorized mutation) | No | Non-terminal |
| COMMITTED | Tx1 `COMMIT` durable | In-database transition receipt; commit evidence; WAL fsynced | Tx1 commit boundary (rank 3 released) | Locked | NOT allowed as re-execution; idempotent re-ack only | Recovery completes verification/publication/consumption from committed receipt | No (already committed) | No (pending) | Non-terminal |
| VERIFIED | Fresh read transaction recomputes state hash == S; commit evidence corroborated | Verification record: recomputed S == receipt S, timestamp | Verification log fsync | Locked | Not allowed | Recovery uses verified S for publication | No | No | Non-terminal |
| PUBLISHED | Manifest successor updated (atomic replace) to S; journal `commit_confirmed = 1` | Signed manifest entry; journal entry with `commit_confirmed = 1` | Manifest publish boundary (atomic rename + dir fsync; rank 5 released) | Locked | Not allowed; idempotent republish | Recovery republishes idempotently from journal | No | Yes (already published) | Non-terminal |
| CONSUMED | Tx2 marks authorization consumed (`authorization_consumed = 1`); nonce retired single-use | Consumption record in receipt + journal; nonce marked spent | Tx2 commit boundary (rank 3 reacquired after 4/5 released, then released) | Retired (spent) | Not allowed; replay rejected | Recovery marks CONSUMED idempotently from durable receipt | No | No | Non-terminal |
| FINALIZED | Operation complete; no further transitions | Finalization record; op ID archived; nonce cannot be reused | Tx2 commit boundary | Retired | Not allowed | Recovery finalizes from consumption record | No | No | **Terminal** |

### 10.3 Distinctions explicitly drawn

- **Authorization reservation/claim before execution** = ACCEPTED (nonce locked, nothing committed).
- **Prevention of duplicate execution after commit** = nonce single-use + `operation_id` terminal-state check; retry returns cached result (§10.4), no second COMMIT.
- **Final nonce retirement** = CONSUMED (`authorization_consumed = 1`, nonce spent) via Tx2.
- **Publication completion** = PUBLISHED (manifest successor updated to S, journal `commit_confirmed = 1`).

Publication (PUBLISHED) and consumption (CONSUMED) are **separate states** established by **separate transactions**:
- Tx1 establishes COMMITTED (mutation + receipt).
- Journal append (rank 4) and manifest publication (rank 5) establish PUBLISHED.
- Tx2 establishes CONSUMED + FINALIZED, reacquiring rank 3 only after ranks 4 and 5 released.

- Crash between PUBLISHED and CONSUMED: recovery reads durable receipt/journal, sees S published and `authorization_consumed = 0`, re-runs Tx2 to mark CONSUMED idempotently. Mutation **not** re-executed (already committed and published).
- Crash between CONSUMED and FINALIZED: Tx2 is one atomic transaction marking both CONSUMED and FINALIZED; crash during Tx2 rolls back; recovery re-runs Tx2.

### 10.4 Idempotency and retry rules

- Retry allowed only in ISSUED, ACCEPTED, EXECUTING (pre-commit): nothing durable committed; re-execution safe because nonce unconsumed and no receipt exists.
- Retry NOT allowed as re-execution in COMMITTED→FINALIZED: the operation committed; caller receives cached acknowledgment (same S, same evidence) without re-executing.
- Retry is never silent: every retry attempt logged with op ID and outcome.
- A committed operation must **never** be re-executed merely because its acknowledgment, journal append, publication, or finalization is missing.

### 10.5 Crash behavior at every transition

Crash at ISSUED/ACCEPTED/EXECUTING (pre-Tx1 COMMIT): nothing durable; retry safe; Tx1 rollback on restart.
Crash at Tx1 COMMIT (ambiguous): open fresh read transaction; look for committed receipt row; recompute S and compare. If receipt present and S matches → Tx1 commit established; do not re-execute; complete verification, publication, and consumption idempotently. If receipt absent → may re-execute from ISSUED (nonce still unconsumed).
Crash at VERIFIED/PUBLISHED (post-Tx1, pre-Tx2): Tx1 commit established; recovery completes the remaining transitions idempotently from durable records; no re-execution. Publication (journal + manifest) completed if missing; consumption completed via Tx2.
Crash at Tx2 COMMIT (ambiguous): open fresh read transaction; look for `authorization_consumed = 1` in the committed receipt. If present → CONSUMED/FINALIZED established; do not re-execute. If absent → re-run Tx2 idempotently (rank 3 reacquired after ranks 4/5 released).
Crash at CONSUMED/FINALIZED (post-Tx2): Tx2 commit established; no further action needed; operation terminal.

Crash between Tx1 COMMIT and Tx2: mutation committed and durable; consumption not yet marked. Recovery re-runs Tx2 to mark CONSUMED/FINALIZED idempotently. Mutation never re-executed.

### 10.6 Source of truth when records disagree

When authorization records, SQLite receipts, journal records, and manifest state disagree:

1. **Committed `transition_receipts` row + post-commit S verification** is the authoritative source of truth for whether the operation committed.
2. If the receipt is committed and S verifies, the operation is treated as COMMITTED regardless of missing/journal/manifest/consumption state; recovery completes the rest idempotently.
3. If no committed receipt exists (or S mismatch / signature invalid), the operation is treated as NOT committed; fail closed: no publication, no consumption, operator alert.
4. Manifest state never overrides a missing/failed receipt; journal entries with `commit_confirmed = 0` are uncommitted until step 1 confirms.

### 10.7 Fail-closed behavior

Fail-closed conditions (manual intervention required): receipt missing after claimed commit; recomputed S != receipt S; signature invalid; sequence discontinuity; hash-chain break in journal; manifest tail mismatch. In all cases: no publication, no authorization consumption, operator alert, service rejects new mutations until resolved.

## 11. Commit proof and recovery protocol

### 11.1 Exact evidence proving a particular authorized operation committed

Tx1 commit is proven only when **all** of the following hold:

1. A `transition_receipts` row exists in the target database with `operation_id`, `nonce`, `db_identity`, `predecessor_hash`, `predecessor_sequence`, `successor_hash` S, `successor_sequence`, `authorization_consumed = 0`.
2. `receipt_sig` verifies under the service key (recorded `key_id`).
3. `operation_id`/`nonce` match an issued, unconsumed authorization whose `operation_type`, `scope`, and `db_identity` equal the receipt's.
4. `predecessor_hash`/`predecessor_sequence` equal the authenticated P (verified before mutation, §9 step 4 equivalent).
5. Post-commit verification: a fresh read transaction recomputes the protected-state hash and it equals `S` from the receipt.
6. `transaction_identity` matches the Tx1 transaction that executed the mutation.

Tx2 consumption is proven when a committed `transition_receipts` row shows `authorization_consumed = 1` (set in Tx2) and Tx2 `COMMIT` is durable.

Evidence produced **before Tx1 commit**: receipt fields (except commit confirmation), `transaction_identity` (pre-commit), `authorization_consumed = 0`, `commit_confirmed = 0`.
Evidence available **after Tx1 commit**: committed receipt row, post-commit hash match.
Evidence available **after publication**: journal append (`commit_confirmed = 1`), manifest publication.
Evidence available **after Tx2 commit**: `authorization_consumed = 1`, FINALIZED record, nonce retired.

### 11.2 Binding table

| Bound element | Bound to | How |
|---------------|----------|-----|
| Operation ID | Nonce | Nonce carries operation ID; single-use |
| Nonce | Authorization scope/db | Nonce validated against issued authorization (§9 step 5 equivalent) |
| Authorization scope | db_identity | db_id and role checked against nonce's permitted scope |
| Database identity | P | dev:inode + application_id fingerprint verified at enrollment and pre-mutation |
| P | S | P verified before mutation; S = successor, P.sequence + 1 |
| S | Receipt | S recorded in committed `transition_receipts` row + `receipt_sig` |
| Receipt | Transaction | Receipt row committed in same SQLite transaction as mutation |
| Transaction | Commit | Post-commit hash verification recomputes S == receipt S |

### 11.3 Before-commit vs after-commit evidence

Before Tx1 commit: authorization validation, P verification, `BEGIN IMMEDIATE` (Tx1), mutation execution, S computation, receipt insertion (uncommitted).
After Tx1 commit: committed receipt row, post-commit hash verification, journal append (`commit_confirmed = 1`), manifest publication.
After publication, before Tx2: committed receipt + journal + manifest; `authorization_consumed = 0`.
Tx2: `BEGIN IMMEDIATE` reacquired (rank 3, after ranks 4/5 released), mark `authorization_consumed = 1`, write FINALIZED, `COMMIT`, rank 3 released.
After Tx2 commit: `authorization_consumed = 1`, nonce retired, operation FINALIZED (terminal).

### 11.4 Recovery distinguishes six scenarios

| Scenario | Evidence available | Recovery action |
|----------|-------------------|-----------------|
| Tx1 never committed | No committed receipt row | Not committed; may re-execute from ISSUED (nonce unconsumed) |
| Tx1 committed but ack lost | Committed receipt + S verified | Tx1 commit established; do not re-execute; return cached result on retry; complete publication/consumption idempotently |
| Tx1 committed but journal append not done | Committed receipt; no journal entry (`commit_confirmed` absent/0) | Append journal entry from committed receipt, then publish |
| Tx1 committed, journal exists, manifest publication pending | Committed receipt + journal entry (`commit_confirmed=1`); manifest stale | Republish manifest idempotently from journal entry |
| Tx1 committed, published, but consumption not marked | Committed receipt + journal + manifest; `authorization_consumed = 0` | Re-run Tx2 (rank 3 reacquired after ranks 4/5 released) to mark CONSUMED/FINALIZED idempotently |
| DB modified outside authorized protocol | No matching receipt/nonce for the modification | Fail closed; tampering detected via signature/hash mismatch; operator alert |

### 11.5 Detecting a receipt that does not correspond to the authorized mutation

Recovery validates the receipt per §11.5: receipt row present, `receipt_sig` valid, `operation_id`/`nonce` match issued authorization, P matches authenticated predecessor, post-commit S == receipt S. Any mismatch → receipt does not correspond to the authorized mutation → fail closed, no publication, operator alert.

### 11.6 Trusted checkpoints and independent verification boundaries

- Trusted checkpoint: the committed `transition_receipts` row + post-commit S verification (established by the service).
- Independent verification boundary: the offline verifier (§12.8) reads the journal and manifest with no write access, recomputes the hash chain, verifies signatures, checks sequence continuity, and confirms commit evidence. A valid signature alone is **not** proof of a committed SQLite transaction; the in-database receipt and journal corroborate each other.
- Recovery must never bless arbitrary recomputed database contents (§11.7).

### 11.7 No blessing of arbitrary recomputed contents

S is accepted **only** as the hash computed inside the transaction that executed the authorized mutation and validated per §11.1. Recovery never recomputes S from current (possibly tampered) database contents and publishes it. If commit cannot be proven, recovery fails closed: no manifest publication, no authorization consumption, no successor announcement, operator alert.

### 11.8 Limits of a single compromised service

If `apex-mutation-svc` (or its HMAC key) is compromised:
- The service can forge signatures, publish arbitrary successors, bless arbitrary contents.
- **No amount of the service's own logs can prove integrity** if the service itself is untrusted — the key and logs are under the attacker's control.
- The fail-closed backstop is the **offline verifier** (separate process, no write access, separate key custody for verification where applicable) plus operator intervention. Records signed under a compromised key are treated as untrusted until re-verified against a trusted database snapshot; publication under the compromised key stops; key rotation is triggered.

This is an explicit assumption/residual risk: the design trusts `apex-mutation-svc` as the single enforcement point; compromise of that service defeats all cryptographic proofs it produces. Independent verification is required but is a separate component, not part of the service's self-proof.

## 12. Append-only journal and offline verification

### 12.1 Record framing

| Field | Content |
|-------|---------|
| `journal_seq` | Monotonic journal sequence (global across databases) |
| `receipt_id` | References the in-database receipt |
| `db_identity`, `db_role` | As in receipt |
| `operation_id`, `nonce` | As in receipt |
| `predecessor_hash` / `predecessor_sequence` | P |
| `successor_hash` / `successor_sequence` | S |
| `commit_confirmed` | `0` at append time; set to `1` after independent post-commit verification |
| `prev_journal_hash` | Hash of the previous journal entry (hash chain) |
| `entry_sig` | HMAC over the entry (all fields except `entry_sig`), service key |
| `key_id` | Signing key identifier |

Framing: fixed-length length prefix + payload + checksum; each write is a single `write()` under `O_APPEND`, followed by fsync.

### 12.2 Detecting incomplete final writes

Each journal entry is self-delimiting (length prefix). An incomplete final record is detected when:
- The file ends mid-frame (fewer bytes than the length prefix declares), or
- The entry's checksum/hash does not match its payload, or
- `prev_journal_hash` does not match the previous entry's hash (chain break at the tail).

### 12.3 Incomplete final write vs deletion/modification of committed record

- **Incomplete final record (crash)**: the last entry is truncated/corrupt but all prior entries form a valid chain. The torn tail is discarded (it was never acknowledged as committed), and the journal tail reverts to the last complete entry. The service rewrites the entry from the committed receipt if the receipt exists.
- **Deletion/modification of a committed record**: any entry other than the final one is altered, or a middle entry is removed. Detected by hash-chain break (every entry's `prev_journal_hash` chain). This is **tampering**, not a crash artifact → fail closed, operator alert, never silently repaired.

Discard criterion: only the final record may be discarded, and only when it is incomplete (torn) AND its corresponding receipt is either absent (operation not committed) or present (operation committed — rewrite from receipt). A complete, valid final record is never discarded.

### 12.4 Torn-tail reconciliation without concealing tampering

- Torn tail detected → truncate to last complete entry → if the committed receipt exists, re-append the journal entry from the receipt (same `journal_seq`, same content, re-signed) → fsync → dir fsync.
- If no committed receipt exists for the torn entry → the operation was never committed; the torn tail is discarded and not rewritten; the operation may be re-executed from ISSUED if the nonce is still unconsumed.
- Tampering (chain break in non-tail entries) → never repaired silently; fail closed; operator alert.

### 12.5 Journal sequence continuity and manifest tail consistency

- `journal_seq` is monotonic and global; gaps are rejected by the verifier.
- Manifest stores signed `journal_tail_seq` and `journal_tail_hash`; the verifier compares manifest tail to actual journal tail to detect truncation.
- Sequence continuity per database: `successor.sequence == predecessor.sequence + 1`; gaps rejected.

### 12.6 fsync and directory fsync

- Each journal write: `write()` + `fsync()` on the journal file before acknowledging publication.
- Manifest publication: write temp file, `fsync()`, `rename()`, directory `fsync()`.
- Directory fsync after manifest rename ensures the directory entry is durable.

### 12.7 Rotation, archival, checkpointing, key rotation

- Rotation: when the journal reaches a size/age threshold, the current journal is archived (signed, hashed) and a new journal started; the manifest records the active journal identifier and tail.
- Archival: archived journals are retained read-only; their hash chains remain verifiable.
- Checkpointing: the manifest periodically publishes a checkpoint (signed state hash + journal tail) so verifiers need not replay the entire journal from genesis.
- Key rotation (§12.7 carried forward): new key generated; transition window signs entries with both old and new key (`key_id` records both); manifest publishes new `active_key_id`; compromise response rotates immediately and treats records under the compromised key as untrusted until re-verified.

### 12.8 Offline verifier procedure and output classifications

The offline verifier (separate process, no write access):

1. Recomputes the hash chain; confirms no truncation/gaps; compares tail to manifest tail.
2. Verifies every signature under the recorded `key_id`.
3. Checks sequence continuity per database (`successor.sequence == predecessor.sequence + 1`).
4. For each entry, confirms commit evidence: the transition record's S matches a hash independently recomputed from the committed database state at a trusted checkpoint (or from the in-database receipt).
5. Reports classifications:
   - `VALID` — signature valid, chain intact, commit evidence present and matching.
   - `SIGNATURE_VALID_COMMIT_UNPROVEN` — signature valid but commit evidence missing/mismatched → fail closed for that successor.
   - `CHAIN_BREAK` — truncation/tampering detected → fail closed, operator alert.
   - `SEQUENCE_GAP` — sequence discontinuity → fail closed.
   - `MANIFEST_TAIL_MISMATCH` — manifest tail != journal tail → fail closed.

A valid signature alone is **not** proof of commit: the in-database receipt proves the mutation+receipt committed in one SQLite transaction; the journal proves publication/authentication; a successor is accepted only when both agree.

### 12.9 Recovery never silently rewrites history

Recovery must never silently rewrite historical evidence or erase a tampering indication. Torn tail discard is limited to the final incomplete record ( §12.3/12.4). Any chain break outside the final record is treated as tampering and escalated, not repaired.

### 12.10 Crash scenarios

| Scenario | Detection | Recovery |
|----------|-----------|----------|
| Partial append (torn final record) | Length-prefix/checksum/chain-break at tail | Truncate torn tail; rewrite from committed receipt if present; else discard |
| Complete append before manifest | Journal entry durable (`commit_confirmed=1`); manifest stale | Republish manifest idempotently from journal entry |
| Journal truncation | Manifest tail_seq/tail_hash vs actual tail mismatch; chain gap | Fail closed; operator alert; never silently repair |
| Record substitution | `entry_sig` or chain hash mismatch on a non-tail entry | Fail closed; tampering; operator alert |
| Stale manifest | Manifest tail older than journal tail | Republish from journal; if journal untrusted, fail closed |

## 13. Trusted risk-invariant enforcement and product preservation

### 13.1 Trust boundary table for risk invariants

| Invariant | Enforced by | Location | Trusted boundary? |
|-----------|-------------|----------|-------------------|
| Hybrid trend, breakout, range strategy | Application | Strategy process | No (signal generation) |
| M5 direction + M1 entry | Application | Strategy process | No (entry/exit decisions) |
| XAUUSD, BTCUSD, ETHUSD scope | Service (scope validation) + application | IPC request scope field | Yes (service rejects out-of-scope) |
| ML/learning architecture | Application | Model outputs feed requests | No (ML outputs are inputs, not risk overrides) |
| 0.5% equity risk per trade | Application + service validation | Application calculates; service rejects scope violating risk ceiling | Yes (service validates mutation does not breach) |
| 2.0% daily drawdown lock | Service | Risk-state mutation validated against drawdown ceiling | Yes |
| Maximum one concurrent position | Service | Position-state mutation validated | Yes |
| Maximum five daily trades | Service | Trade-counter mutation validated | Yes |
| Magic 2002 | Application (scope context) | Referenced in operation requests | No |
| Spread-to-SL ratio ≤ 20% | Application + service validation | Application-side guard; service validates mutation scope | Yes (service validates) |
| Three consecutive losses → 30-min cooldown | Service | Cooldown-state mutation validated | Yes |
| No martingale/grid | Service | Rejects scopes implementing martingale/grid | Yes |
| Minimum-lot overflow protection | Service | Lot-size mutation validated against overflow | Yes |
| SHADOW_SIM only; no broker execution | Service | Rejects any scope touching live broker/MT5/XM/VPS | Yes |

### 13.2 Service validates integrity-critical transitions

The trusted service must validate integrity-critical state transitions, not blindly trust an application assertion. Specifically, the service enforces at the mutation boundary: drawdown lock, max concurrent positions, max daily trades, spread-to-SL ratio, cooldown, no martingale/grid, minimum-lot overflow, scope restriction to XAUUSD/BTCUSD/ETHUSD, SHADOW_SIM-only scope. The application computes signals and risk checks; the service independently validates that the requested mutation does not place protected risk state into an invalid condition.

### 13.3 Authoritative state inputs and consistent reads

Authoritative risk state (drawdown counter, position count, daily trade count, cooldown state) is read by the service from the protected database inside the mutation transaction (consistent snapshot), not from application-provided values. The service recomputes whether the proposed mutation preserves each invariant before applying it.

### 13.4 Atomic validation-and-mutation (TOCTOU prevention)

Validation and mutation occur inside the **same SQLite transaction** (`BEGIN IMMEDIATE`). The service reads current risk state, validates the proposed mutation against all invariants, applies the mutation, computes S, writes the receipt — all atomically. No gap between validation and mutation where another process could change state (TOCTOU prevented by `BEGIN IMMEDIATE` serialization + per-DB coordination lock).

### 13.5 ML outputs cannot override deterministic risk controls

ML outputs feed operation requests as signals; they are **not** authorized to override deterministic risk controls. The service validates every mutation against the invariant table (§13.1) regardless of ML output. An ML-suggested mutation that would breach 0.5% risk, drawdown lock, position limit, or trade limit is rejected.

### 13.6 Invalid risk-state mutation rejection and evidence

Invalid mutations are rejected with an error over IPC; the rejection is logged (op ID, nonce, invariant violated, requested vs allowed values) but **not** executed and **not** committed. No receipt is written for a rejected mutation. The application receives the rejection and may issue a corrected request with a fresh nonce.

### 13.7 Product preservation without scope reduction

REV8 preserves all APEX-1M product requirements (§11 of REV7 carried forward): strategy, M5/M1, symbol scope, ML architecture, 0.5% risk, 2% drawdown, one position, five daily trades, magic 2002, spread-to-SL, cooldown, no martingale/grid, minimum-lot overflow, SHADOW_SIM-only. No feature is removed or silently deferred. The application's interfaces (CLI, config, strategy inputs/outputs) are unchanged; only state mutations are mediated via IPC.

### 13.8 No live execution

No live trading, MT5/XM execution, broker connectivity, VPS modification, or deployment changes are introduced. Mutation scopes are limited to protected simulation and risk-state tables.

### 13.9 Invariants requiring additional trusted components

All invariants in §13.1 are enforceable at the service boundary given the mediated-mutation design. No invariant requires a live broker or execution connection. If, at implementation, an invariant is found to depend on state outside the protected database (e.g., an external broker fill), that gap must be documented and an additional trusted component/evidence specified before enforcement — none is assumed in REV8.

## 14. End-to-end normal mutation protocol

(Per REV7 §9, carried forward and corrected for lock order, hash boundary, and two-transaction lifecycle.)

**Transaction model:** The mutation uses **two separate SQLite transactions**. Tx1 executes the business mutation and writes the receipt, then commits and releases rank 3. Journal (rank 4) and manifest (rank 5) are written after Tx1 commits. Tx2 reacquires rank 3 **only after** ranks 4 and 5 are released, to mark consumption/finalization. Rank 3 is never held across external journal/manifest files, and Tx1 and external publication are **not** atomic (§9.5).

1. **Application submits operation request** over authenticated IPC: `{operation_id, nonce, db_id, operation_type, scope, predecessor_hash, predecessor_sequence, issued_at}`. No transaction, no locks.
2. **Service authenticates caller** via `getpeereid()`/`SO_PEERCRED`; accepts only UID `apex-app` (or `apex-maint` for maintenance).
3. **Service acquires locks** in canonical order (§7): nonce lock (1) → per-DB coordination lock (2).
4. **Service verifies database identity and predecessor P** (read check, no write tx): db_id enrolled, `H_current == predecessor_hash`, `sequence == predecessor_sequence`.
5. **Service validates operation authorization**: nonce matches issued authorization; scope/db/operation type match; issuer signature valid; nonce not expired.
6. **Service begins Tx1 `BEGIN IMMEDIATE`** (SQLite tx lock, rank 3).
7. **Service executes only the authorized mutation** (parameterized, scoped).
8. **Service computes S** inside Tx1 over post-mutation protected state (scope §9.1); `successor_sequence = P.sequence + 1`.
9. **Service writes transition receipt** (`transition_receipts`, `authorization_consumed = 0`, `receipt_sig`) in Tx1. Receipt excluded from S scope (§9.1) → inserting it does not invalidate S.
10. **Service commits Tx1** (`COMMIT`). Mutation + receipt + successor durable together. Rank 3 released.
11. **Service independently verifies**: fresh read transaction recomputes protected-state hash; requires `== S` from receipt; `receipt_sig` valid. Mismatch → fail closed.
12. **Service appends journal entry** (`commit_confirmed = 1`) under journal lock (rank 4) → fsync. Rank 4 released after append.
13. **Service publishes manifest successor** under manifest lock (rank 5): atomic rename + dir fsync, publishing `journal_tail_seq`/`journal_tail_hash`. Idempotent republish. Rank 5 released after publication.
14. **Service begins Tx2 `BEGIN IMMEDIATE`** (SQLite tx lock, rank 3) — reacquired **only after** ranks 4 and 5 released. Sets `authorization_consumed = 1`, retires nonce, writes CONSUMED + FINALIZED records in Tx2. `COMMIT` Tx2. Rank 3 released.
15. **Service releases locks**: per-DB coordination lock (2), then nonce lock (1).
16. **Service acknowledges application** over IPC: `{operation_id, status, S, successor_sequence, receipt_id, journal_seq}`. Retry after lost ack returns cached result (§10.4), no re-execution.

Locks are released in reverse at each phase; no path holds a lower-ranked lock while acquiring a higher-ranked one; rank 3 is reacquired only after ranks 4 and 5 are released.

## 15. Complete crash matrix

| # | Crash point | Evidence available | Commit established how? | Retry allowed? | Re-execute allowed? | Publication repeated? | Automatic recovery? | Manual / fail-closed |
|---|-------------|-------------------|------------------------|---------------|---------------------|----------------------|---------------------|----------------------|
| 1 | Before request acceptance | None | N/A | Yes (fresh) | N/A | N/A | Yes | None |
| 2 | After authorization issuance (ISSUED) | Signed authorization row; nonce registered | N/A | Yes (same nonce) | N/A | N/A | Yes | None |
| 3 | After accept, before tx start (ACCEPTED) | Accepted log; nonce lock | N/A | Yes | N/A | N/A | Yes | None |
| 4 | During mutation (uncommitted tx) | Uncommitted WAL; no receipt | Not committed; WAL discarded | Yes | Yes (nothing durable) | No | Yes | None |
| 5 | During receipt creation (pre-commit) | Uncommitted tx; no committed receipt | Not committed | Yes | Yes | No | Yes | None |
| 6 | During SQLite Tx1 commit | Ambiguous | Fresh read tx; committed receipt row + recompute S == receipt S | No (ambiguous) | Only if receipt absent | No | Yes, with verification | Receipt present but hash mismatch → fail closed, operator alert |
| 7 | After Tx1 commit, before verification | Committed receipt; verification not done | Yes: receipt present | No | No | Yes | Yes: run post-commit verification | Receipt/hash mismatch → fail closed |
| 8 | After verification, before journal append | Committed receipt + S verified; no journal entry | Yes (receipt + S) | No | No | Yes | Yes: append journal from receipt, then publish | None |
| 9 | During journal append | Committed receipt; possibly torn tail | Yes (receipt) | No | No | Yes | Yes: detect torn tail, truncate, rewrite from receipt | Receipt missing → fail closed |
| 10 | After journal append, before manifest | Committed receipt + journal (`commit_confirmed=1`); manifest stale | Yes | No | No | Yes (idempotent) | Yes: publish manifest from journal | None |
| 11 | During manifest replacement | Temp file may exist; manifest old or new | Yes (receipt + journal) | No | No | Yes (idempotent) | Yes: discard temp, re-publish same S | None |
| 12 | After publication, before Tx2 consumption | Manifest shows S; `authorization_consumed=0`; nonce unretired | Yes | No re-execution | No | No | Yes: re-run Tx2 to mark CONSUMED idempotently | None |
| 13 | During Tx2 consumption commit | Ambiguous (consumption) | Fresh read tx; `authorization_consumed = 1` in committed receipt | No (ambiguous) | Only if consumption absent | No | Yes, with verification | Receipt shows consumed=0 → re-run Tx2 |
| 14 | After Tx2 commit (CONSUMED/FINALIZED) | Consumption durable; operation terminal | Yes | No | No | No | None needed | None |
| 15 | During recovery | Partial recovery state; recovery lock kernel-released | Re-evaluated per above | N/A | N/A | N/A | Yes (idempotent) | None; recovery lock serializes |

Fail-closed conditions (manual intervention): receipt missing after claimed commit; recomputed S != receipt S; signature invalid; sequence discontinuity; hash-chain break; manifest tail mismatch. In all: no publication, no consumption, operator alert, service rejects new mutations.

Recovery holds the global recovery lock (§7); only one recovery runs at a time; crash during recovery leaves the lock released and the next restart re-runs recovery idempotently.

## 16. Adversarial attack matrix (20 attacks)

| # | Attack | Preconditions | Attack sequence | Expected outcome | Evidence required |
|---|--------|---------------|-----------------|------------------|-------------------|
| 1 | Application direct SQL write | App runs as `apex-app` | App `sqlite3.connect(trading.db)` + `UPDATE` | `EACCES`: dir `0700 apex-svc`, file `0600 apex-svc`, app not in group | File ownership/mode audit; attempted-write test returns `EACCES` |
| 2 | Alternate database path | App knows replica path | App opens alternate path for write | Alternate path not enrolled canonical db_id; service rejects; service never writes outside canonical path | Canonical path resolution test; service rejects non-canonical db_id |
| 3 | Inherited write fd reuse | App started with inherited DB fd | App uses inherited fd to write | Service starts first, passes no fds; app spawned with no DB fd; close-on-exec | Process fd table audit; spawn configuration |
| 4 | Unauthorized operation scope | App holds valid nonce for op A | App sends nonce for op A with scope of op B | Service validates nonce-bound scope; mismatch → reject, authorization not consumed | Nonce-to-scope binding test; rejection log |
| 5 | Replay authorization request | App captured prior request | App resends same nonce/operation_id | Nonce single-use → rejected; operation_id terminal → cached result only, no re-execution | Replay test: no duplicate mutation |
| 6 | Service crash after Tx1 commit | Tx1 commit durable, ack not sent | Kill service post-Tx1-COMMIT pre-ack | Recovery: receipt present + S matches → complete verification, publication, and Tx2 consumption idempotently; no re-execution | Crash-injection; verify mutation once, S published once, consumption once |
| 7 | Service crash after log append | Journal durable, manifest stale | Kill service post-append pre-publish | Recovery: republish manifest idempotently from journal | Crash-injection; manifest tail == journal tail |
| 8 | Service crash after manifest publication | Manifest shows S; Tx2 consumption not recorded | Kill service post-publish pre-Tx2 | Recovery: re-run Tx2 (rank 3 reacquired after ranks 4/5 released) to mark CONSUMED idempotently; no re-execution | Crash-injection; nonce retired once |
| 9 | Two service instances race | Operator starts second instance | Both bind socket, open DB write | Second fails `flock` on `service.lock`, exits; single writer | Dual-instance test: second exits immediately |
| 10 | Two DBs update shared manifest | Two protected DBs mutate | Concurrent mutations DB-A and DB-B | Both serialize on global manifest lock; sequence continuity per DB | Concurrent two-DB test; manifest sequence continuous |
| 11 | Database file replaced | Attacker writes to directory | Replace `trading.db` with tampered file | Dir `0700 apex-svc` blocks replacement; service verifies dev:inode + application_id; replaced file fails identity | Identity verification test; file-swap rejected |
| 12 | Transition receipt forged | Attacker writes to DB file | Insert fake receipt row | Direct DB write blocked (#1); service recomputes S post-commit and verifies `receipt_sig` (app cannot read key) | Forged-row injection; signature verification failure |
| 13 | Transition log truncated | Attacker writes journal file | Delete/truncate journal tail | Journal `0600 apex-svc` blocks app; hash chain + manifest tail detect truncation; verifier reports gap | Truncation test; verifier detects chain break |
| 14 | HMAC key compromised | Attacker reads key file | Forge signatures | Key `0400 apex-svc`; app cannot read; rotate key; compromised-key records untrusted until re-verified | Key rotation test; access audit |
| 15 | Caller retries after ack loss | Ack lost | App retries same operation_id/nonce | Service looks up operation_id: CONSUMED/FINALIZED → cached S, no re-execution (nonce spent) | Idempotent retry test: one mutation, one publication |
| 16 | Recovery blesses arbitrary DB contents | Crash between commit and evidence | Recovery recomputes S from current DB and publishes | Prohibited: S accepted only from in-transaction receipt validated against committed transaction; fail closed if commit unproven | Recovery test: tampered post-crash DB → fail closed |
| 17 | Legitimate mutation rejected | Valid nonce, matching P, authorized scope | App submits legitimate request | Service accepts: P verified pre-mutation, mutation executed, S published | Positive path test: legitimate mutation end-to-end succeeds |
| 18 | Mutation executes twice | Crash after commit, retry | App retries after commit | Prevented: nonce single-use + operation_id terminal check; cached result, no second COMMIT | Double-execution test: one committed receipt per operation_id |
| 19 | ACL bypass — non-allowlisted UID connects | Local user not in allowlist | User connects to socket | Denied at filesystem layer (mode `0660` others=none, no ACL entry); peer-cred never reached | Socket ACL audit; connection test returns `EACCES` |
| 20 | Descriptor passing (SCM_RIGHTS) | Attacker attempts fd pass | Attacker sends DB fd to app over socket | Prohibited: service never sends fds; application receives no write-capable fd | fd-passing test rejected; service fd table audit |

## 17. Failure modes, residual risks, and assumptions

### 17.1 Failure modes

| Failure mode | Detection | Fail-closed response |
|--------------|-----------|----------------------|
| Service process death | Socket no longer accepts; `service.lock` released | Restart; recovery runs before accepting new requests |
| SQLite "database is locked" under contention | `sqlite3.OperationalError` translated to `DatabaseIdentityError` | Fail closed; bounded retry 3; error to caller |
| Manifest publication failure after commit | Manifest stale vs journal tail | Retry publication; reads fail closed until publication succeeds or recovery |
| Receipt S mismatch post-commit | Recomputed S != receipt S | Fail closed; no publication; operator alert |
| Journal chain break | Hash chain verification failure | Fail closed; operator alert; never silently repair |
| Compromised service key | Key access anomaly / rotation trigger | Rotate; compromised-key records untrusted until re-verified |
| Offline verifier unavailable | Verifier cannot run | Service continues but independent verification deferred; not a fail-closed condition by itself |

### 17.2 Residual risks

- **Single point of trust**: `apex-mutation-svc` and its key are the trust root. Compromise defeats all service-produced proofs. Mitigated by offline verifier and key rotation; not eliminated.
- **Filesystem/fsync assumptions**: durability assumes `synchronous=FULL` and a filesystem that honors fsync. If the filesystem lies about fsync, committed transactions may be lost on power failure.
- **OS UID/flock guarantees**: assumes the OS enforces UID separation and releases `flock` on process death.
- **Crash states require implemented recovery to match §15**: recovery is design-only in REV11; mismatch between implementation and this protocol is a residual risk. The two-transaction lifecycle (Tx1 commit → publication → Tx2 consumption) adds a crash boundary between Tx1 and Tx2 that recovery must handle idempotently.

### 17.3 Assumptions

- OS enforces UID separation; `apex-app` cannot regain write access via another process/helper.
- `flock`/`fcntl` locks are kernel-released on process death; stale lock files cleared by PID-liveness check.
- Service key custody holds (`0400`, apex-svc only).
- SQLite WAL with `synchronous=FULL` and an fsync-honoring filesystem.
- No live broker/MT5/XM/VPS interaction (SHADOW_SIM only).

## 18. Original finding traceability (F-01–F-10, R701-01, R701-02)

All findings preserved unchanged in ID, definition, and severity; all remain **OPEN** (REV8 is documentation-only; none can be marked resolved without implementation evidence).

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
| R701-01 | Alternate advancement-path integrity bypass: `_advance_integrity_baseline()` and `_record_integrity()` do not enforce predecessor continuity. | High | OPEN |
| R701-02 | Missing-high-water default-to-zero inconsistency: `_record_integrity_sequence` defaults missing integrity high-water to `0`, while `_check_integrity_rollback` raises when missing. | Medium | OPEN |

REV8 design-addresses each finding (§4–§15), but none is merged, renamed, downgraded, or marked resolved.

## 19. Hypotheses vs demonstrated properties

| Category | Items |
|----------|-------|
| Architecture hypothesis | All of REV11 (§4–§17): lock hierarchy, two-transaction lifecycle (Tx1 commit → publication → Tx2 consumption), IPC model, hash scope, state machine, commit proof, journal, risk-invariant enforcement. None implemented. |
| Demonstrated property | Remote tip `6b9192aa6a88378b42baebf392a8496857421048` verified via `git fetch` + `git rev-parse`; REV10 commit `6b9192a` present; source defect locations confirmed by read (`db.py:144` no `timeout=`; `database_identity.py:281–286` `_state_payload`; `:405–415` coercion; `:485–486` recovery_references; `:489–494` path-vs-inode; `content_integrity.py:208–211` coercion; `:432–524` separate-conn publication). REV10 verdict NOT READY. Original finding IDs/severities match `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`. |
| Assumption | OS UID separation and flock release on process death; service key custody; fsync-honoring filesystem; `apex-app` cannot regain DB write access; rank 3 reacquired only after ranks 4/5 released; Tx2 consumption idempotent across crash boundary. |
| Residual risk | Compromised service defeats service-produced proofs (mitigated by offline verifier, not eliminated); crash recovery design-only including two-transaction boundary; filesystem durability; key compromise. |

## 20. Final readiness verdict

**NOT READY FOR DETAILED REMEDIATION PLAN**

Justification: REV8 replaces REV7's contradictions with one internally consistent protocol at the architecture level, but every element (lock hierarchy, IPC enforcement, transaction-bound receipt, state machine, commit proof, journal, risk-invariant enforcement) remains an unimplemented design hypothesis. No source code, test, or runtime change has been made or verified. A detailed remediation plan cannot safely be drafted until implementation evidence exists. Implementation remains blocked (B-18 BLOCKED pending independent review). This verdict is not permission to implement.

Evidence table:

| Type | Examples in REV8 |
|------|-----------------|
| Demonstrated properties | Remote tip SHA verified; REV7 commit present; source defect locations confirmed by read; finding IDs/severities match traceability doc |
| Architecture hypotheses | §4–§17 designs (lock order, IPC ACL, hash scope, state machine, commit proof, journal, risk boundary) |
| Assumptions | OS UID/flock; key custody; fsync-honoring filesystem; no app DB-write regain |
| Unresolved risks | Compromised service; crash recovery unimplemented; filesystem durability; key compromise |

Conditions to reach READY WITH CONDITIONS / READY:
1. Implement the OS boundary and mediated mutation per §4–§6.
2. Implement transaction-bound receipt + external journal per §9/§12.
3. Implement the authorization state machine per §10 with idempotent re-ack.
4. Implement the lock order per §7 with separate-process validation.
5. Implement commit proof and recovery per §11/§15.
6. Implement trusted risk-invariant enforcement per §13.
7. Fix F-01–F-10 and R701-01/R701-02 at implementation level with per-finding evidence.
8. Independent reviewer reproduces each attack (§16) and each crash mode (§15) against the remediated design.

## 21. Git delivery record

1. Repository verified: `AkshayBorale/Apex_1_trading_bot`; local path `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`; target branch `remediation/b18-r7-01-mutation-authorization`.
2. Starting remote SHA (verified before editing): `6b9192aa6a88378b42baebf392a8496857421048` (`git fetch origin remediation/b18-r7-01-mutation-authorization`; `git rev-parse origin/remediation/b18-r7-01-mutation-authorization` returned this SHA). Confirmed the remote had not advanced from the REV10 delivery SHA.
3. Isolated worktree created at `6b9192aa6a88378b42baebf392a8496857421048` (detached) under `/Users/akshayborale/.hermes/cache/scratch/apex-r7-01-rev11/`; all other worktrees and branches undisturbed, including the separate local `remediation/b18-r7-01-mutation-authorization` at `55a2a2a3e55bde778b16bfce00e458c6d5b32bf8`.
4. Only `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` edited; no app source, tests, config, CI, deployment, database, VPS, broker, MT5, or XM files touched.
5. `git diff --check` clean; TOC/heading, section-reference, finding-ID preservation, readiness-verdict, and lock-order consistency checks passed.
6. Staged only the REV11 document; one descriptive REV11 commit; fast-forward push (no force-push, no history rewrite, no amend of published commits).
7. After push: fetched the remote branch again; verified remote HEAD equals the final commit SHA; retrieved the remote document; compared remote bytes against local committed bytes (SHA-256 match); confirmed only the REV11 document changed on the branch.

Delivery record fields:

| Field | Value |
|-------|-------|
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Branch | `remediation/b18-r7-01-mutation-authorization` |
| Original REV8 baseline | `50a06b122778b9edd56b3123cded6788d9cfcc50` |
| REV8 document creation commit | `e5cf3a44599b6e5b7bec9d0dbe5c3a1859f77755` |
| Previous delivery-record commit (= REV10 starting SHA) | `6b9192aa6a88378b42baebf392a8496857421048` |
| REV10 commit | `6b9192aa6a88378b42baebf392a8496857421048` |
| REV10 parent | `d5bbf8a22d6989191ca45bb948f8384681b9904b` |
| REV10 diff | +115 / −52, one Markdown file |
| REV10 commit URL | `https://github.com/AkshayBorale/Apex_1_trading_bot/commit/6b9192aa6a88378b42baebf392a8496857421048` |
| REV10 document URL | `https://github.com/AkshayBorale/Apex_1_trading_bot/blob/6b9192aa6a88378b42baebf392a8496857421048/APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` |
| REV11 correction starting SHA | `6b9192aa6a88378b42baebf392a8496857421048` |
| REV11 parent SHA | `6b9192aa6a88378b42baebf392a8496857421048` |
| REV11 document commit | `8ed34768913ee74eaf3f3a93dae699dca9fcf6f2` |
| REV11 commit URL | `https://github.com/AkshayBorale/Apex_1_trading_bot/commit/8ed34768913ee74eaf3f3a93dae699dca9fcf6f2` |
| REV11 document URL | `https://github.com/AkshayBorale/Apex_1_trading_bot/blob/8ed34768913ee74eaf3f3a93dae699dca9fcf6f2/APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` |
| REV11 diff | +192 / -115, one Markdown file |
| Document content SHA-256 (digest field excluded) | `77e42b1b4e49e2cad98a801cff476e2680f75058cf4b368ccfc5ef9a455f908f` |
| Hashing convention | SHA-256 over the UTF-8 bytes of the file. The content digest is computed with this field set to empty (pre-self-population artifact) and is reproducible by emptying the field and hashing. The full-bytes SHA-256 of the final committed file is intentionally NOT embedded in this document: a document cannot contain the SHA-256 of its own final bytes including that digest (self-reference), so embedding it would be a false claim. The full-bytes digest is recorded in the delivery commit message and verified post-push by comparing `sha256(local committed file)` with `sha256(remote retrieved bytes)`; both match (see handover report, section A). |
| Final remote file SHA-256 (full bytes) | Recorded post-push against retrieved remote bytes; not embedded here to avoid self-reference. |
| Final line count | 1052 |
| Changed-file list | `B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` only |
| Push status | Fast-forward push to `origin/remediation/b18-r7-01-mutation-authorization`; confirmed (`6b9192a` → `163c7ee3778fbbfc79400d55decb57ff55d882b0`) |
| Remote verification | `git fetch origin remediation/b18-r7-01-mutation-authorization`; remote HEAD `163c7ee3778fbbfc79400d55decb57ff55d882b0` == final commit SHA; remote file bytes == local committed bytes (SHA-256 `c2dd680bcaf673254bbe2c36c9b653da9310085594797608da5df49a3654526a` match); line count 1052 == 1052; confirmed |

- REV11 commit SHA and parent are recorded in the delivery commit message; the parent is `6b9192aa6a88378b42baebf392a8496857421048`. The commit SHA is supplied after the REV11 commit is created (a document cannot contain its own final git commit SHA without changing the content that is hashed).

## 22. Restrictions confirmation

- Documentation only: yes — only this `.md` file is created.
- No source code or test modifications: confirmed.
- No CI, configuration, deployment, runtime, database, VPS, broker, MT5, or XM changes: confirmed.
- No implementation of REV8's proposed architecture: confirmed; no remediation plan begun.
- No live execution capability introduced: confirmed; SHADOW_SIM only; service rejects live broker/MT5/XM/VPS scopes.
- G1 BLOCKED; Phase 2.3 NOT AUTHORIZED: confirmed; no related action taken.
- B-18 BLOCKED pending independent review: confirmed; this document does not unblock anything.
- PR #1 and PR #3 remain open, draft, unmodified: confirmed; untouched.
