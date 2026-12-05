# B-18 Recovery/Publication Specification — Adversarial Review v1

**Review type:** Documentation-level adversarial architecture review  
**Target specification:** `B18_RECOVERY_PUBLICATION_PROTOCOL_SPECIFICATION.md`  
**Target commit:** `1bae0791b31e7673273256bc27edf89681160aa7`  
**Target branch:** `specification/b18-recovery-publication-protocol-v1`  
**Review baseline:** exact target commit fetched from GitHub  
**Review result:** **NOT ACCEPTED as implementation-ready**  
**Implementation status:** Not reviewed as an implementation; no implementation authorization exists  
**Safety status:** B-18 BLOCKED; G1 BLOCKED; SHADOW_SIM ONLY

## 1. Executive assessment

The specification is materially more coherent than the earlier REV8–REV11 text and it correctly preserves the approved D1–D5 direction. The normal-operation lock schedule is understandable: rank 2 spans a same-database operation; Tx1 commits before journal/manifest publication; rank 4 precedes rank 5; Tx2 reacquires rank 3 only after higher-ranked publication locks are released. The document also correctly limits rank 6 and prohibits runtime recovery.

However, the specification still has unresolved protocol-level gaps that affect its strongest guarantees. The most serious is that the permitted torn-tail truncation can be indistinguishable from truncation of a previously durable journal frame when the manifest has not yet advanced. The manifest/anti-rollback-anchor publication order also leaves an undefined crash state. Tx2's authenticated lifecycle evidence and nonce reservation/retry semantics are not fully specified.

These are not stylistic concerns. They affect sequence non-reuse, rollback detection, at-most-once processing and whether recovery can safely reach READY.

**Recommendation:** retain this document as a useful architecture draft, but do not call it implementation-ready and do not begin implementation. Resolve the findings below, then request a fresh adversarial review of the revised specification. No source change is recommended or authorized by this review.

## 2. Findings summary

| ID | Severity | Finding | Affected sections | Status |
|---|---|---|---|---|
| AR-01 | Critical | Torn-tail truncation cannot distinguish an interrupted append from rollback/truncation of a previously durable final frame | §§10.3–10.4, 11.2–11.4, 13 | Open |
| AR-02 | High | Manifest publication and independent anti-rollback-anchor advancement have an undefined crash window | §§5.3, 11.3–11.4, 12 | Open |
| AR-03 | High | Tx2 consumption/finalization has no fully defined authenticated, idempotent lifecycle record | §§5.1, 6.2–6.3, 8, 19.1 | Open |
| AR-04 | High | ACCEPTED/nonce reservation durability and retry semantics contradict or leave ambiguous the stated at-most-once model | §§6.2, 8, 13, 14 | Open |
| AR-05 | Medium | Recovery READY semantics across multiple databases and partial recovery progress need a single explicit rule | §§7.4, 12.1, 14.2, 19.4 | Open |

## 3. Detailed findings

### AR-01 — Torn-tail truncation can conceal loss of a durable journal entry

**Severity: Critical**

**Specification locations:** §10.3 Case B; §10.4; §11.2; §11.3; §11.4; §13 crash cases 12–16.

The specification permits truncating an incomplete final frame to the last verified boundary and reusing the next sequence. It also states that a complete valid frame consumes its sequence, including when the process crashes before acknowledging the append.

The current protocol does not always have evidence that distinguishes these two histories:

**History A — genuine interrupted append**
1. Tx1 commits receipt R.
2. The journal append begins.
3. The process/storage fails before a complete valid frame is durable.
4. The final bytes are incomplete.
5. Recovery truncates the incomplete tail and appends R at the next sequence.

**History B — previously durable frame later lost/truncated**
1. Tx1 commits receipt R.
2. The complete journal frame for R is written and fsynced.
3. The process crashes before manifest publication.
4. The final journal frame is later truncated or rolled back, leaving an incomplete tail.
5. The manifest still reflects the preceding journal tail because manifest publication had not completed.
6. Recovery observes the same apparent on-disk condition as History A, truncates the tail and appends R using the sequence that the earlier complete frame had already consumed.

At recovery time, the receipt may still exist and the manifest may still be behind. The specification has not defined an independent durable witness for the previously fsynced journal tail that makes History B distinguishable from History A. A signed manifest that intentionally lags journal publication does not prove that no later frame was previously durable.

This creates a path by which a previously consumed journal sequence can be reused after loss of the final frame, contrary to the D2 guarantee. It also means the crash matrix's Case B action is not justified solely by observing an incomplete final frame.

**Required closure:**
- Define an independently authenticated, rollback-resistant witness for the durable journal append high-water and its update protocol, including its own crash boundaries; or
- Prohibit automatic truncation/reuse whenever the system cannot prove the incomplete frame was never a complete durable frame, and fail closed for operator recovery.
- Explicitly analyze the crash ordering between journal fsync, witness update, manifest publication and acknowledgement.
- Add adversarial tests for post-fsync tail truncation/rollback before manifest publication, not only process termination during a write.

Do not assume that a file's current incomplete tail proves the frame was never previously complete.

### AR-02 — Manifest and anti-rollback-anchor update ordering is incomplete

**Severity: High**

**Specification locations:** §5.3; §11.3 steps 7–12; §11.4; §12.1.

The publication algorithm writes and fsyncs the new manifest, atomically renames it, fsyncs the directory, rereads/verifies it, and only then updates/verifies the independent monotonic anchor.

This creates a crash window:

1. New manifest generation G+1 is durably published.
2. Process crashes before the independent anchor advances from G to G+1.
3. Startup observes a correctly signed manifest at G+1 and an anchor still at G.

The specification says stale/rollback-sensitive states fail closed, but does not define whether this state is:
- a legitimate interrupted anchor update that can be safely completed;
- a rollback/substitution condition that must remain unavailable; or
- a state requiring a separate authenticated recovery operation.

The reverse order is not automatically safe either: advancing the anchor before the manifest is durable can leave the anchor ahead of the active manifest after a crash. The protocol needs an explicit transition/commit design, not just a prescribed order.

**Required closure:**
- Define a two-phase or otherwise crash-consistent anchor/manifest protocol.
- Enumerate crashes before and after each durable anchor and manifest transition.
- State exactly which evidence permits automatic completion and which combinations fail closed.
- Ensure the anchor cannot be advanced or reset by the same untrusted process whose rollback it is intended to detect.
- Add fault-injection tests for every boundary.

### AR-03 — Tx2 lifecycle state is not yet authenticated or idempotently specified

**Severity: High**

**Specification locations:** §§5.1, 6.2–6.3, 8 steps 17–19, 19.1.

The Tx1 receipt is described as immutable and signed. The specification then says Tx2 marks authorization consumed and operation finalized, but explicitly excludes mutable lifecycle state from the immutable receipt signature and defers the alternative to a “separately authenticated lifecycle record or ... signed state transition.”

No concrete logical record schema, unique key, signature binding, state-transition rules or replay policy for that lifecycle evidence is defined. Yet the state machine treats CONSUMED and FINALIZED as durable states and the crash matrix expects recovery to distinguish them.

If a mutable `authorization_consumed` column is not authenticated, database tampering can change the apparent lifecycle state. If a separate record is intended, its exact relationship to receipt ID, operation ID, nonce, Tx2 transaction, key status and terminal state is not specified.

**Required closure:**
- Define an append-only or otherwise authenticated Tx2 lifecycle record with canonical fields and signature coverage.
- Bind it to exactly one receipt, operation, nonce and database identity.
- Define unique constraints and idempotent retry behavior for Tx2.
- Specify how a crash during Tx2 COMMIT is resolved without repeating the business mutation.
- Define whether CONSUMED and FINALIZED are one atomic transition or two distinct durable states.
- Remove any apparent reliance on unauthenticated mutable receipt columns.

### AR-04 — ACCEPTED/nonce reservation semantics are ambiguous

**Severity: High**

**Specification locations:** §§6.2, 8, 13 rows 1–6, 14.1.

The operation state machine describes ACCEPTED as having “authenticated request/nonce reservation” durable evidence. However, the restart behavior says to “release stale in-memory reservation” and revalidate durable authorization. Those statements do not define whether acceptance/nonce reservation is durable or only in memory.

The distinction matters:
- If the nonce reservation is durable, the protocol must say how a retry of the same operation resumes, how a different operation using the nonce is rejected, and how an abandoned reservation is safely released.
- If it is only in memory, it is not durable evidence and cannot by itself distinguish an accepted request from a never-accepted request after restart.
- If Tx1 committed but its outcome is initially ambiguous, the protocol must not permit a new operation to reuse the nonce merely because a receipt lookup is temporarily unavailable.

The unique constraints mentioned later are not a substitute for defining the durable reservation lifecycle and recovery semantics.

**Required closure:**
- Define the durable authorization/nonce reservation record and its authenticated fields, or explicitly define ACCEPTED as non-durable and remove it from the durable-evidence column.
- Bind nonce reservation to operation ID, receipt ID when created, database identity/role and authorization scope.
- Define retry of the same operation versus replay by a different operation.
- Define release/expiry semantics that cannot reopen a nonce after a possibly committed Tx1.
- Add crash tests before Tx1, during COMMIT and after COMMIT with acknowledgement loss.

### AR-05 — Multi-database recovery and READY semantics remain underspecified

**Severity: Medium**

**Specification locations:** §§7.4, 12.1, 14.2, 19.4.

The draft defaults to whole-service FAILED_CLOSED if any enrolled database required for readiness cannot reconcile. It also says independent database processing may proceed only if the overall recovery policy allows partial progress, while §19.4 leaves the exact multi-database projection/availability policy open.

The default is directionally clear, but the protocol does not yet define:
- whether recovery may durably publish a valid subset of databases before another database fails;
- whether the global manifest may contain a partial set of newly reconciled DB states while service remains FAILED_CLOSED;
- how a restart resumes that partial progress;
- whether a database not needed by a particular SHADOW_SIM operation can be excluded from the readiness set; and
- whether READY is global or scoped to a fixed, authenticated database inventory.

**Required closure:**
- Freeze the enrolled database inventory and readiness scope.
- State whether partial recovery publication is allowed while the service remains unavailable.
- Define deterministic resume behavior after partial progress.
- Ensure the manifest never implies global readiness when only a subset was reconciled.

## 4. Areas that passed this review pass

The following aspects are directionally sound in the current draft, subject to implementation proof:

1. **D1 dedup direction:** receipt ID is the journal deduplication key; one matching entry is reused, duplicates/conflicts fail closed.
2. **D2 ordering distinction:** global journal sequence is append order, not SQLite commit order; per-database chain remains independent.
3. **D3 serialization intent:** rank 2 spans the normal same-database operation, reducing the chance of a later same-DB transition overtaking an earlier pending publication.
4. **Tx1 separation:** mutation and receipt are intended to commit together; publication occurs afterward.
5. **Tx2 lock correction:** rank 3 is reacquired only after ranks 4 and 5 are released.
6. **Rank-6 qualification:** rank 6 is not falsely described as excluding normal mutations; startup singleton/request gate is the intended exclusion mechanism.
7. **D5 lifecycle:** runtime recovery is explicitly prohibited; READY follows startup recovery.
8. **Fail-closed posture:** the draft generally avoids choosing a file by timestamp or silently manufacturing a new baseline.

These are specification-level observations, not runtime or test evidence.

## 5. Source and evidence boundary

The review fetched the exact target specification at commit `1bae0791b31e7673273256bc27edf89681160aa7`, the approved D1–D5 decision record, the REV8/REV11 protocol correction, and the application source files:
- `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py`
- `APEX-1M-Foundation-Remediated-v0.3.0/app/database_identity.py`
- `APEX-1M-Foundation-Remediated-v0.3.0/app/content_integrity.py`

The source inspection is consistent with the prior implementation-gap assessment: the inspected application package contains the existing SQLite database and external integrity-baseline design, not the new receipt/journal/manifest publication service specified here. This review does not claim the new protocol is implemented.

No code was executed. No crash-injection, concurrency, filesystem durability or dynamic adversarial tests were run. All findings are protocol reasoning against the written specification. The review does not close any original B-18 finding.

## 6. Required next gate

Before another specification revision is accepted:

1. Resolve AR-01 with a defensible durable-tail/torn-write distinction.
2. Define the crash-consistent manifest/anti-rollback-anchor transition for AR-02.
3. Specify authenticated Tx2 lifecycle evidence for AR-03.
4. Specify durable nonce reservation/retry semantics for AR-04.
5. Freeze multi-database recovery/readiness semantics for AR-05.
6. Update the crash matrix and acceptance criteria to test the resolved cases.
7. Obtain a fresh adversarial review against the resulting exact commit.

Do not begin implementation based on this draft. Do not change B-18, G1, Phase B, Phase 2.3, DEMO or live-execution authorization.

**Final verdict: NOT ACCEPTED AS IMPLEMENTATION-READY.** Retain as an architecture draft; B-18 remains BLOCKED; SHADOW_SIM ONLY.
