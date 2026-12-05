# APEX-1M — B-18 Recovery and Publication Protocol Specification

**Status:** Architecture specification draft v1.5 — witness-backed append reservation, fenced takeover event model and restart reconciliation incorporated; adversarial review required  
**Repository:** `AkshayBorale/Apex_1_trading_bot`  
**Classification:** Documentation only. No implementation or runtime behavior is asserted.

## 1. Authority and current status

This document consolidates the owner-approved D1–D5 directions in `B18_RECOVERY_PROTOCOL_DECISIONS.md` into one proposed recovery/publication protocol.

| Item | Status |
|---|---|
| D1 receipt-to-journal idempotency | Owner direction approved |
| D2 journal append-order sequence | Owner direction approved |
| D3 per-database predecessor ordering | Owner direction approved |
| D4 authenticated manifest reconciliation | Owner direction approved |
| D5 startup-only recovery | Owner direction approved |
| Specification | Draft; independent review required |
| Implementation / dynamic validation | Not implemented / not performed |
| B-18 / G1 | BLOCKED / BLOCKED |
| Operating mode | SHADOW_SIM ONLY |

**Not authorized:** source implementation, tests/code changes, schema migrations, CI/runtime/deployment changes, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, Phase B, Phase 2.3, DEMO, live execution, or safety-gate changes. PR #1 and PR #3 remain untouched. A separate explicit authorization is required before implementation.

This is a design specification, not evidence that any property exists in source. Earlier crash matrices were hypothetical; they are not treated as executed tests.

## 2. Source basis and interpretation

The specification is constrained by:
- `B18_RECOVERY_PROTOCOL_DECISIONS.md` at the owner-approved decision commit.
- `B18_R7_REV8_PROTOCOL_CONSISTENCY_CORRECTION.md`, including REV10/REV11 lifecycle corrections.
- `B18_FINAL_RECOVERY_PROTOCOL_CHALLENGE.md`, which distinguishes protocol uncertainty from implementation gaps.
- `B18_SPECIFICATION_ADVERSARIAL_REVIEW_V1.md`, with findings AR-01–AR-05 addressed conservatively in this revision.

The source design establishes a two-transaction lifecycle: Tx1 commits business mutation plus receipt; journal and manifest publication follow; Tx2 separately records consumption/finalization after journal and manifest locks are released. The canonical lock ranks are 1–6. The independent challenge found no implemented receipt table, Tx2, journal, recovery coordinator or rank-lock implementation in the inspected application source.

This specification tightens ambiguous edges under approved D1–D5. It does not resolve B-17 trust-root or broker-origin authenticity requirements.

## 3. Goals, non-goals and invariants

### 3.1 Goals
- Never re-execute a committed business mutation after lost acknowledgement or restart.
- Associate each committed receipt with exactly one authenticated journal entry.
- Define global journal sequence as durable append order.
- Preserve a separate predecessor/successor chain per database.
- Publish manifests only from verified journal state.
- Fail closed on ambiguous, malformed, conflicting or unverifiable evidence.
- Complete recovery before accepting normal requests.
- Define deterministic restart behavior at every durable boundary.

### 3.2 Non-goals
- Runtime recovery while requests are served.
- Automatic repair of arbitrary corruption.
- Treating local signatures as proof of broker-origin authenticity.
- Enabling broker, MT5/XM, DEMO, live trading or VPS operations.
- Changing strategy, risk limits, symbols, ML scope or product features.
- Closing B-18 findings by documentation alone.

### 3.3 Normative invariants
- **I-01 At-most-once mutation:** committed operation/nonce is never re-executed.
- **I-02 Tx1 atomicity:** business mutation and transition receipt commit in the same SQLite transaction.
- **I-03 Receipt authenticity:** every immutable receipt field is authenticated.
- **I-04 Journal uniqueness:** each committed receipt ID has exactly one journal entry.
- **I-05 Append-order sequence:** complete valid journal frames consume a contiguous global append sequence, even if acknowledgement is lost.
- **I-06 Per-DB order:** later same-database transitions cannot overtake unresolved earlier transitions.
- **I-07 Manifest subordination:** manifest is a signed projection/checkpoint of verified journal state, never a source of new authority.
- **I-08 No silent repair:** every incomplete or ambiguous journal tail fails closed; no automatic truncation or sequence reuse is permitted.
- **I-09 Startup gate:** no normal request is accepted before successful recovery.
- **I-10 Lock order:** locks are acquired strictly ascending and released in reverse.
- **I-11 Rank-6 limitation:** rank 6 serializes recovery instances; it does not exclude mutations unless every mutation path participates.
- **I-12 Specification is not implementation evidence.**

## 4. Trust model and assumptions

### 4.1 Required authenticated inputs
- Database identity and role enrollment.
- Receipt, journal and manifest signing key identities/status.
- Authorization issuer identity, nonce, operation scope and expiry.
- Canonical protected-state serialization and schema version.
- Journal genesis/checkpoint trust anchor.
- Enforceable service singleton/startup gate.
- Independent monotonic anti-rollback anchor.

B-17 trust-root, signer enrollment/rotation/revocation, anti-rollback and broker-origin authenticity remain separate blockers. This specification does not assert those controls exist.

### 4.2 Threats in scope
Process crash, power loss/torn final frame, lost acknowledgement, duplicate/replayed request or receipt, same-DB and cross-DB concurrency, stale manifest/temp file, missing/malformed/reordered evidence, identity/path substitution, journal gaps/forks, committed receipt without journal entry, and journal entry without matching receipt.

### 4.3 Environmental assumptions requiring proof
- SQLite commit durability is valid on the target filesystem and configuration.
- Append, fsync, atomic rename and directory-fsync semantics are valid on the target filesystem.
- Lock files use a filesystem with reliable interprocess advisory-lock semantics; network filesystems are excluded unless separately qualified.
- Service process/key custody is protected from unauthorized in-process code and privileged compromise.
- Singleton is acquired before any request listener accepts work.
- Anti-rollback anchor is independent and monotonic.
- Hardware/controller cache behavior is included in durability qualification.

Failure of an assumption invalidates the associated guarantee; it cannot be hidden by a unit-test pass.

## 5. Logical record schemas and binding

These are logical protocol schemas, not approved SQL migrations. Exact SQL types, constraints, indexes, canonical byte encodings and migration strategy require separate review.

### 5.1 Transition receipt

| Field | Meaning |
|---|---|
| `receipt_id` | Globally unique immutable ID; journal dedup key |
| `operation_id`, `nonce` | Idempotent operation and single-use authorization |
| `db_identity`, `db_role` | Enrolled immutable database identity and role |
| `schema_version` | Protected-state serialization/schema version |
| `operation_type`, `scope` | Authorized mutation and exact scope |
| `transaction_identity` | Identifies Tx1 |
| `predecessor_hash`, `predecessor_sequence` | Authenticated state before mutation |
| `successor_hash`, `successor_sequence` | State after mutation; sequence = predecessor + 1 |
| `committed_at` | Audit metadata only; not an ordering authority |
| `key_id`, `receipt_sig` | Authentication of every immutable field |

Rules:
1. Receipt ID is immutable and unique.
2. Operation ID and nonce bind to exactly one issued authorization and database scope.
3. Receipt binds identity, role, operation, transaction and predecessor/successor.
4. Signature covers every immutable field, including key ID and schema version.
5. Mutable lifecycle state is never trusted as an unauthenticated column. Tx2 inserts one separately authenticated, append-only terminal lifecycle record as defined in §5.5; the immutable Tx1 receipt signature is not rewritten.
6. Journal sequence is not allocated in Tx1.
7. Tx1 also inserts the durable authorization-consumption row defined in §5.6 in the same SQLite transaction as the business mutation and receipt.
8. Receipt rows are excluded. from protected business-state hash to avoid self-reference; they are independently authenticated.

### 5.2 Journal entry

Required fields: frame/version; global `journal_seq`; `receipt_id`; database identity/role; operation ID/nonce/type/scope; predecessor and successor hashes/sequences; transaction identity; previous journal hash; signing key ID and signature.

Every receipt-bound field must match the committed receipt exactly after canonical decoding. Journal cannot introduce a different operation, identity, transition or authorization.

REV8's `commit_confirmed` concept needs an append-only interpretation. An append-only journal entry must never be edited in place. If a post-verification marker is required, represent it as a separate authenticated event referencing the original entry/receipt, not as mutation of the original frame. This is a proposed clarification for review.

### 5.3 Manifest

Required fields: format/version; active journal ID and genesis/checkpoint; verified journal tail sequence/hash; per-database latest published identity/role/hash/sequence; signing key ID/signature; monotonic generation/checkpoint bound to the independent anti-rollback anchor.

Manifest is a signed projection of verified journal state. It cannot create a receipt or journal entry. Manifest ahead of journal is a fail-closed inconsistency.

### 5.4 Protected-state hash

Hash only the defined protected business-state tables in deterministic schema/table/row/column order. Freeze table allowlist, canonical type encoding, NULL representation, numeric rules, UTF-8 validation, schema binding and hash version. Receipts, journal, manifest and SQLite sidecars are excluded from business-state hash but independently authenticated. Schema/serialization changes require a versioned continuity procedure.

### 5.5 Authenticated Tx2 lifecycle record

Tx2 inserts exactly one immutable terminal lifecycle record. Logical fields: unique lifecycle record ID; receipt ID; operation ID and nonce; database identity and role; fixed terminal state `FINALIZED`; hash of the exact immutable Tx1 receipt; journal sequence and entry hash; manifest generation and hash; key ID and signature over every preceding immutable field.

Rules:
1. Tx2 inserts this record and commits it atomically. CONSUMED and FINALIZED are one durable terminal transition, not separate mutable flags.
2. Unique constraints require exactly one terminal record per receipt and operation.
3. The record is append-only; no update/delete. Terminal state is derived from the verified record, not a mutable receipt column.
4. A retry verifies the receipt, journal entry and manifest binding. Exactly one valid terminal record means return cached result; no record means Tx2 may be retried; duplicates, malformed records or mismatches fail closed.
5. A crash during Tx2 COMMIT is resolved by a fresh trusted read. If exactly one valid terminal record exists, Tx2 committed. If none exists and DB integrity/identity are fully verified, retry Tx2 only. If the read or commit outcome is uncertain, remain FAILED_CLOSED.
6. Lifecycle signing key and trust remain subject to B-17/key-custody review. This schema does not claim production authenticity.

### 5.6 Durable authorization-consumption record

Tx1 inserts one immutable authorization-consumption record in the same SQLite transaction as the business mutation and receipt. Logical fields: issuer ID, authorization ID, nonce, operation ID, database identity/role, authorization-scope hash, expiry, receipt ID, Tx1 transaction identity, key ID and signature. Unique key: (issuer ID, nonce, database identity); operation ID and authorization ID are also unique within their defined issuer/database scope.

Rules:
1. Rank-1 nonce lock is a concurrency guard, not durable evidence.
2. ACCEPTED is an in-memory admission state only. It does not consume the nonce and is not represented as durable state.
3. Durable nonce consumption occurs only when Tx1 commits the business mutation, receipt and authorization-consumption record together.
4. A retry with the same operation ID resolves to the existing receipt/result and never re-executes the mutation. A different operation using the same issuer/nonce/database identity is rejected.
5. Tx1 rollback leaves no durable consumption record; retry is allowed only after trusted evidence proves the transaction did not commit.
6. If Tx1 commit outcome or DB read is uncertain, do not release/reuse the nonce for a new operation. Fail closed.
7. Cross-database nonce reuse is scoped according to the issuer's explicit database scope. If authorization is globally single-use across databases, a separately durable global issuer ledger is required; per-DB uniqueness does not provide global uniqueness.

## 6. State machines

### 6.1 Service lifecycle

```text
STOPPED -> STARTING -> SINGLETON_HELD -> RECOVERY_RUNNING
                                      -> READY
                                      -> FAILED_CLOSED
READY -> STOPPING -> STOPPED
```

- Acquire singleton before binding/accepting normal IPC requests.
- Listener remains closed or rejects all mutations during startup/recovery.
- Only READY permits normal SHADOW_SIM requests.
- FAILED_CLOSED accepts no mutations and preserves evidence.
- A second service process must fail singleton acquisition and must not recover or serve.
- Process death releases kernel locks; next startup repeats recovery from durable evidence.

### 6.2 Operation lifecycle

```text
ISSUED -> ACCEPTED (volatile admission only)
       -> EXECUTING -> COMMITTED -> VERIFIED
       -> JOURNALED -> MANIFEST_PUBLISHED -> FINALIZED
```

| State | Durable evidence | Mutation allowed? | Restart action |
|---|---|---:|---|
| ISSUED | Valid authorization | No | Validate and admit if still valid |
| ACCEPTED | None; volatile only under rank-1 lock | No | Discard volatile state; resolve durable receipt/consumption before any retry |
| EXECUTING | Tx1 uncommitted | Only this Tx1 | Rollback; retry only if non-commit is proven |
| COMMITTED | Tx1 mutation + receipt + authorization-consumption record committed atomically | No | Verify/publish; never re-execute |
| VERIFIED | Fresh recomputed hash equals receipt | No | Continue journal reconciliation |
| JOURNALED | Exactly one valid journal entry | No | Reuse entry |
| MANIFEST_PUBLISHED | Manifest publishes verified journal tail | No | Verify exact generation/hash |
| FINALIZED | Exactly one authenticated Tx2 terminal lifecycle record | No | Return cached terminal result |

There is no durable ACCEPTED state. Nonce consumption is part of Tx1. Absence of a receipt/consumption record is not proof of rollback if DB identity, open/read, integrity or rollback validation failed. Uncertain commit outcome fails closed.

### 6.3 Two transaction boundaries

**Tx1:** business mutation + immutable transition receipt + durable authorization-consumption record in one SQLite transaction. Commit is the business mutation and nonce-consumption commit point; rank 3 releases at commit.

**External publication:** fresh read verifies successor; journal append/fsync; manifest publication and anti-rollback-anchor transition. These are not atomic with Tx1.

**Tx2:** after journal and manifest publication have been verified and ranks 4/5 are released, reacquire rank 3 and insert the authenticated terminal lifecycle record from §5.5. Tx2 never re-executes the business mutation. CONSUMED and FINALIZED become true atomically at Tx2 commit.

## 7. Lock hierarchy and lifecycle

### 7.1 Canonical rank order

| Rank | Lock | Granularity | Purpose |
|---:|---|---|---|
| 1 | Authorization nonce lock | Per nonce | Prevent concurrent nonce use |
| 2 | Database coordination lock | Per canonical DB identity | Serialize same-DB mutation/recovery/publication |
| 3 | SQLite transaction | Per DB | Tx1 or Tx2 atomicity |
| 4 | Journal lock | Global | Scan, dedup, allocate sequence, append |
| 5 | Manifest lock | Global | Reconcile and atomically replace manifest |
| 6 | Recovery lock | Global | Serialize recovery instances only |

All acquisitions ascend; releases reverse.

### 7.2 Normal operation sequence

1. Acquire rank 1 nonce lock.
2. Acquire rank 2 database lock.
3. Verify identity, authorization and predecessor.
4. Acquire rank 3; execute Tx1.
5. Commit Tx1; release rank 3.
6. Fresh-read verify receipt and successor.
7. Acquire rank 4; verify full journal, dedup, allocate sequence if absent, append/fsync; release rank 4.
8. Acquire rank 5; reconcile/publish manifest; directory fsync; release rank 5.
9. Reacquire rank 3 only after ranks 4 and 5 are released; Tx2 consumption/finalization; commit/release rank 3.
10. Release rank 2 then rank 1.

Rank 2 remains held across same-DB operation publication and Tx2 so another same-DB operation cannot publish a successor out of order. This does not serialize independent DBs.

### 7.3 Recovery lock and startup singleton

Startup-only recovery is protected for its entire duration by the service singleton/startup gate. No normal request is accepted during recovery. Rank 6 remains required for each recovery invocation under the REV11 model, but it is a recovery-instance guard, not a normal-mutation exclusion mechanism.

**Recovery lock schedule (one database or a canonically ordered set of databases):**

1. The service singleton is already held; this is an outer startup gate, not a ranked lock.
2. Acquire required rank-2 database locks in canonical identity order.
3. Acquire rank 3 for the recovery's SQLite verification/receipt-state transaction. Complete the read/verification or any permitted receipt-state work, then COMMIT/ROLLBACK and release rank 3 before acquiring rank 4 or 5.
4. If journal reconciliation is required, acquire rank 4; scan/deduplicate/append/fsync; release rank 4 after the journal operation.
5. If manifest reconciliation is required, acquire rank 5 after rank 4 (when rank 4 was needed); publish/verify; release rank 5.
6. Acquire rank 6 last for the recovery invocation's serialized completion/fail-closed decision. Release rank 6 first.
7. If Tx2 consumption/finalization is required, reacquire rank 3 only after ranks 4, 5 and 6 have all been released. Commit/rollback Tx2 and release rank 3.
8. Release rank-2 locks in reverse canonical acquisition order. The startup singleton remains held until recovery is complete and the service transitions READY or FAILED_CLOSED.

For a recovery invocation that does not need journal or manifest work, acquire rank 6 after rank 2/3 work has completed and rank 3 has been released. Do not acquire rank 3 while rank 6 remains held. A phase that needs to return to a lower-ranked lock must release every higher-ranked lock first.

The singleton plus closed request gate—not rank 6 alone—enforces startup exclusivity. If those controls cannot be proven to precede every request path, D5 is not enforced and the design fails review.

### 7.4 Multi-database locks

Acquire all required rank-2 locks in ascending canonical immutable database identity order. Do not sort by caller-supplied path strings alone. Resolve/authenticate identity first; reject aliases, duplicate identities, symlink/path substitutions or enrollment mismatch.

No global atomicity across independent SQLite databases is assumed. Process each DB's predecessor chain independently and document partial-progress semantics. Default policy in this draft is whole-service FAILED_CLOSED if any enrolled DB required for service readiness cannot reconcile.

### 7.5 Timeouts

Any lock timeout fails closed. Release acquired locks in reverse. Do not partially continue publication or Tx2. Lock-file existence/PID text is not proof of ownership or completion.

## 8. Normal operation protocol

1. Confirm service READY.
2. Authenticate IPC peer.
3. Validate authorization, scope, DB identity/role, nonce and expiry.
4. Acquire ranks 1 and 2.
5. Verify enrolled DB identity and predecessor hash/sequence.
6. Begin Tx1.
7. Revalidate predecessor and authorization-relevant state inside Tx1.
8. Execute exactly the authorized mutation.
9. Compute successor protected-state hash and sequence = predecessor + 1.
10. Construct/sign immutable receipt and authorization-consumption record.
11. Insert both in Tx1 with unique receipt/operation/nonce constraints.
12. Commit Tx1; release rank 3.
13. Fresh-read verify receipt, authorization and recomputed successor hash.
14. Acquire rank 4; complete journal verification and D1 dedup:
    - exactly one match: verify all immutable bindings and reuse sequence;
    - no match: verify predecessor chain, allocate next sequence and append;
    - duplicate/mismatch/incomplete scan/non-tail corruption: fail closed.
15. For a new entry, write complete frame, fsync, reread and verify; release rank 4.
16. Acquire rank 5; derive manifest from verified journal, write temp, fsync temp, atomic rename, fsync directory, reopen/verify; release rank 5.
17. Reacquire rank 3 only after ranks 4/5 are released; insert the authenticated terminal lifecycle record bound to the verified journal entry and manifest; commit/release rank 3.
18. Release ranks 2 then 1.
19. Acknowledge operation/receipt IDs, successor hash/sequence and journal sequence.

After Tx1 commit, every restart must complete publication or fail closed. It must never execute the business mutation again.

## 9. Receipt-to-journal reconciliation (D1)

### 9.1 Full verification prerequisite

Before dedup lookup establish trusted genesis/checkpoint; complete framing/canonical decoding; valid signatures/key status; contiguous global sequence; correct previous hash; no duplicate sequence or receipt ID; no missing/altered middle frame; and valid per-DB predecessor/successor continuity.

A scan that cannot establish complete retained history across archives/checkpoints is incomplete and cannot authorize append. An incomplete tail is also incomplete history and fails closed under §10.3.

### 9.2 Dedup algorithm

For committed receipt R:
1. Verify R signature, the Tx1 authorization-consumption record, DB identity/role, transaction identity and current protected-state relationship.
2. Scan complete verified journal for `receipt_id == R.receipt_id`.
3. Exactly one entry: verify every receipt-bound field, sequence/hash-chain position and per-DB transition; reuse sequence, do not append.
4. Zero entries: ensure no later same-DB entry makes R unreconcilable; allocate next global sequence under rank 4; append.
5. More than one, any mismatch or unverifiable journal: fail closed and preserve evidence.

Journal entry without matching committed receipt is orphan evidence: do not infer commit, manufacture receipt or rewrite history. Fail closed.

Receipt present but journal absent: append exactly once only if receipt, successor hash and unique predecessor chain all verify. If later same-DB receipts exist, establish full chain and process in per-DB sequence order; otherwise fail closed.

## 10. Journal framing, sequence and torn-tail semantics (D2)

### 10.1 Frame format

Self-delimiting frame: fixed-format length prefix, canonical serialized payload, checksum/digest, authenticated entry signature and explicit version. Freeze byte format, maximum frame size, encoding, checksum and parser limits before implementation. Reject oversized, malformed or non-canonical frames.

### 10.2 Sequence allocation

- Hold rank 4 from complete journal-tail verification through sequence allocation, append, fsync and post-write verification.
- Next sequence = verified tail + 1.
- No sequence allocated in Tx1 or before rank 4.
- Complete valid authenticated frame consumes sequence even if acknowledgement is lost.
- Gaps, duplicates, forks or reuse of a sequence present in a complete valid frame fail closed.

### 10.3 Incomplete or ambiguous final frame — fail closed

An incomplete final frame is not automatically truncatable. Current bytes alone cannot prove that the frame was never previously complete and durable: a complete frame may have been fsynced and subsequently lost/truncated before the manifest advanced. The manifest may legitimately lag the journal during publication, so it is not an independent witness of the latest durable append.

Therefore:
- Any incomplete final frame, partial prefix, incomplete payload or ambiguous tail causes FAILED_CLOSED.
- Do not truncate, rewrite, skip or reuse a sequence automatically.
- Preserve journal bytes, active manifest, temporary files, DB receipts, authorization-consumption records, file metadata and hashes for operator review.
- Do not append any new journal frame or proceed to Tx2 while the tail is unresolved.
- Recovery requires a separate authenticated operator procedure and independently trustworthy evidence sufficient to establish the last consumed sequence. If such evidence is unavailable, the journal remains unavailable; do not manufacture a new baseline.
- Complete-length invalid frames and non-tail corruption also fail closed.

This deliberately sacrifices automatic availability to preserve D2 sequence non-reuse. A future design using an independent append high-water witness would require its own trust, atomicity and crash-boundary specification and a new adversarial review; it is not assumed here.

### 10.4 Durability boundary

A journal append is eligible for acknowledgement only after complete write, successful journal fsync, reread and verification of the complete frame/signature/sequence/chain position. A crash after fsync but before acknowledgement is recovered by scanning and reusing the complete valid entry. If the tail is incomplete or ambiguous, fail closed under §10.3; do not infer that the last sequence was unused.

### 10.5 Global vs per-DB order

Global sequence orders durable journal append events, not SQLite commit order across databases. Per-DB predecessor/successor continuity is independent and mandatory. A different DB may append first despite another DB's earlier Tx1 commit; this is permitted if it does not violate same-DB ordering.

## 11. Manifest reconciliation (D4)

### 11.1 Authority

Verified journal is append history. Manifest is an authenticated projection/checkpoint. It cannot authorize append, manufacture receipt or override per-DB predecessor chain.

### 11.2 Reconciliation matrix

| State | Action |
|---|---|
| Journal and manifest tails equal, signatures valid | Continue; verify per-DB projections |
| Journal ahead of manifest; all entries/receipts/DB chains verify | Rebuild manifest from journal and publish |
| Manifest behind due interrupted publication | Same as journal-ahead only after full verification; no timestamp inference |
| Manifest ahead of journal | Fail closed |
| Same sequence, different hash | Fail closed |
| Invalid/unknown/revoked manifest key | Fail closed |
| Invalid journal signature/hash chain | Fail closed |
| Gap/duplicate/fork in journal | Fail closed |
| Receipt/journal field mismatch | Fail closed |
| Duplicate receipt ID | Fail closed |
| Pending receipt while DB advanced | Reconstruct complete per-DB chain; if not unique, fail closed |
| Missing manifest or journal | Do not initialize trusted replacement from current DB alone; require authenticated genesis/checkpoint or explicit recovery authority |
| Temp manifest after crash | Verify active manifest/journal; discard temp only if proven incomplete/unpublished and not sole valid copy; otherwise fail closed |

### 11.3 Manifest and independent-anchor publication protocol

The manifest is published first; the independent monotonic anchor is advanced only after the manifest has been durably replaced and reread/verified. The anchor provider must support an authenticated monotonic compare-and-set operation bound to manifest generation, journal ID, tail sequence and tail hash.

1. Hold rank 5.
2. Read and authenticate the current manifest and independent anchor.
3. Require exact agreement between active manifest generation/tail and anchor generation/tail before starting. Any pre-existing disagreement fails closed.
4. Verify complete journal and tail. An incomplete/ambiguous tail fails closed under §10.3.
5. Verify new receipts and per-DB chains; derive candidate manifest only from authenticated evidence.
6. Canonically serialize and sign candidate manifest at generation G+1.
7. Write a unique temp file in the same directory/filesystem; fsync the temp file.
8. Atomically rename over the active manifest; fsync the containing directory.
9. Reopen and verify active manifest bytes, signature, generation G+1 and journal tail.
10. Advance the independent monotonic anchor from exactly (G, old tail) to exactly (G+1, new tail) using provider-enforced compare-and-set; read back and verify exact new value.
11. Release rank 5 only after both manifest and anchor agree.

**Crash/restart rule:** if the process crashes after step 8/9 but before step 10 completes, the manifest is ahead of the anchor. Startup MUST fail closed. It must not automatically advance the anchor merely because the new manifest is correctly signed; that would erase the distinction between interrupted publication and rollback/substitution. An authenticated operator recovery must inspect preserved evidence and the anchor provider's audit/history, then explicitly authorize completion or rejection. If the anchor is ahead of the manifest, or same generation with different tail/hash, fail closed as rollback/substitution. No automatic rollback of the manifest and no automatic anchor reset are permitted.

If the anchor provider cannot guarantee monotonic compare-and-set and independent readback, this protocol cannot claim rollback resistance and remains not implementation-ready.

### 11.4 Rollback and publication ambiguity

A correctly signed old manifest is stale if the independent anchor records a later generation/tail. Reject it. A manifest ahead of the anchor is an interrupted or substituted publication and is indistinguishable without external evidence; fail closed. An anchor ahead of the manifest or equal generation with a different journal tail/hash also fails closed. Missing, resettable, malformed or unavailable anchor fails closed.

The normal publication order is manifest durable first, anchor monotonic compare-and-set second. There is intentionally no automatic recovery for the manifest-ahead/anchor-behind window. This avoids treating a valid signature as proof that a newer manifest is the legitimate successor. Availability can be restored only through a separately authenticated operator recovery using evidence independent of the manifest file itself.

## 12. Startup-only recovery (D5)

### 12.1 Startup sequence

1. Start non-serving.
2. Acquire enforceable singleton before binding/accepting requests.
3. Verify singleton ownership/process identity.
4. Keep listener closed or reject all normal mutations.
5. Enter RECOVERY_RUNNING.
6. Verify trust roots, key status, anti-rollback anchor, fixed enrolled-database inventory, DB identities/roles, journal genesis/checkpoint and manifest signature.
7. Acquire required rank-2 locks in canonical identity order.
8. Reconcile all committed receipts and authorization-consumption records across the complete enrolled-database inventory. Append only when the journal is complete and unambiguous; any incomplete/ambiguous tail fails closed.
9. Verify every per-DB predecessor/successor chain and the global journal sequence/hash chain.
10. Publish one manifest projection covering the complete enrolled-database inventory; advance and verify the independent monotonic anchor under §11.3.
11. Verify every Tx2 terminal lifecycle record. Insert missing terminal records idempotently only after exact receipt, journal entry and manifest/anchor binding have been verified.
12. Verify all enrolled DBs, receipts, journal, manifest, anchor and terminal lifecycle records. No unresolved receipt or partial state may remain.
13. Release locks in reverse order; persist/verify startup completion evidence.
14. Transition READY and only then accept normal requests.

Any failure -> FAILED_CLOSED. Do not accept mutations, create fresh trust roots, reset counters, initialize replacement manifest or silently repair evidence. A partial recovery may have appended valid journal entries, but it must not publish a manifest that implies global readiness. On restart, re-scan and reuse those entries; do not re-execute committed mutations.

### 12.2 Singleton and rank 6

Singleton must be an OS-enforced interprocess exclusion primitive covering recovery and service lifetime. PID file alone is insufficient. Stale PID cleanup cannot rely only on PID text/process name.

Rank 6 is required for each recovery invocation and follows the explicit phase schedule in §7.3: acquire it last, release it first, and release it before Tx2 reacquires rank 3. It is not relied on to block normal mutations. Singleton and closed request gate enforce startup exclusivity.

### 12.3 Runtime recovery prohibited

No recovery while normal requests are served. Runtime recovery requires a separate quiescence/admission/drain/lock design and separate owner approval. It is not an implicit extension of this specification.

## 13. Crash/restart matrix

All rows are expected behavior, not executed tests.

| # | Crash boundary | Evidence/restart action | Re-execute mutation? |
|---:|---|---|---:|
| 1 | Before request acceptance | Revalidate authorization; accept fresh request if valid | Yes, if no Tx1 commit is proven |
| 2 | After volatile ACCEPTED, before Tx1 | Discard in-memory admission; verify DB integrity and absence of committed receipt/consumption record | Only if non-commit proven |
| 3 | During Tx1 before commit | SQLite rollback; verify no committed receipt/consumption record | Yes, if rollback proven |
| 4 | After mutation SQL, before receipt/consumption insert | Tx1 rollback | Yes, if rollback proven |
| 5 | After receipt/consumption insert, before commit | Tx1 rollback | Yes, if rollback proven |
| 6 | During Tx1 COMMIT | Fresh trusted DB read; verify receipt, consumption record and successor; ambiguity fails closed | Only if non-commit proven |
| 7 | After Tx1 commit, before verification | Verify committed receipt and recompute hash | No |
| 8 | During verification | Repeat read-only verification | No |
| 9 | After verification, before journal | Dedup; append only if journal complete and chain permits | No |
| 10 | After rank 4 acquired, before sequence allocation | Rescan verified tail and dedup | No |
| 11 | After in-memory sequence allocation, before write | Allocation was not durable; rescan under rank 4; append only if no ambiguous tail | No |
| 12 | During prefix/payload/checksum/signature write | Any incomplete/ambiguous tail -> FAILED_CLOSED; preserve bytes; no truncation/reuse | No |
| 13 | Complete valid frame written and fsynced, before acknowledgement | Verify and reuse exact entry; no duplicate append | No |
| 14 | Complete valid frame exists but manifest not yet published | Rebuild candidate only after full journal/receipt/DB-chain verification | No |
| 15 | After manifest durable, before anchor update | Manifest ahead of anchor -> FAILED_CLOSED; authenticated operator recovery only | No |
| 16 | Anchor update outcome ambiguous | Read independent anchor; exact new value means completed; exact old value or any mismatch -> FAILED_CLOSED/operator recovery | No |
| 17 | After manifest and anchor agree, before Tx2 | Verify publication binding; execute Tx2 only | No |
| 18 | During Tx2 before commit | Roll back Tx2; verify no terminal record; retry Tx2 only | No |
| 19 | During Tx2 commit | Fresh trusted read; exactly one valid terminal record means committed; none means retry only if DB integrity is certain; ambiguity fails closed | No |
| 20 | After Tx2 commit, before ack | Return cached terminal result | No |
| 21 | During multi-DB startup recovery after one DB's journal append | Keep service FAILED_CLOSED; preserve append; next startup rescans and reuses it | No |
| 22 | During multi-DB startup recovery before global manifest | No partial-ready manifest; resume from verified journal on next startup | No |
| 23 | During terminal Tx2 finalization across DB inventory | Keep service FAILED_CLOSED; verify/retry missing terminal records without repeating mutations | No |
| 24 | After checks, before READY | Repeat final inventory-wide invariant check; only then READY | No |
| 25 | After READY, before first request | Accept normal authorized requests | Normal request only |

**Critical:** “No receipt found” alone is not proof of rollback if DB open/read, identity, integrity or rollback validation failed. Re-execution is permitted only when trustworthy evidence proves Tx1 did not commit. An incomplete journal tail is never automatically truncated or reused.

## 14. Concurrency/interleaving matrix

### 14.1 Same database

| Interleaving | Required result |
|---|---|
| A acquires rank 2 before B | B waits; after A, B re-reads predecessor and must match A successor |
| A commits Tx1; B arrives before publication | A retains rank 2 through publication/Tx2; B cannot commit successor first |
| A crashes after Tx1 | Locks release; startup recovery publishes A before READY; B admitted afterward |
| Same issuer/nonce used by A and B for same DB | Rank-1 lock serializes admission; Tx1 unique consumption record allows one committed operation; different operation is rejected |
| A retries after lost ack | Resolve existing receipt/consumption record; return cached result; no second Tx1 |
| Tx1 rolls back with trusted proof | Nonce remains unconsumed; same authorized operation may retry |
| Tx1 outcome uncertain | Nonce is not reusable; fail closed |
| Stale predecessor | Reject before mutation |
| State changes between pre-check and Tx1 | Revalidate inside Tx1; abort if changed |

### 14.2 Different databases

| Interleaving | Required result |
|---|---|
| A and B commit Tx1 on separate DBs | Allowed; DB commits independent |
| A and B contend for rank 4 | Global lock serializes append; sequence follows actual append order |
| B appends before A despite A earlier Tx1 | Permitted globally; per-DB order still mandatory |
| A holds rank 4 while B waits | B rescans verified tail after lock acquired |
| One enrolled DB has unresolved receipt | Whole service remains FAILED_CLOSED; no READY |
| Recovery appends valid entries for only a subset before another DB fails | Journal progress may persist; no global manifest/READY publication; next startup reuses verified entries |
| Global manifest publication | Only after all enrolled DBs reconcile; manifest contains full fixed inventory |
| Multi-DB recovery | Acquire rank-2 locks in canonical identity order; release in reverse |

### 14.3 Replay/duplicate cases

Duplicate receipt ID, same ID/different payload, same operation/different receipt, issuer/nonce reused for another operation within the same DB scope, journal entry without receipt, mismatched identity/role/predecessor/successor/operation/nonce, duplicate authorization-consumption record or duplicate terminal lifecycle record all fail closed. A finalized retry returns cached result or terminal rejection; it never executes mutation again.

## 15. Failure and operator recovery

### 15.1 Automatic fail-closed conditions
Invalid/unknown/revoked key; invalid signature; malformed record; identity/role mismatch; missing/invalid anti-rollback anchor; journal gap/duplicate/fork/chain break; any incomplete/ambiguous journal tail; duplicate receipt ID; receipt/journal mismatch; manifest/anchor disagreement; per-DB gap/fork; successor hash mismatch; DB advanced beyond pending receipt without unique chain; duplicate/missing/conflicting nonce-consumption or terminal lifecycle evidence; uncertain Tx1/Tx2 outcome; lock/singleton/gate failure; filesystem durability failure; incomplete enrolled-DB inventory; or any unclassified state.

### 15.2 Operator recovery
Must be a separate authenticated procedure. Preserve originals, hashes and metadata; identify trust anchor; determine last verified journal/manifest/DB state; document proposed repair. Never reset counters, regenerate keys, bless current DB as a new baseline, delete conflicting evidence or rewrite journal merely to make startup pass. No repair command or authority is implemented/authorized here.

## 16. Acceptance criteria for a future authorized implementation

All mandatory; evidence must identify exact reviewed commit.

### 16.1 Static/schema
- [ ] Unique constraints for receipt ID and operation/nonce idempotency.
- [ ] Full immutable receipt authentication and canonical encoding.
- [ ] Mutation and receipt share Tx1.
- [ ] Tx2 is distinct, inserts exactly one authenticated terminal lifecycle record and cannot execute business mutation.
- [ ] Tx1 commits authorization-consumption record atomically with mutation and receipt.
- [ ] ACCEPTED is volatile only; durable nonce consumption is tied to Tx1.
- [ ] Journal parser rejects malformed, oversized and non-canonical frames.
- [ ] Sequence allocation only under rank 4 after verified-tail scan.
- [ ] Receipt-ID dedup enforced.
- [ ] Manifest derives only from verified journal/receipts.
- [ ] Singleton acquired before request acceptance.
- [ ] All lock paths obey rank order/reverse release.
- [ ] No false rank-6 mutation-exclusion claim.
- [ ] No runtime recovery while serving.
- [ ] No broker/MT5/XM/live-order capability introduced.

### 16.2 Crash injection
Inject process termination and storage failure at every §13 boundary, including every SQLite statement/commit, journal write segment/fsync, manifest temp write/file fsync/rename/directory fsync, independent-anchor compare-and-set/readback, Tx2 commit and READY transition. Include deliberate post-fsync journal-tail truncation/rollback before manifest publication. Prove:
- restart matches matrix;
- committed mutation never re-executes;
- no duplicate receipt entry;
- no complete valid journal sequence reused;
- manifest never advances beyond journal;
- unresolved state never reaches READY;
- evidence retained.

### 16.3 Concurrency
- Same-DB controlled concurrent mutations prove rank-2 serialization and Tx1 predecessor revalidation.
- Different-DB concurrent commits prove global append serialization without claiming commit-order semantics.
- Multi-DB tests prove canonical lock ordering and no deadlock.
- Duplicate nonce/operation/receipt tests prove replay rejection.
- Two-process tests prove singleton recovery/service exclusion.
- Request-gate tests prove no mutation before recovery success.

### 16.4 Corruption/adversarial
Test partial prefix/payload/checksum and verify automatic fail-closed/no truncation; post-fsync tail truncation before manifest publication; complete-length bad checksum; invalid signature/unknown/revoked key; middle-frame deletion/alteration/reorder/duplication; sequence gap/duplicate/fork; manifest ahead/behind/same-seq-different-hash; every manifest/anchor crash permutation; missing manifest/journal; reset anchor; duplicate receipt; receipt/journal mismatch; duplicate nonce-consumption and terminal lifecycle records; Tx2 commit ambiguity; stale/forked DB chain; partial multi-DB recovery and restart; path alias/symlink/identity substitution; malformed high-water/rollback; lock timeout/stale PID/singleton contention; fsync/rename failure.

### 16.5 Evidence/report
Exact commit, environment, commands, counts/failures; actual crash injection not hypothetical matrix; controlled concurrency plus repeated stress; static audit of every lock path; trace each original B-18 finding to tests/evidence; independent clean-checkout reproduction. No finding closes by documentation alone.

## 17. Independent review checklist

Reviewer must challenge:
1. Singleton precedes every request path, including maintenance/health/recovery.
2. Rank 2 spans complete same-DB operation/publication/Tx2.
3. No rank 3 acquisition while rank 4/5/6 held.
4. Rank 6 purpose and limitations are exact.
5. Full journal scan across rotation/archive/checkpoint.
6. Duplicate detection does not trust mutable index.
7. Exact receipt/journal binding including key/schema IDs.
8. Complete-length invalid tail always fails closed.
9. Target filesystem append/fsync/rename/directory-fsync guarantees.
10. Incomplete/ambiguous journal tail always fails closed; no automatic truncation or sequence reuse.
11. No append acknowledged before reread/verification.
12. Manifest derived only from verified journal and DB chain.
13. Every manifest/anchor crash boundary fails closed unless exact monotonic compare-and-set completion is proven.
14. Pending receipt reconciled after DB advanced without guessing.
15. Fixed enrolled-DB inventory, partial recovery, manifest publication and global READY semantics are unambiguous.
16. Tx2 terminal lifecycle record is authenticated, unique and idempotent; nonce consumption is atomic with Tx1.
17. Fail-closed paths preserve evidence and never reset sequence/nonce.
18. SQLite/filesystem assumptions verified.
19. Strict SHADOW_SIM with no broker/live execution.
20. Guarantees unavailable without B-17 trust roots/anti-rollback clearly identified.

## 18. Traceability

| Decision | Sections | Required evidence |
|---|---|---|
| D1 receipt dedup | §§5, 9, 13, 14, 16 | Exactly one journal entry per committed receipt across retries/crashes |
| D2 append-order sequence | §§5, 10, 13, 16 | Allocation under rank 4; complete frame consumes sequence |
| D3 per-DB ordering | §§5, 7–9, 14, 16 | Same-DB predecessor cannot be overtaken |
| D4 manifest reconciliation | §§5, 11, 13, 15, 16 | Manifest never outruns verified journal; conflicts fail closed |
| D5 startup-only recovery | §§6, 7, 12, 13, 16 | Singleton + closed request gate before recovery; READY only after proof |

## 19. Remaining specification questions before implementation

The five adversarial-review findings AR-01 through AR-05 are addressed at the protocol-design level in this revision using conservative fail-closed choices. They are not closed security findings and have not been validated by implementation or tests. The following remain prerequisites to any implementation-ready approval:

1. **Independent trust and key custody:** identify/approve actual receipt, journal, manifest and lifecycle signing identities, enrollment/rotation/revocation, and an independent monotonic-anchor provider. B-17 remains unresolved.
2. **Operator recovery authority:** define independent operator identity, approval workflow, evidence retention and audit trail for an incomplete journal tail or manifest/anchor disagreement. No automatic recovery is permitted for these conditions.
3. **Journal archive/checkpoint semantics:** define complete-history verification, retention, checkpoint signatures and dedup across rotation; absence of retained history must fail closed.
4. **Filesystem qualification:** specify supported platform/filesystem and prove append/fsync/rename/directory-fsync durability, including controller-cache behavior.
5. **SQLite commit ambiguity:** define exact trusted evidence for Tx1/Tx2 commit outcome and prove that a failed/unavailable read cannot be interpreted as non-commit.
6. **Schema and canonical encoding:** freeze SQL constraints, record serialization, signature input, hash versioning and migration compatibility.
7. **Lock and singleton implementation:** prove OS primitive, FD lifetime, process-death behavior, canonical identity binding and that no alternate request path bypasses startup gating.
8. **Authorization scope:** confirm whether nonce uniqueness is per issuer/database scope or globally single-use. Global single-use requires a separate durable issuer ledger.
9. **Key retirement and historical verification:** define how old signatures remain verifiable after routine key retirement while compromised/revoked keys remain rejected.
10. **Independent dynamic evidence:** implement only after separate authorization, then run crash injection, corruption, concurrency and clean-checkout reproduction against exact commit.

No implementation may begin while these prerequisites remain unresolved unless the owner explicitly approves a final implementation-ready specification. This document does not grant implementation authorization.

## 20. Verdict and next gate

**Architecture direction:** aligned with owner-approved D1–D5.  
**Protocol completeness:** revised to resolve AR-01–AR-05 conservatively at the design level; independent review and §19 prerequisites remain.  
**Implementation readiness:** NOT READY.  
**B-18:** BLOCKED; no finding closed.  
**G1:** BLOCKED.  
**Operating restriction:** SHADOW_SIM ONLY.  
**Not authorized:** implementation, tests/code, schema migration, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes.

**Next gate:** independent adversarial review of this revised specification, resolution of §19, and explicit owner approval of a final implementation-ready specification. A separate implementation authorization is required afterward.


---

## 21. Normative v1.2 amendments — independent append witness and hash boundary

**Precedence:** This section is normative and supersedes conflicting wording in §§3, 4, 5, 7–10, 13–14, 16–20. Where earlier text permits a missing receipt to receive the next sequence, the witness reservation protocol below controls. Where earlier text says allocate immediately before append, the durable reservation point below controls. This amendment does not claim implementation or validation.

### 21.1 Owner-approved architecture direction

The owner has authorized incorporation of this design direction:

1. journal_seq is serialized journal append-order, not SQLite commit order.
2. A sequence becomes irrevocably consumed when an independent witness durably reserves the exact canonical frame under rank 4.
3. The witness is a sequence/frame durability authority. It does not independently attest SQLite Tx1 commit or broker-origin authenticity.
4. The application coordinator independently verifies the committed Tx1 receipt, authorization-consumption record, database identity/role, business-state successor and per-DB chain before reservation or restoration.
5. Only one global reservation may be unresolved at a time. No later reservation may overtake it.
6. Exact-byte restoration is permitted only for a contiguous missing final suffix when the local journal is an exact byte-for-byte prefix of authenticated witness history and every corresponding Tx1 receipt/DB chain is freshly verified. Partial tails, middle gaps, forks, mismatches, ambiguous DB state or unavailable/untrusted witness fail closed.
7. LOCAL_APPEND_CONFIRMED is an authenticated coordinator attestation, not independent observation by the witness of local filesystem durability. Restoration has distinct immutable events.
8. The business-state hash uses a versioned explicit allowlist of business tables/columns/canonical schema. All protocol metadata rows and schema objects are excluded from that business hash and independently authenticated/schema-verified.
9. Nonce uniqueness is per issuer/database identity, consistent with §5.6. Global single-use is not claimed; an issuer requiring global uniqueness must supply a separately designed global ledger.
10. The single-outstanding-reservation/global-rank-4 design and remote durability round trip are accepted as the current design trade-off. No batching, pipelining or multiple outstanding reservations is permitted without a separate reviewed protocol.

This is architecture-design approval only. It is not approval of a provider, production trust root, implementation, schema migration, test/code change, deployment, Phase B, Phase 2.3, DEMO or live execution.

### 21.2 Witness authority and trust boundary

The witness is an independent append-only sequence/frame reservation service. It is not a transaction coordinator, database commit oracle, broker, broker-origin authenticator or replacement for B-17.

The witness MUST:
- operate in a failure and administrative domain independent of enrolled SQLite databases, journal/manifest host and ordinary backups;
- provide authenticated, linearizable compare-and-append and idempotent readback;
- maintain a non-resettable monotonic generation and hash-chain head with rollback/fork detection;
- retain complete canonical signed frame bytes, not only a counter or digest;
- retain immutable reservation and event history;
- provide stable reservation/event idempotency keys for lost-response retry;
- fail closed on outage, ambiguity, rollback, reset, fork, incomplete history, unavailable frame bytes or failed authentication;
- expose independently reviewable identity, administrative separation, key custody, rotation/revocation, audit retention and disaster-recovery evidence.

A local file, SQLite table, same-host secondary file, caller-supplied HMAC key or unauthenticated remote counter is not an independent witness.

The witness validates canonical frame structure, journal identity, sequence, predecessor hash, receipt ID/digest as immutable bindings, frame bytes/digest, caller authorization and witness head. A receipt signature may be checked as an integrity check, but MUST NOT be interpreted as proof that Tx1 committed.

### 21.3 Reservation record and immutable events

Each reservation binds at least journal identity and witness generation; sequence exactly equal to witnessed head + 1; stable reservation ID; receipt ID and digest; enrolled DB identity and role; predecessor journal hash; exact frame digest and losslessly stored canonical frame bytes; frame/schema/hash/allowlist versions; signer/key identifiers and witness authentication.

The witness event history is append-only. Its current head/status is a derived projection, never an in-place mutable record.

| Event | Normative meaning |
|---|---|
| RESERVATION_ACCEPTED | Exact frame and sequence durably bound to receipt and predecessor |
| LOCAL_APPEND_CONFIRMED | Authenticated coordinator attests it wrote, fsynced, reread and verified exact bytes |
| RESTORE_DETECTED | Startup proves a previously confirmed frame is wholly absent from an otherwise exact local prefix |
| RESTORE_STARTED | Unique recovery invocation is authorized to replay the exact already-reserved frame |
| RESTORE_COMPLETED | Coordinator attests exact bytes were restored, fsynced, reread and verified |
| RESERVATION_REJECTED | Optional immutable rejected-attempt audit event; consumes no sequence |

Events bind journal ID, sequence, reservation ID, receipt ID/digest, predecessor hash, frame digest, provider event time/generation, recovery invocation ID where applicable, caller identity, event reason and provider authentication.

Original events are never edited, deleted or overwritten. A restoration MUST NOT rewrite/reuse LOCAL_APPEND_CONFIRMED. The witness does not directly observe the local filesystem; confirmation/restoration-completed events are coordinator attestations whose evidentiary value depends on coordinator identity, process integrity and key custody under B-17.

A reservation permanently consumes its sequence. It can never be cancelled, reassigned or reused.

### 21.4 Application coordinator commit verification

Before creating a reservation and before replaying/restoring one, the trusted application coordinator MUST:

1. Open the enrolled DB by canonical enrolled identity, not caller-supplied path.
2. Verify DB identity, role, schema version, integrity and readability.
3. Perform a fresh identity-bound read proving exactly one matching Tx1 receipt and authorization-consumption record exist.
4. Verify receipt signature, immutable fields, authorization binding, operation ID, DB identity/role and Tx1 transaction identity.
5. Recompute protected business-state hash and verify predecessor/successor relationship.
6. Reconstruct/verify the complete same-DB chain and ensure no later transition makes the receipt unreconcilable.
7. Fail closed on missing, duplicate, stale, rolled-back, unreadable, malformed or ambiguous evidence.

A missing receipt is not proof of Tx1 rollback if DB identity/open/read/integrity/rollback validation is uncertain. The witness MUST NOT manufacture or substitute for DB commit proof. No business mutation may be re-executed merely because a witness reservation is absent.

### 21.5 Serialized append protocol and lock order

The existing rank hierarchy remains unchanged: rank 1 nonce, rank 2 DB coordination, rank 3 SQLite transaction, rank 4 global journal, rank 5 manifest, rank 6 recovery invocation. The witness adds no ranked lock.

Normal operation:
1. Acquire ranks 1 and 2.
2. Execute Tx1 under rank 3; atomically commit business mutation, receipt and authorization-consumption record; release rank 3.
3. Fresh-read and verify committed receipt/authorization/DB successor while rank 2 remains held.
4. Acquire rank 4.
5. Verify complete local journal and witness history; perform receipt dedup against both.
6. Construct exact canonical frame bytes.
7. Call witness compare-and-append with bounded deadline and stable idempotency key. Wait for authenticated durable acknowledgement/readback.
8. Only after reservation durability is established, append those exact bytes locally; fsync; reread and verify byte equality, signature, sequence, predecessor and receipt binding.
9. Append LOCAL_APPEND_CONFIRMED with idempotent event key and verify witness readback.
10. Release rank 4 only after reservation/append/confirmation is resolved.
11. Acquire rank 5 and perform existing manifest/anchor publication; release rank 5.
12. Reacquire rank 3 only after ranks 4 and 5 are released; execute Tx2; release rank 3.
13. Release ranks 2 then 1.

Rank 2 remains held across same-DB publication and Tx2. The witness MUST NOT call back into the application/database while rank 4 is held. No rank-3 or lower-ranked lock acquisition is permitted while rank 4 is held.

A timeout/lost response is ambiguous, not failure. Retry only with the same idempotency key and byte-identical request after authenticated witness-history readback. Never create a new reservation or release rank 4 to allow a later append while the previous reservation outcome is unresolved. If outcome cannot be resolved, fail closed.

### 21.6 Startup reconciliation and exact suffix restoration

Before READY:
1. Authenticate and verify complete witness history/head.
2. Verify local journal from trusted genesis/checkpoint.
3. Compare every local frame byte-for-byte with corresponding witness reservation.
4. Require local journal to be an exact prefix of witness history; no local frame may lack a witness reservation.
5. For each missing reserved frame, freshly verify Tx1 receipt, authorization-consumption record, DB identity/role, business-state hash and complete per-DB chain under §21.4.

Permitted restoration requires all of:
- witness history authenticated and complete;
- local journal is an exact byte-for-byte prefix ending at a frame boundary;
- missing data is a contiguous final suffix only;
- each missing frame's committed receipt and DB chain independently verify;
- no manifest/anchor or witness conflict;
- unique recovery invocation ID and immutable restoration audit events.

For each missing frame, append RESTORE_DETECTED, then RESTORE_STARTED, replay the exact reserved frame bytes at the original sequence, fsync/reread/verify, and append RESTORE_COMPLETED. Recovery is idempotent and never creates a replacement reservation.

Partial final bytes, middle deletion, mismatched frame, fork, conflicting receipt, unreadable/ambiguous DB, unavailable witness, incomplete witness history or conflicting anchor MUST remain FAILED_CLOSED. No automatic truncation, overwrite, reset, sequence reassignment or new baseline is permitted.

A successfully restored journal may be ahead of the old manifest. The existing conservative manifest/anchor procedure remains in force: publication only after full witness/journal/receipt/per-DB verification; manifest-ahead/anchor-behind disagreement fails closed for authenticated operator recovery, never automatic anchor advancement/reset.

### 21.7 Explicit protected business-state hash boundary (AR-06)

The protected-state hash MUST be computed from a versioned explicit allowlist of business tables, columns, canonical type encoding, row ordering, NULL/number/string rules and business-schema definitions. It MUST NOT hash the entire SQLite schema or every table by default.

Explicitly excluded from the business-state hash:
- transition receipt rows and receipt table/schema/index/trigger metadata;
- authorization-consumption rows and their table/schema/index/trigger metadata;
- Tx2 terminal lifecycle rows and their table/schema/index/trigger metadata;
- local journal, manifest, witness cache, checkpoint, recovery-progress and security-audit metadata rows/files and schema objects;
- SQLite WAL/SHM/journal sidecars and storage-engine transient files;
- protocol-only indexes and foreign-key support objects.

Only allowlisted business schema contributes to the business hash. Protocol schema is checked separately against a versioned expected schema fingerprint. No automatic allowlist expansion is permitted. The hash algorithm/version and exact allowlist identifier MUST be bound into every receipt and journal frame.

Exclusion from the business hash is not exemption from integrity controls:
- receipts are signature-verified and uniqueness/reconciliation-checked;
- authorization-consumption records are issuer/authorization-bound and unique within issuer/database scope;
- terminal lifecycle records are authenticated, unique and bound to receipt/journal/manifest;
- journal/witness events are authenticated and hash-chain verified;
- manifest is signed and compared with the independent anchor;
- protocol tables, columns, indexes, unique constraints, foreign keys and triggers are schema-verified at startup. Missing/altered protocol schema fails closed.

### 21.8 Nonce scope

Nonce uniqueness remains per issuer/database identity: unique key (issuer_id, nonce, database_identity), with operation and authorization IDs unique within their issuer/database scope. This does not claim global single-use across databases. If an issuer requires global single-use, a separate global issuer ledger is required and must be separately specified and reviewed. No such ledger is included in v1.2.

### 21.9 Mandatory additional acceptance evidence

After separate implementation authorization, add mandatory tests for:
- complete-frame truncation at exact previous frame boundary after local fsync;
- crash after reservation, during local write, after fsync, after confirmation, during each restoration event and after restore fsync;
- no witness claim of Tx1 commit based only on receipt signature;
- missing/unreadable/rolled-back DB evidence blocks replay/restoration;
- original confirmation event remains immutable after restoration;
- lost provider responses do not duplicate reservations/events;
- provider concurrent CAS, failover, stale backup restore, rollback, fork/reset and exact-frame retrieval;
- rank 4 held through reservation, local append, fsync, reread and confirmation; no callbacks acquire rank 3/lower locks;
- bounded fail-closed provider outage/latency and unresolved reservation behavior;
- hash allowlist and canonicalization versions bound to receipt/frame;
- protocol metadata insertion leaves business hash unchanged while metadata tampering/schema alteration is independently rejected.

Provider qualification and B-17 trust/key-custody evidence are prerequisites, not tests that can be waived by unit-test results. No finding closes by documentation alone.

### 21.10 Remaining blockers and verdict

The following remain open prerequisites:
1. B-17 approval of witness provider identity, independent administrative/storage domain, key custody, enrollment/rotation/revocation, audit retention and anti-rollback qualification.
2. Authenticated operator recovery authority and procedure for manifest/anchor disagreement and conditions outside permitted exact suffix restoration.
3. Complete journal archive/checkpoint/retention semantics.
4. Target filesystem and SQLite durability/commit ambiguity qualification.
5. Frozen schema/canonical encoding and hash allowlist migration compatibility.
6. Lock/singleton/request-gate implementation proof.
7. Independent dynamic crash, corruption, concurrency, provider failover and clean-checkout reproduction after separate implementation authorization.

**AR-01 remains OPEN / CRITICAL. AR-06 remains OPEN / HIGH.** This v1.2 amendment defines a candidate design; it does not close either finding. B-18 and G1 remain BLOCKED. Operating mode remains SHADOW_SIM ONLY. Implementation readiness remains NOT READY.

No source implementation, test/code changes, schema migration, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or changes to PR #1 / PR #3 are authorized by this amendment.



---

## 22. Normative v1.3 amendment — crash-resumable restoration and witness stream identity

**Precedence:** This section is normative and supersedes conflicting wording in §§3, 8, 19–21, including the v1.2 prohibition on all partial final frames. This amendment selects only the narrowly bounded proof-bound continuation defined below. It does not permit arbitrary torn-tail repair. D1–D5 and OD-01–OD-07 remain unchanged.

### 22.1 Decision and authority

The architecture owner explicitly delegated the OD-08 policy choice to the assistant. The selected policy is **Option A: proof-bound exact-suffix continuation**. The rationale is to preserve automatic crash recovery after a permitted restoration write without weakening fail-closed behavior for arbitrary corruption. The delegation authorizes this architecture choice and documentation amendment only; it does not authorize implementation.

The following remain prohibited: truncation, overwrite, normalization, arbitrary partial-tail repair, sequence reuse, replacement reservation, baseline reset, or treating local bytes as authority.

### 22.2 AR-07 — exact-suffix continuation of one reserved frame

A partial final frame MAY be resumed only when every condition below is freshly proven before any additional byte is written:

1. The complete witness stream history and current head authenticate and verify.
2. Exactly one unresolved reservation exists for the next sequence N in that stream, and the witness retains the complete exact canonical frame bytes, frame length and digest.
3. Every complete local frame is byte-for-byte identical to the corresponding witness frame, forming an exact prefix through N-1.
4. The local partial tail has length k where 0 < k < frame_length, begins exactly at the expected offset after frame N-1, and equals the first k bytes of the exact reserved frame N byte-for-byte.
5. There are no extra bytes, middle gaps, competing reservations, stream aliases, forks, mismatched frames, or ambiguous local/witness/manifest/anchor states.
6. The application coordinator freshly verifies the Tx1 receipt, authorization-consumption record, enrolled DB identity and role, schema/integrity/readability, protected business-state hash and complete per-DB predecessor/successor chain under §21.4.
7. The exact reservation, sequence, frame digest, expected offset and partial length are bound into the recovery attempt and its authenticated witness events.
8. Startup singleton and rank 4 exclude every other local writer for the entire inspect/append/fsync/readback operation. The witness independently enforces stream-wide reservation serialization under §22.4.
9. Recovery appends only the exact remaining suffix beginning at offset k. It MUST NOT truncate, rewrite, replace or normalize any byte already present.
10. Recovery handles short writes without assuming one write call writes the entire suffix. It tracks actual progress, then fsyncs, rereads and verifies the complete frame byte-for-byte, including canonical framing, digest, signature, sequence, predecessor and receipt bindings.
11. If another crash occurs at any byte offset, the next startup repeats all proofs against the same reservation and appends only the still-missing exact suffix. It MUST NOT allocate a new sequence, reservation or frame.

Any failed, unavailable, stale or ambiguous proof condition leaves the service FAILED_CLOSED and preserves evidence. If the existing partial bytes differ by even one byte from the exact expected prefix, no continuation is allowed.

A whole-frame absence at a valid frame boundary remains eligible for the existing exact-frame restoration rule in §21.6. A partial frame is eligible only under this §22.2 continuation rule. All other partial tails remain forbidden.

### 22.3 AR-08 — immutable restoration events and idempotency

Every witness event MUST bind:
- stream ID, journal ID, sequence and reservation ID;
- receipt ID/digest and exact frame digest/length;
- event type and stable event ID;
- recovery attempt ID for restoration events, with prior attempt ID when resuming;
- previous witness event hash / expected witness head;
- observed local journal length, frame offset and partial-byte count;
- authenticated coordinator identity, provider generation/time and event reason.

The canonical event ID MUST be deterministic and versioned, derived from a domain-separated hash over stream ID, journal ID, sequence, reservation ID, event type and recovery attempt ID. The exact hash, canonical encoding and domain-separator version are implementation prerequisites and MUST be frozen before implementation. The witness enforces uniqueness on (stream_id, event_id).

Rules:
1. Same event ID with byte-identical canonical payload is an idempotent retry and returns the original event result.
2. Same event ID with different payload is a security conflict and MUST fail closed.
3. Events are append-only; no event is updated or deleted.
4. A new process creates a new recovery_attempt_id linked to the prior attempt and its last event hash. It MUST NOT impersonate or mutate a prior process's events.
5. At most one active restoration attempt may be authorized per reservation; witness compare-and-append serializes attempt acquisition.
6. Legal restoration progression is:
   `RESTORE_DETECTED -> RESTORE_STARTED -> (RESTORE_PROGRESS)* -> (RESTORE_RESUMED -> RESTORE_STARTED -> (RESTORE_PROGRESS)*)* -> RESTORE_COMPLETED`.
   A new process may use RESTORE_RESUMED to link its attempt to the prior attempt before continuing. The exact event ordering and canonical payloads must be frozen before implementation.
7. RESTORE_PROGRESS is an immutable observation of the verified exact-prefix offset. It is not a durability claim unless a subsequent fsync/readback has proven the recorded bytes durable.
8. RESTORE_COMPLETED is permitted only after full-frame fsync, reread and exact verification. At most one terminal completion event exists per reservation; exact duplicate requests return the existing event, conflicting completion fails closed.
9. A failed proof may append an immutable RESTORE_BLOCKED event. It does not resolve, cancel or release the reservation.
10. Original LOCAL_APPEND_CONFIRMED is never edited or reused to describe restoration. Witness events remain coordinator attestations; the witness does not claim independent observation of the local filesystem.

A reservation remains unresolved until local append/restore confirmation, manifest/anchor publication and Tx2 finalization have all reached their authenticated, verified terminal states. No later sequence may be reserved earlier.

### 22.4 AR-09 — immutable witness stream namespace and global reservation scope

One immutable `stream_id` MUST identify the complete enrolled database inventory and its single global journal. It is not caller-selected per operation.

The authenticated stream enrollment record MUST bind:
- stream ID and stream format/version;
- immutable journal ID and trusted genesis/checkpoint identity;
- complete enrolled DB inventory identity and inventory version/hash;
- canonical DB identities and roles;
- witness provider identity and trust/key identifiers;
- anti-rollback anchor identity;
- canonical frame, hash-chain and schema/allowlist versions;
- authenticated enrollment authority and enrollment record.

Within a stream:
1. Reservation uniqueness is enforced on (stream_id, journal_id, sequence); reservation ID is unique within stream ID; event ID is unique within stream ID.
2. There is at most one unresolved reservation across all enrolled databases, clients, processes, hosts and provider failover regions.
3. Compare-and-append is linearizable against one global stream head. Each accepted sequence is exactly prior head + 1 and binds the prior head hash.
4. All provider aliases for the same enrolled inventory MUST resolve to the same immutable stream identity and monotonic head.
5. The witness enforces these constraints server-side. The local rank-4 lock is necessary for local ordering but is not evidence of deployment-wide serialization.
6. A second stream or alias for the same enrolled inventory is rejected unless an independently authenticated and separately reviewed migration/rotation procedure authorizes it.
7. Provider failover MUST NOT create a second writable head or accept writes from a stale replica. Stale restore, rollback, fork, reset, missing history or ambiguous head causes FAILED_CLOSED.
8. Disaster recovery MUST preserve stream identity, monotonic head and complete immutable event/reservation history. Re-enrollment from local journal state alone is prohibited.
9. Any change to inventory, genesis/checkpoint, journal identity, witness trust domain or anti-rollback anchor requires a separately authenticated migration procedure and review. It is not an ordinary restart or provider failover.

The witness must enforce one-unresolved-reservation globally across every client and failover region. A per-host lock, per-process mutex or per-database reservation limit does not satisfy this invariant.

### 22.5 Reservation lifecycle and release gate

The reservation lifecycle is:

`ABSENT -> RESERVED -> LOCAL_CONFIRMED -> PUBLICATION_VERIFIED -> FINALIZED`

The restoration path is a continuation of the same reservation:

`RESERVED -> RESTORE_DETECTED -> RESTORE_STARTED -> (RESTORE_RESUMED)* -> RESTORE_COMPLETED -> PUBLICATION_VERIFIED -> FINALIZED`

RESTORE events do not create a new reservation or sequence. A reservation is not resolved merely because local journal bytes exist. The one-outstanding-reservation gate is released only after the journal append/restore is verified, the manifest/anchor publication is verified under the existing conservative rules, and the authenticated Tx2 terminal lifecycle record is committed and freshly verified. Any unresolved or ambiguous transition blocks later sequence reservation.

### 22.6 Mandatory acceptance evidence after separate implementation authorization

Add mandatory evidence for:
- crash after every byte offset during restoration; exact-suffix continuation succeeds only for matching bytes and same reservation;
- mismatch at every possible partial-prefix position fails closed;
- existing partial bytes are never modified;
- repeated crashes and new recovery attempts remain idempotent and preserve sequence/reservation identity;
- short writes, fsync failure, readback failure and concurrent writer attempts cannot produce RESTORE_COMPLETED;
- same event ID/same bytes is idempotent; same ID/different bytes fails closed;
- crash between every restoration event and deterministic retry by a new process;
- two simultaneous restoration attempts cannot both become active;
- multiple hosts/processes/failover regions cannot reserve competing next sequences;
- stale provider replicas, stream aliases, replacement enrollment and stale-backup restoration are rejected;
- disaster recovery preserves stream identity and complete event history;
- reservation gate is not released before verified manifest/anchor publication and Tx2 finalization.

These are acceptance requirements, not executed tests. No finding closes by specification text alone.

### 22.7 Remaining blockers and verdict

AR-07, AR-08 and AR-09 are addressed at the specification-design level only; independent adversarial review and implementation evidence remain required. AR-01 remains OPEN / CRITICAL. AR-06 remains OPEN / HIGH. B-17, B-18 and G1 remain BLOCKED. Operating mode remains SHADOW_SIM ONLY. Implementation readiness remains NOT READY.

Provider identity/trust/key custody, administrative independence, anti-rollback qualification, operator recovery authority, archive/checkpoint semantics, filesystem and SQLite durability, canonical event encoding, schema/hash allowlist migration, lock/singleton/request-gate proof and independent dynamic crash/corruption/concurrency/failover evidence remain prerequisites.

No source implementation, tests/code changes, schema migration, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or changes to PR #1 / PR #3 are authorized by this amendment.



---

## 23. Normative v1.4 amendment — fenced restoration takeover and single stream sequence namespace

**Precedence:** This section is normative and supersedes conflicting wording in §§21–22, including the attempt-ownership and reservation-uniqueness rules. It addresses AR-10 and AR-11 only. It preserves D1–D5 and OD-01–OD-08. This is an architecture amendment, not implementation or provider qualification.

### 23.1 AR-10 — restoration attempt ownership, lease and fencing

A recovery attempt is not safely replaceable merely because its process appears inactive or a timeout elapsed. A delayed or partitioned process may resume. Every takeover therefore requires both witness-authorized ownership transfer and enforcement of a higher fencing epoch at the actual journal-write boundary.

#### 23.1.1 Attempt record

Each restoration attempt MUST bind:
- stream_id, journal_id, sequence and reservation_id;
- unique recovery_attempt_id;
- monotonically increasing fencing_epoch scoped to the stream/reservation;
- lease generation and witness-authoritative lease expiry;
- prior attempt ID and prior attempt terminal/superseded event hash, when applicable;
- exact frame digest/length and expected local offset;
- authenticated coordinator identity and witness event-chain predecessor.

The witness maintains one authoritative current attempt and fencing_epoch for the unresolved reservation. Attempt records/events remain append-only; current ownership is a derived, authenticated projection.

#### 23.1.2 Initial acquisition and renewal

1. The first eligible coordinator acquires an attempt by witness compare-and-append against the current reservation and stream head.
2. The witness issues a fencing_epoch strictly greater than every epoch previously issued for that reservation. Epochs are never reused, reset or decremented.
3. The witness issues a bounded lease using witness-authoritative time/generation. Caller-supplied timestamps are not accepted as lease authority.
4. Renewal is a compare-and-append operation that succeeds only for the current attempt ID and current fencing_epoch before the witness-defined expiry. Renewal returns authenticated lease generation/expiry.
5. A lost renewal response is ambiguous. The coordinator reads authenticated witness state; it must not assume renewal succeeded or continue writing after its locally known lease expires.
6. The coordinator MUST stop issuing writes before its lease expires unless it has authenticated proof of renewal. A safety margin for clock uncertainty and request latency is required; local wall clock is not the authority for expiry.

#### 23.1.3 Takeover

1. A new coordinator may request takeover only after the witness confirms the previous lease has expired, or after an authenticated operator takeover procedure has established that the prior writer is fenced.
2. The witness atomically appends an immutable ATTEMPT_SUPERSEDED event for the prior attempt and issues a strictly higher fencing_epoch to the new recovery_attempt_id in one serialized state transition.
3. No two attempts may be current for the same reservation. The witness rejects renewal or new writes using a superseded attempt ID or stale epoch.
4. The new attempt MUST re-run all §22.2 exact-prefix, witness-history, Tx1/DB/receipt/chain, stream, manifest and anchor checks. It may not rely solely on the prior attempt's proof.
5. RESTORE_RESUMED links the new attempt to the superseded attempt and records the exact local byte offset observed. It does not itself authorize writing until the current fencing epoch is enforced by the journal writer.
6. If lease state, witness time, prior writer status or takeover outcome is ambiguous, remain FAILED_CLOSED.

A timeout is not proof that the old process is dead. Lease expiry transfers logical ownership only; the storage fence below is mandatory to prevent a delayed old process from writing.

#### 23.1.4 Mandatory journal-write fencing

Every journal append/resume operation MUST be mediated by one trusted, serialized journal-writer boundary that enforces the current fencing_epoch atomically with the write.

- The writer MUST reject stale epochs and superseded attempt IDs.
- The current epoch check and acceptance of each write operation MUST be one atomic storage-side operation; a check-then-write sequence with a race window is insufficient.
- The writer MUST serialize all writes for the enrolled journal and verify reservation ID, sequence, frame digest, expected offset and exact suffix bytes.
- A writer MUST NOT expose an unrestricted writable journal handle to a coordinator that can continue writing after losing its lease or epoch.
- The writer's accepted epoch and append outcome must be durably auditable and bound to the witness attempt.
- A stale process that resumes after pause, network partition or lease expiry MUST be unable to write any byte.

A conventional local file append API does not, by itself, enforce a remote fencing token atomically. The target journal storage or a trusted append gateway must demonstrate this property. It MUST NOT be claimed merely because the coordinator checked the token immediately before calling write().

#### 23.1.5 Deployment profiles and fail-closed fallback

Exactly one of these qualified profiles must be selected before implementation:

**Profile A — Fenced shared storage / append gateway.** The storage service or trusted append gateway atomically enforces fencing epochs on every append and serializes all journal writes across hosts. Failover takeover is permitted only after a higher epoch is installed at that same enforcement boundary and stale writers are rejected.

**Profile B — Single-host journal writer.** The journal has one enrolled writer host. A proven OS-level singleton/advisory lock is held for the entire write operation, and no second host has write access to the journal. A replacement process cannot take over while the old process still holds the lock. After process/host failure, takeover requires proof the old writer is terminated or the host/storage path is fenced. Automatic multi-host failover is disabled. A hung or unreachable host requires authenticated operator fencing; lease expiry alone does not permit another host to write.

No profile may permit concurrent unfenced writable journal copies. If neither profile can be qualified on the target filesystem/storage, partial-frame continuation is unavailable and the service remains FAILED_CLOSED for operator recovery.

#### 23.1.6 Required crash and takeover behavior

The protocol MUST define and test (after separate implementation authorization):
- crash before attempt acquisition;
- lost acquisition response;
- crash after lease acquisition but before RESTORE_STARTED;
- crash during lease renewal and lost renewal response;
- lease expiry while coordinator is paused;
- takeover before and after ATTEMPT_SUPERSEDED;
- stale coordinator resumes after higher epoch issuance;
- crash before, during and after each partial write;
- crash after final byte but before fsync;
- crash after fsync but before readback;
- crash after readback but before RESTORE_COMPLETED;
- append gateway restart and fencing-epoch persistence;
- operator fencing of an unreachable/hung writer.

At every point, either exactly one current fenced writer may progress or the service remains FAILED_CLOSED. A stale writer must never be able to alter the journal.

### 23.1.7 Takeover barrier — ordering witness revocation and storage fencing

Witness lease expiry alone does not instantly fence a process that already holds a local writer handle. Takeover therefore uses an explicit two-stage barrier:

1. **Prepare epoch:** The witness atomically expires/revokes the old attempt's right to renew and issues a unique candidate fencing_epoch to the new attempt in a PENDING_FENCE state. The old epoch is no longer renewable. The new attempt is not yet authorized to write.
2. **Install fence:** The new coordinator presents the authenticated candidate epoch to the qualified journal-writer boundary. The writer atomically serializes this operation against all append operations, durably advances its accepted epoch, and thereafter rejects every lower epoch. Any old-epoch append already linearized before the fence installation may have completed; no old-epoch append may linearize after it.
3. **Confirm takeover:** The coordinator obtains authenticated durable readback proving the writer's accepted epoch and journal head/offset. It then completes the witness compare-and-append transition from PENDING_FENCE to ACTIVE for the new attempt, recording the fence receipt and observed journal state.
4. **Begin continuation:** Only after both storage fence installation and witness ACTIVE confirmation may the new attempt append RESTORE_RESUMED/RESTORE_STARTED and write the exact remaining suffix. It MUST re-read and re-verify the local journal after the fence barrier because the old attempt may have completed an exact append immediately before fencing.
5. **Ambiguous outcome:** If the fence installation or witness activation response is lost, the new coordinator performs authenticated readback using the same candidate epoch and idempotency key. It MUST NOT issue another epoch or write until the outcome is resolved. If the writer's accepted epoch cannot be proven, remain FAILED_CLOSED.

The old process may finish only operations that the writer linearized before the fence installation. It cannot write after the barrier, even if it resumes with an old lease or token. The new process cannot write before the barrier and witness activation complete. This establishes a non-overlapping handoff rather than assuming that a witness event alone fences a separate filesystem.

The journal-writer boundary MUST persist the highest accepted fencing_epoch in rollback-resistant state appropriate to the qualified deployment. On restart or failover it MUST recover that epoch before accepting any append. If the epoch store is missing, stale, rolled back or inconsistent with witness state, the writer rejects all writes and the service remains FAILED_CLOSED. Provider/writer disaster recovery must preserve the epoch high-water mark as well as the journal stream head.


### 23.2 AR-11 — one immutable journal identity and one sequence namespace per stream

A stream has exactly one immutable journal_id. That identity is established by the authenticated stream enrollment record, not supplied as a free namespace by an append caller.

Normative rules:
1. The unique reservation key MUST be `(stream_id, sequence)`. A reservation ID is also unique within stream_id.
2. Every reservation request and stored reservation MUST contain a journal_id exactly equal, byte-for-byte after canonical decoding, to the journal_id in the authenticated immutable enrollment record for that stream.
3. The witness MUST reject a request with any other journal_id before allocating or consuming a sequence. It MUST NOT create a second sequence namespace within the same stream.
4. Compare-and-append operates against the single stream head and enrolled journal identity. Caller-supplied journal_id is a checked binding, never a partition key or routing selector.
5. Every event, frame, reservation and checkpoint in the stream MUST bind the same enrolled journal_id. An alias resolves to the same stream and journal identity; it cannot create another head.
6. Inventory or journal identity change is not an in-place edit. It requires a separately authenticated stream migration with a cutover record binding old stream ID/head/hash, new stream ID/journal ID/genesis checkpoint, inventory version, anti-rollback anchor and authorized migration identity.
7. The old stream MUST be placed into a durable non-writable terminal/cutover state before the new stream accepts reservations. There may be no overlapping writable streams for the same enrolled inventory.
8. Migration cannot be initiated from local journal state alone. Missing old witness history, ambiguous old head or unavailable migration authority means FAILED_CLOSED.
9. Provider disaster recovery and aliases preserve the one stream_id, one journal_id and one monotonic head. A stale replica cannot accept writes or create a replacement journal namespace.

### 23.3 AR-10 / AR-11 acceptance evidence

After separate implementation authorization, add mandatory evidence:
- lease expiry and takeover use witness-authoritative time/generation, not caller time;
- takeover atomically supersedes old attempt and issues a higher epoch;
- stale epoch is rejected at the actual storage-write boundary, including a paused process that resumes after takeover;
- token check/write race is impossible by construction and demonstrated under concurrency;
- lost lease-renewal response is resolved by authenticated readback and never causes speculative writes;
- Profile A or B is explicitly selected and qualified; unsupported multi-host failover is disabled under Profile B;
- journal gateway restart preserves the highest accepted epoch and rejects old epochs;
- same stream/same sequence/different journal_id is rejected;
- reservation uniqueness is enforced on (stream_id, sequence);
- every event/frame/checkpoint must match the enrolled journal_id;
- attempted second stream or overlapping migration is rejected;
- migration cutover is atomic from the perspective of reservation admission and preserves old-head continuity.

These are mandatory future acceptance criteria, not executed tests. No finding closes by specification text alone.

### 23.4 Remaining blockers and verdict

AR-10 and AR-11 are addressed at the specification-design level only. The target storage fencing profile, witness lease/epoch semantics, provider identity and linearizability, B-17 trust/key custody, anti-rollback, disaster recovery, filesystem durability and dynamic crash/concurrency/failover evidence remain unqualified.

AR-01 remains OPEN / CRITICAL. AR-06 remains OPEN / HIGH. B-17, B-18 and G1 remain BLOCKED. Operating mode remains SHADOW_SIM ONLY. Implementation readiness remains NOT READY.

No source implementation, tests/code changes, schema migration, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or changes to PR #1 / PR #3 are authorized by this amendment.


---

## 24. Normative v1.5 amendment — fenced-attempt event model and restart reconciliation

**Precedence:** This section completes the event/state/idempotency rules for the v1.4 fencing design in §23.1. It does not change the selected two-stage takeover barrier, deployment profiles, stream identity, sequence namespace, D1–D5, or OD-01–OD-08. If a general restoration-event rule in §22.3 conflicts with this section for attempt/fencing events, this section controls. This remains a documentation-only architecture specification.

### 24.1 Canonical event envelope

Every attempt/fencing event MUST be an immutable witness event with this canonical envelope:

| Field | Requirement |
|---|---|
| `event_schema_version` | Explicit version; unknown versions rejected |
| `stream_id`, `journal_id` | Exact immutable enrolled identities |
| `reservation_id`, `sequence` | Exact unresolved reservation and its sequence |
| `attempt_id` | Attempt to which the event applies |
| `prior_attempt_id` | Required for supersession/takeover; otherwise explicit null |
| `fencing_epoch` | Current or candidate epoch as defined by event type |
| `event_type` | One of the event types in §24.2 |
| `event_idempotency_key` | Deterministic key defined in §24.3 |
| `canonical_payload_digest` | Digest of the complete canonical event payload |
| `expected_witness_head` | Compare-and-append predecessor |
| `witness_generation`, `witness_time` | Witness-assigned monotonic generation and authoritative time |
| `coordinator_identity` | Authenticated enrolled coordinator identity |
| `writer_identity` | Required for writer/fence events; otherwise explicit null |
| `previous_event_hash` | Hash of the preceding event in the one immutable stream |
| `key_id`, `event_authentication` | Authenticated event envelope under the qualified witness trust model |

All fields, null encodings, integer encodings, string normalization, digest algorithm, domain separators and signature input MUST be frozen in a versioned canonical encoding before implementation. No caller-supplied timestamp or generation is authoritative. Missing, unknown, duplicate, non-canonical or contradictory fields fail closed.

### 24.2 Normative event types and payloads

The following events are append-only. Each event MUST bind the complete envelope in §24.1 and the event-specific fields below.

1. **ATTEMPT_ACQUIRED**
   - Binds a newly unique `attempt_id`, its initial fencing epoch, lease duration/expiry as assigned by the witness, and the reservation's exact frame digest/length and current observed journal head/offset.
   - Also binds the authenticated enrolled writer identity, its freshly read durable accepted fencing epoch, durable epoch-record identity/version, and the exact journal head/offset read from that writer. The accepted epoch MUST equal the epoch assigned to this attempt; the writer MUST prove that this epoch is already enforced at the append boundary before the witness admits the attempt.
   - The initial writer epoch and writer identity MUST be established by the authenticated stream/writer enrollment procedure. If the writer cannot prove its durable epoch high-water mark or its journal identity/head, acquisition fails closed; a coordinator assertion or local lock is insufficient.
   - The witness compare-and-append of ATTEMPT_ACQUIRED is the atomic transition from ABSENT to ACTIVE for this attempt. It grants no write authority beyond the exact writer identity and epoch proven in the event. A lost response is resolved by readback of the same event key and exact payload.
   - Legal only when the reservation is unresolved and no other attempt/candidate is active.
   - A retry returns the original acquisition result; it does not create a second attempt or extend the lease.

2. **LEASE_RENEWED**
   - Binds the same attempt and epoch, prior lease generation, new witness-assigned lease generation/expiry, and the expected witness head.
   - Legal only for the currently ACTIVE attempt before expiry and before any FENCE_PREPARED event.
   - Renewal is compare-and-append. A lost response is resolved by readback of the same deterministic event key; the caller MUST NOT submit a new renewal with altered payload.

3. **LEASE_EXPIRED**
   - Is a witness-authored immutable event or a witness-authenticated immutable expiry observation, not a caller assertion.
   - Binds the last lease generation/expiry, witness time/generation proving expiry, attempt ID and epoch.
   - Expiry alone does not authorize a replacement writer or permit a storage write. It only permits the witness to begin the §23.1.7 fencing barrier.

4. **FENCE_PREPARED** (the normative event for PENDING_FENCE / supersession)
   - Atomically supersedes the prior attempt and creates exactly one candidate attempt/epoch.
   - Binds prior attempt ID/epoch, candidate attempt ID/epoch, the expiry or authenticated operator-takeover basis, reservation/frame binding, last known witness head, and the unique candidate-fence operation ID.
   - The old attempt cannot renew after this event. The candidate attempt is PENDING_FENCE and MUST NOT write.
   - There may be only one unresolved candidate fence for the reservation/stream. A new candidate epoch is prohibited until the existing candidate is resolved by activation or a separately authenticated safe abort under §24.6.

5. **FENCE_INSTALLED**
   - Records the authenticated writer's durable fence receipt after the writer has atomically installed the candidate epoch at the actual append boundary.
   - MUST bind: writer identity; stream ID; enrolled journal ID; reservation ID; sequence; prior attempt ID/epoch; candidate attempt ID/epoch; candidate-fence operation ID; writer's previous accepted epoch; newly accepted epoch; observed journal head hash/sequence and byte offset; journal file/storage identity; durable epoch-record identity/version; fence receipt digest; and writer authentication.
   - The receipt MUST prove that all appends linearized before fence installation are reflected in the observed head/offset and that no lower epoch can linearize afterward.
   - A coordinator assertion or ordinary file readback without the qualified writer's authenticated durable receipt is insufficient.

6. **ATTEMPT_ACTIVATED**
   - Is a witness compare-and-append transition from PENDING_FENCE to ACTIVE.
   - Binds the exact FENCE_PREPARED event hash, exact FENCE_INSTALLED event hash and receipt digest, candidate attempt/epoch, writer identity, observed head/offset, and the witness head on which activation is based.
   - Legal only for the exact candidate tuple prepared by the currently unresolved FENCE_PREPARED event. No substitution of attempt, epoch, writer, reservation, journal, stream or observed head is permitted.
   - Only after this event is durably confirmed may the candidate coordinator continue restoration, and it MUST re-read/re-verify the local journal after the fence barrier before writing.

7. **FENCE_BLOCKED**
   - Records an immutable fail-closed reason when proof is insufficient or state conflicts.
   - Does not release the reservation, reactivate the prior attempt, authorize candidate writes, or permit a new epoch.

8. **FENCE_ABORTED**
   - Is permitted only if the witness and qualified writer jointly prove that the candidate epoch was never installed, no write under that candidate epoch occurred, and the old epoch remains the writer's accepted epoch.
   - Binds authenticated writer readback, witness state, candidate operation ID and reason.
   - It MUST NOT be used after candidate epoch installation or whenever installation outcome is ambiguous. Following a valid abort, the old attempt is not automatically reactivated; any later attempt requires a fresh acquisition and a new reviewed transition after the prior candidate is terminally resolved.

No generic status update, mutable attempt row, caller timestamp, or local database flag substitutes for these immutable events.

### 24.3 Deterministic idempotency and uniqueness

The event idempotency key MUST be deterministic and domain-separated over:

`(canonical_payload_version, stream_id, reservation_id, attempt_id, fencing_epoch, event_type, transition_operation_id)`.

For events that supersede or fence another attempt, the canonical payload MUST additionally bind `prior_attempt_id` and `prior_fencing_epoch`. The transition operation ID is created once for the logical transition and is retained across retries.

Normative constraints:

1. `(stream_id, event_idempotency_key)` is unique across the complete witness stream.
2. `(stream_id, reservation_id, candidate_fencing_epoch)` is unique for FENCE_PREPARED.
3. At most one unresolved FENCE_PREPARED candidate exists for a reservation/stream.
4. `(stream_id, reservation_id, attempt_id, fencing_epoch, event_type)` has at most one canonical event, except where a separately versioned event explicitly defines a monotonically increasing lease generation.
5. Same key plus byte-identical canonical payload returns the original event and original result.
6. Same key plus any different payload, digest, predecessor head or event type is a security conflict and MUST fail closed.
7. A timeout or lost response is not permission to mint a new transition operation ID, event key, attempt ID or candidate epoch. The caller MUST perform authenticated readback using the original key and exact payload.
8. If readback is unavailable or cannot prove whether the event committed, the state remains unresolved and FAILED_CLOSED. No speculative retry with a new key is allowed.
9. The witness MUST enforce uniqueness and transition legality atomically at its authoritative append boundary; client-side checks are insufficient.

### 24.4 Legal attempt/fencing state machine

The only legal state progression is:

```text
ABSENT
  -> ATTEMPT_ACQUIRED(A, E; writer durably enforces E)
  -> ACTIVE(attempt A, epoch E)
  -> LEASE_RENEWED*(A, E)
  -> EXPIRED(A, E)
  -> PENDING_FENCE(prior A/E, candidate B/E+1)
  -> FENCE_INSTALLED(B/E+1, authenticated writer receipt)
  -> ATTEMPT_ACTIVATED(B/E+1, exact witness compare-and-append)
  -> ACTIVE(B, E+1)
```

A valid FENCE_ABORTED may resolve PENDING_FENCE only under §24.2(8); it does not itself restore ACTIVE authority to the prior attempt. FENCE_BLOCKED is terminal for automated progress and leaves the reservation unresolved. A later attempt after a safe abort requires a new acquisition transition and must not reuse the aborted candidate epoch.

Additional invariants:

- Epochs are strictly increasing within the one enrolled stream and writer identity domain; no epoch reuse or wraparound is permitted.
- An attempt has exactly one epoch. A candidate attempt cannot be ACTIVE before its exact fence receipt is durably installed and ATTEMPT_ACTIVATED is durably committed by the witness.
- The prior attempt is superseded at FENCE_PREPARED and can never be renewed or reactivated.
- The writer's accepted epoch is authoritative at the append boundary. The witness's logical state alone does not authorize a write.
- The witness's ACTIVE state alone does not prove the writer is correctly fenced; the exact authenticated FENCE_INSTALLED receipt is a required predecessor.
- A reservation cannot be released and no later sequence can be reserved until restoration, publication, manifest/anchor verification and Tx2 finalization meet the existing §22.5 release gate.
- Any illegal transition, duplicate candidate, forked witness head, epoch rollback, missing receipt or identity mismatch produces FAILED_CLOSED.

### 24.5 Mandatory startup reconciliation matrix

Before any append is accepted after restart, the coordinator MUST obtain authenticated, fresh readbacks from both the witness and the qualified journal writer. It MUST compare the exact stream, journal, reservation, attempt, epoch, writer identity, journal head and offset. The following matrix is normative:

| Witness state | Writer state | Required action |
|---|---|---|
| PENDING_FENCE for candidate B/E+1; no FENCE_INSTALLED event | Writer still accepts E; authenticated readback proves E+1 was never installed and no candidate write occurred | Re-submit the same fence-install operation for B/E+1 using the same operation ID and payload. Do not create a new epoch. |
| PENDING_FENCE for candidate B/E+1; no FENCE_INSTALLED event | Writer reports E+1 installed or installation outcome is uncertain | Do not write or issue another epoch. Obtain the writer's durable authenticated fence receipt and append/read back the exact FENCE_INSTALLED event using the original event key. If receipt cannot be obtained or verified, FAILED_CLOSED. |
| PENDING_FENCE for candidate B/E+1; valid FENCE_INSTALLED event exists | Writer durably accepts E+1 and receipt exactly matches stream/journal/reservation/attempt/epoch/head/offset | Append or read back ATTEMPT_ACTIVATED for that exact candidate using its original deterministic key. Only after authenticated confirmation may B continue, following a fresh journal read/verification. |
| ACTIVE for candidate B/E+1; valid FENCE_INSTALLED event exists | Writer durably accepts E+1 and exact receipt/head/offset agree | Resume only as B/E+1 after fresh local journal and reservation proof. Existing reservation/sequence is retained. |
| ACTIVE for B/E+1 | Writer accepts E, accepts an epoch greater than E+1, has missing/rolled-back epoch state, or receipt/head/offset differs | FAILED_CLOSED; no append, no automatic epoch repair, no fallback to E. |
| PENDING_FENCE for B/E+1 | Writer reports an unrelated epoch, different writer identity, different journal identity, missing durable epoch record, rollback, fork or conflicting head/offset | FAILED_CLOSED; preserve evidence; no new candidate. |
| No unresolved witness candidate | Writer epoch is ahead of witness state, witness history is missing, or writer cannot authenticate its current high-water mark | FAILED_CLOSED; no automatic witness reconstruction from local journal bytes. |
| FENCE_ABORTED for candidate B/E+1 | Writer proves old epoch E remains installed and candidate was never installed; witness confirms terminal abort | Candidate B remains permanently unusable. A new attempt requires a fresh acquisition and strictly higher epoch; prior A is not reactivated. |

A row may be followed only when every stated identity and proof predicate is satisfied. Partial matches are mismatches. The coordinator MUST NOT infer “writer old epoch” from a missing response; it requires authenticated writer readback. A writer that cannot provide a durable monotonic epoch proof is unavailable and the service remains FAILED_CLOSED.

### 24.6 Safe abort, blocked state and operator recovery

- FENCE_ABORTED is allowed only on affirmative, authenticated proof from the writer that candidate epoch installation did not occur, the accepted epoch remains exactly the prior epoch, and no candidate-epoch append was accepted. Absence of a FENCE_INSTALLED witness event is not proof.
- If candidate installation may have occurred, or the writer is unreachable, do not abort. Keep PENDING_FENCE unresolved and FAILED_CLOSED until the exact receipt/state can be recovered or an independently authenticated operator recovery procedure resolves it.
- FENCE_BLOCKED is append-only and preserves the conflicting evidence. It never releases the one-outstanding-reservation gate.
- Operator recovery authority, identity, dual-control requirements, evidence preservation, and any manual storage-fencing procedure remain unqualified B-17/B-18 prerequisites. This section grants no operator authority.
- No local edit, truncation, epoch reset, journal replacement, witness re-enrollment or new stream is permitted as a shortcut around an unresolved fence candidate.

### 24.7 AR-12 closure criteria and remaining status

AR-12 is addressed at the specification-design level only when an adversarial reviewer confirms that the event schema, deterministic idempotency, legal transitions and restart matrix are internally consistent with §§22–23. It is not closed by this text alone. Implementation closure would additionally require separately authorized provider/writer integration and dynamic crash, lost-response, stale-process, epoch rollback, concurrency and failover evidence.

AR-01 remains OPEN / CRITICAL. AR-06 remains OPEN / HIGH. B-17, B-18 and G1 remain BLOCKED. Operating mode remains SHADOW_SIM ONLY. Implementation readiness remains NOT READY. No source implementation, tests/code changes, schema migration, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or changes to PR #1 / PR #3 are authorized.


---

## 25. Normative v1.6 amendment — strict broker-origin evidence policy and independent closure gates

**Precedence and scope:** This section records the owner-approved strict broker-origin evidence policy and separates the evidence required to close B-17, AR-01 and AR-06. It does not relax any earlier control, authorize implementation, or treat one trust domain as a substitute for another. The companion owner decision is `B17_STRICT_BROKER_ORIGIN_EVIDENCE_OWNER_DECISION.md`.

### 25.1 Owner-approved broker-origin policy (B-17)

For every future automated risk approval, capital-protection decision, daily-state transition, exposure decision or automated release of a dispatched-intent reservation, all material broker/account state MUST be supported by **Class A — broker-cryptographically-authenticated evidence**.

Class A requires a broker-controlled signing authority, or an independently reviewed equivalent whose source authority and trust root are demonstrably outside the local APEX host/terminal/collector trust domain. The signed payload MUST bind broker/company, server/environment, account identity and relevant account mode/currency; canonical versioned fields; freshness/time; monotonic sequence/epoch; and query completeness/capture semantics.

The following do not satisfy Class A:
- local HMAC, local signatures, local hash chains or local database integrity records;
- TLS or authenticated transport without a broker-origin authenticated payload and defined signed-field semantics;
- MT5 terminal-reported values, authenticated local IPC, collector process identity or local hardware attestation alone;
- remote collection or attestation whose only source is the same local terminal;
- caller-provided timestamps, sequence values, completeness flags, references or absence assertions.

Class B trusted-local-process observations may be considered only for separately authorized shadow diagnostics. Class C local integrity and Class D caller/synthetic data remain local-integrity and synthetic classes respectively. No combination or relabelling of B/C/D upgrades them to Class A.

A valid signature authenticates the signed statement to the enrolled key; it does not establish objective economic correctness. Field semantics, valuation, fees, conversions, history coverage and completeness require separate review.

Until Class A protocol evidence and independent validation exist, no automated approval may rely on broker/account state. Unknown, stale, partial, contradictory, unverifiable or unavailable evidence means UNKNOWN/REJECTED; relevant locks and dispatched reservations remain unresolved. This policy does not claim that XM currently supplies a signed snapshot or any particular interface.

### 25.2 B-17 closure evidence — broker source trust

B-17 remains BLOCKED until all of the following are supplied and independently reviewed:

1. Authoritative broker/vendor protocol documentation and a demonstrated source interface; no inferred XM capability.
2. Broker-controlled trust-root provenance and identity binding, enrollment ceremony, key ownership, rotation, expiry, revocation and compromise response.
3. Frozen canonical signed-payload format, exact field coverage, signature algorithms, domain separation, version handling and immutable raw-payload retention.
4. Signed broker/server/account identity, account mode/currency, source time, freshness, sequence/epoch and anti-replay semantics.
5. Documented query scope, pagination/cursors, partial/error states, stable capture window, history retention, late corrections and authoritative completeness/absence semantics.
6. Economic definitions and conformance evidence for equity, balance, floating P&L, costs, conversion, trading date, day-start denominator and instrument contract/tick metadata.
7. Representative positive and negative signed samples, altered-field/signature failures, wrong-account/server, stale/future, duplicate/replay, sequence rollback, key rotation/revocation and incomplete-page cases.
8. Independent cryptographic and semantic review against the exact protocol/version and retained evidence package.

Local HMAC or terminal/collector attestation may continue to protect local records, but MUST be labelled as such and MUST NOT satisfy B-17. If the broker does not provide an acceptable Class A protocol, the requirement is not waived: automated risk approval remains blocked.

### 25.3 AR-01 closure evidence — independent journal append witness

AR-01 is distinct from B-17. The B-18 witness is responsible for journal sequence/frame reservation, stream-head serialization and anti-rollback. It is not a broker-origin authenticator, SQLite Tx1 commit oracle, or authority for economic truth.

AR-01 remains OPEN / CRITICAL until the exact provider and storage profile are qualified with evidence for:

1. Witness legal identity, ownership, administrative control and separation from the APEX host, local terminal, journal writer and ordinary APEX operator.
2. Trust-root provisioning, key custody, enrollment, rotation, revocation, audit access/retention and authenticated client identity.
3. Linearizable compare-and-append, one immutable stream/head, one unresolved reservation, unique sequence and immutable event history across all clients, hosts and failover regions.
4. Monotonic anti-rollback state that cannot be reset or silently restored from a stale backup; independent readback and authenticated provider history.
5. Durable acknowledgement semantics, write/readback behavior, failover fencing, split-brain prevention, disaster recovery and preservation of complete history.
6. Provider crash/lost-response, duplicate request, stale replica, rollback, alias, failover, partition and concurrent reservation evidence.
7. For the selected writer profile, proof that the fencing epoch is enforced atomically at the actual journal append boundary and cannot be bypassed by a stale process or alternate writable path.
8. Independently reproduced acceptance evidence on the exact provider/writer version and supported storage topology.

A local file, SQLite table, local HMAC, per-host lock, local monotonic clock or coordinator assertion is not an independent witness. The witness provider's authority and trust root must be separately assessed from the broker-origin trust root required by B-17.

### 25.4 AR-06 closure evidence — protected business-state hash boundary

AR-06 remains OPEN / HIGH until the logical boundary in §21.7 is converted into a frozen, independently verified implementation contract:

1. An explicit versioned allowlist enumerates every protected business table and every included column. No wildcard or implicit “all tables” rule.
2. Protocol metadata remains excluded from the business-state hash and is checked separately against a versioned expected protocol-schema fingerprint.
3. Canonical serialization defines schema binding, table/row/column order, primary-key ordering, type tags, NULL representation, integer/decimal rules, text encoding/normalization, binary encoding and rejection of unsupported/non-canonical values.
4. The allowlist identifier, hash algorithm/version, business-schema version and canonicalization version are bound into each relevant receipt and journal frame.
5. Additions, removals, renames, type changes, triggers, generated columns, views, indexes and migration behavior are explicitly classified. No automatic allowlist expansion or silent compatibility fallback.
6. Independent golden vectors cover empty tables, NULL, numeric boundaries, Unicode, binary values, row-order changes, schema changes, excluded protocol rows and included business-row mutations.
7. Mutation tests demonstrate that every protected business-state mutation changes the digest and protocol-only metadata changes do not; unsupported schema drift fails closed.
8. Backup/restore and migration tests prove continuity or explicit versioned re-baselining under separately authenticated authority; no current-state self-blessing.

The allowlist and canonicalization are not considered closed merely because a specification table exists. The exact schema, implementation, migration and independent test evidence must be reviewed.

### 25.5 Cross-domain separation and evidence labels

The following authorities MUST remain distinct unless a future independently reviewed design proves otherwise:

| Trust domain | Authority | Must not be treated as |
|---|---|---|
| Broker-origin source | Authenticates broker-origin payloads and source identity/semantics | Journal sequence witness or local database commit oracle |
| B-18 independent witness | Authenticates journal reservation/event sequence and monotonic stream head | Broker-origin source or economic truth authority |
| Journal writer | Enforces fencing epochs and durable journal append semantics | Independent witness or broker authenticator |
| APEX local integrity | Detects local record changes under stated local key/host assumptions | Broker-origin authenticity or independent anti-rollback authority |

No single signature, HMAC, attestation, hash or provider receipt is presumed to prove properties outside its explicitly defined trust domain.

### 25.6 Current status and authorization

- **B-17:** BLOCKED pending Class A broker-origin protocol, trust-root and completeness evidence.
- **AR-01:** OPEN / CRITICAL pending independent witness/provider and writer-profile qualification.
- **AR-06:** OPEN / HIGH pending frozen schema allowlist/canonicalization and independent implementation evidence.
- **AR-12:** Addressed at specification-design level as recorded by the v1.5 adversarial review; implementation evidence remains absent.
- **B-18 / G1:** BLOCKED. Implementation readiness: NOT READY.
- **Operating mode:** SHADOW_SIM ONLY.

This amendment and the companion owner decision are documentation-only. They do NOT authorize source implementation, tests, schema migrations, provider integration, broker/MT5/XM connectivity, terminal/EA/bridge work, deployment, Phase B, Phase 2.3, DEMO, live execution, VPS/SSH/Wine/systemd changes, or changes to PR #1 / PR #3.
