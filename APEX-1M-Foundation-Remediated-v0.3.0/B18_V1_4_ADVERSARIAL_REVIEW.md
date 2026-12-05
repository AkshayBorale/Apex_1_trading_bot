# B-18 v1.4 — Adversarial Review

**Exact specification commit reviewed:** `230d0aac4db340424948dc167065f2ea07874496`  
**Specification branch:** `specification/b18-recovery-publication-protocol-v5`  
**Review branch:** `review/b18-v1-4-adversarial-review`  
**Review type:** Assistant-performed static adversarial document review. Not a third-party security audit. No source implementation, tests, code execution, provider, filesystem, crash-injection, concurrency or failover experiments were performed.

## 1. Verdict

**SUBSTANTIAL DESIGN PROGRESS — AR-10 and AR-11 addressed at the specification level; AR-12 MEDIUM remains OPEN.**

The v1.4 amendment directly addresses the two v1.3 findings:
- AR-10 now has witness-issued fencing epochs, bounded leases, explicit storage-boundary fencing, deployment profiles, and a two-stage takeover barrier.
- AR-11 now uses `(stream_id, sequence)` as the unique reservation key and requires every reservation to match the single immutable enrolled journal ID.

The two-stage takeover barrier is an important improvement: the new attempt cannot write until the storage writer has durably installed the higher epoch and the witness has confirmed the new attempt ACTIVE. Old writes are serialized before the fence barrier; stale writes are rejected afterward.

One remaining protocol-completeness issue concerns the durable event/state model for the new PENDING_FENCE / ACTIVE handoff.

## 2. Finding

### AR-12 — MEDIUM: Fencing takeover state transitions and idempotency are not fully integrated into the normative witness event model

**Affected sections:** §§22.3, 23.1.1–23.1.3, 23.1.7.

v1.4 introduces the following required states/actions:
- candidate epoch issued in PENDING_FENCE;
- old attempt superseded;
- storage fence installed;
- witness transition to ACTIVE;
- fence receipt/readback;
- retries after lost responses using the same candidate epoch and idempotency key.

However, the inherited §22.3 event model defines canonical event identity and legal restoration progression, but does not add a complete normative event schema/state machine for:
- ATTEMPT_SUPERSEDED;
- FENCE_PREPARED / PENDING_FENCE;
- FENCE_INSTALLED (or authenticated storage fence receipt);
- ATTEMPT_ACTIVATED / ACTIVE;
- lease renewal and lease expiry events;
- cancellation/abandonment of a candidate epoch when fence installation is proven not to have occurred.

The v1.4 text requires idempotent retry of candidate epoch installation, but does not define the exact stable idempotency key, event payload, uniqueness constraint and legal transition for each of these operations. It also does not fully define how startup reconstructs state if the process crashes after storage fence installation but before witness ACTIVE confirmation.

**Failure/restart sequence:**
1. Witness records PENDING_FENCE and issues candidate epoch E+1.
2. Storage writer durably installs E+1 and rejects E.
3. Coordinator crashes before witness records ACTIVE.
4. On restart, storage reports E+1, while witness still reports PENDING_FENCE.
5. The spec says readback and retry must use the same candidate epoch/idempotency key, but does not normatively define the exact event/state transition that makes this retry idempotent or how the coordinator proves the fence receipt belongs to the exact candidate transition.
6. An implementation may invent incompatible recovery behavior, or remain permanently blocked despite a correctly installed fence.

The reverse ambiguity also exists if the witness activation response is lost: the coordinator must distinguish an already-ACTIVE attempt from a still-PENDING_FENCE attempt without creating another epoch or conflicting event.

**Required closure:**
1. Extend the normative witness event schema to include explicit attempt/fence events, at minimum:
   - ATTEMPT_ACQUIRED;
   - LEASE_RENEWED;
   - LEASE_EXPIRED (derived from witness time or an authenticated immutable observation);
   - ATTEMPT_SUPERSEDED / FENCE_PREPARED;
   - FENCE_INSTALLED, containing authenticated writer identity, stream/journal/reservation, candidate epoch, durable fence receipt/digest and observed journal head/offset;
   - ATTEMPT_ACTIVATED;
   - FENCE_BLOCKED / FENCE_ABORTED only where safe, with strict conditions.
2. Define a stable deterministic idempotency key for each event/transition, bound to stream ID, reservation ID, attempt ID, epoch, event type and canonical payload version.
3. Define unique constraints and legal state transitions, including same-ID/same-bytes retry and same-ID/different-bytes rejection.
4. Define startup reconciliation for every crash point:
   - witness PENDING_FENCE + writer old epoch;
   - witness PENDING_FENCE + writer candidate epoch installed;
   - witness ACTIVE + writer candidate epoch installed;
   - witness/writer epoch mismatch, stale state or missing fence receipt.
5. Only the exact PENDING_FENCE candidate may be activated. No new epoch may be issued while an earlier candidate's outcome is ambiguous.
6. The writer's fence receipt must be authenticated, durable, monotonic and bound to the same enrolled stream/journal/reservation and exact candidate epoch.
7. Any mismatch, rollback, missing receipt or unresolvable state remains FAILED_CLOSED.

This is a bounded amendment to event/state completeness. It does not require changing the chosen fencing architecture.

## 3. AR-10 and AR-11 disposition

### AR-10 — HIGH: Crashed attempt / stale writer fencing
**Design addressed; closure pending AR-12 and implementation evidence.**

Positive:
- witness-authoritative leases and monotonic fencing epochs;
- explicit old-attempt supersession;
- storage-side atomic epoch enforcement rather than check-then-write;
- Profile A for fenced shared storage or Profile B for single-host locking with multi-host failover disabled;
- two-stage takeover barrier;
- no new attempt writes before durable storage fence and witness ACTIVE confirmation;
- writer epoch high-water persistence requirement.

Remaining prerequisites include actual provider/writer semantics, durable epoch storage, B-17 trust and key custody, and target deployment qualification.

### AR-11 — HIGH: Single stream sequence namespace
**Design addressed at specification level; provider enforcement/evidence pending.**

Positive:
- unique key `(stream_id, sequence)`;
- every request and reservation must match the immutable enrolled journal ID;
- compare-and-append uses one stream head;
- journal identity changes require authenticated migration and old-stream cutover;
- overlapping writable streams for the same inventory prohibited.

No provider has been selected or qualified, so this is not an implementation closure.

## 4. Earlier findings and safety gates

- AR-01: OPEN — CRITICAL.
- AR-06: OPEN — HIGH.
- AR-07: design addressed; dynamic evidence pending.
- AR-08: design addressed; dynamic evidence pending.
- AR-09: design addressed; provider enforcement/evidence pending.
- AR-10: design addressed; AR-12 and dynamic evidence pending.
- AR-11: design addressed; provider enforcement/evidence pending.
- AR-12: OPEN — MEDIUM.
- B-17: BLOCKED.
- B-18: BLOCKED.
- G1: BLOCKED.
- Operating mode: SHADOW_SIM ONLY.
- Implementation readiness: NOT READY.

## 5. Positive changes in v1.4

- Takeover now distinguishes logical witness ownership from actual storage write fencing.
- A two-stage barrier prevents the replacement attempt from writing before the higher epoch is durably installed.
- Old writes are serialized before the barrier; stale writes are rejected after it.
- The writer must preserve its epoch high-water mark across restart/failover.
- The single sequence namespace is independent of caller-supplied journal ID.
- The specification explicitly allows a conservative single-host profile with automatic multi-host failover disabled where shared-storage fencing cannot be qualified.
- Existing safety restrictions and non-authorization remain intact.

## 6. Review method and limitations

- Read exact specification commit `230d0aac4db340424948dc167065f2ea07874496`.
- Reviewed §23 against inherited §§21–22 and the v1.3 adversarial findings AR-10/AR-11.
- Static document analysis only.
- No source implementation, tests, code execution, crash injection, filesystem/provider qualification, concurrency experiment or failover test.
- This is an assistant-performed review, not an independent third-party security audit.

## 7. Required next revision

A focused v1.5 amendment should address only AR-12 by specifying the attempt/fencing event schema, deterministic idempotency, legal transitions and startup reconciliation matrix. Preserve OD-01–OD-08 and the v1.4 fencing architecture. Do not rewrite the protocol wholesale.

No source implementation, tests/code changes, schema migration, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or changes to PR #1 / PR #3 are authorized.
