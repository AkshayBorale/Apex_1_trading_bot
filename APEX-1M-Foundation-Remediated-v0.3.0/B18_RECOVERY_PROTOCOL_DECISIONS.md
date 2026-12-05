# APEX-1M — B-18 Recovery Protocol Decisions

Purpose: record the architecture-owner direction approved in chat on 2026-12-05, following review of the corrected B-18 recovery challenge and the D1–D5 recommendation set.

Repository: `AkshayBorale/Apex_1_trading_bot`
Decision-record baseline: `d6f97014cb93a862fb06723995dd36fe5fc24728`
Owner approval scope: architecture direction for D1–D5 only.

## Approval and authority boundary

**D1–D5 architecture direction: APPROVED BY THE USER.**

This approval selects the direction below for the next specification step. It does not establish that the protocol is complete, internally proven, implemented, tested, or ready for production. Detailed state transitions, crash semantics, data schemas, concurrency behavior, and acceptance criteria must still be written and independently reviewed.

**Not authorized:** source implementation, test/code changes, database migrations, deployment, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, Phase B, Phase 2.3, DEMO, live execution, or any safety-gate/authorization change.

**Safety remains:** SHADOW_SIM ONLY. B-18 BLOCKED. G1 BLOCKED. Original B-18 findings remain open. PR #1 and PR #3 remain untouched.

---

## D1 — Receipt-to-journal idempotency

<badge>APPROVED DIRECTION</badge>

**Owner decision:** `receipt_id` is the unique journal deduplication key.

Required protocol behavior:

1. Before appending for a committed receipt, recovery scans the complete, integrity-verified journal for `receipt_id`.
2. If exactly one entry exists, verify its signature, journal-chain position, database identity/role, operation ID, nonce, predecessor and successor hashes/sequences, and all other immutable receipt-bound fields. Reuse that entry and its `journal_seq`; do not append another.
3. If no entry exists, recovery may append one only after verifying the receipt and predecessor state, while holding the journal serialization lock.
4. If more than one entry exists, any immutable field conflicts, or the journal cannot be completely verified, fail closed. Never select an arbitrary duplicate, silently rewrite history, or continue to manifest publication/Tx2.
5. The implementation specification must define how a torn final frame is distinguished from a complete valid entry and how the journal scan proves completeness.

This is an approved design direction, not an existing REV8 capability. No journal or recovery implementation currently exists in source.

## D2 — Journal sequence semantics

<badge>APPROVED DIRECTION</badge>

**Owner decision:** `journal_seq` represents durable journal append/publication order, not SQLite database commit order.

Required protocol behavior:

1. Allocate the next sequence only inside the serialized journal append operation, under the journal lock, immediately before writing the frame.
2. A sequence value held only in memory is not considered allocated durably.
3. A complete, valid, authenticated journal frame is authoritative evidence that the sequence has been consumed, even if the process crashed before acknowledging the append.
4. An incomplete/torn final frame must be detected by the framing/checksum rules and handled by a specified recovery procedure. The specification must define when truncation to the last verified frame is safe and whether the incomplete frame's sequence is reused. No sequence may be silently skipped or reused when a complete valid entry already exists.
5. The journal hash chain and sequence continuity must be verified before new appends. Corruption or ambiguity fails closed.
6. Per-database predecessor/successor order is a separate invariant; global append order must not be misrepresented as database commit order.

The above selects append order and append-time allocation. Exact torn-write, fsync-boundary, and filesystem durability semantics remain specification work and must be independently challenged.

## D3 — Per-database ordering

<badge>APPROVED DIRECTION</badge>

**Owner decision:** preserve each database's predecessor/successor chain and never publish a later state in a way that makes an earlier committed but unpublished receipt impossible to reconcile.

Required protocol behavior:

1. A successor must bind to the authenticated predecessor hash and sequence for that same database.
2. A pending committed receipt must be reconciled before a later mutation on that database can be published if publishing the later mutation would obscure or invalidate the earlier transition.
3. Recovery must not infer ordering from wall-clock timestamps or global journal sequence alone.
4. If multiple pending transitions exist for one database, recovery must establish their predecessor chain and process only the uniquely justified order.
5. Any gap, fork, mismatch, or ambiguous predecessor relationship fails closed and requires an explicit recovery/owner process; do not invent a chain.

The exact coordination mechanism and interaction with the database mutation gate must be specified before implementation.

## D4 — Manifest reconciliation

<badge>APPROVED DIRECTION</badge>

**Owner decision:** manifest reconciliation requires authenticated evidence and verified chain continuity. Unresolved disagreement fails closed; no generic automatic repair is authorized.

The detailed specification must cover all of these cases:

- Journal ahead of manifest.
- Manifest equal to journal.
- Manifest behind journal.
- Manifest ahead of journal.
- Manifest and journal disagree on sequence, hash, identity, or content.
- Receipt and journal disagree.
- Duplicate `receipt_id` values.
- A pending receipt exists while the database has subsequently advanced.
- Missing, malformed, truncated, or unverifiable journal/manifest state.

Before republishing a manifest, require:
1. Authenticated journal and manifest evidence under the approved trust model.
2. Complete journal-frame, signature, sequence, and hash-chain verification.
3. Verified per-database predecessor/successor continuity.
4. Exactly one valid receipt-to-journal relationship for the transition.
5. A uniquely determined target state.

If any required evidence is absent or conflicting, fail closed and preserve evidence for operator review. Do not repair by trusting whichever file has the newest timestamp, highest apparent sequence, or most convenient contents.

The source of truth and exact recovery action for every permutation must be explicit in the specification. This approval does not declare those cases already solved.

## D5 — Recovery serialization and lifecycle

<badge>APPROVED DIRECTION</badge>

**Owner decision:** recovery is startup-only and must complete successfully before the service accepts normal requests.

Required protocol behavior:

1. The service must establish an enforceable singleton/service-start gate before recovery begins.
2. Request acceptance remains disabled until recovery completes and all required database, journal, manifest, and receipt invariants are verified.
3. If recovery fails or encounters an unresolved state, the service remains unavailable for normal mutations and reports a fail-closed condition.
4. Runtime recovery while normal requests are being served is out of scope for this design. It requires a separate quiescence and concurrency design and separate owner approval.
5. Preserve the REV11 lock-order constraints. Never acquire a lower-ranked lock while holding a higher-ranked lock.
6. Do not claim rank 6 excludes normal mutations unless every relevant mutation path actually participates in the same enforced exclusion protocol.
7. Define multi-database lock acquisition order using a deterministic canonical database identity ordering.

The startup-only choice is approved as the target lifecycle. The actual singleton, request gate, lock implementation, and failure behavior do not exist merely because this decision has been recorded.

---

## Consolidated owner decision status

| Decision | Owner-approved direction | Remaining specification work |
|---|---|---|
| D1 — Receipt/journal idempotency | `receipt_id` dedup; verify one matching entry; reuse its sequence; fail closed on duplicates/conflicts | Exact immutable field binding, complete scan and torn-tail handling |
| D2 — Journal sequence | Durable append/publication order; allocate under journal lock immediately before append | Torn-write, fsync, recovery and sequence reuse rules |
| D3 — Per-database ordering | Preserve predecessor chain; do not publish a later transition that makes an earlier receipt unreconcilable | Pending-transition scheduling and mutation gating |
| D4 — Manifest reconciliation | Authenticated evidence and verified continuity; conflicts fail closed; no generic auto-repair | Exhaustive state matrix and action for every case |
| D5 — Recovery lifecycle | Startup-only; service does not accept requests until recovery succeeds; preserve lock order | Singleton enforcement, request gate, lock implementation and failure semantics |

## Next authorized work

The next permitted work is **specification-only**:

1. Produce one consolidated B-18 recovery/publication protocol specification implementing these owner-approved directions.
2. Include explicit state machines, receipt/journal/manifest schemas, trust assumptions, lock ownership and acquisition/release tables, startup gate semantics, and complete crash/interleaving matrices.
3. Define every allocation/write/fsync/rename/commit boundary and the exact restart action after each.
4. Include multi-database and same-database concurrent interleavings, duplicate/replayed receipt cases, malformed/torn state, and rollback cases.
5. Derive objective acceptance criteria and independent adversarial review cases.
6. Independently review the specification against REV8, REV11, the corrected challenge report, and this decision record.

No source code, tests, database schema, CI, runtime, deployment, or broker integration may be changed in this next step. A separate explicit authorization is required before any implementation.

---

## Evidence and limitations

- This record captures the user's approval of the D1–D5 direction on 2026-12-05.
- It does not claim that any protocol behavior has been implemented or dynamically tested.
- Earlier crash matrices and interleavings remain hypothetical until executed against an authorized implementation.
- Original B-18 findings and severities remain open; this decision record does not close or downgrade any finding.
- B-18 remains BLOCKED and G1 remains BLOCKED.
- SHADOW_SIM ONLY. Phase B, Phase 2.3, DEMO, and live execution remain NOT AUTHORIZED.
