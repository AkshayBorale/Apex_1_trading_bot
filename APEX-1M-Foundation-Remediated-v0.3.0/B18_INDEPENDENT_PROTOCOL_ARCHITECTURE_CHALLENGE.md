# APEX-1M — Independent B-18 Protocol Architecture Challenge (REV11)

## Document control

| Field | Value |
|-------|-------|
| Output file | `APEX-1M-Foundation-Remediated-v0.3.0/B18_INDEPENDENT_PROTOCOL_ARCHITECTURE_CHALLENGE.md` |
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Review branch | `review/b18-independent-protocol-architecture-challenge` |
| Starting HEAD (exact, verified local + remote) | `26f1d233e2181130512d5fc7dfa04266ce9afd43` |
| Starting HEAD parent | `163c7ee3778fbbfc79400d55decb57ff55d882b0` |
| Target baseline branch (reviewed, not modified) | `remediation/b18-r7-01-mutation-authorization` |
| Primary document under challenge | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` (REV8/REV11 decision baseline) |
| Classification | Architecture review only — documentation; no source, test, CI, config, deployment, database, VPS, broker, MT5, or XM changes |
| Safety status | SHADOW_SIM only; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; Phase B NOT AUTHORIZED; DEMO NOT AUTHORIZED; B-18 BLOCKED; no MT5/XM/broker/VPS; PR #1 and PR #3 untouched |
| Review mode | Adversarial, fresh reviewer — did not author REV8–REV11, does not rely on prior agent conclusions |

---

## 1. Executive verdict: FAIL

The proposed B-18 protocol (REV8/REV11 decision baseline) is **internally coherent as a paper design** but is **not implemented anywhere in the inspected repository tree**. Every element the startup-recovery gate and concurrency safety depend on — the service-singleton lock, the IPC server/socket, the nonce lock, the per-database coordination lock, the journal/manifest locks, the recovery coordinator, the authorization state machine, and the `transition_receipts` table — is absent from `app/` and from the rest of the Python source. No client request path exists, so no request path can be gated by any lock.

Consequently:
- Startup-only recovery is an **architectural assumption, not a demonstrated property**.
- The lock hierarchy (rank 1–6) is an **unimplemented hypothesis**, not a demonstrated lock table.
- The two-transaction lifecycle (Tx1 commit → publication → Tx2 consumption) is an **unimplemented hypothesis**; the schema contains no `transition_receipts` table.
- All eight protocol decisions listed in §1 of the challenge are **unproven**; none is backed by implementation evidence.

Verdict: **FAIL**. The design cannot be conditionally passed because there is no implementation to condition; the entire protocol is pre-implementation architecture.

---

## 2. Scope and inspected paths

**Scope:** Review the proposed B-18 protocol decision baseline against the exact current remote REV11 document, and establish whether the current repository contains an *implementation* proving each claimed property. Do not implement, do not modify REV11, do not change safety authorizations.

**Inspected paths (all under `APEX-1M-Foundation-Remediated-v0.3.0/`):**
- `app/db.py` — SQLite WAL schema, `ApexDB` context manager, mutation APIs, `_advance_integrity_baseline` publication (77,657 bytes, 1,438 lines)
- `app/database_identity.py` — signed identity manifest, enrollment, `_check_rollback`, `_record_sequence`, `_state_payload`, `_write_state` (25,041 bytes, 649 lines)
- `app/content_integrity.py` — integrity baseline, `publish_integrity_baseline`, `_record_integrity_sequence`, `_read_integrity_manifest`, `reestablish_integrity_baseline` (28,810 bytes, 649 lines)
- `app/config.py` — HMAC key custody, signing (15,709 bytes)
- `app/models.py`, `app/risk_engine.py`, `app/symbol_validator.py`, `app/strategy/`, `app/market_data/`, `app/pipeline/`, `app/simulation/`
- `tests/test_b18_r7_authenticated_content_integrity.py`, `tests/test_b18_r7_crash_consistency_adversarial.py`
- `design/evidence-interface-v1.0.1/` — evidence-interface design artifact (separate from `app/`)
- Primary document: `B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` (REV8/REV11, 1052 lines)

**Not present (explicitly stated):** No IPC server, no Unix-domain socket, no `service.lock` flock, no nonce lock, no rank-2/rank-4/rank-5/rank-6 locks, no `recovery.lock`, no `journal.lock`, no `manifest.lock`, no recovery coordinator, no `transition_receipts` table, no authorization state machine (ISSUED→…→FINALIZED), no service entry point (`def main`, `serve`, `listen`, `accept`, socket bind).

---

## 3. Method and evidence rules

- A claim counts as a **demonstrated repository fact** only when verified by reading the on-disk source at a specific file:line.
- A claim counts as an **architecture hypothesis** when it appears only in `B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` or other `.md` design documents with no corresponding source.
- A claim counts as an **assumption** when the design depends on it but no source enforces it.
- A claim counts as **unverified** when it is neither in source nor specified precisely enough to test.
- No implementation evidence is invented. Where a service, IPC server, lock manager, or recovery coordinator does not exist in the inspected tree, that is stated explicitly.

---

## 4. Demonstrated repository facts (verified by source read)

| # | File:line | What the source shows | Bearing on REV8/REV11 claims |
|---|-----------|----------------------|------------------------------|
| D1 | `app/db.py:144` | `sqlite3.connect(self.db_path)` with **no `timeout=`** | Confirms F-08 (raw lock errors escape; no bounded wait/backoff). Contradicts REV8 §7.5 "5s per attempt, 3 attempts, then fail closed" — not implemented. |
| D2 | `app/db.py:146` | `PRAGMA synchronous=FULL` set per connection | Partial durability basis; consistent with REV8 §9.7 claim, but does not by itself prove commit atomicity with external publication. |
| D3 | `app/db.py` `SCHEMA_SQL` (lines 163–279) | Schema contains: `daily_risk_state`, `order_intents`, `trades`, `trade_features`, `broker_audit_log`, `processed_deals`, `executed_trades`, `logical_trade_outcomes`, `position_reservations`, `daily_risk_state_history`. **No `transition_receipts` table.** | The REV8/REV11 receipt-based two-transaction lifecycle (Tx1 writes receipt in same tx; Tx2 marks `authorization_consumed=1`) has **no schema support**. Commit proof per §11.1 cannot be implemented as specified. |
| D4 | `app/db.py:666–675` (`insert_intent`) | `BEGIN IMMEDIATE` → `COMMIT` → `_advance_integrity_baseline(...)` via a **separate** persistence call after commit | Confirms F-05/F-07 publication window: DB commit and external publication are separate persistence resources; a crash between them leaves state committed but unpublished. |
| D5 | `app/db.py:1106–1112` (`_update_daily_equity_only_core`) | `with ApexDB(...) as conn:` commits on context exit; `_advance_integrity_baseline(db_path, role, new_hash)` called **after** the block (separate connection) | Same publication window; confirms Tx1 and publication are not atomic. |
| D6 | `app/db.py:1172–1173` (`record_executed_trade`) and `:1289–1290` (`record_closed_trade_outcome`) | `_advance_integrity_baseline` invoked after `with ApexDB` block commits | Same publication window across all public mutation APIs. |
| D7 | `app/database_identity.py:281–286` (`_state_payload`) | Signs `{"version":1,"entries":state.get("entries",{})}` only; high-water values inside `entries` are covered by the envelope signature, but there is no per-value high-water authentication beyond that | F-01 (actual high-water values not independently authenticated) is **not resolved**; no per-value binding exists. |
| D8 | `app/database_identity.py:406–415` (`_check_rollback`) | `last = int(state.get(_state_key(...)))`; `except (TypeError, ValueError): last = None`; if `last is None` no rollback rejection occurs | Confirms F-02: malformed high-water value is coerced to `None`, silently bypassing rollback validation. Same defect in `content_integrity.py`. |
| D9 | `app/database_identity.py:489–494` (`enroll_database`) | Reads `state.get(canonical_path, 0)` — **path key**; while `_record_sequence:424` writes `dev:ino` key | Confirms F-09: enrollment and sequence recording use different keys; enrollment reads a path key that `_record_sequence` never writes. |
| D10 | `app/database_identity.py:485–486` (`enroll_database`) | Re-enrollment returns early, preserving the existing entry including any `recovery_references` | Confirms F-03: legacy recovery references survive re-enrollment; no independent operator-approval mechanism exists. |
| D11 | `app/content_integrity.py:206–214` (`_record_integrity_sequence`) | Same malformed-coercion pattern: `except (TypeError, ValueError): last = 0` | Confirms F-02 recurs in the integrity high-water path. |
| D12 | `app/content_integrity.py:391–458` (`publish_integrity_baseline`) | Opens its own `ApexDB(db_path)` connection **after** the caller's DB transaction has committed; predecessor continuity checked at `:434` against `entry.get("canonical_hash")` | Confirms F-05/F-07 publication window. Predecessor-continuity check is implemented but operates on the separate post-commit connection, so it cannot make commit+publication atomic. |
| D13 | `app/content_integrity.py:94–108` (`_read_integrity_manifest`) | Reads the manifest (version check, entries dict) and returns it; **never reads/validates the top-level `sequence` counter against any high-water state**; sequence is only incremented on write (`:456`, `:636`) | Confirms F-10: manifest top-level sequence counter is written but **unread** on the validation path (no anti-rollback for the manifest sequence itself). |
| D14 | `app/content_integrity.py:531–638` (`reestablish_integrity_baseline`) | Controlled recovery requires a pre-authorized `recovery_reference` and `expected_hash`; fails closed on mismatch | This is the closest thing to recovery, but it is an **enrollment-time/manual recovery helper**, not a startup recovery coordinator, not gated by a service lock, not tied to an IPC socket, and not invoked before accepting requests. |
| D15 | Search across all `app/*.py` for `flock`, `service.lock`, `singleton`, `nonce`, `socket`, `IPC`, `getpeereid`, `SO_PEERCRED`, `SOCK_STREAM`, `journal.lock`, `manifest.lock`, `recovery.lock`: **0 results** | No service-singleton lock, no IPC server, no Unix-domain socket, no nonce lock, no rank locks (2/4/5/6), no peer-credential authentication | The entire startup-recovery gate and IPC access-control model of REV8 §6–§7 is **absent from source**. |
| D16 | Search across all `app/*.py` for `def main`, `serve(`, `listen(`, `accept(`, `.bind(`: **0 results** (only `server_id` test constant and `BrokerDateAuthority`) | No service entry point, no socket listener, no accept loop | There is no request path at all; therefore no request path can be gated by recovery state or any lock. |
| D17 | `design/evidence-interface-v1.0.1/evidence_interface/replay.py:62` | A `recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1), ...)` table exists in a **design-directory evidence-interface module** | This `singleton` is a table row convention inside a design artifact, **not** a `flock`-based service-singleton lock, not wired to any IPC socket, not part of `app/`, not invoked at service startup. It does not implement any gate. |

**Conclusion from §4:** Zero of the startup-recovery gate properties, zero of the lock-hierarchy properties, and zero of the two-transaction lifecycle properties are implemented. The repository contains database mutation APIs and an integrity-manifest publication mechanism with a post-commit publication window, but no service, no IPC, no locks, no recovery coordinator, and no receipt table.

---

## 5. Startup-recovery gate analysis (critical challenge)

The challenge requires establishing whether the repository implements all of the following:

| # | Required property | Implemented? | Evidence |
|---|-------------------|--------------|----------|
| G1 | Service acquires the singleton lock before creating/exposing the IPC socket | **No** | No `service.lock` flock, no socket bind, no service entry point (D15, D16). |
| G2 | No client can submit or queue a mutation before recovery completes | **No** | No client request path, no recovery coordinator, no gating (D15, D16). |
| G3 | A second service instance cannot bypass the lock or expose another endpoint | **No** | No exclusive `flock` on `service.lock`; no socket ownership check; nothing prevents two processes (D15). |
| G4 | The lock remains held for the entire service lifetime | **No** | No lock exists to hold (D15). |
| G5 | Process crashes and restarts cannot expose a partially recovered service | **No** | No startup recovery run-before-accept; no socket-stale handling; no PID-liveness gate (D15, D16). |
| G6 | Recovery failure prevents the service from accepting requests | **No** | No recovery function is invoked at startup; no READY-state gate (D15, D16). |
| G7 | Socket permissions, stale socket handling, startup ordering, lock ownership coherent | **No** | No socket file, no socket ACL, no stale-socket unlink logic, no lock files (D15). |

### 5.1 Classification

**Startup-only recovery is classified as an architectural assumption, not a demonstrated property.** The repository contains no service process, no IPC socket, no singleton lock, and no recovery coordinator. Therefore the claim that "recovery is startup-only and must complete before the service accepts IPC requests" (REV8 decision #5) and the claim that "a service-singleton lock is expected to prevent concurrent service instances" (decision #6) are **unimplemented assumptions**.

### 5.2 Need for an explicit lifecycle state machine

Yes — the design needs an explicit lifecycle state machine such as `STARTING → RECOVERING → READY` with all mutation requests rejected unless `READY`. However, this need cannot be evaluated as "implemented" because:
- There is no IPC server to host the state machine.
- There is no socket to bind only in `READY`.
- There is no request path to reject in non-READY states.
- There is no recovery function to run in `RECOVERING`.

The state machine itself is an **additional unimplemented hypothesis**, not a correction grounded in existing code.

---

## 6. Transaction and lock lifecycle analysis

### 6.1 Proposed vs actual (REV8/REV11 vs repository)

| Phase | REV8/REV11 proposed acquisition/release | Actual repository implementation |
|-------|------------------------------------------|----------------------------------|
| Normal mutation — nonce lock (rank 1) | Acquire before mutation; hold to finalization; release last | **Not implemented.** No `transition_receipts`, no nonce lock table, no nonce single-use enforcement in source. |
| Normal mutation — per-db coord lock (rank 2) | `flock` on `<db>.lock`, held across Tx1 and reacquired for Tx2 | **Not implemented.** No `.lock` sidecar files, no `flock` anywhere (D15). |
| Normal mutation — SQLite tx lock (rank 3) | `BEGIN IMMEDIATE`; release at Tx1 COMMIT; reacquire for Tx2 after ranks 4/5 released | **Partially.** `BEGIN IMMEDIATE` used in mutation APIs (D4–D7) but rank 3 is not coordinated with any rank-2 flock, and publication uses a **separate connection after commit** (F-05/F-07 window). |
| Journal lock (rank 4) | `flock` on `journal.lock`, after Tx1 commit, before Tx2 | **Not implemented.** No journal file, no `journal.lock`, no append-only journal (D15). |
| Manifest lock (rank 5) | `flock` on `manifest.lock`, after journal, before Tx2 | **Partially.** Integrity manifest exists (`content_integrity.py`) but no `flock`; publication is a separate-connection atomic-rename (`_atomic_write_json` with `os.replace` + dir fsync in `database_identity.py:149–192`), not coordinated with rank 4 or any mutation lock. |
| Recovery lock (rank 6) | `flock` on `recovery.lock`; held entire recovery; serializes recovery instances | **Not implemented.** No `recovery.lock`, no recovery coordinator (D15). |

### 6.2 Specific challenges — answered from source

- **Is the nonce lock genuinely independent of SQLite?** N/A — no nonce lock exists in source. The design's claim that rank 1 is a persisted nonce row + advisory lock is unimplemented.
- **Can rank 1 be held safely across publication and Tx2?** Unverifiable — rank 1 does not exist in source.
- **Is rank 2 always held across the entire normal mutation operation?** Unverifiable — no rank-2 lock exists; mutation APIs use only `BEGIN IMMEDIATE` (rank 3 equivalent) with no cross-process coordination.
- **Can any path acquire rank 2 while holding rank 4 or 5?** No such path exists in source because ranks 2, 4, 5 do not exist. This is a specification gap, not a demonstrated safe path.
- **Can multiple database locks be acquired in deterministic order?** No — no per-database locks exist in source; the canonical `dev:inode` ordering (REV8 §7.4) is unimplemented.
- **Can a process hold one database lock while waiting for a global journal/manifest lock that another process needs while holding a conflicting database lock?** Cannot occur in source (no locks), but also cannot be prevented in source (no lock-order enforcement). Deadlock freedom is a hypothesis.
- **Are all releases in strict reverse acquisition order?** No lock acquisitions exist in source, so no release sequence exists to audit.
- **Are locks released after exceptions, cancellation, process death, timeout?** No locks exist in source. `ApexDB.__exit__` rolls back on exception and commits otherwise (db.py:152–159), so SQLite transactions are released at context exit — but this is rank 3 only, and publication after the block (D4–D7) is outside any transaction boundary.

### 6.3 Two-phase transaction status

The REV8 two-phase model (Tx1 commit → release rank 3 → journal/manifest → reacquire rank 3 for Tx2) is **not implemented**. There is a single transaction per public mutation API followed by a post-commit separate-connection publication (D4–D7). There is no Tx2, no `authorization_consumed` column, no `transition_receipts` row, no receipt signature. The `authorization_consumed = 0 → 1` lifecycle and nonce retirement exist only in `.md` documents.

---

## 7. Lock acquisition/release matrices

### 7.1 Proposed matrix (REV8/REV11 §7.6) — hypothesis only

| Code path | Locks acquired (canonical order) | Released | Implemented? |
|-----------|----------------------------------|----------|--------------|
| Normal mutation Tx1 | nonce(1) → per-db coord(2) → SQLite tx(3) | Reverse at Tx1 COMMIT: 3, then 2, then 1 at finalization | **No** |
| Normal mutation journal/manifest | journal(4) → manifest(5) (after Tx1 COMMIT released rank 3) | Reverse after Tx1 commit and before Tx2: 5, then 4 | **No** |
| Normal mutation Tx2/consumption | per-db coord(2) → SQLite tx(3) (after 4/5 released) | Reverse at Tx2 COMMIT: 3, then 2, then 1 | **No** |
| Enrollment | per-db coord(2) → SQLite tx(3) → journal(4) → manifest(5) | Reverse: 5, 4, 3, 2 | **No** (manifest write exists but no locks) |
| Recovery (one DB) | per-db coord(2) → SQLite tx(3) → journal(4 if needed) → manifest(5 if needed) → recovery(6) | Reverse: 6, 5, 4, 3, 2 | **No** |
| Recovery (multiple DBs) | per-db coord(2) sorted by canonical `dev:inode` → … → recovery(6) | Reverse | **No** |
| Backup | per-db coord(2) → journal(4) → manifest(5) | Reverse: 5, 4, 2 | **No** |
| Maintenance | per-db coord(2) → SQLite tx(3) → journal(4) → manifest(5) | Reverse: 5, 4, 3, 2 | **No** |
| Key rotation | per-db coord(2) → journal(4) → manifest(5) | Reverse: 5, 4, 2 | **No** |
| Journal repair | journal(4) [+ recovery(6) if during recovery] | Reverse | **No** |
| Manifest republishing | journal(4) → manifest(5) | Reverse: 5, 4 | **No** |

### 7.2 Actual matrix (repository)

| Code path | Locks acquired | Released | Implemented? |
|-----------|----------------|----------|--------------|
| Public mutation APIs (`insert_intent`, `record_executed_trade`, `record_closed_trade_outcome`, `reserve_apex_position`, `transition_position_reservation`, `release_*`) | SQLite `BEGIN IMMEDIATE` (implicit via `ApexDB` context) only | `COMMIT`/`ROLLBACK` at `ApexDB.__exit__` (db.py:152–159) | **Partially (rank 3 only)** |
| Integrity publication (`_advance_integrity_baseline`, `publish_integrity_baseline`) | Separate `ApexDB` connection (read-only identity checks); atomic-rename manifest write (`_atomic_write_json`) | None coordinated with mutation transaction | **No lock coordination** (F-05/F-07 window) |
| Service startup / socket / singleton / recovery | None | None | **Not implemented** |

---

## 8. Crash-state matrix

For each durable boundary, the repository state and the REV8/REV11 claim. "Repository" reflects actual source behavior; "REV8 claim" is the hypothesis.

| # | Boundary | Repository state (actual) | REV8/REV11 claim | Gap |
|---|----------|---------------------------|------------------|-----|
| C1 | Before Tx1 | No mutation transaction begun; integrity baseline read via `verify_integrity_baseline` | Nonce locked, rank 1+2 held, P verified | Ranks 1/2 not implemented; no request path |
| C2 | During Tx1 | `BEGIN IMMEDIATE` active; mutation + hash computed; **uncommitted** | EXECUTING; rank 3 held; mutation atomic | Rank 3 held but no rank 2 coordination; no receipt table |
| C3 | Immediately after Tx1 commit | Mutation durable (synchronous=FULL); publication **not yet done** (separate conn after commit, D4–D7) | COMMITTED; receipt durable; rank 3 released; publication pending | **Publication window exists** — crash here leaves committed-but-unpublished mutation with no recovery (F-05/F-07) |
| C4 | During post-commit verification | `verify_integrity_baseline` recomputes hash and compares to baseline | Recompute S == receipt S in fresh read tx | Receipt table absent; verification is baseline-vs-current, not receipt-vs-recomputed |
| C5 | During journal append | No append-only journal exists in source | Journal entry appended under rank 4 + fsync | Journal not implemented |
| C6 | After journal fsync | N/A (no journal) | Journal durable; `commit_confirmed=1` | Not implemented |
| C7 | During manifest replacement | Atomic rename + dir fsync via `_atomic_write_json` (database_identity.py:149–192) | Manifest replacement under rank 5; atomic rename + dir fsync | Atomic rename implemented but **not coordinated** with rank 4 or any mutation lock; no manifest sequence anti-rollback on read (F-10) |
| C8 | After manifest fsync, before dir fsync | `_atomic_write_json` fsyncs file then renames then fsyncs dir | Dir fsync after rename ensures directory entry durable | Implemented for manifest, but isolated from mutation lifecycle |
| C9 | After manifest publication | Manifest updated; DB already ahead; subsequent reads fail closed until baseline reconciled | PUBLISHED; manifest shows S | Publication not atomic with commit; crash between C3 and C9 unrecovered |
| C10 | Before Tx2 | N/A (no Tx2) | `authorization_consumed=0`; manifest shows S; nonce unretired | Tx2 not implemented; `authorization_consumed` column absent |
| C11 | During Tx2 | N/A | `BEGIN IMMEDIATE` reacquired after ranks 4/5 released; mark consumed | Not implemented |
| C12 | After Tx2 commit, before ack | N/A | CONSUMED+FINALIZED durable; nonce retired | Not implemented |

**Key crash gap:** A crash after Tx1 commit but before publication (C3→C9) leaves the mutation committed and unpublished. The repository has **no recovery coordinator** to reconcile from the committed receipt (there is no receipt table), so this state is unrecovered — contradicting REV8 §10.4/§11.4 which requires recovery to complete publication/consumption idempotently.

---

## 9. Multi-database concurrency analysis

### 9.1 Global sequence coherence

REV8/REV11 assumes a single coherent journal and manifest sequence maintained under global journal (rank 4) and manifest (rank 5) locks, with databases processed in canonical `dev:inode` order.

**Repository reality:** There is no global journal, no manifest lock, no per-database coordination lock, and no canonical multi-database ordering in source. The integrity manifest (`content_integrity.py`) tracks per-database `integrity_sequence` and a top-level `sequence`, but:
- The top-level `sequence` is incremented on write but **never validated on read** (D13) → no anti-rollback for the manifest sequence itself.
- Per-database `_record_sequence` uses a `dev:ino` key while enrollment reads a `path` key (D9) → sequence keys are inconsistent across code paths.
- Two concurrent mutations on different databases serialize only on SQLite's per-file writer lock, not on a global manifest lock → interleaved publication with no guaranteed sequence continuity.

### 9.2 Specific multi-database cases

| Case | REV8/REV11 expectation | Repository behavior | Status |
|------|------------------------|---------------------|--------|
| Two independent databases mutate concurrently | Both serialize on global manifest lock (rank 5); sequence continuity per DB | Each DB commits independently; publication via separate connections; no global serialization | **Not implemented; sequence continuity not guaranteed** |
| One DB under recovery while another has committed work | Recovery holds rank 2/6; other DB's committed work unaffected | No recovery coordinator; no per-DB locks | **Not implemented** |
| Recovery interrupted after reconciling one DB | Idempotent resume per-DB from committed receipts | No receipt table; no recovery coordinator | **Not implemented** |
| Global journal append succeeds, manifest publication fails | Recovery republishes manifest idempotently from journal | No journal; no recovery | **Not implemented** |
| Manifest published but Tx2 not committed | Recovery re-runs Tx2 to mark consumed idempotently | No Tx2; no receipt | **Not implemented** |
| Multiple DBs reference different predecessor sequence values | Global sequence enforces `successor.sequence == predecessor.sequence + 1` per DB | No predecessor/sequence validation at publication boundary | **Not implemented** |

### 9.3 Serialization requirement

Global publication **must** be serialized under a single manifest lock to preserve sequence continuity, and the canonical `dev:inode` ordering must be enforced to prevent deadlock. Neither exists in source. A startup gate (even if implemented) would **not** provide the required exclusion for concurrent mutations at runtime — it only excludes a second *service instance*, not concurrent requests within one instance. REV8 conflates instance-level exclusion with request-level serialization.

---

## 10. Adversarial scenarios (required 18 + extensions)

All scenarios below were evaluated against the **actual repository** (not the design document). For each: outcome.

| # | Scenario | Outcome in repository |
|---|----------|----------------------|
| A1 | Two simultaneous requests using the same nonce | **No nonce exists.** No nonce table, no nonce single-use, no request path. Nonce replay is not prevented or detected. |
| A2 | Two different nonces against one database | No nonce validation; two concurrent mutation APIs can run against the same DB file, serialized only by SQLite writer lock (no rank-2 coordination) → lost-update window not closed by design locks. |
| A3 | Two databases publishing concurrently | Each publication opens a separate connection; manifest written via atomic rename; no global manifest lock → concurrent publishes can interleave; top-level manifest sequence unvalidated on read (F-10). |
| A4 | Recovery starts while a mutation is in progress | **No recovery coordinator exists.** No recovery can "start"; no lock serializes recovery against mutation. |
| A5 | Service crashes after Tx1 commit | Mutation durable; publication pending (separate conn after commit); **no recovery** to complete publication → committed-but-unpublished state is unrecovered. |
| A6 | Service crashes after journal fsync | **No journal exists.** No journal tail to detect or reconcile. |
| A7 | Service crashes between manifest replacement and directory fsync | Manifest atomic rename + dir fsync exists in `_atomic_write_json`, but it is isolated from the mutation transaction; no cross-resource recovery. |
| A8 | Service crashes after publication but before Tx2 | **No Tx2.** `authorization_consumed` never transitions; no consumption recovery. |
| A9 | Recovery crashes while repairing a torn journal tail | **No journal; no recovery.** |
| A10 | A second recovery process starts during the first recovery | **No recovery process exists; no recovery lock (rank 6).** |
| A11 | A lock acquisition times out after earlier locks were acquired | **No locks exist.** SQLite `BEGIN IMMEDIATE` has no `timeout=` (D1, F-08) → `OperationalError` escapes as raw exception; no bounded retry, no fail-closed release sequence. |
| A12 | A forged receipt is presented during recovery | **No receipt table; no recovery.** Forged-row injection (REV8 attack 12) is not mitigated in source because receipts do not exist. |
| A13 | A valid receipt is replayed against the wrong database identity | **No receipts; no db_identity binding in a receipt.** |
| A14 | A database is restored from an older backup | Identity manifest binds fingerprint/dev:ino (partially); rollback state missing → `_check_rollback` fails closed (D8), but malformed high-water coerces to None bypassing the check (F-02). Recovery reference not pre-authorized (F-03) → controlled recovery fails closed requiring manual intervention. |
| A15 | A stale IPC socket remains after process death | **No IPC socket exists.** No stale-socket handling, no PID-liveness unlink, no bind retry. |
| A16 | Service startup fails after acquiring the singleton lock | **No singleton lock exists.** |
| A17 | A client attempts a mutation while service state is RECOVERING | **No service state; no RECOVERING state; no client request path.** All mutations reach the DB APIs directly with no gate. |
| A18 | A process attempts to bypass the normal service request path | **There is no normal service request path to bypass.** `app/db.py` mutation APIs are directly callable; direct file writes are blocked only by OS permissions (not shown as enforced for the DB file itself beyond `0600`/`0700` claims in docs). |

**Additional scenario A19:** A crash between Tx1 commit and publication leaves the mutation committed but unpublished. Repository behavior: publication is a separate post-commit connection (D4–D7); no recovery coordinator reconciles. **Result: unrecovered committed-but-unpublished state.** This directly contradicts REV8 §10.4/§11.4 and §15 crash row 6–12.

---

## 11. Findings ranked by severity

### 11.1 Implementation-gap findings (new)

| ID | Severity | REV8/REV11 section/claim | Finding | Reproduction / interleaving | Why it fails / is unproven | Required correction | Type |
|----|----------|--------------------------|---------|-----------------------------|---------------------------|---------------------|------|
| IG-01 | Critical | §6–§8, §14 (IPC, singleton lock, startup gate) | No service process, IPC socket, or service-singleton lock exists anywhere in `app/` or Python source (D15, D16). | Start two Python processes importing `app.db`; both can mutate the same DB concurrently with no exclusion. | The claim that a `flock` on `service.lock` serializes instances and gates the socket is unimplemented; no request path exists to gate. | Implement service entry point, exclusive `flock` on `service.lock` before socket bind, socket ACL/peer-cred, startup recovery before accept. | Implementation defect (absent) |
| IG-02 | Critical | §9–§11, §14 (two-transaction lifecycle, receipt, Tx2) | No `transition_receipts` table in schema (D3); no `authorization_consumed` column; no Tx2; no receipt signature; no nonce single-use. | Submit a mutation; no receipt row is written; no commit proof per §11.1 can be formed. | The entire Tx1→publication→Tx2 lifecycle and commit-proof mechanism have no schema or code support. | Add `transition_receipts` table, receipt write in Tx1, Tx2 consumption transaction, nonce retirement. | Implementation defect (absent) |
| IG-03 | Critical | §11.4, §15 (recovery after Tx1 commit) | No recovery coordinator runs before accepting requests; no idempotent completion of publication/consumption after a crash between Tx1 commit and Tx2. | Crash after Tx1 commit; restart; mutation remains committed-but-unpublished forever. | REV8 §10.4 requires recovery to complete publication/consumption idempotently; nothing in source performs recovery. | Implement startup recovery that reconciles committed receipts and completes pending publication/consumption before accepting requests. | Implementation defect (absent) |
| IG-04 | High | §7 (lock hierarchy ranks 1–6) | No `flock`-based per-database coordination lock (rank 2), no journal lock (rank 4), no manifest lock (rank 5), no recovery lock (rank 6). Canonical `dev:inode` ordering unimplemented. | Two concurrent mutation APIs against the same DB file are coordinated only by SQLite writer lock; no cross-process flock. | Lock-order deadlock freedom and cross-process serialization are hypotheses; no mechanism enforces them. | Implement `flock` sidecar locks per DB, journal.lock, manifest.lock, recovery.lock with canonical ordering and reverse release. | Implementation defect (absent) |
| IG-05 | High | §8 (IPC access control) | No socket, no ACL `u:apex-app:rw`, no peer-credential (`getpeereid`/`SO_PEERCRED`) check, no UID allowlist. | Any process able to reach the (non-existent) socket path would connect; `apex-app` reachability is not implemented. | REV8 §6.1–§6.8 access-control model is unimplemented; no mediation of mutation requests. | Implement socket bind with owner/mode/ACL and peer-cred UID validation at accept. | Implementation defect (absent) |

### 11.2 Pre-existing findings (re-confirmed against source, all OPEN)

| ID | Severity | Source confirmation | Status |
|----|----------|---------------------|--------|
| F-01 | High | `database_identity.py:281–286` signs only the `entries` envelope; no per-value high-water authentication (D7) | OPEN |
| F-02 | High | `database_identity.py:406–415` and `content_integrity.py:206–214` coerce malformed high-water to `None`/`0`, bypassing rollback validation (D8, D11) | OPEN |
| F-03 | High | `database_identity.py:485–486` re-enrollment preserves existing entry incl. `recovery_references` (D10) | OPEN |
| F-04 | High | No cross-process synchronization (`flock`) anywhere (D15) | OPEN |
| F-05 | High | Publication via separate connection after DB commit (D4–D7, D12) | OPEN |
| F-06 | Medium | Enrollment is non-atomic across DB+manifest+baseline (separate writes) | OPEN |
| F-07 | Medium | Concurrent mutations can be lost — no rank-2 coordination, no global manifest lock (D15) | OPEN |
| F-08 | Medium | `db.py:144` `sqlite3.connect` with no `timeout=`; raw `OperationalError` escapes (D1) | OPEN |
| F-09 | Medium | Enrollment reads `state.get(canonical_path,0)` while `_record_sequence` writes `dev:ino` (D9) | OPEN |
| F-10 | Low | Manifest top-level `sequence` written but never validated on read (`_read_integrity_manifest` at :94–108) (D13) | OPEN |

### 11.3 Evidence classification summary

- **Demonstrated repository facts:** D1–D17 (§4). These are source-verified and show the protocol is unimplemented.
- **Architecture hypotheses:** All of REV8 §4–§17 (lock hierarchy, IPC model, hash scope, state machine, commit proof, journal, risk-invariant enforcement) — explicitly admitted unimplemented in REV8 §19 ("None implemented").
- **Assumptions:** OS UID separation, `flock` release on process death, key custody, fsync-honoring filesystem, rank-3 reacquired only after ranks 4/5 released, Tx2 idempotency — none enforced in source.
- **Unverified claims:** Every REV8/REV11 claim about lock ordering, recovery behavior, crash matrix outcomes, and adversarial outcomes — none reproducible from source.

---

## 12. Minimum corrections required before REV12

These are prerequisites for the protocol to be *implementable*, not a redesign of REV8:

1. Implement the service entry point with an exclusive `flock` on `service.lock` acquired **before** creating/binding the IPC socket; hold for service lifetime; release on exit; PID-liveness stale-lock handling.
2. Implement the IPC Unix-domain socket with owner `apex-svc`, mode `0660`, ACL `u:apex-app:rw`, and peer-credential UID validation (`getpeereid`/`SO_PEERCRED`) at accept; reject all other UIDs.
3. Implement an explicit lifecycle state machine `STARTING → RECOVERING → READY`; run recovery in `RECOVERING`; accept mutation requests only in `READY`; recovery failure → fail closed, do not accept requests.
4. Implement the `transition_receipts` table and the `authorization_consumed` nonce lifecycle; write the receipt inside Tx1; implement Tx2 consumption as a second transaction reacquiring the SQLite lock only after journal/manifest locks are released.
5. Implement `flock`-based per-database coordination lock (rank 2), journal lock (rank 4), manifest lock (rank 5), recovery lock (rank 6) with canonical `dev:inode` ordering, strict reverse release, `finally`/timeout handling, and kernel release on process death.
6. Implement startup recovery that reconciles committed receipts (mark CONSUMED/FINALIZED), completes pending publication idempotently, and never replays a committed business mutation.
7. Make commit+publication atomic or recoverable: either publish within the same transaction boundary or guarantee recovery completes publication from committed receipts (close the F-05/F-07 window).
8. Fix F-01–F-10 and R701-01/R701-02 at the implementation level with per-finding evidence (malformed-coercion removal, path/inode key alignment, manifest sequence anti-rollback on read, timeout on `sqlite3.connect`).

---

## 13. Explicit list of unresolved assumptions

1. OS enforces UID separation; `apex-app` cannot regain DB write access via another process/helper (not enforced in source).
2. `flock`/`fcntl` locks are kernel-released on process death; stale lock files cleared by PID-liveness check (no `flock` exists in source).
3. Service key custody holds (`0400`, apex-svc only) (key custody claims in docs; not verified as enforced for the DB file).
4. SQLite WAL with `synchronous=FULL` and an fsync-honoring filesystem (`synchronous=FULL` is set, D2; filesystem behavior not verified).
5. Rank 3 (`BEGIN IMMEDIATE`) is reacquired for Tx2 only after ranks 4 and 5 are released (no ranks 4/5 exist; Tx2 does not exist).
6. Tx2 consumption is idempotent across the crash boundary (Tx2 does not exist).
7. Recovery is startup-only and completes before accepting requests (no recovery, no service).
8. A service-singleton lock prevents concurrent instances (no singleton lock).
9. Global publication serialized under a single manifest lock preserves sequence continuity (no manifest lock).
10. The offline verifier exists as a separate process with no write access (no verifier process in source).

---

## 14. Safety and delivery conformance

- Documentation only: this report is the sole artifact; no source, test, CI, config, deployment, runtime, database, VPS, broker, MT5, or XM files modified.
- REV11 source document `B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` was **not modified**.
- PR #1 and PR #3 not touched.
- B-18 remains BLOCKED; this report does not unblock anything.
- No implementation, deployment, or live execution performed.
- Review branch `review/b18-independent-protocol-architecture-challenge` created from exact starting SHA `26f1d233e2181130512d5fc7dfa04266ce9afd43` (parent `163c7ee3778fbbfc79400d55decb57ff55d882b0`); existing remediation branch `remediation/b18-r7-01-mutation-authorization` not modified.

---

## 15. Git delivery record (to be completed on push)

| Field | Value |
|-------|-------|
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Review branch | `review/b18-independent-protocol-architecture-challenge` |
| Starting SHA | `26f1d233e2181130512d5fc7dfa04266ce9afd43` |
| Parent SHA | `163c7ee3778fbbfc79400d55decb57ff55d882b0` |
| Commit SHA | (to be filled after commit) |
| Remote HEAD after push | (to be verified after push) |
| Changed-file list | `B18_INDEPENDENT_PROTOCOL_ARCHITECTURE_CHALLENGE.md` only |
| Diff statistics | (to be filled after commit) |
| Commit URL | (to be filled after push) |
| Report URL | (to be filled after push) |
| Push status | (to be verified after push; never claim without remote ref verification) |

---

## Reviewer attestation

I did not author REV8–REV11 and did not rely on any prior agent's conclusions. Every repository fact above was verified by reading the on-disk source at the cited file:line. Every claim that is not source-verified is explicitly classified as an architecture hypothesis, assumption, or unverified claim. The executive verdict is **FAIL** because the startup-recovery gate, lock hierarchy, IPC access control, two-transaction lifecycle, and recovery coordinator are absent from the inspected tree; startup-only recovery is an architectural assumption, not a demonstrated property.
