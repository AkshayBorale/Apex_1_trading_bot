# B-18 v1.5 — Adversarial Review

**Exact specification commit reviewed:** `50b17b469570fd547c2d6047d9448784e06522a6`  
**Specification branch:** `specification/b18-recovery-publication-protocol-v6`  
**Review branch:** `review/b18-v1-5-adversarial-review`  
**Review type:** Assistant-performed static adversarial document review. Not a third-party security audit. No source implementation, dynamic tests, code execution, provider, filesystem, crash-injection, concurrency or failover experiments were performed.

## 1. Verdict

**AR-12 ADDRESSED AT THE SPECIFICATION-DESIGN LEVEL; NO NEW DOCUMENT-LEVEL BLOCKER IDENTIFIED IN THE REVIEWED AMENDMENT. B-18/G1 REMAIN BLOCKED AND IMPLEMENTATION REMAINS NOT READY.**

The v1.5 amendment completes the previously missing normative attempt/fencing event model and adds deterministic idempotency, legal transitions, startup reconciliation, and safe-abort constraints. The follow-up clarifications make initial attempt acquisition depend on authenticated writer epoch readback and place the explicit ATTEMPT_ACTIVATED event in the takeover state machine.

This verdict is limited to internal document consistency and completeness of the AR-12 response. It is not evidence that a witness provider, writer boundary, storage epoch, or any implementation enforces these rules.

## 2. AR-12 disposition

**AR-12 — MEDIUM: Fencing takeover state transitions and idempotency were not fully integrated into the normative witness event model.**

**Disposition: ADDRESSED AT SPECIFICATION-DESIGN LEVEL.**

The exact reviewed specification now provides:

1. A canonical event envelope binding stream, journal, reservation, sequence, attempt, epoch, event type, deterministic idempotency key, canonical payload digest, witness head/generation/time, coordinator/writer identity and authentication.
2. Explicit ATTEMPT_ACQUIRED, LEASE_RENEWED, LEASE_EXPIRED, FENCE_PREPARED, FENCE_INSTALLED, ATTEMPT_ACTIVATED, FENCE_BLOCKED and FENCE_ABORTED events.
3. Deterministic event keys and stream-wide uniqueness, same-key/same-payload idempotency, and same-key/different-payload fail-closed behavior.
4. A legal state machine that includes the two-stage takeover barrier and the explicit ATTEMPT_ACTIVATED witness transition.
5. A restart matrix for PENDING_FENCE with the old writer epoch, candidate epoch installed with/without a witness FENCE_INSTALLED event, ACTIVE with matching/mismatching writer state, and unresolved/aborted states.
6. A strict rule that no new candidate epoch is issued while an earlier candidate remains ambiguous.
7. A safe-abort condition requiring affirmative authenticated writer proof that the candidate epoch was never installed and no candidate write was accepted.
8. Initial ATTEMPT_ACQUIRED admission only after fresh authenticated writer readback proves that the assigned initial epoch is already durably enforced at the actual append boundary.

The event and transition model is materially more deterministic than v1.4 and closes the specific documentary ambiguity described in AR-12.

## 3. Focused consistency checks

The review checked the amendment against the existing §§22–23 and the v1.4 findings:

- **Event identity:** Attempt/fencing events retain the one enrolled stream and journal identity and bind the unresolved reservation/sequence.
- **Retry behavior:** Lost responses use the original transition operation ID, event key and exact canonical payload; no speculative new epoch or key is permitted.
- **Takeover ordering:** FENCE_PREPARED supersedes the old attempt; the writer installs the higher epoch; FENCE_INSTALLED records the exact authenticated receipt; ATTEMPT_ACTIVATED is then committed by the witness; only then may the candidate resume after fresh journal verification.
- **Writer authority:** A witness state alone does not authorize storage writes. The actual append boundary must enforce the durable epoch.
- **Restart handling:** Mismatched writer/witness state, missing durable epoch proof, rollback, wrong identity, or uncertain candidate installation remains FAILED_CLOSED.
- **Reservation lifecycle:** Fencing events do not release the one-outstanding-reservation gate; the existing publication, manifest/anchor and Tx2 finalization conditions remain required.
- **Initial ownership:** Initial acquisition now explicitly verifies the writer's already-enforced epoch, avoiding an implicit initial ACTIVE state without writer proof.
- **Scope:** The amendment does not remove or relax D1–D5, OD-01–OD-08, the v1.4 two-stage barrier, or the existing no-implementation restrictions.

No additional document-level contradiction requiring another specification amendment was identified within the focused AR-12 scope.

## 4. Earlier findings and safety gates

- AR-01: OPEN — CRITICAL.
- AR-06: OPEN — HIGH.
- AR-07: Addressed at specification-design level; dynamic evidence pending.
- AR-08: Addressed at specification-design level; dynamic evidence pending.
- AR-09: Addressed at specification-design level; provider enforcement/evidence pending.
- AR-10: Addressed at specification-design level; provider/writer enforcement and dynamic evidence pending.
- AR-11: Addressed at specification-design level; provider enforcement/evidence pending.
- AR-12: Addressed at specification-design level; independent review and implementation evidence remain necessary.
- B-17: BLOCKED.
- B-18: BLOCKED.
- G1: BLOCKED.
- Operating mode: SHADOW_SIM ONLY.
- Implementation readiness: NOT READY.

AR-01 and AR-06 are not closed by this amendment. The independent witness trust/provider, B-17 key custody, anti-rollback, operator recovery authority, filesystem/SQLite durability, storage-writer fencing qualification and all required dynamic evidence remain unresolved.

## 5. Review limitations

- Reviewed the exact specification commit stated above, not a mutable working copy.
- Static document analysis only.
- No source implementation or test suite was inspected or executed for this review.
- No witness/provider, writer, filesystem, SQLite durability, crash, concurrency, stale-process or failover behavior was experimentally validated.
- This is an assistant-performed review, not an independent third-party security audit.
- No implementation readiness or safety-gate approval is implied.

## 6. Final disposition

The focused v1.5 amendment is internally coherent for the AR-12 design question on the evidence available from the specification. **No further documentation-only amendment is recommended for AR-12 at this point.** The next meaningful closure work is not another speculative document revision: it is the separately authorized, provider-specific qualification and implementation evidence, after B-17 and the remaining blockers are resolved.

No source implementation, tests/code changes, schema migration, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or changes to PR #1 / PR #3 are authorized by this review.
