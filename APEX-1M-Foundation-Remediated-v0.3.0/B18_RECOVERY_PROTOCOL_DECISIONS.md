# APEX-1M — B-18 Recovery Protocol Decisions

Purpose: record proposed recovery/publication protocol decisions arising from the corrected B-18 challenge report (`B18_FINAL_RECOVERY_PROTOCOL_CHALLENGE.md`).

Repository: `AkshayBorale/Apex_1_trading_bot`
Base commit: `0998bd93edd17d0d9b31a0002ffccdbe8b01fd2c` (`review/b18-final-recovery-protocol-challenge`)

Safety: documentation only. B-18 remains BLOCKED; SHADOW_SIM ONLY. No implementation, no REV12, no authorization change, no source modification.

Status labels: every decision below is either `PROPOSED — NOT APPROVED` or `UNRESOLVED — OWNER DECISION REQUIRED`. No decision is implemented, tested, accepted, or authorized. No decision binds the architecture owner.

---

## D1 — Receipt-to-journal idempotency

**Proposed decision.** `receipt_id` is the journal deduplication key. Before append, recovery searches the complete verified journal for that receipt. Exactly one matching entry: validate immutable fields and reuse its sequence. No matching entry: allocate the next sequence while holding the journal lock, append, fsync, then continue. Multiple entries or content mismatch: fail closed; never silently choose one or rewrite history.

This is a proposed closure rule. REV8 does not specify the receipt-to-journal dedup lookup, and no journal exists in source.

Status: `PROPOSED — NOT APPROVED`

---

## D2 — Journal sequence semantics

**Proposed decision (semantics unresolved).** Recommend that `journal_seq` represent durable journal append/publication order, not SQLite commit order. Allocate it only while holding the journal lock, immediately before append. Define what happens after a torn append and how the sequence is reused or advanced; a sequence calculated in memory is not durable merely because it was calculated. Explicitly distinguish a torn, incomplete final frame from a complete valid entry. Do not claim no gaps are possible without defining crash behavior at every allocation/write/fsync boundary.

Whether `journal_seq` represents append order or commit order is not settled by the source documents.

Status: `UNRESOLVED — OWNER DECISION REQUIRED` (journal append order vs. database commit order); `PROPOSED — NOT APPROVED` (allocate under journal lock at append time).

---

## D3 — Per-database ordering

**Proposed decision.** Preserve the per-database predecessor/successor chain. A later committed mutation must not be published in a way that makes an earlier committed but unpublished receipt impossible to reconcile. If the protocol cannot determine a safe order, fail closed rather than inventing one.

Status: `PROPOSED — NOT APPROVED`

---

## D4 — Manifest reconciliation

**Proposed decision.** Define behavior for: journal ahead of manifest; manifest equal to journal; manifest behind journal; manifest ahead of journal; manifest/journal disagreement; receipt/journal disagreement; duplicate receipt IDs; pending receipt whose database has since advanced.

Do not assume every mismatch can be automatically repaired. State the evidence required before republishing: authenticated journal/manifest state, verified predecessor chain, resolved receipt/journal agreement, and owner determination for conflicts. Automatic repair of any mismatch is not approved; unreconciled mismatches fail closed.

Status: `UNRESOLVED — OWNER DECISION REQUIRED`

---

## D5 — Recovery serialization and lifecycle

**Proposed decision (lifecycle unresolved).** Preserve the REV11 lock-order constraints. Do not reintroduce acquisition of a lower-ranked lock while holding a higher-ranked lock. Do not assert that rank 6 excludes normal mutations unless every relevant mutation path actually participates in that exclusion protocol.

Whether recovery is startup-only or can run while requests are served is unresolved; record it as an approval blocker.

Status: `UNRESOLVED — OWNER DECISION REQUIRED` (recovery lifecycle); `PROPOSED — NOT APPROVED` (lock-order preservation).

---

## Decision status summary

| Decision | Label |
|----------|-------|
| D1 — Receipt-to-journal idempotency | `PROPOSED — NOT APPROVED` |
| D2 — Journal sequence semantics | `UNRESOLVED — OWNER DECISION REQUIRED` (order); `PROPOSED — NOT APPROVED` (allocation under lock) |
| D3 — Per-database ordering | `PROPOSED — NOT APPROVED` |
| D4 — Manifest reconciliation | `UNRESOLVED — OWNER DECISION REQUIRED` |
| D5 — Recovery serialization and lifecycle | `UNRESOLVED — OWNER DECISION REQUIRED` (lifecycle); `PROPOSED — NOT APPROVED` (lock order) |

No proposed decision may be represented as implemented, tested, accepted, or authorized. No owner decision has been made.

---

## Consistency limits

- No crash injection, concurrency testing, or dynamic exploit testing was performed; all scenarios are hypothetical.
- No claim is made that sequence gaps or duplicates are impossible.
- Receipt lookup alone does not solve all crash cases; manifest reconciliation requires authenticated evidence and defined conflict handling.
- Original B-18 finding IDs and severities are preserved in the challenge report; no finding is marked closed.
- No source, test, CI, configuration, runtime, database, deployment, or historical/baseline files are changed.
