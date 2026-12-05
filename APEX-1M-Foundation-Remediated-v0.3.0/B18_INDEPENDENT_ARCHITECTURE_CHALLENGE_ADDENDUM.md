# APEX-1M — B-18 Independent Architecture Challenge Addendum

## Document control

| Field | Value |
|-------|-------|
| Output file | `APEX-1M-Foundation-Remediated-v0.3.0/B18_INDEPENDENT_ARCHITECTURE_CHALLENGE_ADDENDUM.md` |
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Review branch | `review/b18-independent-architecture-addendum` |
| Branch base (exact, verified) | `fdb3d826269a07676009463b7916240f1a19221a` (first independent review commit) |
| Branch base parent | `163c7ee3778fbbfc79400d55decb57ff55d882b0` |
| REV11 baseline (verified remote tip) | `26f1d233e2181130512d5fc7dfa04266ce9afd43` |
| Primary reviewed branch | `remediation/b18-r7-01-mutation-authorization` (remote HEAD = `26f1d233...`, equals REV11 baseline) |
| Primary document under challenge | `APEX-1M-Foundation-Remediated-v0.3.0/B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` (REV8/REV11) |
| First independent review report | `APEX-1M-Foundation-Remediated-v0.3.0/B18_INDEPENDENT_PROTOCOL_ARCHITECTURE_CHALLENGE.md` |
| Classification | Architecture review only — documentation; no source, test, CI, config, deployment, database, VPS, broker, MT5, or XM changes |
| Safety status | SHADOW_SIM only; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; Phase B NOT AUTHORIZED; DEMO NOT AUTHORIZED; B-18 BLOCKED; no MT5/XM/broker/VPS/SSH/Wine/systemd; PR #1 and PR #3 untouched |
| Review mode | Adversarial, fresh reviewer — did not author REV8–REV11, does not rely on prior reviewer conclusions |

---

## 1. Remote ref verification (performed before work)

All three required remote refs were fetched and verified against the required SHAs:

| Ref | Required SHA | Verified remote SHA | Match |
|-----|-------------|---------------------|-------|
| `origin/review/b18-independent-protocol-architecture-challenge` | `fdb3d826269a07676009463b7916240f1a19221a` | `fdb3d826269a07676009463b7916240f1a19221a` | Yes |
| `origin/remediation/b18-r7-01-mutation-authorization` | `26f1d233e2181130512d5fc7dfa04266ce9afd43` | `26f1d233e2181130512d5fc7dfa04266ce9afd43` | Yes |
| REV11 baseline object `26f1d233...` | `26f1d233e2181130512d5fc7dfa04266ce9afd43` | object type `commit`, exists | Yes |

The new branch `review/b18-independent-architecture-addendum` was created from `fdb3d826269a07676009463b7916240f1a19221a` (the first independent review commit), not from the remediation branch. REV11 and the first independent report were not modified.

---

## 2. Verdicts (separate and independent)

### Verdict A — Architecture design: CONDITIONAL PASS

The proposed REV8/REV11 protocol is internally coherent as a paper design for the normal mutation path and the lock-ordering hierarchy (ranks 1–6, ascending order, no reverse acquisition). However, it is **not sufficiently specified for deterministic implementation** in these areas:

- **Global publication ordering** (§4 of this addendum): whether the global sequence is allocated before or after Tx1, whether it is reserved transactionally, and how two databases publishing concurrently preserve sequence continuity are unspecified.
- **Recovery progress marker** (§5): recovery is described as crash-interruptible but no durable progress marker is specified; recovery must reconstruct intent from committed receipts and journal/manifest state alone, which is underspecified for the case where a crash interrupts recovery itself.
- **Service lifecycle** (§6): the `STARTING → REVCOVERING → READY` lifecycle is sketched but socket creation timing, listen-backlog gating, stale-socket removal, second-process binding, and shutdown draining are not specified precisely enough to implement and test.

The design is **not FAIL** because the core mechanisms (hash chain, predecessor verification, receipt-in-transaction, two-phase Tx1/Tx2, lock ordering) are internally consistent. It is **not PASS** because the three specification gaps above are concrete, not trivial, and would produce non-deterministic implementations if resolved differently by different implementers.

### Verdict B — Repository implementation readiness: NOT IMPLEMENTED

The repository does **not** implement the proposed architecture. Source-verified facts (each cited at file:line in §3):

- No service entry point (`def main`, `serve`, `listen`, `accept`, socket bind): 0 results across `app/*.py` (§3, D16).
- No IPC socket, no Unix-domain socket, no `service.lock` flock, no singleton lock (§3, D15).
- No nonce lock, no rank-2 per-database coordination lock, no rank-4 journal lock, no rank-5 manifest lock, no rank-6 recovery lock (§3, D15).
- No `transition_receipts` table in schema (`app/db.py` SCHEMA_SQL lines 162–280; §3, D3).
- No `authorization_consumed` column, no nonce lifecycle, no Tx2 (§3, D3).
- No recovery coordinator; `reestablish_integrity_baseline` in `content_integrity.py:531–638` is a manual controlled-recovery helper, not a startup recovery coordinator (§3, D14).
- Public mutation APIs (`insert_intent` at `db.py:666–675`, `update_daily_equity_only_core` at `db.py:1106–1112`, `record_executed_trade` at `db.py:1172–1173`, `record_closed_trade_outcome` at `db.py:1289–1290`) each do `BEGIN IMMEDIATE` → mutation → `COMMIT` → `_advance_integrity_baseline(...)` via a **separate connection after commit**. This is the F-05/F-07 publication window, implemented but not atomic.

**Relationship between the verdicts:** Verdict A assesses whether the *paper protocol* is sound; Verdict B assesses whether the *repository* implements it. They are independent: an architecture can be conditionally sound (Verdict A) while the implementation is absent (Verdict B). Conversely, an implementation could exist for an unsound architecture. Neither verdict implies the other. The correct reading: the protocol has a coherent core but underspecified gaps; the repository implements none of the service/lock/recovery infrastructure and only a non-atomic publication window of the data plane.

---

## 3. Demonstrated repository facts (source-verified)

| # | File:line | What the source shows | Classification |
|---|-----------|----------------------|----------------|
| D1 | `app/db.py:144` | `sqlite3.connect(self.db_path)` with **no `timeout=`** | Demonstrated fact |
| D2 | `app/db.py:146` | `PRAGMA synchronous=FULL` set per connection | Demonstrated fact |
| D3 | `app/db.py:152–159` | `ApexDB.__exit__`: rollback on exception, commit otherwise, then close | Demonstrated fact |
| D4 | `app/db.py` SCHEMA_SQL lines 162–280 | Schema contains `daily_risk_state`, `order_intents`, `trades`, `trade_features`, `broker_audit_log`, `processed_deals`, `executed_trades`, `logical_trade_outcomes`, `position_reservations`, `daily_risk_state_history`. **No `transition_receipts` table.** | Demonstrated fact |
| D5 | `app/db.py:666–675` (`insert_intent`) | `BEGIN IMMEDIATE` → insert → `compute_integrity_hash(conn)` → `COMMIT` → `_advance_integrity_baseline(...)` via separate call after commit | Demonstrated fact |
| D6 | `app/db.py:1106–1112` (`_update_daily_equity_only_core`) | `with ApexDB(...)` commits on context exit; `_advance_integrity_baseline(db_path, role, new_hash)` called **after** the block (separate connection) | Demonstrated fact |
| D7 | `app/db.py:1172–1173` (`record_executed_trade`) and `:1289–1290` (`record_closed_trade_outcome`) | `_advance_integrity_baseline` invoked after `with ApexDB` block commits | Demonstrated fact |
| D8 | `app/database_identity.py:281–286` (`_state_payload`) | Signs `{"version":1,"entries":state.get("entries",{})}` only; high-water values inside `entries` are covered by the envelope signature | Demonstrated fact |
| D9 | `app/database_identity.py:406–415` (`_check_rollback`) | `last = int(state.get(_state_key(...)))`; `except (TypeError, ValueError): last = None`; if `last is None` no rollback rejection occurs | Demonstrated fact |
| D10 | `app/database_identity.py:421–431` (`_record_sequence`) | `_state_key(canonical_path, identity)` returns `dev:ino` when identity present; writes `state["dev:ino"] = sequence` | Demonstrated fact |
| D11 | `app/database_identity.py:489–491` (`enroll_database`) | Reads `state.get(canonical_path, 0)` — **path key**; `_record_sequence` writes `dev:ino` key | Demonstrated fact |
| D12 | `app/database_identity.py:485–486` (`enroll_database`) | Re-enrollment returns early, preserving existing entry including `recovery_references` | Demonstrated fact |
| D13 | `app/content_integrity.py:206–214` (`_record_integrity_sequence`) | Same malformed-coercion: `except (TypeError, ValueError): last = 0` | Demonstrated fact |
| D14 | `app/content_integrity.py:391–458` (`publish_integrity_baseline`) | Opens its own `ApexDB(db_path)` connection **after** the caller's DB transaction committed; predecessor continuity checked at `:434` against `entry.get("canonical_hash")` | Demonstrated fact |
| D15 | `app/content_integrity.py:94–108` (`_read_integrity_manifest`) | Reads manifest (version check, entries dict); **never reads/validates top-level `sequence`**; sequence only incremented on write (`:456`, `:636`) | Demonstrated fact |
| D16 | `app/content_integrity.py:531–638` (`reestablish_integrity_baseline`) | Controlled recovery requires pre-authorized `recovery_reference` and `expected_hash`; fails closed on mismatch; is an enrollment-time/manual recovery helper, not a startup recovery coordinator | Demonstrated fact |
| D17 | `app/database_identity.py:149–193` (`_atomic_write_json`) | Temp file + `os.write` + `os.fsync(fd)` + `os.replace` + directory `os.fsync`; atomic manifest write | Demonstrated fact |
| D18 | `app/content_integrity.py:21–28` (module docstring) | "The database transaction and the external integrity record are separate persistence resources and cannot be committed atomically. Publication happens after the DB commit." | Demonstrated fact (docstring) |
| D19 | Search across `app/*.py` for `flock`, `service.lock`, `singleton`, `nonce`, `socket`, `IPC`, `getpeereid`, `SO_PEERCRED`, `SOCK_STREAM`, `journal.lock`, `manifest.lock`, `recovery.lock`: 0 results | No service-singleton lock, no IPC server, no Unix-domain socket, no nonce lock, no rank locks (2/4/5/6) | Demonstrated fact (absence) |
| D20 | Search across `app/*.py` for `def main`, `serve(`, `listen(`, `accept(`, `.bind(`: 0 results | No service entry point, no socket listener, no accept loop | Demonstrated fact (absence) |

**No source was modified.** All facts above were verified by reading on-disk source at the cited file:line.

---

## 4. Reassessment of the first report's technical claims

### 4.1 SQLite writer serialization (challenge to first report's lost-update claim)

**First report's claim (paraphrased):** Concurrent mutation APIs may have a lost-update window because rank-2 coordination locks are absent.

**Assessment: Not demonstrated as a data-corruption defect. Corrected to "unimplemented architectural mechanism."**

Source-verified analysis:

- `BEGIN IMMEDIATE` serializes SQLite writers for a given database file. Every public mutation API (`insert_intent` at D5, `update_daily_equity_only_core` at D6, `record_executed_trade` at D7, `record_closed_trade_outcome` at D7) uses `BEGIN IMMEDIATE` inside `ApexDB` (which commits/rolls back at `__exit__`, D3). SQLite's RESERVED→EXCLUSIVE locking means only one writer holds the database write lock at a time. A second `BEGIN IMMEDIATE` on the same database blocks or fails with `SQLITE_BUSY` until the first writer commits/rolls back.

- Exact read/modify/write sequences in current mutation APIs:
  1. `insert_intent` (`db.py:666–675`): `BEGIN IMMEDIATE` → `INSERT INTO order_intents` → `compute_integrity_hash(conn)` (reads current state) → `COMMIT`.
  2. `update_daily_equity_only_core` (`db.py:1100–1112`): `BEGIN IMMEDIATE` → `UPDATE daily_risk_state` (reads stored values, computes new values) → `COMMIT`.
  3. `record_executed_trade` (`db.py:1166–1173`): `BEGIN IMMEDIATE` → inserts/updates trades + `UPDATE daily_risk_state SET trades_today=trades_today+1` → `COMMIT`.
  4. `record_closed_trade_outcome` (`db.py:1283–1290`): `BEGIN IMMEDIATE` → `UPDATE daily_risk_state` (loss_streak, max_loss_streak, cooldown) → `SELECT` → `COMMIT`.

- Is SQLite writer serialization sufficient for each operation?
  - For **single-database, single-process mutations**: Yes, `BEGIN IMMEDIATE` prevents lost updates between concurrent writers on the same database file. The read/modify/write happens inside one transaction with an EXCLUSIVE lock at commit; no other writer can interleave.
  - For **cross-process coordination outside SQLite**: No — `BEGIN IMMEDIATE` only serializes SQLite writers. It does not coordinate the post-commit publication step (`_advance_integrity_baseline` via separate connection, D5–D7), which is a separate persistence resource. Two processes could both commit mutations and then both publish, interleaving manifest writes. This is a **publication ordering** problem, not a lost-update problem.
  - For **cross-database operations**: No — `BEGIN IMMEDIATE` is per-database-file. No global serialization exists.

- **No reproducible lost-update interleaving exists** for the mutation APIs themselves because `BEGIN IMMEDIATE` prevents concurrent writers on the same database. The first report's claim conflates "missing advisory lock" with "lost update." SQLite writer serialization already prevents lost updates at the database level.

- **What the rank-2 lock would add** (beyond SQLite writer serialization): cross-process coordination for enrollment, backup, manifest touches for that database, and serialization of non-SQLite operations (publication, journal append) against mutations on the same database. It is an **additional coordination guarantee**, not a substitute for missing lost-update protection.

**Correction:** The missing rank-2 lock is classified as an **unimplemented architectural mechanism**, not a proven data-corruption defect. No concrete lost-update sequence can be constructed against the current mutation APIs because `BEGIN IMMEDIATE` serializes writers.

### 4.2 Signed high-water state (clarification)

**Which exact values are signed?** The `_state_payload` (D8) signs `{"version":1,"entries":state.get("entries",{})}`. The entire `entries` mapping — including every high-water value inside it — is covered by the envelope signature (`sig` computed over `_state_payload(state)` at `_write_state:300`). The signature is over the canonical JSON serialization of the whole `entries` dict.

**Whether the entire entries mapping is authenticated:** Yes — the `sig` covers the complete `entries` mapping as a unit. Any change to any value inside `entries` invalidates `sig`. The first report's use of "not authenticated" is **incorrect** if applied to values inside `entries`.

**Whether a valid old signed envelope can be replayed:** Yes. `_check_rollback` (D9) reads `last = state.get(_state_key(...))` and rejects only `int(sequence) < last`. An old signed envelope with a sequence <= the recorded high-water passes; an old envelope with a sequence > recorded high-water would be accepted and advance the high-water backward relative to a newer state that was never recorded. Rollback resistance depends on `_check_rollback` being called on every trust-boundary crossing and on the high-water being monotonically advanced — but malformed coercion (D9) bypasses it.

**Whether sequence monotonicity is independently anchored:** No. The high-water is stored inside the same signed state file that `_write_state` rewrites atomically. There is no external anchor (e.g., a separate monotonic counter or journal) that enforces monotonicity independently of the signed state. The manifest top-level `sequence` (D15) is written but never validated on read, so it cannot anchor monotonicity.

**Whether missing, malformed, or rolled-back values can bypass validation:**
- Missing: `_check_rollback` raises `DatabaseIdentityError` when `last is None` (key absent) — fails closed. **Not bypassed.**
- Malformed: `except (TypeError, ValueError): last = None` → if `last is None`, no rollback rejection occurs → **bypassed**. Same in `content_integrity.py:206–214` where `last = 0` on coercion failure → a malformed value resets the high-water to 0, allowing any sequence to pass.
- Rolled-back: an old signed envelope with a lower sequence than a previously seen one is rejected only if `_check_rollback` is called and the high-water is intact. If the high-water itself was rolled back (malformed coercion reset it to 0), rollback is not detected.

**The actual security property missing:** It is **not** "high-water values are unauthenticated" (they are, inside the envelope). The missing properties are: (1) **rollback resistance under malformed input** (coercion to `None`/`0` bypasses the check), and (2) **independent monotonicity anchor** (no external enforcement of sequence monotonicity beyond the signed state file itself). The defect is a combination of **freshness** (replay of old envelopes when high-water is reset) and **rollback resistance** (malformed coercion defeats the high-water guard), not authenticity.

### 4.3 Manifest sequence (top-level `sequence`)

**Determination:** The unread top-level manifest sequence is **not independently security-critical** if authenticated per-database entries and predecessor hashes are correctly validated on every read. Per-database `integrity_sequence` and `canonical_hash` (each signed per entry, D14) plus predecessor-continuity checks (`publish_integrity_baseline` at `:434` compares current hash to `entry.get("canonical_hash")`) already provide anti-rollback per database. The top-level `sequence` is a write-only counter (incremented on every manifest write at `:456` and `:636`, never read on validation at `:94–108`) and adds no additional protection beyond what per-database signed entries provide.

**Rollback/replay example if claiming an exploitable defect:** A rollback of the manifest file to an older version would restore an older top-level `sequence` and older per-database entries. Since `_read_integrity_manifest` (D15) never compares the restored top-level `sequence` against any durable high-water, the rollback is undetected at the manifest level. However, per-database `canonical_hash` values in the rolled-back manifest would still need to match the current database state for `publish_integrity_baseline` to proceed (`:434` predecessor check). A rolled-back manifest whose `canonical_hash` matches the current DB state is benign (it represents a previously authenticated state). A rolled-back manifest whose `canonical_hash` does NOT match the current DB state is rejected by `:434`. So the unread top-level sequence is **not exploitable for a rollback that passes validation** — the per-database signed entries are the real protection.

**Classification:** The manifest top-level `sequence` is a **write-only informational counter**, not an independent security control. No separate defect exists for it beyond the general F-10 (unread sequence). F-10 is confirmed as a documentation/specification gap but not an exploitable rollback vector given the per-database signed-entry protection.

### 4.4 Publication gap (atomicity, durability, detectability, recoverability, idempotency)

Current sequence (source-verified): SQLite mutation `COMMIT` → separate `_advance_integrity_baseline`/`publish_integrity_baseline` call via separate connection (D5–D7, D14).

| Property | Status in repository | Analysis |
|----------|---------------------|----------|
| **Atomicity** | Absent | DB commit and external publication are separate persistence resources (D18 docstring confirms). No two-phase commit, no transaction spanning SQLite + manifest file. |
| **Durability** | Partial | DB commit with `synchronous=FULL` is durable (D2). Manifest write uses `_atomic_write_json` with file fsync + rename + dir fsync (D17) — durable once complete. But the *pair* (commit + publication) is not durable atomically. |
| **Detectability** | Partial | `verify_integrity_baseline` recomputes hash and compares to baseline; mismatch → fail closed. A committed-but-unpublished mutation is detectable on next read (baseline is stale). |
| **Recoverability** | Absent | No recovery coordinator runs at startup. `reestablish_integrity_baseline` (D16) is a manual controlled-recovery helper requiring operator-supplied `recovery_reference` and `expected_hash`. It is not invoked automatically. |
| **Idempotency** | Absent | No publication-intent record; no idempotent republication from committed receipts (no receipt table, D4). |

**Exact post-crash state** (crash after Tx1 commit, before publication): Database contains committed mutation newer than the authenticated baseline. The baseline file still holds the predecessor hash. No receipt exists (no receipt table). On restart, `verify_integrity_baseline` would detect mismatch and fail closed. There is **no automatic recovery** to complete publication. The state is **not permanent data loss** — the mutation is durable in SQLite — but it is **unrecovered** without manual intervention (`reestablish_integrity_baseline` with operator-supplied `expected_hash`).

**Do not equate crash window with permanent data loss:** The committed mutation is durable. The gap is that publication is not completed and no automatic mechanism completes it. The defect is **detectability without automatic recoverability**, not proven permanent loss.

---

## 5. Normal mutation protocol interleaving analysis (challenge to §14 of REV8/REV11)

Proposed sequence (REV8/REV11 §14):
1. Acquire nonce lock (rank 1).
2. Acquire per-database coordination lock (rank 2).
3. Acquire SQLite transaction (rank 3).
4. Validate authorization and predecessor state.
5. Perform business mutation and write transition receipt.
6. Commit Tx1 and release rank 3.
7. Verify committed receipt.
8. Acquire journal rank 4.
9. Acquire manifest rank 5.
10. Publish journal and manifest.
11. Release rank 5, then rank 4.
12. Reacquire SQLite transaction rank 3 while retaining ranks 1 and 2.
13. Mark authorization consumed/finalized.
14. Commit Tx2.
15. Release rank 3, rank 2, rank 1.

**Critical observation:** None of ranks 1, 2, 4, 5, 6 exist in source (D19, D20). Rank 3 (`BEGIN IMMEDIATE`) exists (D1–D3). Tx2 does not exist (D4). The entire sequence is a **protocol hypothesis**, not implemented. Interleavings below are **hypothetical**, constructed against the proposed protocol, not against source behavior.

### 5.1 Two operations on the same database

Op A and Op B on DB X.

| Step | Op A | Op B | Lock state |
|------|------|------|------------|
| 1 | Acquire rank 1 (nonce A) | | A holds 1 |
| 2 | Acquire rank 2 (DB X) | | A holds 1,2 |
| 3 | Acquire rank 3 (Tx1, DB X) | | A holds 1,2,3 |
| 4 | | Block on rank 2 (DB X) — flock is exclusive | B waits on 2 |
| 5 | Commit Tx1, release rank 3 | | A holds 1,2 |
| 6 | Acquire rank 4 (journal) | | A holds 1,2,4 |
| 7 | Acquire rank 5 (manifest) | | A holds 1,2,4,5 |
| 8 | Publish journal+manifest | | A holds 1,2,4,5 |
| 9 | Release rank 5, then rank 4 | | A holds 1,2 |
| 10 | Reacquire rank 3 (Tx2) | | A holds 1,2,3 |
| 11 | Mark consumed, commit Tx2 | | A holds 1,2,3 |
| 12 | Release rank 3, rank 2, rank 1 | | B acquires 2 |

**Result:** Safe — rank 2 (`flock`) serializes. B waits until A fully completes. No deadlock.

### 5.2 Two operations on different databases

Op A on DB X, Op B on DB Y.

| Step | Op A | Op B |
|------|------|------|
| 1 | Acquire rank 1 (nonce A) | Acquire rank 1 (nonce B) |
| 2 | Acquire rank 2 (DB X) | Acquire rank 2 (DB Y) |
| 3 | Acquire rank 3 (Tx1, DB X) | Acquire rank 3 (Tx1, DB Y) |
| 4 | Commit Tx1, release rank 3 | Commit Tx1, release rank 3 |
| 5 | Acquire rank 4 (journal) | Acquire rank 4 (journal) — blocks if A holds it |
| 6 | Acquire rank 5 (manifest) | (waiting on rank 4) |
| 7 | Publish, release 5, then 4 | Acquires rank 4, then 5, publishes |

**Result:** Safe for rank 2/3 (per-database, independent). **Contention on rank 4/5 (global journal/manifest locks)** serializes publication globally. Two databases commit in one order (X then Y, or concurrently) but publish in lock order (whichever acquires rank 4 first). This is the publication-ordering problem: commit order ≠ publish order is possible.

### 5.3 Two operations sharing a nonce

Op A and Op B both present nonce N.

| Step | Op A | Op B |
|------|------|------|
| 1 | Acquire rank 1 (nonce N) | Block on rank 1 (nonce N) |
| 2 | ... complete Tx1, Tx2, release rank 1 at step 15 | (waiting) |
| 3 | Release rank 1 | Acquire rank 1 (nonce N) |
| 4 | | Proceeds — but nonce N is already consumed (authorization_consumed=1) |

**Result:** Rank 1 serializes nonce use. Op B acquires rank 1 after Op A releases it, but must then discover nonce N is consumed (step 4 validation fails). Safe if nonce-consumption check happens after rank 1 acquisition. **Hypothetical** — no nonce table exists (D4).

### 5.4 Two operations publishing to global journal and manifest

Op A (DB X) and Op B (DB Y) both past Tx1, publishing concurrently.

| Step | Op A | Op B |
|------|------|------|
| 1 | Acquire rank 4 (journal) | Block on rank 4 |
| 2 | Acquire rank 5 (manifest) | (waiting on rank 4) |
| 3 | Publish journal entry (seq N) | |
| 4 | Publish manifest (seq N) | |
| 5 | Release rank 5, then rank 4 | Acquire rank 4 |
| 6 | | Acquire rank 5, publish journal entry (seq N+1), publish manifest |

**Result:** Safe — global journal/manifest locks serialize publication. Sequence continuity preserved **if** the sequence is allocated under rank 4/5 and incremented atomically with publication. **Underspecified:** whether sequence is allocated before or after Tx1, and whether it is reserved transactionally (§4 of this addendum §4.4/section 6 below).

### 5.5 Operation holding rank 2 while waiting for rank 4

| Step | Op A (mutation on DB X) | Op B (publication for DB Y) |
|------|------------------------|----------------------------|
| 1 | Acquire rank 1 (nonce A) | |
| 2 | Acquire rank 2 (DB X) | |
| 3 | Acquire rank 3 (Tx1), commit, release rank 3 | |
| 4 | | Acquire rank 4 (journal) |
| 5 | Block on rank 4 (journal) — held by B | Hold rank 4 |
| 6 | | Acquire rank 5 (manifest), publish, release 5, release 4 |
| 7 | Acquire rank 4, publish, release 5, release 4 | |
| 8 | ... Tx2 ... release 2, release 1 | |

**Result:** Safe — linear wait. Op A holds rank 2 while waiting for rank 4; Op B holds rank 4 but does not need rank 2. No circular wait because B never requests rank 2. **But:** if B also needs rank 2 (DB Y) while holding rank 4, and A needs rank 4 while holding rank 2 (DB X), deadlock is possible only if B holds rank 2(Y) and waits for rank 4 while A holds rank 2(X) and waits for rank 4 — but both wait on the *same* rank 4, so one serializes. No circular wait unless B holds rank 2(X) — impossible, flock is exclusive per lock file.

**Starvation risk:** A holds rank 2 (DB X) for the entire duration of publication (steps 4–7), blocking any other operation on DB X during journal/manifest publication. This is **reduced concurrency**, not deadlock. Rank 2 is held across publication, which is a design choice that serializes per-DB operations end-to-end.

### 5.6 Operation holding rank 4 while waiting for rank 5

| Step | Op A | Op B |
|------|------|------|
| 1 | Acquire rank 4 (journal) | |
| 2 | Block on rank 5 (manifest) | Acquire rank 5 (manifest) |
| 3 | (waiting) | Publish, release rank 5 |
| 4 | Acquire rank 5 | |

**Result:** Safe — rank 5 is exclusive; A waits for B. B never needs rank 4 while holding rank 5 (B would have acquired 4 before 5 per canonical order). No inversion.

### 5.7 Recovery interacting with an in-flight mutation

Recovery (Option B per REV8 §7.2): rank 2 → rank 3 → rank 4 → rank 5 → rank 6.

| Step | Mutation Op A (DB X) | Recovery R |
|------|---------------------|-----------|
| 1 | Acquire rank 2 (DB X) | |
| 2 | Acquire rank 3 (Tx1) | |
| 3 | Commit Tx1, release rank 3 (hold 1,2) | |
| 4 | | Block on rank 2 (DB X) — held by A |
| 5 | Acquire rank 4 (journal), rank 5 (manifest), publish | |
| 6 | Reacquire rank 3 (Tx2), commit, release 3,2,1 | Acquires rank 2 |
| 7 | | Acquire rank 3, 4, 5, 6; reconcile; release reverse |

**Result:** Safe — recovery serializes behind rank 2. **But:** recovery holds rank 3 (write transaction) for its entire duration (Option B), which blocks mutations on that DB during recovery. This is accepted trade-off per REV8 §7.2.

### 5.8 Backup, enrollment, maintenance, key rotation interacting with publication

All follow rank 2 → (rank 3) → rank 4 → rank 5 acquisition (REV8 §7.6 matrix). They acquire rank 2 first on their target DB, so they serialize with mutations on that DB. Publication (rank 4/5) is global, so two maintenance operations on different DBs serialize on rank 4/5. No deadlock (ascending order). **Hypothetical** — none implemented.

### 5.9 Retaining rank 1 and rank 2 across publication and Tx2

**Starvation:** Rank 2 held for the full operation (Tx1 → publication → Tx2) serializes all operations on that DB end-to-end. A long publication (journal fsync + manifest fsync) blocks other operations on that DB for the whole duration. Not deadlock, but **reduced throughput / head-of-line blocking** on that DB.

**Lock inversion:** No inversion in the proposed sequence — ranks acquired ascending (1→2→3, release 3, acquire 4→5, release 4/5, reacquire 3, release all). Rank 3 is never acquired while 4 or 5 held. No cycle.

**Resource exhaustion:** Each operation holds two flock file descriptors (rank 2 sidecar + potentially rank 4/5 global) plus rank 1 nonce lock for its full duration. Under high concurrency, file descriptor consumption is bounded by concurrent operations. Not exhaustion under normal load.

**Deadlock:** No deadlock in the proposed sequence (strict ascending order within each phase; rank 3 released before 4/5 acquired; reacquired only after 4/5 released). **However**, this conclusion depends on **advisory-lock semantics** (`flock` is exclusive, kernel-released on process death) and **single-process assumption** (all operations go through one service that enforces the order). If two service instances exist (no singleton lock), both could acquire rank 2 on different DBs and then deadlock on rank 4/5 if acquisition order differs — but canonical order (4 before 5) prevents this even across instances, as long as both follow ascending order. The single-process assumption is not required for deadlock freedom if all paths enforce ascending rank order; it IS required for the nonce lock (rank 1) semantics (in-service persisted nonce row).

**Which conclusions depend on what:**
- Deadlock freedom: advisory-lock semantics + ascending order enforcement (protocol-level, not source-verified).
- Lost-update prevention: SQLite transaction semantics (`BEGIN IMMEDIATE`) — source-verified (D1–D3, D5–D7).
- Publication serialization: advisory-lock semantics on rank 4/5 — not source-verified (locks absent).
- Recovery-mutation serialization: advisory-lock semantics on rank 2 — not source-verified.

---

## 6. Multi-database global publication analysis (challenge to §4/§12 of REV8/REV11)

### 6.1 Whether the global sequence is allocated before or after Tx1

**Underspecified.** REV8/REV11 does not state precisely when `journal_seq` (global monotonic sequence) is allocated. Two options:

- **Allocated before Tx1:** Sequence reserved, then Tx1 commits, then publication uses reserved sequence. If Tx1 fails/rolls back, sequence is leaked (gap) — needs gap handling.
- **Allocated after Tx1:** Sequence assigned at publication time under rank 4/5. Simpler, no leaked sequences, but commit order ≠ sequence order possible (two DBs commit, then publish; the one publishing first gets lower sequence).

The protocol must choose one. Neither is specified.

### 6.2 Whether the sequence is reserved transactionally

**Underspecified / No.** There is no sequence-reservation table or mechanism in source. If allocated before Tx1, it cannot be reserved transactionally with Tx1 (SQLite transaction is per-database; sequence is global). A separate sequence-reservation record would be needed, itself a durability concern.

### 6.3 Concurrent operations on different databases: commit in one order, publish in another

**Possible.** Op A (DB X) and Op B (DB Y):

| Time | Op A (DB X) | Op B (DB Y) | Global journal state |
|------|------------|------------|---------------------|
| T1 | Commit Tx1 (DB X) | | |
| T2 | | Commit Tx1 (DB Y) | |
| T3 | Acquire rank 4, rank 5 | (waits on rank 5 or 4) | |
| T4 | Publish seq 100 (DB X) | | seq 100 = DB X |
| T5 | Release 5, release 4 | Acquire rank 4, rank 5 | |
| T6 | | Publish seq 101 (DB Y) | seq 101 = DB Y |

Commit order: X then Y. Publish order: X then Y. Consistent here.

But reverse:

| Time | Op A (DB X) | Op B (DB Y) |
|------|------------|------------|
| T1 | Commit Tx1 (DB X) | Commit Tx1 (DB Y) |
| T2 | (slow to acquire rank 4) | Acquire rank 4, rank 5 |
| T3 | | Publish seq 100 (DB Y) |
| T4 | Acquire rank 4, rank 5 | Release 5, release 4 |
| T5 | Publish seq 101 (DB X) | |

Commit order: X then Y (or concurrent). Publish order: Y (seq 100) then X (seq 101). **Commit order ≠ publish order.** This is allowed by the protocol as written (no requirement that sequence order matches commit order). The question is whether recovery can reconstruct correct global ordering — yes, if journal_seq is monotonic and each entry references its receipt_id/db_identity, the journal itself establishes the global order regardless of commit order.

### 6.4 Committed receipt published after a later sequence allocated

**Possible** if sequence allocated before Tx1 and not consumed on rollback:

| Time | Op A (DB X) | Op B (DB Y) |
|------|------------|------------|
| T1 | Allocate seq 100 | Allocate seq 101 |
| T2 | Commit Tx1 (DB X) | Commit Tx1 (DB Y) |
| T3 | (crash before publication) | Publish seq 101 (DB Y) |
| T4 | Restart; seq 100 leaked | Publish seq 100 (DB X) — if recovery retries |

Result: seq 100 published after seq 101. Journal order: 101 then 100 — **sequence discontinuity** if recovery expects strict ordering, or out-of-order entries if it doesn't. Recovery must handle this (treat journal_seq as the authoritative order, not require contiguity).

### 6.5 Whether recovery can reconstruct correct global ordering

**Yes, if journal_seq is monotonic and entries are immutable.** Recovery reads the journal, sorts by `journal_seq`, and replays/validates each entry. Predecessor hashes per database provide per-DB ordering; `journal_seq` provides global order. The two together are sufficient **if**:
- `journal_seq` is allocated under rank 4/5 (serialized), and
- Each journal entry records its `journal_seq` immutably at append time.

**Underspecified:** whether `journal_seq` gaps are allowed (from crashed pre-allocation) and whether recovery tolerates gaps.

### 6.6 Whether a manifest can represent partial publication

The manifest stores `journal_tail_seq`/`journal_tail_hash` (REV8 §12.5) plus per-database entries with `integrity_sequence` and `canonical_hash` (D14). A crash after journal fsync but before manifest write leaves the journal ahead of the manifest — the manifest represents **stale** (not partial) publication. A crash during manifest replacement (atomic rename) leaves either old or new manifest — never partial, due to `os.replace` atomicity (D17).

**Classification:** Manifest cannot represent "partial publication" at the file level (atomic rename). It can represent **stale publication** (manifest behind journal). Recovery republishes from journal (§12.6 REV8).

### 6.7 Crash after journal fsync but before manifest publication

Journal entry durable (`commit_confirmed=1` per REV8 §12.1). Manifest stale. **Recoverable:** recovery reads journal tail, republishes manifest idempotently from journal entry. Not data loss.

### 6.8 Crash during manifest replacement

`os.replace` is atomic (D17). Crash leaves either old manifest or new manifest, never torn. Temp file may be orphaned (cleaned up on next recovery). **Recoverable.**

### 6.9 Whether the design needs a durable global publication-intent record

**Yes, if sequence is allocated before Tx1.** A publication-intent record (durable, under rank 4/5, marking "seq N allocated for DB X, pending publication") would allow recovery to complete publication for crashed operations. Without it, a crash between sequence allocation and publication leaks the sequence; a crash between Tx1 commit and publication leaves the mutation committed but unpublished with no intent record to drive recovery.

**Smallest additional protocol decision:** Require that the global sequence is allocated **at publication time** (under rank 4/5), not before Tx1, and that publication is driven from committed receipts during recovery. This eliminates the need for a publication-intent record. Alternatively, add a durable publication-intent table. The first is smaller.

### 6.10 Whether per-database predecessor hashes and a global sequence are sufficient together

**Yes, for ordering.** Predecessor hashes give per-DB chain integrity (each successor's P must match the current DB state). Global `journal_seq` gives total order across databases. Recovery can reconstruct: sort journal by `journal_seq`, validate per-DB predecessor chains against committed DB state. Sufficient if `journal_seq` is immutable at append and gaps are tolerated.

**Concrete interleaving #1 (two databases, commit-publish reorder):** Shown in §6.3 above. Safe — journal_seq establishes global order.

**Concrete interleaving #2 (crash between journal and manifest):**
| Time | Op A (DB X) |
|------|------------|
| T1 | Commit Tx1 (DB X), release rank 3 |
| T2 | Acquire rank 4 (journal), append entry seq 50, fsync |
| T3 | **CRASH** (before rank 5/manifest) |
| T4 | Restart; recovery reads journal tail seq 50 |
| T5 | Recovery republishes manifest with tail=seq 50 |

**Recoverable.** The mutation is committed (Tx1), journal entry durable, manifest stale until recovery republishes.

---

## 7. Recovery crash-state matrix (challenge to §5/§11 of REV8/REV11)

Recovery is hypothetical (no recovery coordinator exists, D16). The matrix below analyzes the **proposed** recovery model against crash points. "Durable" means persisted to disk (SQLite commit with synchronous=FULL, manifest rename+dir fsync, journal fsync).

| # | Crash point | 1. Durable DB state | 2. Durable receipt state | 3. Journal state | 4. Manifest state | 5. Nonce/auth state | 6. Recovery decision | 7. Retry safe? | 8. Never repeat |
|---|------------|-------------------|------------------------|-----------------|------------------|-------------------|---------------------|---------------|-----------------|
| R1 | Before recovery begins | Last committed state (pre-crash) | Last committed receipts | Last durable journal entry | Last published manifest | Nonces as last consumed | Run full recovery from committed receipts | N/A (recovery itself) | N/A |
| R2 | During receipt inspection | Committed (Tx1 done) | Receipt row committed, `consumed=0` | May or may not have entry | May be stale | Nonce locked, unconsumed | Re-inspect receipt idempotently; complete verification/publication/consumption | Yes (inspection is read-only) | Re-executing the business mutation |
| R3 | After journal append | Committed | Receipt committed | Entry durable (`commit_confirmed=1`) | Stale (not yet updated) | Nonce locked, unconsumed | Republish manifest from journal entry | Yes (journal append idempotent if same content) | Re-appending with a new journal_seq (would create duplicate) |
| R4 | After journal fsync | Committed | Receipt committed | Entry durable + fsynced | Stale | Nonce locked, unconsumed | Same as R3 — republish manifest | Yes | New journal append |
| R5 | During manifest replacement | Committed | Receipt committed | Entry durable | Old or new (atomic rename; never torn) | Nonce locked, unconsumed | Discard orphan temp; re-publish same S idempotently | Yes | Publishing a different S |
| R6 | After manifest publication | Committed | Receipt committed | Entry durable | Current (shows S) | Nonce locked, unconsumed | Run Tx2 to mark consumed/finalized | Yes (Tx2 idempotent) | Re-executing business mutation (Tx1) |
| R7 | During Tx2 | Committed (Tx1) | Receipt committed, `consumed=0` (Tx2 not committed) | Entry durable | Current | Nonce locked, unconsumed | Re-run Tx2 (rank 3 reacquired after 4/5 released) | Yes (Tx2 rollback on crash; re-run idempotent) | Re-running Tx1 |
| R8 | After Tx2 commit | Committed | Receipt committed, `consumed=1` | Entry durable | Current | Nonce retired | No action needed — operation terminal | No (already finalized) | Any re-execution |
| R9 | Second crash resuming any of R2–R8 | Same as the state at first crash | Same | Same | Same | Same | Recovery restarts idempotently from committed receipts | Yes | Re-executing committed business mutation |

**Does recovery need a durable progress marker?** No — the committed receipt (Tx1) plus journal/manifest state is sufficient **if** the receipt is authoritative (REV8 §11.6: committed receipt + post-commit S verification is source of truth). Recovery re-inspects receipts idempotently. A progress marker would add complexity without added safety, provided recovery never re-executes a committed business mutation.

**Caveat:** This assumes recovery can reliably distinguish "receipt committed" from "receipt not committed." Without a receipt table (D4), this cannot be implemented. The matrix describes the **protocol design**, not repository behavior.

**Do not assume recovery can reconstruct intent from DB contents alone:** Correct — recovery must use the committed receipt (operation_id, nonce, predecessor_hash, successor_hash) plus journal, not recompute S from possibly-tampered DB contents (REV8 §11.7: "never bless arbitrary recomputed contents"). This is a **protocol requirement**, not yet implemented.

---

## 8. Startup lifecycle specification (challenge to §6 of REV8/REV11)

Current status: **Not implemented** (D19, D20 — no service, socket, singleton lock, recovery coordinator).

### Minimum lifecycle specification (implementable and testable)

```
States: STARTING → RECOVERING → READY → (SHUTTING_DOWN → STOPPED)
```

**Transitions and guard conditions:**

1. **STARTING → RECOVERING:** Service process starts, acquires exclusive `flock` on `service.lock` (fails if another live instance holds it), loads signing key, verifies protected directory/DB/manifest/key ownership and modes (fail to start if any check fails).

2. **RECOVERING → READY:** Recovery runs to completion (reconciles committed receipts, completes pending publication/consumption idempotently). Recovery failure → transition to a fail-closed state (do not accept requests; require operator intervention), **not** READY.

3. **READY → SHUTTING_DOWN:** Service receives shutdown signal. Stops accepting new connections on the IPC socket. Drains in-flight mutations (waits bounded 30s for active Tx1/Tx2 to commit/rollback; rolls back uncommitted). Releases `service.lock` last.

### Socket lifecycle questions answered

| Question | Specification answer |
|----------|---------------------|
| When is the socket created? | After `service.lock` acquired, in STARTING, before RECOVERING. Socket file exists but service is not READY. |
| When does the socket begin accepting connections? | Only in READY. In RECOVERING, socket exists but `listen()` is not called (or accept loop not running). |
| Can requests queue in kernel listen backlog before READY? | **No** — `listen()` is not called until READY. The kernel backlog only exists after `listen()`. |
| Can a client hold a connection open during recovery? | **No** — no connections are accepted before READY. A client that connected in a previous READY session and kept the socket open would be disconnected at shutdown; recovery runs while no connections accepted. |
| Are stale sockets removed safely? | At bind time in STARTING: if socket file exists, check PID liveness of prior instance via PID file; if dead, `unlink` and retry bind; if live, exit ("already running"). |
| Can a second process bind an alternate socket path? | Yes, technically — but it would not hold `service.lock` (exclusive flock), so it is not the authorized service. The singleton lock prevents a second *authorized* instance; an alternate-path process is a separate (unauthorized) program. OS file permissions (socket in `/run/apex-1m/` owned `apex-svc:apex-svc` `0755`) prevent unauthorized processes from creating sockets at the canonical path. |
| Is singleton lock held for service lifetime? | Yes — acquired in STARTING, released in SHUTTING_DOWN/STOPPED. Kernel-released on process death (flock semantics). |
| Does startup recovery failure prevent readiness? | Yes — RECOVERING → READY transition only on recovery success. Failure → fail-closed, no READY. |
| Is runtime recovery ever needed? | No — recovery is startup-only. Runtime crashes are handled by restart → recovery → READY. |
| Does shutdown drain active mutations before releasing singleton lock? | Yes — bounded drain (30s), then release lock. |

**Design sufficiency vs implementation status:** The lifecycle specification above is sufficient as a design (STARTING→RECOVERING→READY with READY gate, singleton lock, socket gating, stale handling, shutdown drain). It is **not implemented** (no service process, socket, flock, or recovery coordinator in source).

---

## 9. Finding-by-finding reassessment (IG-01–IG-05, F-01–F-10)

### IG findings (implementation gaps from first report)

| ID | Classification | Explanation |
|----|---------------|-------------|
| IG-01 | **Confirmed** | No service process, IPC socket, or service-singleton lock exists (D19, D20). Source-verified absence. Not overstated — the claim is exactly what the source shows. |
| IG-02 | **Confirmed** | No `transition_receipts` table (D4), no `authorization_consumed` column, no Tx2 (D4). Source-verified absence. |
| IG-03 | **Confirmed** | No recovery coordinator runs before accepting requests; no idempotent completion after crash between Tx1 commit and Tx2 (D16 — `reestablish_integrity_baseline` is manual, not automatic). |
| IG-04 | **Confirmed** | No `flock`-based per-database coordination lock (rank 2), no journal lock (rank 4), no manifest lock (rank 5), no recovery lock (rank 6) (D19). |
| IG-05 | **Confirmed** | No socket, no ACL `u:apex-app:rw`, no peer-credential check (D19, D20). |

### F findings (pre-existing, from REV8 baseline)

| ID | Classification | Explanation |
|----|---------------|-------------|
| F-01 | **Confirmed but overstated** | High-water values inside `entries` ARE signed (envelope signature covers the whole `entries` mapping, D8). The actual defect is weaker: no **per-value** authentication beyond the envelope, and malformed coercion bypasses rollback (F-02). "Not authenticated" is incorrect; "envelope-authenticated but not independently anchored / not rollback-resistant under malformed input" is accurate. |
| F-02 | **Confirmed** | `_check_rollback` (database_identity.py:406–415, D9) coerces malformed `int(last)` to `None`, bypassing validation. Same pattern in `content_integrity.py:206–214` (`last = 0`, D13). Source-verified. Not overstated. |
| F-03 | **Confirmed** | `enroll_database` (database_identity.py:485–486, D12) preserves `recovery_references` on re-enrollment; no independent operator-approval mechanism. Source-verified. |
| F-04 | **Confirmed** | No cross-process synchronization (`flock`) anywhere (D19). Source-verified absence. |
| F-05 | **Confirmed** | Publication via separate connection after DB commit (D5–D7, D14, D18 docstring). Source-verified. Not overstated — but it is a publication window, not proven data loss (§4.4). |
| F-06 | **Confirmed** | Enrollment is non-atomic across DB+manifest+baseline (separate writes at database_identity.py:510 `_record_sequence`, :509 `_write_manifest`, :516–518 `_create_initial_baseline`). Source-verified. |
| F-07 | **Partially confirmed** | The first report claimed concurrent mutations can be lost due to missing rank-2 lock. Reassessed: `BEGIN IMMEDIATE` serializes writers (§4.1), so lost updates are prevented at the DB level. The real gap is publication ordering (F-05 window), not lost updates. F-07 is confirmed as "missing rank-2 coordination" but **not** as "lost updates occur." |
| F-08 | **Confirmed** | `db.py:144` `sqlite3.connect` with no `timeout=` (D1); raw `OperationalError` escapes. Source-verified. |
| F-09 | **Confirmed** | Enrollment reads `state.get(canonical_path, 0)` (path key, D11); `_record_sequence` writes `dev:ino` key via `_state_key` (D10, :424). Key mismatch confirmed by source read of `_state_key` (:386–395 returns `dev:ino` when identity present, else `canonical_path`). |
| F-10 | **Confirmed** | Manifest top-level `sequence` written but never validated on read (`_read_integrity_manifest` at :94–108, D15). Source-verified. Not exploitable as a rollback vector given per-database signed entries (§4.3), but remains a specification gap. |

**All original B-18 findings remain OPEN.** This addendum reclassifies and corrects wording but does not close any finding. Closing requires separate authorization and implementation evidence.

---

## 10. Minimum architecture decisions required before REV12

A small, stable list (not a redesign):

1. **Global sequence allocation timing:** Decide whether `journal_seq` is allocated before or after Tx1, and whether it is reserved transactionally. Recommended: allocate at publication time under rank 4/5 (smallest change, eliminates leaked-sequence problem).

2. **Recovery progress model:** Confirm that committed receipt + journal/manifest state is sufficient for recovery (no durable progress marker needed), with the rule that recovery never re-executes a committed business mutation.

3. **Publication intent / idempotent republication:** Decide whether recovery completes pending publication from committed receipts (requires receipt table) or from journal entries. This determines whether Tx2 consumption recovery is receipt-driven or journal-driven.

4. **Service lifecycle gate:** Formalize `STARTING → RECOVERING → READY` with socket `listen()` only in READY, singleton `flock` on `service.lock` held for service lifetime, stale-socket PID-liveness handling, and bounded shutdown drain.

5. **Malformed high-water coercion fix (F-02):** Decide whether malformed high-water values fail closed (reject) rather than coercing to `None`/`0`. This is the smallest fix for the rollback-resistance gap.

6. **Manifest sequence anti-rollback (F-10):** Decide whether the top-level manifest `sequence` should be validated on read against a durable high-water, or explicitly deprecated as write-only (since per-database signed entries already provide protection).

None of these require implementation now; they are decisions that must be made before REV12 can be specified deterministically. This addendum **does not recommend implementation as the immediate next step** — it recommends decisions first.

---

## 11. Unresolved assumptions

1. `flock`/`fcntl` locks are kernel-released on process death (no `flock` exists in source to verify).
2. SQLite WAL with `synchronous=FULL` and an fsync-honoring filesystem (`synchronous=FULL` is set, D2; filesystem behavior not verified).
3. Rank 3 (`BEGIN IMMEDIATE`) is reacquired for Tx2 only after ranks 4 and 5 are released (no ranks 4/5 exist; Tx2 does not exist).
4. Tx2 consumption is idempotent across the crash boundary (Tx2 does not exist).
5. Recovery is startup-only and completes before accepting requests (no recovery, no service).
6. A service-singleton lock prevents concurrent instances (no singleton lock).
7. Global publication serialized under a single manifest lock preserves sequence continuity (no manifest lock).
8. The offline verifier exists as a separate process with no write access (no verifier process in source).
9. OS UID separation prevents `apex-app` from regaining DB write access via another process (not enforced in source).

**What would settle each:** An implementation that exercises the lock hierarchy, recovery coordinator, and service lifecycle under crash injection; or a formal specification that pins down the assumptions above. None can be settled by source inspection alone because the mechanisms do not exist in source.

---

## 12. Reviewer limitations and evidence provenance

**Limitations:**
- No GitHub API/network access for CI verification; git operations limited to local fetch/clone and branch operations.
- The environment default pytest (9.2.0) differs from CI-pinned (8.4.2 per `requirements-ci.txt`); no CI-equivalent test run was performed, and none is required for this documentation-only review.
- All interleavings in §5 and §6 are **hypothetical**, constructed against the proposed protocol, not executed against source (no service/locks exist to test).
- Recovery crash matrix (§7) describes the **protocol design**, not repository behavior (no recovery coordinator exists).
- The first report's claims were challenged using source reads, but no new experiments (e.g., concurrency testing, crash injection) were performed.

**Evidence provenance:**
- All repository facts (§3, D1–D20) verified by reading on-disk source at cited file:line in `APEX-1M-Foundation-Remediated-v0.3.0/app/`.
- All protocol claims (§4–§8) derived from `B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md` (REV8/REV11) at the checked-out tree.
- First-report findings (§9) reclassified against both the source and the first independent review report at commit `fdb3d826269a07676009463b7916240f1a19221a`.
- Remote refs verified via `git fetch origin` and `git rev-parse` (§1); all matched required SHAs.

**Classification key used throughout:**
- **Demonstrated repository fact:** verified by reading on-disk source at a specific file:line.
- **Protocol-derived conclusion:** derived from REV8/REV11 design document, not source-verified.
- **Assumption:** the design depends on it but no source enforces it.
- **Hypothetical interleaving:** constructed against the proposed protocol; not executed.
- **Unverified claim:** neither in source nor specified precisely enough to test.

---

## Git delivery record

| Field | Value |
|-------|-------|
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Review branch | `review/b18-independent-architecture-addendum` |
| Branch base SHA | `fdb3d826269a07676009463b7916240f1a19221a` |
| Parent SHA | `163c7ee3778fbbfc79400d55decb57ff55d882b0` |
| Commit SHA | (to be filled after commit) |
| Changed files | `APEX-1M-Foundation-Remediated-v0.3.0/B18_INDEPENDENT_ARCHITECTURE_CHALLENGE_ADDENDUM.md` only |
| REV11 modified? | No |
| First review report modified? | No |
| PR #1 / PR #3 touched? | No |

---

## Reviewer attestation

I did not author REV8–REV11 and did not rely on the first independent reviewer's conclusions. Every repository fact above was verified by reading the on-disk source at the cited file:line. Every claim that is not source-verified is explicitly classified as a protocol-derived conclusion, assumption, hypothetical interleaving, or unverified claim. The two verdicts are independent: Verdict A (architecture) = CONDITIONAL PASS; Verdict B (implementation) = NOT IMPLEMENTED. No source code, test, CI, config, deployment, database, VPS, broker, MT5, or XM files were modified. REV11 and the first independent review report were not modified. PR #1 and PR #3 remain open, draft, and unmerged. All original B-18 findings remain OPEN.
