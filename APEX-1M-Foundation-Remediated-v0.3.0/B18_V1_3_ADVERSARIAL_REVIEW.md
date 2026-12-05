# B-18 v1.3 — Adversarial Review

**Exact specification commit reviewed:** `f9c2c3d3adb37af8da453c50a50eb067bf266415`  
**Specification branch:** `specification/b18-recovery-publication-protocol-v4`  
**Review branch:** `review/b18-v1-3-adversarial-review`  
**Owner decision record:** `B18_V1_3_DECISION_RECORD.md` at the reviewed commit  
**Review type:** Assistant-performed static adversarial document review. Not a third-party security audit. No source implementation, tests, code execution, provider, filesystem, crash-injection, concurrency or failover experiments were performed.

## 1. Verdict

**NOT ACCEPTED — AR-10 HIGH and AR-11 HIGH remain OPEN.**

The v1.3 amendment materially addresses the recovery dead-end identified in AR-07: it allows continuation only when the partial tail is the exact byte-for-byte leading prefix of the one already-reserved next frame, and it prohibits truncation or rewriting. It also improves restoration event identity and introduces an immutable witness stream namespace.

However, the new rules do not fully define how a crashed restoration attempt is fenced/reclaimed, and the reservation uniqueness key does not independently enforce a single sequence namespace if a second journal ID is presented under the same stream. These gaps prevent acceptance of the claimed retry and global serialization properties.

This review does not close AR-01 or AR-06. AR-07, AR-08 and AR-09 are improved at the design level, but are not closed pending the findings below and independent review/evidence.

## 2. Findings

### AR-10 — HIGH: Crashed restoration attempt can remain active indefinitely; no lease/fencing takeover protocol

**Affected sections:** §22.3 rules 4–6; §22.2 rules 8 and 11; §22.4 rules 2 and 5.

**Specification requirements:**
- At most one active restoration attempt may be authorized per reservation.
- A new process creates a new recovery_attempt_id linked to the prior attempt and its last event hash.
- A new process may use RESTORE_RESUMED to link to the prior attempt before continuing.
- Witness compare-and-append serializes attempt acquisition.
- Repeated crashes must be resumable.

**Gap and failure sequence:**
1. Process A obtains the one active restoration attempt and appends RESTORE_STARTED.
2. Process A crashes while writing the local frame.
3. Process B starts and correctly verifies the exact partial prefix and the same reservation.
4. The witness still records Process A's attempt as active.
5. The specification says only one active attempt is allowed, but does not define when/how A becomes inactive, how B proves A is dead, or how B atomically fences A before taking over.
6. If the witness never expires or revokes A, B cannot proceed and recovery is stranded.
7. If the witness simply permits B to start a new attempt, A could be paused rather than dead and later resume, creating concurrent local writes unless A is fenced at the storage/write boundary.

**Impact:** Either permanent recovery unavailability or a split-brain writer risk. A process crash/restart guarantee cannot be established by attempt IDs and append-only events alone.

**Required closure:**
- Define an authenticated attempt lease or explicit attempt-state transition with a monotonically increasing fencing token/epoch allocated by the witness.
- Define expiry using witness-authoritative time or an explicit authenticated operator takeover; do not trust caller-supplied time.
- On takeover, witness atomically marks the prior attempt superseded and issues a strictly higher fencing token.
- Every local append/resume operation must present and enforce the current fencing token at the actual journal-write boundary. A stale process/token must be unable to write, even if it resumes after a pause or network partition.
- Specify how the filesystem/storage layer enforces fencing (or explicitly constrain deployment to a single host/process with a proven singleton primitive and define failover behavior accordingly).
- Define crash points before/after lease renewal, fencing-token issuance, local write, fsync and event append.
- If current attempt ownership cannot be proven, fail closed; never allow two active attempts.

A simple timeout without a fencing token is insufficient because a delayed process can resume after its lease expires.

### AR-11 — HIGH: Reservation uniqueness key does not fully enforce the one global sequence namespace

**Affected section:** §22.4 rule 1 and the stream enrollment invariant.

The stream enrollment binds one immutable journal_id to one stream_id and describes one global journal. However, the stated reservation uniqueness key is `(stream_id, journal_id, sequence)`. That key permits two records with the same stream_id and sequence but different journal_id values unless the witness separately enforces that every reservation journal_id exactly equals the one immutable journal_id in the authenticated enrollment record.

The text says the stream binds an immutable journal identity, but does not explicitly state the mandatory equality check on every reservation nor make the sequence uniqueness key independent of a caller-supplied journal ID.

**Failure sequence:**
1. An enrolled stream has journal_id J1 and current head N-1.
2. A request is submitted with the same stream_id but an alternate journal_id J2 and sequence N.
3. If the witness relies only on the declared composite uniqueness key, (stream,J1,N) and (stream,J2,N) are distinct keys.
4. The single global sequence invariant can be bypassed or split across journal namespaces if the provider does not independently reject J2.

**Required closure:**
- Make `(stream_id, sequence)` the unique reservation key for a stream with exactly one immutable journal identity.
- Every reservation MUST contain a journal_id exactly equal to the immutable journal_id in the authenticated stream enrollment record; mismatch is rejected before reservation.
- The provider's compare-and-append must compare against one stream head and one journal identity, not caller-selected namespace fields.
- Explicitly define migration to a new journal ID as a new authenticated stream migration with continuity proof; it must not coexist as a second sequence namespace in the old stream.
- Add adversarial tests for same stream/same sequence/different journal ID, aliases, stale enrollment versions and failover.

Until these constraints are normative and provider-enforced, AR-09's global uniqueness claim is incomplete.

## 3. Status of AR-07, AR-08 and AR-09

### AR-07 — Partial-frame restoration
**Design progress: substantial; closure not yet accepted.** §22.2 provides a narrow exact-prefix continuation rule and prevents arbitrary repair. The missing attempt-fencing mechanism is captured in AR-10. Also, the exact append/storage fencing behavior requires a qualified target environment.

### AR-08 — Event identity/idempotency
**Design progress: substantial; closure not yet accepted.** Stable event identity, duplicate-payload semantics, linked attempts and immutable events are specified. AR-10 shows that event idempotency does not itself establish exclusive attempt ownership or safe takeover.

### AR-09 — Stream namespace/global reservation
**Design progress: substantial; closure not yet accepted.** Immutable stream enrollment, one global head, one unresolved reservation and cross-client/failover scope are specified. AR-11 identifies a remaining ambiguity in the uniqueness key and required journal identity binding.

## 4. AR-01 and AR-06 remain open

- **AR-01 — CRITICAL: OPEN.** Witness independence, B-17 trust/key custody, monotonicity/anti-rollback, provider disaster recovery, exact history retention, Tx1 commit verification and qualified storage behavior remain unproven. The restoration algorithm is still only specified, not implemented or tested.
- **AR-06 — HIGH: OPEN.** The allowlist/hash boundary remains a design direction; exact allowlist, canonical encoding, schema fingerprint, migration compatibility and enforcement evidence remain outstanding.

## 5. Positive changes in v1.3

- Exact-suffix continuation is constrained to the one authenticated, already-reserved next frame.
- Existing partial bytes cannot be truncated, overwritten or normalized.
- Fresh Tx1/authorization/DB/business-hash/per-DB chain verification remains mandatory.
- New recovery attempts are linked to prior attempts.
- Same event ID with different canonical payload is a hard conflict.
- Stream enrollment binds inventory, journal, genesis/checkpoint, provider trust and anti-rollback identity.
- One unresolved reservation is explicitly deployment-wide across clients, hosts, processes and failover regions.
- Reservation release is delayed until journal, manifest/anchor and Tx2 finalization are verified.
- Safety gates and non-authorization remain explicit.

## 6. Review method and limitations

- Read exact specification commit `f9c2c3d3adb37af8da453c50a50eb067bf266415`.
- Read the v1.3 delegated architecture decision record at the same commit.
- Compared the new §22 rules with inherited §7.3, §21.5 and §21.6 lock, restoration and lifecycle rules.
- Static document analysis only.
- No source implementation, test execution, crash injection, filesystem/provider qualification, concurrency experiment or failover test.
- This is an assistant-performed review, not an independent third-party security audit.

## 7. Safety disposition

- AR-01: OPEN — CRITICAL.
- AR-06: OPEN — HIGH.
- AR-07: DESIGN IMPROVED; closure pending AR-10 and dynamic evidence.
- AR-08: DESIGN IMPROVED; closure pending AR-10 and dynamic evidence.
- AR-09: DESIGN IMPROVED; closure pending AR-11 and provider enforcement/evidence.
- AR-10: OPEN — HIGH.
- AR-11: OPEN — HIGH.
- B-17: BLOCKED.
- B-18: BLOCKED.
- G1: BLOCKED.
- Operating mode: SHADOW_SIM ONLY.
- Implementation readiness: NOT READY.

No source implementation, tests/code changes, schema migration, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or changes to PR #1 / PR #3 are authorized.
