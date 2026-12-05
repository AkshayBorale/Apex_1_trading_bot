# APEX-1M — B-18 Recovery and Publication Protocol Specification

**Status:** Architecture specification draft v1.0 — owner-direction aligned; independent review required  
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
- **I-08 No silent repair:** ambiguity fails closed; only a proven incomplete final frame receives the narrow tail treatment in §10.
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
5. Mutable consumption/finalization state must not be silently included in an immutable signature. It requires a separately authenticated lifecycle record or an explicitly versioned signed state transition. This is an open schema detail.
6. Journal sequence is not allocated in Tx1.
7. Receipt rows are excluded from protected business-state hash to avoid self-reference; they are independently authenticated.

### 5.2 Journal entry

Required fields: frame/version; global `journal_seq`; `receipt_id`; database identity/role; operation ID/nonce/type/scope; predecessor and successor hashes/sequences; transaction identity; previous journal hash; signing key ID and signature.

Every receipt-bound field must match the committed receipt exactly after canonical decoding. Journal cannot introduce a different operation, identity, transition or authorization.

REV8's `commit_confirmed` concept needs an append-only interpretation. An append-only journal entry must never be edited in place. If a post-verification marker is required, represent it as a separate authenticated event referencing the original entry/receipt, not as mutation of the original frame. This is a proposed clarification for review.

### 5.3 Manifest

Required fields: format/version; active journal ID and genesis/checkpoint; verified journal tail sequence/hash; per-database latest published identity/role/hash/sequence; signing key ID/signature; monotonic generation/checkpoint bound to the independent anti-rollback anchor.

Manifest is a signed projection of verified journal state. It cannot create a receipt or journal entry. Manifest ahead of journal is a fail-closed inconsistency.

### 5.4 Protected-state hash

Hash only the defined protected business-state tables in deterministic schema/table/row/column order. Freeze table allowlist, canonical type encoding, NULL representation, numeric rules, UTF-8 validation, schema binding and hash version. Receipts, journal, manifest and SQLite sidecars are excluded from business-state hash but independently authenticated. Schema/serialization changes require a versioned continuity procedure.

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
ISSUED -> ACCEPTED -> EXECUTING -> COMMITTED -> VERIFIED
       -> JOURNALED -> MANIFEST_PUBLISHED -> CONSUMED -> FINALIZED
```

| State | Durable evidence | Mutation allowed? | Restart action |
|---|---|---:|---|
| ISSUED | Valid authorization | No | Validate and accept if still valid |
| ACCEPTED | Authenticated request/nonce reservation | No | Revalidate durable authorization |
| EXECUTING | Tx1 uncommitted | Only this Tx1 | Rollback; retry only if non-commit proven |
| COMMITTED | Tx1 mutation + receipt committed | No | Verify/publish; never re-execute |
| VERIFIED | Fresh recomputed hash equals receipt | No | Continue journal reconciliation |
| JOURNALED | Exactly one valid journal entry | No | Reuse entry |
| MANIFEST_PUBLISHED | Manifest publishes verified journal tail | No | Verify/republish idempotently |
| CONSUMED | Tx2 lifecycle state committed | No | Verify terminal lifecycle |
| FINALIZED | Durable terminal operation record | No | Return cached terminal result |

Absence of a receipt is not proof of rollback if DB identity, open/read, integrity or rollback validation failed. Uncertain commit outcome fails closed.

### 6.3 Two transaction boundaries

**Tx1:** business mutation + receipt in one SQLite transaction. Commit is the business mutation commit point; rank 3 releases at commit.

**External publication:** fresh read verifies successor; journal append/fsync; manifest atomic replace and directory fsync. These are not atomic with Tx1.

**Tx2:** after rank 4 and rank 5 are released, reacquire rank 3 to mark consumption/finalization. Tx2 never re-executes the business mutation.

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
10. Construct/sign immutable receipt.
11. Insert receipt in Tx1 with unique receipt/operation/nonce constraints.
12. Commit Tx1; release rank 3.
13. Fresh-read verify receipt, authorization and recomputed successor hash.
14. Acquire rank 4; complete journal verification and D1 dedup:
    - exactly one match: verify all immutable bindings and reuse sequence;
    - no match: verify predecessor chain, allocate next sequence and append;
    - duplicate/mismatch/incomplete scan/non-tail corruption: fail closed.
15. For a new entry, write complete frame, fsync, reread and verify; release rank 4.
16. Acquire rank 5; derive manifest from verified journal, write temp, fsync temp, atomic rename, fsync directory, reopen/verify; release rank 5.
17. Reacquire rank 3 only after ranks 4/5 released; Tx2 marks consumed/finalized; commit/release rank 3.
18. Release ranks 2 then 1.
19. Acknowledge operation/receipt IDs, successor hash/sequence and journal sequence.

After Tx1 commit, every restart must complete publication or fail closed. It must never execute the business mutation again.

## 9. Receipt-to-journal reconciliation (D1)

### 9.1 Full verification prerequisite

Before dedup lookup establish trusted genesis/checkpoint; complete framing/canonical decoding; valid signatures/key status; contiguous global sequence; correct previous hash; no duplicate sequence or receipt ID; no missing/altered middle frame; and valid per-DB predecessor/successor continuity.

A scan that cannot establish complete retained history across archives/checkpoints is incomplete and cannot authorize append.

### 9.2 Dedup algorithm

For committed receipt R:
1. Verify R signature, authorization binding, DB identity/role, transaction identity and current protected-state relationship.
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

### 10.3 Torn final frame classification

**A — Complete valid frame:** framing, checksum, canonical decode, signature, sequence and previous hash all pass. It consumes sequence; dedup by receipt ID.

**B — Incomplete final frame:** file ends before declared frame is complete and all preceding bytes form a complete valid chain. Truncate only the incomplete final bytes to the exact prior verified boundary, fsync journal, then reconcile receipt. If valid committed receipt exists, append a complete new frame using next sequence after last complete frame. If no committed receipt exists, do not recreate it. The incomplete frame did not consume a sequence because no complete valid frame existed.

**C — Complete-length invalid frame:** all declared bytes exist but checksum, signature, canonical encoding, sequence or previous hash fails. Do not automatically truncate; fail closed.

**D — Non-tail corruption:** any invalid/missing/reordered middle frame fails closed; never silently repair.

### 10.4 Durability boundary

Append is durably published only after complete write, successful journal fsync, and reread/verification of the complete frame/signature/sequence/chain position. Crash after fsync but before acknowledgement: recover the complete entry and dedup; never append duplicate. Filesystem guarantees require target qualification.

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

### 11.3 Publication algorithm

1. Hold rank 5.
2. Verify active manifest and anti-rollback anchor.
3. Verify complete journal and tail.
4. Verify new receipts and per-DB chains.
5. Derive manifest only from authenticated evidence.
6. Canonically serialize and sign.
7. Write unique temp in same directory/filesystem.
8. fsync temp.
9. Atomic rename over active manifest.
10. fsync containing directory.
11. Reopen/verify active manifest bytes, signature, generation and journal tail.
12. Update/verify independent monotonic anchor under its separately approved protocol.
13. Release rank 5.

Failure means do not mark published or proceed to Tx2. Restart compares active manifest, temp, journal and anchor; never select by mtime.

### 11.4 Rollback

A correctly signed old manifest is still stale if anchor records later generation/tail. Reject rollback. Missing/resettable/malformed/inconsistent anchor fails closed. Signature proves content authenticity, not freshness.

## 12. Startup-only recovery (D5)

### 12.1 Startup sequence

1. Start non-serving.
2. Acquire enforceable singleton before binding/accepting requests.
3. Verify singleton ownership/process identity.
4. Keep listener closed or reject all normal mutations.
5. Enter RECOVERY_RUNNING.
6. Verify trust roots, key status, anti-rollback anchor, DB identities/roles, journal genesis/checkpoint and manifest signature.
7. Recover DBs in canonical identity order.
8. Reconcile receipts, journal and manifest.
9. Verify protected-state hashes, per-DB sequences and global tail.
10. Confirm no pending receipt, duplicate, gap, fork, stale manifest or incomplete marker remains.
11. Persist required recovery completion record.
12. Transition READY and only then accept normal requests.

Any failure -> FAILED_CLOSED. Do not accept mutations, create fresh trust roots, reset counters, initialize replacement manifest or silently repair evidence.

### 12.2 Singleton and rank 6

Singleton must be an OS-enforced interprocess exclusion primitive covering recovery and service lifetime. PID file alone is insufficient. Stale PID cleanup cannot rely only on PID text/process name.

Rank 6 is required for each recovery invocation and follows the explicit phase schedule in §7.3: acquire it last, release it first, and release it before Tx2 reacquires rank 3. It is not relied on to block normal mutations. Singleton and closed request gate enforce startup exclusivity.

### 12.3 Runtime recovery prohibited

No recovery while normal requests are served. Runtime recovery requires a separate quiescence/admission/drain/lock design and separate owner approval. It is not an implicit extension of this specification.

## 13. Crash/restart matrix

All rows are expected behavior, not executed tests.

| # | Crash boundary | Evidence/restart action | Re-execute mutation? |
|---:|---|---|---:|
| 1 | Before request acceptance | Revalidate authorization; accept fresh request if valid | Yes, if no Tx1 commit |
| 2 | After nonce reservation, before Tx1 | Prove no committed receipt; release stale in-memory reservation | Only if no receipt and authorization valid |
| 3 | During Tx1 before commit | SQLite rollback; verify no committed receipt | Yes, if rollback proven |
| 4 | After mutation SQL, before receipt | Tx1 rollback | Yes, if rollback proven |
| 5 | After receipt insert, before commit | Tx1 rollback | Yes, if rollback proven |
| 6 | During Tx1 COMMIT | Fresh DB read; verify receipt/signature/successor; ambiguity fails closed | Only if non-commit proven |
| 7 | After Tx1 commit, before verification | Verify committed receipt and recompute hash | No |
| 8 | During verification | Repeat read-only verification | No |
| 9 | After verification, before journal | Dedup; append only if absent and chain permits | No |
| 10 | After rank 4 acquired, before sequence allocation | Rescan verified tail and dedup | No |
| 11 | After in-memory sequence allocation, before write | Recompute tail; allocate under lock again | No |
| 12 | During prefix write | Classify incomplete tail per §10.3 | No |
| 13 | During payload/checksum/signature write | Complete valid frame consumes seq; incomplete tail narrowly truncated; invalid complete-length fails closed | No |
| 14 | After full write, before fsync | Inspect; complete valid frame consumed, incomplete tail per §10.3 | No |
| 15 | After fsync, before ack | Verify and reuse entry; no duplicate append | No |
| 16 | After journal, before manifest | Rebuild manifest from verified journal | No |
| 17 | During temp manifest write | Verify active manifest/journal; discard incomplete temp only if safe | No |
| 18 | After temp fsync, before rename | Verify candidate and publish deterministically from journal | No |
| 19 | During rename | Verify active path against journal/anchor; republish if old; accept if new and valid | No |
| 20 | After rename, before dir fsync | Verify; if durability uncertain, fail closed or republish from journal | No |
| 21 | After dir fsync, before reread | Reopen/verify manifest | No |
| 22 | After publication, before Tx2 | Execute Tx2 only | No |
| 23 | During Tx2 before commit | Roll back Tx2; verify unconsumed; retry Tx2 | No |
| 24 | During Tx2 commit | Fresh read; consumed -> finalize idempotently; unconsumed -> retry Tx2; mismatch fails | No |
| 25 | After Tx2 commit, before ack | Return cached terminal result | No |
| 26 | During startup recovery | Re-run deterministic reconciliation | No for committed receipt |
| 27 | After checks, before READY | Repeat final invariant check; only then READY | No |
| 28 | After READY, before first request | Accept normal authorized requests | Normal request only |

**Critical:** “No receipt found” alone is not proof of rollback if DB open/read, identity, integrity or rollback validation failed. Re-execution is permitted only when trustworthy evidence proves Tx1 did not commit.

## 14. Concurrency/interleaving matrix

### 14.1 Same database

| Interleaving | Required result |
|---|---|
| A acquires rank 2 before B | B waits; after A, B re-reads predecessor and must match A successor |
| A commits Tx1; B arrives before publication | A retains rank 2 through publication/Tx2; B cannot commit successor first |
| A crashes after Tx1 | Locks release; startup recovery publishes A before READY; B admitted afterward |
| Same nonce used by A and B | Unique nonce/lock allows one; other rejected |
| A retries after lost ack | Return cached result; no second Tx1 |
| Stale predecessor | Reject before mutation |
| State changes between pre-check and Tx1 | Revalidate inside Tx1; abort if changed |

### 14.2 Different databases

| Interleaving | Required result |
|---|---|
| A and B commit Tx1 on separate DBs | Allowed; DB commits independent |
| A and B contend for rank 4 | Global lock serializes append; sequence follows actual append order |
| B appends before A despite A earlier Tx1 | Permitted globally; per-DB order still mandatory |
| A holds rank 4 while B waits | B rescans verified tail after lock acquired |
| One DB has unresolved receipt | Default: whole service remains FAILED_CLOSED; no READY until all required DBs reconcile |
| Multi-DB recovery | Acquire rank-2 locks in canonical identity order |

### 14.3 Replay/duplicate cases

Duplicate receipt ID, same ID/different payload, same operation/different receipt, nonce reused for another operation, journal entry without receipt, mismatched identity/role/predecessor/successor/operation/nonce, or replayed complete frame all fail closed. A finalized retry returns cached result or terminal rejection; it never executes mutation again.

## 15. Failure and operator recovery

### 15.1 Automatic fail-closed conditions
Invalid/unknown/revoked key; invalid signature; malformed record; identity/role mismatch; missing/invalid anti-rollback anchor; journal gap/duplicate/fork/chain break; duplicate receipt ID; receipt/journal mismatch; manifest ahead; per-DB gap/fork; successor hash mismatch; DB advanced beyond pending receipt without unique chain; uncertain Tx1/Tx2 outcome; lock/singleton/gate failure; filesystem durability failure; or any unclassified state.

### 15.2 Operator recovery
Must be a separate authenticated procedure. Preserve originals, hashes and metadata; identify trust anchor; determine last verified journal/manifest/DB state; document proposed repair. Never reset counters, regenerate keys, bless current DB as a new baseline, delete conflicting evidence or rewrite journal merely to make startup pass. No repair command or authority is implemented/authorized here.

## 16. Acceptance criteria for a future authorized implementation

All mandatory; evidence must identify exact reviewed commit.

### 16.1 Static/schema
- [ ] Unique constraints for receipt ID and operation/nonce idempotency.
- [ ] Full immutable receipt authentication and canonical encoding.
- [ ] Mutation and receipt share Tx1.
- [ ] Tx2 is distinct and cannot execute business mutation.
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
Inject process termination and storage failure at every §13 boundary, including every SQLite statement/commit, journal write segment/fsync, manifest temp write/file fsync/rename/directory fsync, Tx2 commit and READY transition. Prove:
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
Test partial prefix/payload/checksum; complete-length bad checksum; invalid signature/unknown/revoked key; middle-frame deletion/alteration/reorder/duplication; sequence gap/duplicate/fork; manifest ahead/behind/same-seq-different-hash; missing manifest/journal; reset anchor; duplicate receipt; receipt/journal mismatch; stale/forked DB chain; path alias/symlink/identity substitution; malformed high-water/rollback; lock timeout/stale PID/singleton contention; fsync/rename failure.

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
10. Sequence reuse after proven incomplete tail is safe.
11. No append acknowledged before reread/verification.
12. Manifest derived only from verified journal and DB chain.
13. Stale signed manifest detected by independent monotonic anchor.
14. Pending receipt reconciled after DB advanced without guessing.
15. Multi-DB partial progress and READY semantics unambiguous.
16. Tx2 idempotent and independent of business mutation.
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

## 19. Open specification questions before implementation

These do not reverse approved D1–D5; they require resolution and independent review:
1. **Receipt lifecycle authentication:** how mutable consumed/finalized state is authenticated without invalidating immutable Tx1 receipt signature.
2. **Journal event model:** approve append-only post-verification/commit-confirmation event representation; no in-place journal rewrite.
3. **Archive/checkpoint semantics:** full-journal dedup and sequence continuity across rotation/checkpoints.
4. **Manifest multi-DB projection:** whether READY requires all enrolled DBs; this draft defaults to whole-service fail-closed.
5. **Anti-rollback anchor:** identify independent provider, enrollment, monotonic update and recovery. If absent, rollback-sensitive startup fails closed.
6. **Tx1 ambiguity:** exact SQLite evidence for ambiguous commit and trustworthy proof of receipt absence before retry.
7. **Filesystem qualification:** supported platform/filesystem and durability validation.
8. **Lock implementation:** ownership, process-death behavior, FD lifetime, path identity and multiprocess semantics.
9. **Service gate:** listener ordering and prevention of alternate request-path bypass.
10. **Retention/key rotation:** archive retention, key retirement/revocation and old-key verification.

No implementation may begin while these remain unresolved unless the owner explicitly approves a final implementation-ready specification. This document does not grant that authorization.

## 20. Verdict and next gate

**Architecture direction:** aligned with owner-approved D1–D5.  
**Protocol completeness:** materially specified, but not accepted; §19 and independent review remain.  
**Implementation readiness:** NOT READY.  
**B-18:** BLOCKED; no finding closed.  
**G1:** BLOCKED.  
**Operating restriction:** SHADOW_SIM ONLY.  
**Not authorized:** implementation, tests/code, schema migration, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes.

**Next gate:** independent adversarial review of this specification, resolution of §19, and explicit owner approval of a final implementation-ready specification. A separate implementation authorization is required afterward.
