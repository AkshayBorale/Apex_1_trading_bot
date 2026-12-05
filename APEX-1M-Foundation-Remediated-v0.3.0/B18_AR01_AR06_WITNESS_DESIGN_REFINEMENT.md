# B-18 — AR-01 / AR-06 Witness Design Refinement

**Status:** Design refinement proposal; owner approval required. Not implementation-ready.  
**Parent proposal:** `B18_AR01_AR06_CLOSURE_DESIGN_PROPOSAL.md`, commit `b86a487b36582659b4c812e61ca083bfa7df92ff`.  
**Base specification:** v1.1, commit `9f8a6ae47527e72e684acd72bba25c686f1d9a39`.  
**Purpose:** Resolve four gaps identified during adversarial analysis: receipt/commit trust boundary, restoration evidence, witness trust/rollback qualification, and lock-order/concurrency semantics.  
**Changes:** Documentation only. No source, tests, schemas, runtime, deployment or safety settings changed.

## 1. Revised conclusion

The independent witness remains a plausible mechanism for distinguishing a never-written frame from a previously durable frame that disappeared at a complete-frame boundary. However, the parent proposal overstated what the witness itself can verify.

The witness can prove that it durably reserved a particular sequence and exact frame bytes, and can retain an append-only record of local append confirmation. **It cannot, merely by validating a receipt signature, independently prove that the corresponding SQLite Tx1 committed.** A signature proves origin/integrity under its key assumptions; it is not a database commit proof.

Accordingly, separate these authorities:

1. **Database/application transaction authority:** establishes whether Tx1 committed and whether the receipt, authorization-consumption record and business successor are present and consistent in the enrolled database.
2. **Witness authority:** establishes the immutable sequence reservation and exact frame bytes, and records append/restore observations. It does not decide business commit validity.
3. **Journal verifier:** proves local journal bytes match the witness reservation history and the authenticated receipt evidence.
4. **Manifest/anchor authority:** publishes only a fully verified journal head under the existing conservative manifest/anchor protocol.

If the enrolled database cannot provide a trustworthy, fresh and identity-bound read proving Tx1 commit, the operation remains unresolved and startup fails closed. The witness must never manufacture or substitute for that proof.

## 2. Receipt and Tx1 commit trust boundary

### 2.1 What the witness verifies

The witness validates only the journal-reservation contract:

- canonical frame encoding and bounded frame size;
- journal identity, requested sequence and witnessed predecessor hash;
- reservation ID idempotency;
- receipt ID and receipt digest as opaque immutable bindings;
- exact frame bytes and frame digest;
- witness caller/service authentication and authorization to append to this journal stream;
- witness monotonic head and no unresolved prior reservation.

The witness may validate a receipt signature if the relevant trust roots and key policy are provisioned, but this is an additional integrity check only. It MUST NOT report “Tx1 committed”, “business operation committed” or “database state authenticated” solely from that signature.

### 2.2 What the application coordinator verifies

Before creating a new reservation, and before replaying/restoring an existing one, the trusted application coordinator MUST:

1. Open the enrolled database using the canonical enrolled identity, not an untrusted caller path.
2. Establish database identity, role, schema version and integrity/readability.
3. Perform a fresh read that proves exactly one matching Tx1 receipt and authorization-consumption record exist.
4. Verify receipt signature, all immutable fields, authorization binding, operation ID, DB identity/role and Tx1 transaction identity.
5. Recompute the protected business-state hash and verify the receipt's predecessor/successor relationship.
6. Verify that no later same-DB transition makes this receipt unreconcilable; reconstruct the complete per-DB chain where required.
7. Fail closed on missing, duplicate, malformed, stale, rolled-back, unreadable or ambiguous database evidence.

A missing receipt is not proof of Tx1 rollback if database identity, open/read, integrity or rollback validation is uncertain. Never re-execute or reserve a substitute operation in that state.

### 2.3 Commit proof limitation

The design does not claim an independent cryptographic proof of SQLite commit merely because a receipt was signed. The database/application trust boundary remains a prerequisite requiring B-17 review and implementation evidence. If the architecture requires the witness itself to independently adjudicate Tx1 commit without trusting the application coordinator or database process, this proposal does not satisfy that requirement; a separately designed commit-attestation authority would be needed and would introduce another distributed atomicity/trust problem.

The witness is a durable sequence/frame witness, not a transaction coordinator and not a broker-origin authenticator.

## 3. Append-only witness event model

Replace the ambiguous state transition in parent proposal §3.3 with the following immutable event log. The current head and reservation status are derived projections; they are never edited in place.

| Event | Meaning |
|---|---|
| `RESERVATION_ACCEPTED` | Exact frame and sequence durably bound to receipt ID and predecessor |
| `LOCAL_APPEND_CONFIRMED` | Coordinator reports that exact bytes were written, fsynced, reread and verified |
| `RESTORE_DETECTED` | Startup reconciliation proves a previously confirmed frame is wholly absent from an otherwise exact local prefix |
| `RESTORE_STARTED` | Recovery invocation has been authorized to replay the exact already-reserved frame |
| `RESTORE_COMPLETED` | Exact frame bytes have been restored, fsynced, reread and verified |
| `RESERVATION_REJECTED` | Optional immutable audit event for a rejected attempt; it consumes no sequence |

Events bind journal ID, sequence, reservation ID, receipt ID/digest, predecessor hash, frame digest, event time from provider, provider generation, recovery invocation ID where applicable, caller identity, event reason and provider authentication.

A reservation permanently consumes its sequence. No event cancels, deletes, reassigns or reuses it. A rejected request does not consume a sequence.

### 3.1 Valid event progression

Normal path:

```text
RESERVATION_ACCEPTED
  -> LOCAL_APPEND_CONFIRMED
```

Crash before local append:

```text
RESERVATION_ACCEPTED
  -> (restart verifies committed receipt and exact DB chain)
  -> exact frame replay
  -> LOCAL_APPEND_CONFIRMED
```

Previously confirmed frame later disappears at a complete-frame boundary:

```text
RESERVATION_ACCEPTED
  -> LOCAL_APPEND_CONFIRMED
  -> RESTORE_DETECTED
  -> RESTORE_STARTED
  -> exact frame replay
  -> RESTORE_COMPLETED
```

The original `LOCAL_APPEND_CONFIRMED` event remains immutable. Restoration is never represented by rewriting or reusing it. Repeated recovery is idempotent: if the exact bytes are already restored, verify them and complete/return the existing restoration outcome without appending a duplicate frame or duplicate terminal event.

### 3.2 Restoration authorization and audit

A restoration event is permitted only if all conditions hold:

- Witness history is authenticated and complete.
- The local journal is an exact byte-for-byte prefix of the witness reservation history.
- The missing data is a contiguous final suffix, not a middle gap or fork.
- The enrolled DB currently contains the exact committed receipt and authorization-consumption record for each missing reservation.
- Each receipt's signature, DB identity, predecessor/successor chain and protected-state hash verify.
- No conflicting manifest/anchor or witness history is present.
- A unique recovery invocation ID is durably recorded.
- The provider supports append-only restoration events and idempotent retry.

If any condition fails, remain FAILED_CLOSED and preserve all evidence. The recovery coordinator must not invent receipt evidence, create a new sequence, change frame bytes or reset the witness.

## 4. Refined crash/recovery matrix

| Crash or observed condition | Required recovery |
|---|---|
| Tx1 did not commit; no reservation exists | Only retry after trusted DB evidence proves non-commit and authorization remains valid |
| Tx1 committed; no reservation exists | Verify committed receipt/DB chain, then reserve next sequence |
| Reservation accepted; local append not started | Re-verify committed receipt/DB chain; replay exact witnessed bytes |
| Partial local frame after reservation | Preserve bytes and fail closed. Do not truncate/overwrite automatically; separate recovery procedure required |
| Complete local frame matches reservation; confirmation event absent | Verify DB receipt/chain and exact frame; append confirmation idempotently |
| Confirmation exists; entire final frame absent; journal is exact prefix | Append RESTORE_DETECTED, RESTORE_STARTED, replay exact bytes, fsync/reread, append RESTORE_COMPLETED |
| Confirmation exists; frame absent and DB receipt absent | Fail closed. Do not restore an orphan frame and do not infer Tx1 commit |
| Confirmation exists; frame absent and DB cannot be trusted/read | Fail closed; no restore |
| Local frame differs from witness bytes | Fail closed; preserve both evidence sets |
| Missing frame is not a contiguous final suffix | Fail closed |
| Witness unavailable, rolled back, forked or incomplete | Fail closed; no new append or READY |
| Witness has reservation absent from local journal and receipt conflicts | Fail closed |
| Manifest/anchor disagreement | Existing §11.3–11.4 conservative operator-recovery rule; no automatic anchor advancement/reset |

A successfully restored journal may be ahead of the old manifest. The existing manifest reconciliation rule may rebuild/publish only after complete witness, journal, receipt and per-DB chain verification. The independent manifest anchor remains subject to its existing compare-and-set and fail-closed crash rules.

### 4.1 Meaning and limits of append confirmation

\`LOCAL_APPEND_CONFIRMED\` is an authenticated, immutable **coordinator attestation** that the trusted writer reports it completed the local write, fsync, reread and byte-for-byte verification. The witness provider does not directly observe the journal filesystem and MUST NOT describe this event as independent proof that the local frame was durable. Its evidentiary value depends on the coordinator identity, process integrity, key custody and audit trail, all of which remain subject to B-17 review.

This limitation does not weaken the sequence-binding property: the exact frame was already durably reserved before the local append. Whether the process crashed before writing, after writing, or after a previously confirmed frame was later lost, recovery can only replay the same reserved bytes after independently re-verifying the committed Tx1 receipt and DB chain. The event distinction is useful for incident history, not for authorizing a different recovery result.

If the coordinator cannot be trusted to attest honestly, the confirmation event cannot be relied upon to prove a prior local append. Recovery still MUST compare actual local bytes with the witness and MUST fail closed on any state outside the explicitly permitted exact-prefix/suffix-replay cases.

## 5. Witness independence and rollback-resistance qualification

“Independent failure domain” must be demonstrated, not treated as a vendor label. Before implementation approval, the provider design must identify and evidence:

### 5.1 Administrative independence
- Separate administrative principals and access controls from the APEX host, database operator and journal-storage administrator.
- No shared privileged credential capable of rolling back both journal and witness.
- Separation of duties for provider configuration, key administration, restore operations and audit review.
- Immutable audit access for an independent reviewer.

### 5.2 Storage and disaster-recovery independence
- Durable storage outside the journal/database host and its ordinary backup/restore domain.
- Backup retention that cannot silently replace the current witness head with an older snapshot.
- Region/account/tenant failure assumptions and disaster-recovery procedure.
- Provider-side anti-rollback generation and fork detection across restore/failover.
- Exact-frame retention and export/retrieval availability for the full required journal retention period.

### 5.3 Cryptographic and protocol properties
- Provider identity authentication and mutually authenticated transport.
- Authenticated event records with defined canonical encoding and key IDs.
- Key generation, custody, rotation, revocation and historical verification.
- Linearizable compare-and-append semantics across concurrent clients and failover.
- Strong idempotency for retries after lost responses.
- Authenticated readback of the entire relevant history, not merely a caller-selected latest counter.
- Independent verification of monotonic generation and hash-chain continuity.
- Bounded request/response size and denial-of-service controls.

### 5.4 Qualification evidence
A provider's documentation or feature claim is insufficient. Qualification must include independently reproducible tests for:
- concurrent compare-and-append races;
- duplicate request and lost-response retry;
- provider process/node failover;
- stale backup restore and attempted rollback;
- history truncation, fork and reset attempts;
- key rotation/revocation and historical record verification;
- exact frame-byte retrieval after disaster recovery;
- unavailable/partitioned provider behavior;
- administrative compromise boundary and audit retention.

If provider independence or rollback resistance cannot be proven, AR-01 remains OPEN / CRITICAL. The protocol must not fall back to a local counter, local database or local file.

## 6. Lock hierarchy and concurrency refinement

The parent specification defines rank 1 nonce, rank 2 DB coordination, rank 3 SQLite transaction, rank 4 global journal, rank 5 manifest and rank 6 recovery invocation locks.

The witness adds no new ranked lock. Its compare-and-append call is performed while rank 4 is held. This preserves a single serialization point for all journal streams governed by that rank-4 lock.

### 6.1 Normal operation

1. Acquire ranks 1 and 2.
2. Execute Tx1 under rank 3; commit and release rank 3.
3. Fresh-read and verify committed receipt, authorization-consumption record and DB successor while rank 2 remains held.
4. Acquire rank 4.
5. Verify complete local journal and witness history; deduplicate receipt.
6. Construct exact canonical frame.
7. Call witness reservation API with a bounded deadline and stable idempotency key; wait for authenticated durable readback.
8. Append exact bytes locally; fsync, reread and verify.
9. Append witness confirmation event; verify authenticated readback.
10. Release rank 4.
11. Acquire rank 5 and perform the existing manifest/anchor protocol; release rank 5.
12. Reacquire rank 3 only after ranks 4 and 5 are released; execute Tx2; release rank 3.
13. Release ranks 2 and 1.

Rank 2 remains held across same-DB publication and Tx2, preserving the existing per-DB predecessor ordering. The witness must not call back into the application or database while rank 4 is held. It receives only the already constructed immutable request and returns an authenticated result.

### 6.2 Recovery

Startup singleton and closed request gate remain outermost. Acquire rank-2 DB locks in canonical identity order. Complete and release rank-3 DB reads before rank 4. Under rank 4, verify witness/local journal, append restoration audit events and replay exact bytes. Release rank 4 before rank 5 manifest work. Release ranks 4/5/6 before any Tx2 rank-3 reacquisition, exactly as the parent lock schedule requires.

No rank-3 acquisition, DB callback or lower-ranked lock is permitted while rank 4 is held. Witness API callbacks into the application are prohibited.

### 6.3 Timeouts and provider failure

- Every witness call has a bounded deadline.
- A timeout or lost response is an ambiguous outcome, not proof of failure. Retry using the same reservation/event idempotency key and identical bytes; first read authenticated witness history.
- Never create a new reservation ID or sequence merely because the response was lost.
- If the provider cannot resolve whether the event committed, remain FAILED_CLOSED.
- Do not release rank 4 and let another append proceed while a reservation outcome is unresolved.
- Rank-4 lock timeout or provider outage fails the operation closed; no manifest/Tx2 completion and no new journal sequence.
- No asynchronous background worker may reorder reservations outside the rank-4 serialization protocol.

### 6.4 Throughput and availability trade-off

The single outstanding reservation and global rank-4 lock serialize all journal appends and include a remote durability round trip. This can reduce throughput and increase tail latency. No batching, pipelining or multiple outstanding reservations is approved in this proposal because those optimizations complicate ordering and crash recovery. Any future optimization requires a separate protocol proof and adversarial review.

## 7. AR-06 clarification

The parent proposal's AR-06 boundary remains unchanged:

- Protected-state hash is computed from a versioned explicit allowlist of business tables, columns and canonical business-schema definitions.
- Receipt, authorization-consumption, terminal lifecycle, journal, manifest, witness-cache, checkpoint, recovery-progress and security-audit metadata rows and schema objects are excluded.
- Protocol metadata remains independently authenticated and schema-verified; exclusion from the business hash is not exemption from integrity checks.
- Only allowlisted business schema contributes to the business hash. Protocol schema is validated against a separate versioned expected schema fingerprint.
- No automatic allowlist expansion is permitted.

One additional rule: the business-hash algorithm/version and exact allowlist identifier MUST be bound into each receipt and journal frame. A hash value without its canonicalization version and allowlist version is not sufficient for cross-version verification.

## 8. Additional acceptance criteria

After separate implementation authorization, the test/evidence plan must additionally prove:

1. Witness cannot label a receipt as Tx1-committed based only on signature validation.
2. Missing/unreadable/rolled-back DB evidence prevents reservation replay/restoration.
3. A previously confirmed frame that disappears at an exact frame boundary generates distinct RESTORE_DETECTED / RESTORE_STARTED / RESTORE_COMPLETED evidence.
4. The original LOCAL_APPEND_CONFIRMED event remains present and byte-identical after restoration.
5. Crash injection after each restoration event, each write segment, fsync, reread and provider response produces deterministic idempotent recovery.
6. Lost witness responses do not create duplicate reservations or event records.
7. Provider failover and backup rollback cannot reduce the authenticated witness head.
8. Two concurrent DB writers cannot reserve the same sequence or overtake an unresolved reservation.
9. Rank-4 is held through reservation, local append, fsync, reread and confirmation; no callback acquires rank 3 or another lower-ranked lock.
10. Provider latency/outage causes bounded fail-closed behavior without releasing an unresolved reservation to another writer.
11. Hash allowlist version and canonicalization version are bound into receipts and journal frames.
12. Protocol metadata mutations do not alter the business hash but are rejected by their own integrity/schema checks.

## 9. Owner decisions still required

The following decisions remain unapproved:

1. Approve/reject D2 sequence consumption at durable witness reservation.
2. Approve/reject the independent witness as a new trust authority, subject to B-17 qualification.
3. Approve/reject exact-byte suffix restoration under the strict database/receipt/prefix conditions above.
4. Approve/reject the AR-06 explicit business-table allowlist and separate protocol-schema verification.
5. Confirm per-issuer/per-database nonce scope or require a separate global issuer ledger.
6. Confirm that the witness is only a sequence/frame durability authority and does not independently attest SQLite Tx1 commit.
7. Accept the throughput/availability trade-off of one outstanding global reservation and a remote round trip while rank 4 is held.

No owner decision is implied by this document.

## 10. Status and safety

- AR-01: **OPEN — CRITICAL** pending owner decision, B-17 witness qualification, integration into a reviewed specification and later dynamic evidence.
- AR-06: **OPEN — HIGH** pending owner decision, normative specification integration and later implementation evidence.
- AR-02: manifest/anchor operator recovery remains unresolved.
- AR-03: terminal lifecycle schema and key custody remain implementation prerequisites.
- AR-04: nonce scope remains an owner decision.
- AR-05: enrolled inventory authority and multi-DB dynamic proof remain open.
- B-18: **BLOCKED**.
- G1: **BLOCKED**.
- Operating mode: **SHADOW_SIM ONLY**.

This refinement is documentation-only. It does not authorize source implementation, tests, schema migration, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or modification of PR #1 / PR #3.
