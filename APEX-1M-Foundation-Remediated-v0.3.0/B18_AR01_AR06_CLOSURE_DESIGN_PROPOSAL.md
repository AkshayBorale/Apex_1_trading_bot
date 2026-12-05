# B-18 AR-01 / AR-06 Closure Design Proposal

**Status:** Proposal for architecture-owner decision; not approved, not implementation-ready.  
**Basis:** B-18 specification v1.1 at `9f8a6ae47527e72e684acd72bba25c686f1d9a39`; adversarial review v2 at `2f8fa8eaf4ec2dda1b3df57d2c41ad2041e1a55d`.  
**Scope:** Resolve the whole-frame journal rollback ambiguity (AR-01) and protocol-metadata hash boundary (AR-06).  
**Execution:** Documentation-only analysis. No code, tests, schema migrations, runtime, deployment or safety settings changed.

## 1. Executive recommendation

Adopt an **independent, append-only journal reservation witness** that durably reserves the exact immutable journal frame before the local journal write. The witness must store the complete canonical frame bytes, not only a counter or digest. It must provide rollback-resistant, authenticated, linearizable compare-and-append semantics in a failure domain independent of the journal, manifest, databases and their backups.

Only one global journal reservation may be outstanding at a time. A reservation permanently binds one sequence to one receipt and one exact frame. The local journal append follows the reservation. The next sequence cannot be reserved until the previous frame has been written, fsynced, reread and verified, and the witness has recorded confirmation.

On startup, the witness ledger is authoritative for which sequence/frame reservations have been consumed. If the local journal is an exact verified prefix and one or more complete final frames are wholly absent, recovery may restore the exact byte-for-byte frames from the witness at their already-reserved sequence numbers. It must never assign those sequences to other receipts. Partial final bytes, middle corruption, conflicting frames, witness disagreement or unavailable witness fail closed; no truncation or guessing.

For AR-06, define the protected-state hash as an explicit allowlist of business tables and their business-schema definitions. Explicitly exclude all protocol metadata rows and schema objects—including receipts, authorization-consumption records, terminal lifecycle records and their indexes—from that business hash. Verify these excluded protocol records through their own signatures, constraints, foreign-key/reconciliation checks and schema-integrity checks.

**Important:** the witness is a new trust authority and protocol dependency. It does not close B-17, establish broker-origin authenticity, or authorize implementation. Owner approval is required before integrating this design into the specification.

## 2. AR-01 — Exact failure to prevent

The current v1.1 order permits:

1. Tx1 commits receipt R.
2. A complete frame for R at sequence N is written and fsynced.
3. Before manifest publication/anchor advancement, the journal is rolled back to the exact byte boundary before N.
4. The manifest and existing anti-rollback anchor still identify N-1.
5. Startup sees a valid journal prefix through N-1 and receipt R without a journal entry.
6. The current §9.2 algorithm can allocate N again.

A partial-tail check does not detect this: the entire frame is absent. The manifest anchor also cannot detect it because publication has not advanced.

The protocol needs evidence outside the journal's rollback domain that N was already bound to R and to the exact frame.

## 3. Proposed witness contract

### 3.1 Independence and trust requirements

The witness provider MUST:

- Persist in a failure domain independent of the local SQLite databases, journal file, manifest, host filesystem and their ordinary backups.
- Provide authenticated, linearizable compare-and-append / compare-and-set semantics.
- Maintain a monotonic, non-resettable journal sequence and hash-chain head, with rollback/fork detection.
- Return authenticated readback and durable-commit acknowledgement.
- Enforce idempotency by a stable reservation ID.
- Retain the exact canonical frame bytes (including frame header, payload, digest, signature and version), not merely the sequence number or frame hash.
- Retain immutable reservation and confirmation history; no update/delete of prior records.
- Fail closed on unavailable, reset, stale, forked, malformed or unverifiable state.
- Expose a verifiable provider identity, key lifecycle, audit history and recovery procedure.

A local file, SQLite table, second file on the same disk, caller-supplied HMAC key, or unauthenticated remote counter is not an independent witness.

### 3.2 Reservation record

Each immutable reservation contains at least:

| Field | Requirement |
|---|---|
| `journal_id` | Identity of this journal stream |
| `journal_seq` | Exactly previous witnessed sequence + 1 |
| `reservation_id` | Stable idempotency identifier |
| `receipt_id` | Unique receipt bound to this sequence |
| `db_identity`, `db_role` | Enrolled database identity and role |
| `previous_journal_hash` | Exact witnessed prior tail hash |
| `frame_hash` | Digest of the exact complete frame bytes |
| `frame_bytes` | Exact canonical signed frame bytes, stored losslessly |
| `record_version`, `key_id`, `witness_authentication` | Versioned authenticated witness record |

The witness verifies that the supplied frame decodes canonically and that its sequence, receipt, previous hash and all receipt-bound fields agree with the authenticated Tx1 receipt and current witnessed head before accepting the reservation.

### 3.3 Witness state machine

The witness is append-only. Logical states are derived from immutable events:

```text
HEAD(N-1, HN-1)
  -> RESERVED(N, receipt R, prev HN-1, exact frame F, hash HF)
  -> JOURNAL_CONFIRMED(N, HF)
  -> HEAD(N, HF)
```

The provider may represent HEAD as a derived projection, but the immutable reservation and confirmation events are retained. The reservation itself consumes N permanently; it is never cancelled, reassigned or reused. A failed request after reservation must finish the exact reservation or remain failed closed.

The witness accepts a new reservation only when:
- no prior reservation is unresolved;
- the requested sequence is exactly witnessed head + 1;
- the previous hash equals the witnessed head hash;
- the receipt ID is not already reserved;
- the reservation ID is either new or an exact idempotent retry with byte-identical content.

A retry with the same reservation ID and identical bytes returns the original reservation. Same ID with different bytes, another receipt attempting the reserved sequence, or any head mismatch fails closed.

### 3.4 Serialized append protocol

While holding the existing global rank-4 journal lock:

1. Fully verify the local journal and witness history.
2. Confirm the local journal tail exactly equals the witness-confirmed head. If not, follow §4; do not allocate.
3. Resolve D1 receipt dedup against both journal and witness. Exactly one matching reservation/frame is reused. Conflicts fail closed.
4. Construct and sign the complete canonical frame bytes.
5. Call witness compare-and-append to reserve the next sequence, binding the exact frame bytes, receipt ID and predecessor hash. Wait for authenticated durable acknowledgement/readback.
6. Only after reservation durability is proven, write those exact bytes to the local journal.
7. fsync the journal; reread the complete frame; verify exact byte equality, signature, sequence, previous hash and receipt binding.
8. Append the immutable witness confirmation event for that reservation and verify authenticated readback.
9. Release rank 4. Only then may another reservation be created.

A sequence is reserved before the local append, but only one reservation can be outstanding. Therefore reservation order and eventual physical journal append order are identical. The service never allows a later frame to overtake an unresolved reservation. A crash can delay physical append, but cannot transfer the reserved sequence to a different frame or receipt.

The existing manifest/anti-rollback publication remains downstream. It must be derived from the witness-verified journal head and may not outrun it.

## 4. Startup reconciliation and crash semantics

At startup, before READY:

1. Authenticate the witness provider and obtain a complete, verified witness history/head.
2. Verify the local journal from its trusted genesis/checkpoint.
3. Compare each local frame byte-for-byte with the corresponding witnessed reservation.
4. Require local frames to be a prefix of witness history; no local frame may exist without exactly one matching witness reservation.
5. Require sequence, receipt ID, predecessor hash, frame digest and exact frame bytes to match.

| Observed state | Required action |
|---|---|
| Local journal and witness history match exactly | Continue normal reconciliation |
| Witness has one RESERVED frame; local journal ends exactly at its predecessor boundary | Restore the exact witnessed frame bytes at the reserved sequence, fsync, reread, verify, then confirm witness record |
| Witness has JOURNAL_CONFIRMED frame; local journal ends exactly at its predecessor boundary because the entire frame disappeared | Restore the exact witnessed frame bytes at the same sequence, fsync, reread and verify; preserve evidence of rollback and raise a security/availability event |
| Local journal contains exact complete frame but witness confirmation is absent | Verify exact bytes and receipt binding, then append confirmation idempotently |
| Local journal contains a partial final frame | FAILED_CLOSED; preserve bytes. Do not truncate or overwrite automatically |
| Local journal has a mismatched frame, middle deletion, fork, reordered frame or bytes not matching witness | FAILED_CLOSED; preserve all evidence |
| Witness has a gap, duplicate, rollback, reset, fork or unavailable history | FAILED_CLOSED |
| Local journal contains a frame absent from witness | FAILED_CLOSED; never adopt it based on local signature alone |
| Reservation exists for a receipt but receipt is absent/invalid | FAILED_CLOSED; no substitution or reassignment |
| Manifest/anchor differs from the reconciled witness-backed journal head | Apply the existing §11.3–11.4 fail-closed rule; no automatic anchor advancement or reset |

**Availability trade-off:** exact reconstruction is permitted only when the independently authenticated witness contains the complete immutable frame bytes and the local journal is an exact prefix ending at a frame boundary. It is not a general repair mechanism. Any ambiguity fails closed. The restoration event must be separately recorded in the witness audit history and local security evidence.

### 4.1 Why this distinguishes the two histories

- Crash before reservation: witness remains at N-1; no frame for R is reserved. Recovery may reserve N for R after validating its receipt.
- Crash after reservation but before append: witness already binds N to R and exact frame F. Recovery appends F at N; it cannot allocate N to another receipt.
- Crash after fsync and whole-frame rollback: witness still retains N, R and F. Recovery detects the local journal is behind and restores F at N.
- Crash after local append but before witness confirmation: the exact local frame matches the durable reservation; recovery confirms the same reservation, not a new sequence.

The independent witness is what makes these histories distinguishable. Without its independence and rollback guarantees, the proof does not hold.

## 5. Witness failure and threat limits

The witness introduces a critical trust dependency:

- If the provider can roll back its own ledger, AR-01 remains unresolved.
- If the provider loses the stored frame bytes, exact reconstruction is unavailable and service remains FAILED_CLOSED.
- If provider CAS is not linearizable, two writers could reserve the same sequence or fork the head.
- If the witness shares the same storage/administrative rollback domain as the journal, it is not independent.
- If its signing identity/key is compromised, authenticity and reservation integrity are not established.
- If it is unavailable, no new journal append or READY transition is permitted.
- If the witness is reset or re-enrolled from current local files, that is not recovery; it is a new trust root and remains prohibited absent separate authority.

B-17 must approve provider identity, key custody, enrollment, rotation, revocation, operator authority, audit retention and anti-rollback properties. A provider feature claim is not evidence; qualification must be independently demonstrated.

## 6. D2 compatibility and owner decision

This proposal preserves the intent that `journal_seq` expresses append order, not SQLite commit order. It adds a durable reservation point before the physical local append.

Because a reserved sequence is permanently bound before local bytes are written, the owner must explicitly approve the following interpretation:

> **Proposed D2 clarification:** `journal_seq` is the serialized journal append-order sequence. A sequence becomes irrevocably consumed when the independent witness durably reserves the exact frame under rank 4. The physical journal append must then complete with those exact bytes before another sequence can be reserved. If local append cannot be completed or verified, the service remains FAILED_CLOSED and recovery may only replay the exact reserved frame; it may never cancel, reassign or reuse the sequence.

This is a design change from “allocate immediately before append” in the earlier decision wording. Do not silently treat it as already approved. If the owner rejects this clarification, AR-01 requires another design; the current v1.1 algorithm is not acceptable.

## 7. AR-06 — Protected-state hash boundary

### 7.1 Normative definition

The protected-state hash MUST be computed from a versioned, explicit allowlist of business-state tables and their business-schema definitions. It MUST NOT hash the entire SQLite database schema or every table by default.

Explicitly excluded from the business-state hash:

- Transition receipt rows and receipt table/schema/index/trigger metadata.
- Authorization-consumption rows and their table/schema/index/trigger metadata.
- Tx2 terminal lifecycle rows and their table/schema/index/trigger metadata.
- Any local journal, manifest, witness cache, checkpoint, recovery-progress or security-audit metadata tables/files.
- SQLite WAL/SHM/journal sidecars and other storage-engine transient files.
- Protocol-only indexes and foreign-key support objects.

The allowlist MUST explicitly identify every business table, columns, canonical type encoding, row ordering, NULL/number/string rules and schema version. Only the schema definitions belonging to the allowlisted business tables are included. Adding or updating protocol metadata tables must not alter the business-state hash.

### 7.2 Independent protocol-record verification

Exclusion from the business-state hash does **not** mean protocol metadata is trusted or ignored. Every excluded protocol record must be protected and verified separately:

- Transition receipts: immutable signature over all fields, canonical encoding, unique receipt/operation binding.
- Authorization-consumption records: issuer signature/authorization binding, unique issuer/nonce/database scope, receipt and Tx1 identity binding.
- Tx2 terminal records: lifecycle signature, unique receipt/operation binding, exact receipt/journal/manifest hashes.
- Journal and witness records: authenticated append history, exact frame bytes and predecessor/hash continuity.
- Manifest: signature, generation and independent anchor agreement.
- Protocol schema/constraints: versioned expected schema fingerprint and startup verification of required tables, columns, indexes, unique constraints, foreign keys and triggers. Missing or altered protocol schema fails closed.

No protocol table may be dynamically added to the business-state hash allowlist. A deliberate protocol-schema migration requires an independently approved versioned migration and separate integrity validation.

### 7.3 Required tests after separate implementation authorization

- Insert a receipt, authorization-consumption record and terminal lifecycle record; prove the business-state hash remains unchanged.
- Change each allowlisted business row/column; prove the business-state hash changes.
- Alter/delete/duplicate each excluded protocol record; prove its own signature, uniqueness or reconciliation validation rejects it.
- Alter/drop a protocol table, unique index, foreign key or trigger; prove schema verification fails closed.
- Add an unapproved business table or alter an allowlisted business schema; prove version/schema validation rejects the state rather than silently changing the hash scope.

## 8. Required updates to the next specification revision

If the owner approves the proposed D2 clarification and witness dependency:

1. Add witness trust model and immutable reservation schema.
2. Add the reservation/append/confirm state machine and lock-order details.
3. Replace D1/D2 append algorithm with witness-backed idempotency.
4. Add whole-frame suffix rollback and reservation crash cases to the crash matrix.
5. Define startup replay of exact witnessed bytes; no sequence reuse or arbitrary truncation.
6. Bind manifest generation/tail to the witness-confirmed journal head.
7. Replace vague protected-state hash scope with the explicit business-table allowlist and protocol metadata exclusions above.
8. Add witness availability, rollback, CAS race, provider compromise and data-loss adversarial cases to acceptance criteria.
9. Keep B-17, provider qualification, operator recovery and dynamic validation as explicit blockers.

Do not revise v1.1 as though this proposal were already approved.

## 9. Owner decisions requested

1. **D2 clarification:** approve or reject the definition in §6: sequence consumption occurs at durable independent witness reservation, with one outstanding reservation and exact-byte replay only.
2. **Witness authority:** approve or reject adding an independent append-only witness provider that stores exact canonical frame bytes and offers authenticated monotonic CAS/append/readback.
3. **Recovery policy:** approve or reject exact-byte restoration only when the witness proves the complete missing final suffix and the local journal is an exact prefix; all partial tails/middle corruption remain fail-closed.
4. **AR-06 hash boundary:** approve or reject the explicit business-table allowlist with all protocol metadata rows and schema objects excluded from the business-state hash and independently authenticated.
5. **Nonce scope:** confirm whether nonce uniqueness is per issuer/database or globally single-use. This proposal does not silently add a global issuer ledger.

No source implementation, schema migration, test code, provider integration, deployment, Phase B, Phase 2.3, DEMO or live execution is authorized by this proposal.

## 10. Current status

- AR-01: **OPEN — CRITICAL** until owner-approved witness design is integrated and independently reviewed; dynamic proof remains mandatory.
- AR-06: **OPEN — HIGH** until the explicit hash boundary is approved, specified and later validated.
- AR-02: fail-closed design improved; operator recovery/provider details remain unresolved.
- AR-03: lifecycle schema improved; implementation and key-custody validation remain unresolved.
- AR-04: per-DB nonce semantics specified; owner must confirm global/per-DB scope.
- AR-05: multi-DB READY policy clarified; inventory authority and dynamic validation remain open.
- B-18: **BLOCKED**.
- G1: **BLOCKED**.
- Operating mode: **SHADOW_SIM ONLY**.

This proposal is not an implementation-ready specification and does not grant implementation authorization.
