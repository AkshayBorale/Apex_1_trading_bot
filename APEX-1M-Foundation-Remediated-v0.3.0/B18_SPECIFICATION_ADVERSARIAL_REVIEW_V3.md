# B-18 Specification v1.2 — Adversarial Review v3

**Reviewed specification commit:** 9f8a6ae47527e72e684acd72bba25c686f1d9a39 (v1.2 tree at review base b30037b895cb07697e137c98d94c7a772199834a)  
**Specification branch:** specification/b18-recovery-publication-protocol-v3  
**Review branch:** review/b18-v1-2-adversarial-review  
**Scope:** Exact committed v1.2 specification, including normative §21 amendments and owner decision record.  
**Review type:** Assistant-performed static adversarial document review. Not a third-party security audit. No source implementation, runtime, filesystem, provider, crash-injection, concurrency or dynamic tests were executed.

## 1. Verdict

**NOT ACCEPTED — AR-07 HIGH remains OPEN.**

The v1.2 amendments materially improve the design. They introduce a sequence reservation witness, separate witness reservation from SQLite Tx1 commit proof, add immutable restoration events, and define a separate protocol-metadata integrity boundary for AR-06.

However, the restoration procedure is not crash-idempotent for a crash during the restoration write itself. The specification requires exact-byte restoration, but explicitly rejects every partial final frame. A crash during a permitted restoration can therefore convert a recoverable whole-frame absence into a partial frame that the same protocol refuses to resume automatically. This is a concrete recovery dead end.

AR-01 remains OPEN / CRITICAL and AR-06 remains OPEN / HIGH. This review does not close either finding.

## 2. Findings

### AR-07 — HIGH: Crash during exact-frame restoration creates an unrecoverable partial tail

**Affected sections:** §21.6, §21.9; also §21.3 restoration event progression.

**Normative requirements involved:**
- §21.6 permits replay of exact reserved frame bytes when the local journal is an exact prefix ending at a frame boundary and the missing data is a contiguous final suffix.
- §21.6 explicitly says partial final bytes MUST remain FAILED_CLOSED and prohibits automatic overwrite/truncation.
- §21.9 requires crash injection during each restoration event and after restore fsync, with deterministic idempotent recovery.
- §21.3 defines RESTORE_STARTED before exact-frame replay and RESTORE_COMPLETED after replay/fsync/reread.

**Failure sequence:**
1. The journal contains an exact verified prefix through sequence N-1.
2. Witness history contains the exact reserved frame N and all required Tx1 receipt/DB evidence verifies.
3. Recovery appends RESTORE_DETECTED and RESTORE_STARTED.
4. Recovery begins writing exact frame N to the local journal.
5. The process or host crashes after only the first k bytes of frame N have reached the journal, where 0 < k < frame length.
6. On restart, the local journal is no longer an exact frame-boundary prefix. It has a partial final frame.
7. §21.6 explicitly requires partial final bytes to remain FAILED_CLOSED and prohibits automatic overwrite/truncation. The protocol provides no permitted operation to resume writing the exact remaining bytes.
8. Repeated restarts encounter the same state. The reservation and complete frame remain in the witness, but the recovery algorithm cannot complete.

The protocol has transformed a state it explicitly allows recovery from (whole final frame absent) into a state it explicitly refuses to recover from (partial final frame) as a direct consequence of executing that recovery.

**Impact:** Recovery may become permanently unavailable without separate operator intervention, even though the witness has the exact frame bytes and the local bytes may be a verifiable prefix of that exact frame. This does not necessarily permit sequence reuse or data forgery, but it defeats the claimed idempotent restoration lifecycle and can strand the journal.

**Required closure:**
Define a narrowly scoped RESTORE_RESUME rule for a partial final frame, distinct from arbitrary torn-tail repair:

- Witness history must authenticate and contain exactly one outstanding reservation for the next sequence, with complete exact frame bytes.
- All complete local frames must be an exact byte-for-byte prefix of witness history.
- The partial tail must equal the first k bytes of the exact reserved frame, byte-for-byte, for 0 < k < frame length. Its offset, expected frame length, reservation ID, sequence and frame digest must all match.
- The enrolled DB must freshly prove the corresponding Tx1 receipt, authorization-consumption record, identity/role, business-state hash and per-DB chain as required by §21.4.
- No additional bytes, competing reservation, middle corruption, mismatched frame or manifest/anchor conflict may exist.
- Recovery must append only the remaining exact suffix beginning at offset k; it must not truncate, rewrite or replace the already-present bytes.
- After completing the suffix, fsync, reread and verify the complete frame byte-for-byte; append a distinct immutable RESTORE_RESUMED (or equivalent) event and then RESTORE_COMPLETED.
- If any byte differs from the expected exact frame prefix, remain FAILED_CLOSED and preserve evidence.
- Repeated crashes must be idempotently resumable by the same reservation; no new sequence or reservation ID may be allocated.

The design must also state whether the journal append primitive guarantees no other writer can modify the file during this operation; rank 4 and the startup gate must enforce that serialization.

This is not permission to resume arbitrary partial tails. It is a proof-bound continuation of one already-reserved exact frame, under authenticated witness and DB evidence. If the owner prefers to reject all partial-tail resumption, the specification must explicitly accept that a crash during restoration requires operator recovery and remove any claim that restoration is automatically crash-idempotent.

### AR-08 — MEDIUM: Restoration event idempotency and per-event payload are under-specified

**Affected sections:** §21.3, §21.6, §21.9.

The text requires unique recovery invocation IDs and idempotent event retries, but it does not define canonical event identity/uniqueness constraints or whether RESTORE_DETECTED / RESTORE_STARTED / RESTORE_COMPLETED are unique per reservation, per recovery invocation, or per restoration attempt.

For example, a crash after RESTORE_STARTED but before the first local byte is written leads to a retry. The protocol says recovery is idempotent, but it does not specify whether the retry reuses the same event ID and invocation ID, appends a new attempt event, or resumes the original attempt. The distinction matters for audit history and preventing contradictory terminal events.

**Required closure:**
- Define a stable event ID derived from journal ID, sequence, reservation ID, event type and recovery attempt ID, or equivalent provider-enforced idempotency key.
- Define unique constraints for each event class and legal state transitions.
- Define whether an interrupted attempt is resumed by the same recovery invocation or requires a new invocation linked to the previous one.
- Bind every event to the exact frame digest, prior witness event hash, local journal byte offset/length observed, and recovery invocation identity.
- Define duplicate-event response semantics and reject same event ID with different bytes.

This is a design completeness issue. It can be addressed alongside AR-07.

### AR-09 — MEDIUM: Witness stream identity and reservation concurrency scope need a normative invariant

**Affected sections:** §21.2, §21.3, §21.5, §21.8; existing §5.2 and §7.1.

The specification uses a global journal sequence and a global rank-4 lock, while reservation records include a journal ID and the witness supports compare-and-append. It says only one global reservation may be unresolved, but does not fully define the witness namespace and whether that invariant is global across the whole APEX deployment or scoped to one journal ID.

If the witness provider supports multiple journal IDs, it must be impossible for two independent journal IDs to each hold an unresolved reservation while the design assumes a single global order, unless the protocol explicitly permits separate independent streams. Likewise, failover or multiple service instances must not cause two writers to reserve the same sequence under different stream aliases.

**Required closure:**
- Define one immutable witness stream ID for the complete enrolled database inventory and its global journal.
- Bind the stream ID to the enrollment/inventory version, journal ID, genesis/checkpoint and anti-rollback anchor identity.
- Define the uniqueness key for sequence reservations and idempotency (at minimum stream ID + sequence; reservation ID globally unique within stream).
- State that the one-unresolved-reservation invariant applies to the entire stream across all clients, processes and provider failover regions.
- Reject a second stream/alias for the same enrolled inventory unless a separately reviewed migration/rotation procedure authorizes it.
- Define how stream identity survives witness disaster recovery and how an operator cannot silently re-enroll a replacement stream from local state.

This finding does not assert a current implementation bug; it identifies a missing normative invariant in the specification.

## 3. AR-01 and AR-06 status

### AR-01 — CRITICAL: OPEN

The witness-backed reservation design addresses the original whole-frame truncation ambiguity in principle, provided the witness is genuinely independent, authenticated, monotonic and retains exact frame bytes. However, AR-07 demonstrates that the restoration procedure itself is not yet crash-idempotent. Provider qualification, B-17 trust/key custody, commit verification, archive/checkpoint semantics and dynamic proof also remain prerequisites.

### AR-06 — HIGH: OPEN

The explicit business-table allowlist and separate protocol metadata verification are directionally sound. The exact allowlist, canonicalization, schema fingerprint, version migration and integrity enforcement are not defined as executable artifacts and have not been tested. No closure claim is supported.

## 4. Positive changes in v1.2

The following improvements are acknowledged:
- Witness is explicitly not a SQLite Tx1 commit oracle.
- Application coordinator must freshly verify committed receipt and per-DB chain before replay/restoration.
- Exact frame bytes are retained by the witness, not merely a sequence counter or digest.
- Restoration events are distinct from original append-confirmation events.
- Witness confirmation is accurately described as a coordinator attestation, not independent filesystem observation.
- Rank-4 serialization, bounded deadlines and same-idempotency-key retry are specified.
- Business-state hash boundary excludes protocol metadata while requiring separate integrity/schema verification.
- Per-issuer/per-database nonce scope is explicitly recorded.
- B-17, provider qualification and dynamic validation remain blockers rather than being represented as solved.

## 5. Required next revision

A focused v1.3 amendment should address only:
1. AR-07 partial-frame exact-suffix resume or explicitly approved operator-only recovery trade-off.
2. AR-08 stable event identity, uniqueness and interrupted-attempt semantics.
3. AR-09 immutable witness stream namespace and deployment-wide reservation scope.

Do not rewrite v1.2 wholesale. Preserve owner-approved D1–D5 and OD-01–OD-07 decisions. Any material change to the accepted partial-tail policy or witness stream model should be presented for owner approval before being silently incorporated.

## 6. Review method and limitations

- Read exact v1.2 specification commit b30037b895cb07697e137c98d94c7a772199834a, including §21.
- Read the owner decision record and checked its scope against the specification.
- Static document analysis only.
- No source implementation was inspected for this review.
- No tests, code execution, crash injection, provider interaction, filesystem qualification or concurrency experiment was performed.
- This report is an assistant-performed adversarial review, not an independent third-party security audit.

## 7. Safety disposition

- AR-01: OPEN — CRITICAL.
- AR-06: OPEN — HIGH.
- AR-07: OPEN — HIGH.
- AR-08: OPEN — MEDIUM.
- AR-09: OPEN — MEDIUM.
- B-17: BLOCKED.
- B-18: BLOCKED.
- G1: BLOCKED.
- Operating mode: SHADOW_SIM ONLY.
- Implementation readiness: NOT READY.
- No source implementation, tests/code changes, schema migration, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or changes to PR #1 / PR #3 are authorized.
