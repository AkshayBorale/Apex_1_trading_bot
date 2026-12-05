# APEX-1M — Final B-18 Recovery and Publication Protocol Challenge

## 1. Executive verdict

| Verdict | Determination | Basis |
|---------|--------------|-------|
| Verdict A — Recovery protocol | **INDETERMINATE** | The committed-receipt + journal/manifest model *can* be crash-safe, but the protocol does not specify the journal dedup lookup rule (by `receipt_id` before append) or the journal sequence allocation timing. Without these, repeated crash recovery could duplicate journal entries or leak sequences. Cannot determine crash-safety from the current design alone. |
| Verdict B — Global publication protocol | **INDETERMINATE** | Global sequence allocation timing (before vs after Tx1), commit-vs-publish order relationship, and gap handling are all unspecified. Two databases can commit in one order and publish in another; the protocol permits this but does not define the exact invariant that makes it safe. |
| Verdict C — High-water finding | **Confirmed robustness/validation defect; exploitability not established** | Source-verified malformed coercion (`database_identity.py:406–415`, `content_integrity.py:206–214`) causes fail-open rollback validation. The signed envelope authenticates the `entries` mapping; no dynamic exploitability was demonstrated. This is a confirmed robustness/validation defect, not an established exploitable vulnerability. |
| Verdict D — Repository implementation readiness | **NOT IMPLEMENTED** | No `transition_receipts` table (`db.py` SCHEMA_SQL lines 162–280), no Tx2, no recovery coordinator, no journal, no rank locks (ranks 1,2,4,5,6 absent — 0 results for `flock`/`socket`/etc. across `app/*.py`). The publication window exists (separate connection after commit, `db.py:666–675` etc.) but recovery is not implemented. |

**Central question answer:** Can the proposed recovery and publication protocol recover from repeated crashes without duplicating, losing, reordering, or incorrectly finalizing a committed operation? **Not determinable from the current specification.** The protocol leaves key decisions unresolved: (1) the receipt-to-journal deduplication mechanism needed to prevent duplicate entries on retry; and (2) whether `journal_seq` represents database commit order or durable journal append/publication order. Allocating the sequence under rank 4 at append time is a recommended closure rule, not an existing REV8 requirement. Until these semantics and the associated crash/reconciliation rules are specified, the protocol is not demonstrably crash-safe.

---

## 2. Exact Git baseline and provenance

| Item | Value | Verification |
|------|-------|--------------|
| Repository | `AkshayBorale/Apex_1_trading_bot` | `git remote -v` |
| Required starting commit | `d1e5a45f873c7730f7c0b6d7448bc8a9d0bbe444` | `git cat-file -t` → `commit` |
| Remote HEAD of `review/b18-independent-architecture-addendum` | `d1e5a45f873c7730f7c0b6d7448bc8a9d0bbe444` | `git rev-parse origin/review/b18-independent-architecture-addendum` — matches required SHA |
| Local HEAD (at start) | `d1e5a45f873c7730f7c0b6d7448bc8a9d0bbe444` | `git rev-parse HEAD` — on correct branch, correct commit |
| Parent of starting commit | `d1e5a45f873c7730f7c0b6d7448bc8a9d0bbe444` | `git rev-parse 0998bd93...^` — verified locally |
| New branch | `review/b18-final-recovery-protocol-challenge` | Created from `d1e5a45f873c7730f7c0b6d7448bc8a9d0bbe444` |
| Addendum blob SHA | `0858815b45b8cb8a4be9d9ef75de3306361a5fba` | `git ls-tree d1e5a45... -- <path>` |
| Addendum commit message | `docs: add B-18 independent architecture challenge addendum (REV8/REV11 review)` | `git log -1 --format=%s` |
| REV11 baseline | `26f1d233e2181130512d5fc7dfa04266ce9afd43` | Verified earlier as `origin/remediation/b18-r7-01-mutation-authorization` remote HEAD |
| First independent review report | `fdb3d826269a07676009463b7916240f1a19221a` | Verified as `origin/review/b18-independent-protocol-architecture-challenge` remote HEAD |

All required reads performed against the verified commits. No source was modified. The starting point matches exactly; no discrepancy to report.

---

## 3. Recovery state machine

The recovery model (protocol-derived, from REV8 §9–§12 and the addendum §7) is hypothetical — no recovery coordinator exists in source (addendum D16). States are defined per committed receipt:

```
PENDING (receipt committed, consumed=0)
  ├── JOURNAL_PENDING (no journal entry for receipt_id)
  ├── JOURNAL_DONE (journal entry durable, manifest stale)
  ├── MANIFEST_DONE (manifest current, Tx2 not started)
  ├── CONSUMED_PENDING (manifest current, Tx2 not committed)
  └── FINALIZED (Tx2 committed, consumed=1, nonce retired)
```

Recovery is a re-inspection loop, not a state machine with a progress marker. On each invocation (startup or restart), recovery:

1. Scans all committed `transition_receipts` rows where `authorization_consumed = 0`.
2. For each receipt, determines which recovery actions remain (journal append, manifest publish, Tx2 consumption).
3. Performs each remaining action idempotently.
4. Releases all locks; on crash during recovery, all `flock`s are kernel-released and SQLite transactions roll back; next restart re-runs from step 1.

**Receipt fields** (REV8 §9.6): `receipt_id`, `operation_id`, `nonce`, `db_identity`, `db_role`, `predecessor_hash`, `predecessor_sequence`, `operation_type`, `transaction_identity`, `mutation_rows`, `successor_hash`, `successor_sequence`, `commit_evidence`, `authorization_consumed`, `created_at`, `receipt_sig`.

**Journal entry fields** (REV8 §12.1): `journal_seq`, `receipt_id`, `db_identity`, `db_role`, `operation_id`, `nonce`, `predecessor_hash`, `predecessor_sequence`, `successor_hash`, `successor_sequence`, `commit_confirmed`, `prev_journal_hash`, `entry_sig`, `key_id`.

**Binding between receipt and journal:** `journal.receipt_id` references the in-database receipt. Cross-check via `operation_id` + `nonce`. The immutable operation identity is `operation_id` (single-use per nonce). Uniqueness constraint: at most one committed receipt per `operation_id` per database; at most one journal entry per `receipt_id`.

---

## 4. Recovery crash matrix

Durable means: SQLite committed with `synchronous=FULL` (source: `db.py:146`), journal entry fsynced (REV8 §12.6), manifest renamed + directory fsynced (`database_identity.py:149–193`, addendum D17).

This matrix is a hypothetical crash-state analysis constructed against the proposed protocol — no crash injection or execution was performed. Each recovery decision is classified as: behavior explicitly required by REV8; behavior inferred from REV8; proposed closure rule; or unspecified.

| # | Crash point | DB state | Receipt state | Journal state | Manifest state | Nonce/auth state | Recovery decision | Retry safe? | Mutation twice? | Journal duplicated? | Operation omitted? | Operator needed? |
|---|------------|----------|---------------|---------------|----------------|------------------|-------------------|-------------|-----------------|---------------------|--------------------|------------------|
| R1 | Tx1 committed; receipt exists; journal absent | Mutation committed; receipt row committed (`consumed=0`) | Committed, `consumed=0` | No entry for this `receipt_id` | Stale (no S) | Locked, unconsumed | Proposed recovery: append from verified receipt, fsync; publish manifest; run Tx2 | Conditional | No, if recovery never re-executes Tx1 | Conditional on approved dedup rule and verified receipt | Conditional on complete receipt/journal/manifest reconciliation | Conditional on receipt validity and approved recovery rules |
| R2 | Journal append fsynced; manifest not updated | Committed | Committed, `consumed=0` | Entry durable (`commit_confirmed=1`) | Stale | Locked, unconsumed | Proposed recovery: verify existing entry, then republish manifest | Conditional | No, if recovery never re-executes Tx1 | Conditional on verified existing entry and dedup rule | Conditional on manifest reconciliation | Conditional |
| R3 | Manifest updated; Tx2 not started | Committed | Committed, `consumed=0` | Entry durable | Current (shows S) | Locked, unconsumed | Proposed recovery: verify journal/manifest agreement, then run Tx2 | Conditional | No, if recovery never re-executes Tx1 | Conditional on verified single journal entry | Conditional on reconciliation | Conditional |
| R4 | Tx2 started but rolled back by crash | Tx1 committed; Tx2 rolled back | Committed, `consumed=0` | Entry durable | Current | Locked, unconsumed | Proposed recovery: verify prior stages, then retry Tx2 under approved lock lifecycle | Conditional | No, if Tx2 only finalizes and does not repeat Tx1 | Conditional on verified single journal entry | Conditional on reconciliation | Conditional |
| R5 | Tx2 committed; ack not delivered | Tx1 + Tx2 committed | Committed, `consumed=1` | Entry durable | Current | Retired (spent) | Proposed recovery: verify terminal state; return cached result only if result persistence/retrieval is specified | Conditional | No, if terminal retry cannot replay Tx1 | Conditional on verified journal state | Conditional on terminal-state verification | Conditional |
| R6 | Recovery crashes during R1–R5 | Same as state at crash | Same | Same | Same | Same | Re-inspection may resume only under approved idempotency, dedup, sequence, and reconciliation rules | Conditional | Conditional on Tx1 replay prevention | Conditional on receipt_id dedup rule | Conditional on complete reconciliation | Conditional |
| R7 | Second/third crash during retry | Same as state at crash | Same | Same | Same | Same | Same as R6; repeated recovery safety is not established by the current specification | Conditional | Conditional on Tx1 replay prevention | Conditional on receipt_id dedup rule | Conditional on complete reconciliation | Conditional |
| R8 | Receipt exists; fields don't match journal entry | Committed | Committed | Entry exists | May be stale or current | Locked, unconsumed | **Fail closed** — cannot determine which is authoritative. `operation_id`/`nonce` cross-check; if `successor_hash` differs, no valid resolution | N/A | No | No | Yes — this operation stuck pending | Yes |
| R9 | Journal entry exists; receipt missing | Committed (other data) | No committed receipt for this operation | Entry durable (`commit_confirmed=1`) | May reflect entry | Unknown/locked | **Fail closed** — no commit proof without committed receipt (REV8 §11.1). Cannot validate entry; no publication/consumption | N/A | No | No | Yes | Yes |
| R10 | Receipt + journal agree; manifest has later/conflicting state | Committed | Committed, `consumed=0` | Entry durable | Current but shows later S | Locked, unconsumed | **Fail closed** — a later manifest state may reflect a legitimate later mutation on the same database; whether this receipt is stale or superseded cannot be determined from the matrix alone. Fail closed pending reconciliation; no automatic stale/superseded determination | N/A | No | No | Yes | Yes |

**Does recovery need a durable progress marker?** The current specification does not establish that a progress marker is unnecessary. The claim that re-inspection alone is sufficient is conditional on an approved and implemented receipt-to-journal deduplication rule, defined sequence allocation and torn-write handling, Tx1 replay prevention, and complete manifest reconciliation. Until those conditions are specified and validated, neither repeated-recovery idempotency nor the absence of additional safety from a progress marker is established.

**Why the protocol is currently INDETERMINATE:** REV8 does not specify (a) that recovery must look up the journal by `receipt_id` before appending, or (b) that `journal_seq` is allocated at append time under rank 4. Without (a), recovery after a crash between append and ack could append a second entry with a different `journal_seq` for the same receipt. Without (b), a crash between sequence allocation and Tx1 leaks a sequence number (gap).

---

## 5. Journal idempotency and duplicate prevention — hypothetical crash-state analysis

### Journal record format (conceptual, REV8 §12.1)

| Field | Purpose |
|-------|---------|
| `journal_seq` | Global monotonic sequence, allocated at append time under rank 4 |
| `receipt_id` | References the in-database `transition_receipts` row — the dedup key |
| `db_identity`, `db_role` | Database binding |
| `operation_id`, `nonce` | Cross-check with receipt |
| `predecessor_hash`, `predecessor_sequence` | Per-DB predecessor chain |
| `successor_hash`, `successor_sequence` | Per-DB successor state |
| `commit_confirmed` | `1` after post-commit verification |
| `prev_journal_hash` | Hash chain to previous entry |
| `entry_sig` | HMAC over all fields except `entry_sig` |
| `key_id` | Signing key identifier |

Framing (REV8 §12.1): fixed-length length prefix + payload + checksum; single `write()` under `O_APPEND`, followed by `fsync`.

### Crash-and-retry sequence where first append succeeds but caller doesn't know

| Step | Action | Durable state |
|------|--------|---------------|
| T1 | Service appends journal entry for operation X, `journal_seq=50`, fsyncs | Entry seq 50 durable |
| T2 | Service crashes before sending ack to caller | Caller unaware of outcome |
| T3 | Caller retries with same `operation_id`/`nonce` | Nonce still locked/unconsumed |
| T4 | Recovery runs: scans `consumed=0` receipts, finds receipt for X | Receipt committed |
| T5 | Recovery looks up journal by `receipt_id` → finds entry seq 50 | Entry already present |
| T6 | Recovery skips append (entry exists), publishes manifest, runs Tx2, returns cached S | No duplicate entry |

### How recovery avoids a second entry with a different sequence

Recovery must execute the rule: **"Before appending a journal entry for a committed receipt, look up the journal by `receipt_id`. If an entry exists with the same `receipt_id`, skip the append and reuse that entry's `journal_seq`."** Only if no entry exists does recovery allocate the next `journal_seq` (tail + 1) under rank 4 and append.

This rule is a **proposed closure rule, not an existing REV8 requirement**. REV8 §12.4 says "re-append the journal entry from the receipt (same `journal_seq`, same content, re-signed)" but does not say how recovery knows the original `journal_seq` or how it detects an existing entry. The receipt has no `journal_seq` field (REV8 §9.6). Neither lookup by `receipt_id` nor storing `journal_seq` in the receipt is specified in REV8.

Required behavior under the journal lock (rank 4): recovery must locate an existing journal entry by `receipt_id`; if exactly one entry exists, verify that all immutable fields (`operation_id`, `nonce`, `db_identity`, `db_role`, `predecessor_hash`, `predecessor_sequence`, `successor_hash`, `successor_sequence`) match the committed receipt and reuse its existing `journal_seq`; if no entry exists, allocate the next `journal_seq` under the journal lock and append; if multiple entries exist, fields conflict, or the entry cannot be reconciled safely, fail closed — never silently choose one entry or rewrite history. The dedup lookup itself is not specified in REV8 and no journal exists in source.

### Detection of corrupt journal records

| Corruption | Detection mechanism | Recovery action |
|------------|-------------------|-----------------|
| Partial/truncated final write | Length prefix declares N bytes; file has fewer; or checksum mismatch; or `prev_journal_hash` chain break at tail | Truncate to last complete entry; if committed receipt exists, re-append from receipt (same `journal_seq` if known, else next seq); else discard |
| Duplicated entry (same `receipt_id`, different `journal_seq`) | Scan journal for duplicate `receipt_id` values | Fail closed — ambiguous which entry is authentic; operator alert |
| Reordered entry | `prev_journal_hash` chain break at any point | Fail closed — chain break is tampering, never silently repaired |
| Conflicting entry (same `operation_id`, different `successor_hash`) | `entry_sig` verification fails for one; or `operation_id` cross-check with receipt fails | Fail closed; no publication/consumption |

### What fsync guarantees vs. what still requires format/rules/external checks

| Guaranteed by fsync | NOT guaranteed by fsync — requires format/rules/external checks |
|---------------------|---------------------------------------------------------------|
| The appended bytes are on durable storage after `fsync()` returns | No duplicate-prevention on retry |
| The file's length prefix and payload are consistent with what was written | No ordering guarantee relative to concurrent appends |
| Directory fsync makes the file's directory entry durable | No content validation (signature, chain, predecessor) |
| | No recovery progress tracking |
| | No detection of torn writes beyond the final record |

fsync gives durability of a single append. It does **not** give idempotency, ordering, deduplication, or integrity validation. Those require the journal format (length prefix, checksum, hash chain), recovery rules (dedup lookup, truncation criteria), and external checks (signature verification, offline verifier).

---

## 6. Multi-database global ordering analysis

### Interleaving 1: DB-A commits before DB-B, but DB-B publishes first

| Time | DB-A | DB-B | Journal state |
|------|------|------|---------------|
| T1 | Tx1 commits (S_A) | | |
| T2 | | Tx1 commits (S_B) | |
| T3 | (slow to acquire rank 4) | Acquire rank 4, rank 5 | |
| T4 | | Publish `journal_seq=100` (DB-B) | seq 100 = DB-B |
| T5 | | Release rank 5, rank 4 | |
| T6 | Acquire rank 4, rank 5 | | |
| T7 | Publish `journal_seq=101` (DB-A) | | seq 101 = DB-A |
| T8 | Release rank 5, rank 4 | | |

Commit order: A then B. Publish order: B then A. **Commit order ≠ publish order.** Journal order: 100=B, 101=A. This is safe IF `journal_seq` is the authoritative global order (publication order), not commit order.

### Interleaving 2: Crash after Tx1, before publication; recovery sees pending receipts from both databases

| Time | DB-A | DB-B |
|------|------|------|
| T1 | Tx1 commits (S_A) | Tx1 commits (S_B) |
| T2 | **CRASH** (before publication) | (slow) |
| T3 | Restart; recovery scans `consumed=0` receipts | |
| T4 | Recovery finds receipts for both A and B | |
| T5 | Recovery appends journal entry for A (`journal_seq=101`) | |
| T6 | Recovery appends journal entry for B (`journal_seq=102`) | |
| T7 | Recovery publishes manifest with tail=102 | |

Both pending receipts are recovered; neither is duplicated; per-DB predecessor chains are preserved; global `journal_seq` is contiguous (101, 102).

### Questions answered

1. **Is the global sequence a publication order or a database-commit order?**
   Unresolved — the source documents do not settle whether `journal_seq` represents journal append/publication order or database commit order. Commit order and publication order can differ (Interleaving 1 above), and REV8 does not state which order `journal_seq` must represent.

2. **Is strict correspondence between commit order and publication order required?**
   No. Per-database predecessor hash (`successor.predecessor_hash == current authenticated state hash`) guarantees per-DB integrity. `journal_seq` guarantees global publication order. They are independent dimensions.

3. **What is the exact invariant that replaces it?**
   - Per database: `successor.sequence == predecessor.sequence + 1` AND `successor.predecessor_hash == H_current` (the authenticated hash of the current DB state before mutation).
   - Global (recommended explicit invariant, not a proven existing requirement): `journal_seq` is monotonically increasing with no gaps; each entry has a unique `journal_seq`; `prev_journal_hash` chain is intact; each `receipt_id` appears at most once. Whether this invariant holds in any particular recovery is not established by REV8.
   - Manifest: `journal_tail_seq`/`journal_tail_hash` must equal the actual journal tail (REV8 §12.5).

4. **How does recovery choose which pending receipt receives the next sequence?**
   Recovery processes pending receipts in some deterministic order (e.g., by `receipt_id` or `created_at`). For each, under rank 4: read journal tail → `next_seq = tail.seq + 1` → append entry with `next_seq` → fsync → release rank 4. The order among pending receipts does not affect correctness because per-DB predecessor chains are independent.

5. **Can a later operation publish while an earlier committed operation remains unpublished?**
   Yes — if sequence is allocated at publication time. The earlier operation's receipt stays `consumed=0`; recovery will append it later with a higher `journal_seq`. Per-DB order is preserved by the predecessor hash, not by `journal_seq`.

6. **If allowed, how are gaps, ordering, and recovery handled?**
   No gaps arise if `journal_seq` is allocated at append time (single `write()`+`fsync` under rank 4). If allocation were before Tx1 (not recommended), gaps could arise from crashed allocations. Recovery handles pending receipts by appending them with the next available `journal_seq`.

7. **What prevents two recovery attempts from assigning different sequences to the same operation?**
   The dedup lookup by `receipt_id` before append (Challenge A rule). Without this rule, two recovery runs could both append entries for the same receipt with different sequences. The global rank 4 lock serializes appends but does not by itself prevent a second recovery from appending a duplicate for an already-appended receipt — only the `receipt_id` lookup does.

8. **Are per-database predecessor chains and the global journal chain sufficient together?**
   Yes, IF `journal_seq` is immutable at append time, gaps are not allowed, and each `receipt_id` appears at most once. Per-DB chains provide per-DB integrity; global chain provides publication order and total visibility.

9. **What happens if the journal has a valid global sequence but an invalid per-database predecessor?**
   Fail closed. `publish_integrity_baseline` (`content_integrity.py:434`) compares current hash to `entry.get("canonical_hash")`; `validate_database_identity` checks predecessor continuity. An entry with `journal_seq` valid but `predecessor_hash` not matching current state is rejected — the successor cannot be published because `H_current != predecessor_hash`.

### Counterexample

If `journal_seq` were allocated **before Tx1** (not at append time):

| Time | DB-A | DB-B |
|------|------|------|
| T1 | Allocate `journal_seq=50` | Allocate `journal_seq=51` |
| T2 | Tx1 commits | Tx1 commits |
| T3 | **CRASH** before append | Publish `journal_seq=51` |
| T4 | Restart; seq 50 leaked (gap) | |

Result: journal has seq 51 but no seq 50 → **SEQUENCE_GAP** (REV8 §12.8 classification) → fail closed. Recovery cannot determine whether seq 50's operation committed or not without a publication-intent record. This counterexample shows that pre-Tx1 allocation can create gaps; it is a counterexample to an unsafe possible interpretation of REV8, not proof that REV8 mandates append-time allocation. Append-time allocation under the journal lock is a recommended explicit invariant, not a proven existing requirement.

---

## 7. High-water finding reassessment (Challenge D)

### Exact source inspection

| Function | File:lines | Behavior |
|----------|-----------|----------|
| `_state_payload` | `database_identity.py:281–286` | Returns `{"version":1,"entries":state.get("entries",{})}` — the ENTIRE `entries` dict is the signed payload |
| `_verify_state_signature` | `database_identity.py:289–295` | Verifies `sig` over `_state_payload(state)` — any change to any `entries` value invalidates the signature |
| `_write_state` | `database_identity.py:298–301` | `payload["sig"] = sign_payload(_state_payload(state))` — signature computed over the full `entries` mapping |
| `_check_rollback` | `database_identity.py:406–415` | `last = int(state.get(_state_key(...)))`; `except (TypeError, ValueError): last = None`; if `last is None` → NO rollback rejection (fails OPEN) |
| `_record_sequence` | `database_identity.py:421–431` | `_state_key(canonical_path, identity)` returns `dev:ino` when identity present; writes `state[dev:ino] = sequence` |
| `_record_integrity_sequence` | `content_integrity.py:206–214` | Same coercion: `except (TypeError, ValueError): last = 0`; then `if int(sequence) > last:` — malformed resets high-water to 0 |
| `enroll_database` | `database_identity.py:489–491` | Reads `state.get(canonical_path, 0)` — PATH key; `_record_sequence` writes `dev:ino` key (F-09 path/inode mismatch) |
| `_state_key` | `database_identity.py:386–395` | Returns `f"{dev}:{ino}"` when identity present, else `canonical_path` |

### Answers to Challenge D questions

1. **Can malformed high-water values exist in a validly signed state?** Yes. `_write_state` signs whatever `entries` dict it receives. If `entries` contains a non-int value (e.g., a string), the signature covers it — the malformed value is authenticated (inside the envelope). The signer (`_record_sequence`, `_record_integrity_sequence`) always writes `int(sequence)`, so malformed values arise only from direct file tampering (breaks sig → detected) or legacy/previous-version state.

2. **What realistic path could produce them?** (a) A previous software version that wrote non-int values to the state file and re-signed it (requires key access); (b) manual file edit followed by re-signing (requires key access); (c) state migrated from an older format. Without HMAC key access, an attacker cannot produce a validly signed state with malformed values.

3. **Does an attacker need access to the HMAC key?** Yes, to create a validly signed state containing malformed values. Without the key, any tampering with the state file invalidates `sig` and is detected by `_verify_state_signature`.

4. **Is malformed coercion independently exploitable?** No. Exploitation requires either (a) HMAC key access to produce a validly signed malformed state, or (b) pre-existing corrupted state with a valid signature. It is not a remotely exploitable vulnerability on its own. It is a **robustness defect with limited exploitability** — a defense-in-depth issue.

5. **Does the code fail closed for missing but fail open for malformed?** Yes. Missing key → `last is None` → `raise DatabaseIdentityError` (fail closed). Malformed value → `except: last = None` → `if last is not None` is False → NO rollback rejection → **fails open** (accepts any sequence). Same pattern in `_record_integrity_sequence`: malformed → `last = 0` → any `sequence > 0` passes.

6. **Is the path-versus-inode key mismatch relevant to the same attack?** Partially. `enroll_database` reads `state.get(canonical_path, 0)` (path key) while `_record_sequence` writes `dev:ino` key. They use different keys, so enrollment's high-water read and sequence recording's high-water write don't share state. But `_check_rollback` uses `_state_key(canonical_path, identity)` which returns `dev:ino` when identity present — so `_check_rollback` and `_record_sequence` use the same key (when identity is available). The path/inode mismatch (F-09) is a separate finding from F-02 (malformed coercion), though both relate to state keying.

7. **Smallest safe correction:** Remove the `except (TypeError, ValueError)` coercion in `_check_rollback` and `_record_integrity_sequence`. If the stored high-water value cannot be parsed as `int`, fail closed (`raise DatabaseIdentityError`) instead of coercing to `None`/`0`. This makes malformed values behave like missing values (fail closed). Do not change source code — this is a recommended decision, not an implementation.

### Classification

**Confirmed robustness/validation defect; exploitability not established.**

- Confirmed: source-verified malformed-value fail-open coercion at `database_identity.py:406–415` and `content_integrity.py:206–214`.
- Robustness/validation defect: malformed high-water values bypass rollback validation (fail open), which is incorrect behavior.
- Exploitability: not dynamically demonstrated. The signed envelope covers the `entries` mapping, so malformed values are authenticated (inside the envelope), not unauthenticated; producing a validly signed malformed state requires HMAC key access. Exploitability was not demonstrated against live code and is not established.

The addendum's F-02 correction is accurate: it correctly identifies that high-water values ARE authenticated (inside the signed envelope), and the missing property is rollback resistance under malformed input plus lack of independent monotonicity anchor — not authenticity. The addendum does **not** make the inaccurate claim that high-water values are unsigned.

---

## 8. Git delivery metadata corrections (Challenge E)

Inspection of the addendum commit `d1e5a45f873c7730f7c0b6d7448bc8a9d0bbe444` against its own delivery table (lines 571–583):

| Field | Table value | Actual value | Assessment |
|-------|------------|--------------|------------|
| Repository | `AkshayBorale/Apex_1_trading_bot` | Same | Correct |
| Review branch | `review/b18-independent-architecture-addendum` | Same | Correct |
| Branch base SHA | `fdb3d826269a07676009463b7916240f1a19221a` | Same (`git rev-parse origin/review/...` matches) | Correct |
| Parent SHA | `163c7ee3778fbbfc79400d55decb57ff55d882b0` | Same (`git rev-parse d1e5a45...^`) | Correct |
| Commit SHA | `(to be filled after commit)` | `d1e5a45f873c7730f7c0b6d7448bc8a9d0bbe444` | **Incomplete — placeholder never filled** |
| Changed files | `B18_INDEPENDENT_ARCHITECTURE_CHALLENGE_ADDENDUM.md` only | Same (`git diff --name-only`) | Correct |
| REV11 modified? | No | Same | Correct |
| First review report modified? | No | Same | Correct |
| PR #1 / PR #3 touched? | No | Same | Correct |

**Missing fields not present in the table at all:**
- Remote HEAD after push (was `d1e5a45f873c7730f7c0b6d7448bc8a9d0bbe444`, verified)
- Diff statistics (589 insertions, 1 file)
- Commit URL
- Report URL
- Push status

**Assessment:** No field contains factually incorrect data. The delivery table is **incomplete** — the Commit SHA placeholder was never filled with the actual SHA, and several post-push verification fields (remote HEAD, diff stats, URLs, push status) were never recorded. This is a documentation completeness issue, not an incorrect Git delivery. The actual push was verified: remote HEAD equals local commit SHA (`d1e5a45...`), blob SHA matches locally and remotely (`0858815b...`), `git diff --check` clean.

**Corrections to report separately (do not rewrite the addendum):**
1. Fill in Commit SHA: `d1e5a45f873c7730f7c0b6d7448bc8a9d0bbe444`.
2. Add Remote HEAD after push: `d1e5a45f873c7730f7c0b6d7448bc8a9d0bbe444` (matches).
3. Add Diff statistics: 1 file changed, 589 insertions.
4. Add Commit URL and Report URL.
5. Add Push status: successful, fast-forward, verified.

---

## 9. Counterexamples and unresolved invariants

### Counterexample 1: Journal duplicate on recovery retry (no dedup lookup)

Without the "lookup journal by `receipt_id` before append" rule:

| Time | Recovery run 1 | Recovery run 2 (after crash) |
|------|---------------|-------------------------------|
| T1 | Find committed receipt for op X (`consumed=0`) | Restart; find same receipt |
| T2 | Read journal tail = 50; allocate `journal_seq=51` | Read journal tail = 51; allocate `journal_seq=52` |
| T3 | Append entry seq 51 for op X; fsync | Append entry seq 52 for op X (DUPLICATE — same receipt, different seq) |
| T4 | **CRASH** before ack | |
| T5 | | Journal now has two entries for op X: seq 51 and seq 52 |

**Result:** Duplicate journal entry for the same committed operation. `journal_seq` continuity is broken (two entries, same receipt). The offline verifier would detect duplicate `receipt_id` but recovery itself cannot prevent it without the dedup rule.

### Counterexample 2: Sequence gap from pre-allocation (allocation before Tx1)

Shown in §6 above: allocating `journal_seq` before Tx1 and crashing before publication leaves an irrecoverable gap. Recovery cannot determine whether the allocated sequence's operation committed.

### Counterexample 3: Receipt-journal mismatch (case R8/R9)

- Receipt exists with `operation_id=X`, `successor_hash=S1`; journal entry has `receipt_id=ref-to-X`, `successor_hash=S2` where `S1 != S2`.
- Recovery cannot determine which is authoritative. Fail closed; operator intervention required.
- Or: journal entry exists but no committed receipt → no commit proof → fail closed (operation stuck pending, cannot be retried because intent is unknown).

### Unresolved invariants

1. **Journal dedup rule:** Recovery must look up journal by `receipt_id` before appending. Not specified in REV8.
2. **Journal sequence in receipt:** If recovery must re-append with "same journal_seq" (REV8 §12.4), the receipt needs a `journal_seq` field, or recovery must look up the journal by `receipt_id`. Neither is specified.
3. **journal_seq allocation timing:** Must be at append time under rank 4, not before Tx1. Not specified.
4. **Processing order of pending receipts:** Recovery processes multiple pending receipts in some order; the order doesn't affect per-DB integrity but affects global `journal_seq` assignment. Not specified (doesn't need to be for correctness, but should be deterministic).
5. **Manifest vs journal conflict resolution:** If manifest shows a later state than journal (shouldn't happen if publish follows append), recovery must decide. REV8 says republish from journal — but if journal is untrusted, fail closed. Not fully specified for all conflict permutations.

---

## 10. Minimum decisions required before any further architecture document

1. **Journal dedup lookup rule:** Recovery must look up the journal by `receipt_id` before appending; skip if entry exists. This is the smallest addition that prevents duplicate journal entries on crash recovery.
2. **journal_seq allocation timing:** Allocate at append time under rank 4 (single `write()`+`fsync`), not before Tx1. Eliminates sequence gaps from crashed pre-allocation.
3. **journal_seq in receipt vs. journal lookup:** Decide whether the receipt stores `journal_seq` (enables "same journal_seq" re-append per REV8 §12.4) or recovery always looks up the journal by `receipt_id`. The lookup approach requires no schema change; storing it in the receipt requires a schema addition.
4. **Pending-receipt processing order:** Specify a deterministic order (e.g., by `created_at` or `receipt_id`) for recovery to process multiple pending receipts across databases. Not correctness-critical but needed for deterministic behavior.
5. **Manifest-journal conflict resolution:** Specify recovery behavior when manifest and journal disagree (e.g., manifest shows later seq than journal, or vice versa). REV8's "republish from journal" covers the common case but not all permutations.

None of these require implementation now. They are decisions that must be made before the recovery protocol can be specified deterministically. This challenge **does not recommend implementation as the immediate next step** and **does not write REV12**.

---

## 11. Explicit reviewer limitations

- No crash injection, concurrency testing, or recovery experiments were performed. All crash states and interleavings are hypothetical, constructed against the proposed protocol, not executed against source (no recovery coordinator, journal, or locks exist in source).
- The `transition_receipts` table, Tx2, journal, and rank locks do not exist in source (addendum D3, D4, D19). All recovery analysis is protocol-derived from REV8 §9–§12, not source-verified.
- No GitHub API/network access beyond `git fetch`/`git rev-parse` for remote ref verification.
- The high-water analysis relies on source reads of `database_identity.py` and `content_integrity.py`; no dynamic testing of malformed-value paths was performed.
- The addendum's delivery metadata was inspected via `git log`, `git diff`, `git ls-tree`, and `git rev-parse` — all local git operations, no remote API calls.

---

## 12. Safety and authorization statement

- SHADOW_SIM ONLY. B-18 remains BLOCKED. G1 remains BLOCKED.
- Phase 2.3 NOT AUTHORIZED. Phase B NOT AUTHORIZED. DEMO NOT AUTHORIZED.
- No MT5/XM/broker connection. No VPS, SSH, Wine, or systemd changes.
- No implementation, deployment, or live execution.
- No `OrderSend`, `WebRequest`, broker adapter, or live execution implementation.
- Do not modify Magic 1001 or historical/baseline directories.
- Do not change any authorization state or safety gate.
- Do not close original B-18 findings (all remain OPEN).
- PR #1 and PR #3 untouched (open, draft, unmerged).
- REV8/REV11, first independent report, and previous addendum not modified.
- Documentation only: one new Markdown report created; no source, test, CI, config, deployment, or runtime changes.

---

## Git delivery record

| Field | Value |
|-------|-------|
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Correction branch | `review/b18-protocol-decision-record-correction` |
| Base / parent commit | `d6f97014cb93a862fb06723995dd36fe5fc24728` |
| Changed files in this correction | `APEX-1M-Foundation-Remediated-v0.3.0/B18_FINAL_RECOVERY_PROTOCOL_CHALLENGE.md` only |
| Decision record | Retained unchanged from base commit |
| Commit SHA | See the containing commit metadata; omitted here to avoid a self-referential SHA that changes when this file is committed |
| Remote branch verification | Verify the branch ref after push; the remote HEAD is authoritative |
| PR #1 / PR #3 | Not touched |
| Source / tests / CI / runtime / configuration / deployment | Not changed |

---

## Reviewer attestation

I did not author REV8–REV11, the addendum, or any prior reviewer's conclusions. Every repository fact was verified by reading on-disk source at the cited file:line. Every protocol claim is derived from REV8/REV11 or the addendum and classified as protocol-derived, not source-verified. All crash-state matrices and interleavings are hypothetical, not executed. The two central questions — journal dedup during recovery and journal sequence allocation timing — are unresolved in the current specification; resolving them is the smallest set of decisions needed to make the recovery protocol deterministically crash-safe. No source code was modified. No implementation was performed. B-18 remains BLOCKED.
