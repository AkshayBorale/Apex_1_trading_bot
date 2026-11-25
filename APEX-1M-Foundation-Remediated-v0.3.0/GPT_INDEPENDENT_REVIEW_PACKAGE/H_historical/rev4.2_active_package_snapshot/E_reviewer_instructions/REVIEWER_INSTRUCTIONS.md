# Independent Review Instructions — APEX-1M Revision 4.2

**Project:** v0.4.0 Offline Release Candidate  
**Documentation:** APEX-PD-001 Revision 4.2  
**Review scope:** Technical mathematics, architecture, risk, database/security, documentation consistency and evidence.  
**Gate:** G1 remains **[BLOCKED]**. This package does not authorize implementation, Phase 2.3, broker access, deployment, or trading.

## Review the actual artifacts

1. Start with `A_review_summary/REVISION_4_2_FINAL_HANDOVER_REPORT.md`, `FIVE_FINDING_TRACEABILITY.md`, and `REVIEW_DECISIONS_REQUIRED.md`.
2. Review the three source documents under `B_source_documents/`. The three-database writer topology and backup design are proposals, not implemented v0.4.0 features.
3. Inspect `C_code_test_evidence/app/`, `tests/`, and `tools/static_audit.py` as the unchanged candidate. Run only the offline commands listed in `TEST_REPORT.md` if reproducing the recorded environment.
4. Read `E_reviewer_instructions/FUTURE_ARCHITECTURE_TEST_MATRIX.md`. All future architecture tests are `[REQUIRED — NOT EXECUTED]`; do not treat them as passing candidate tests.
5. Verify package-relative hashes in `SHA256SUMS.txt`. The manifest file itself is intentionally excluded from its own entries; its digest is reported separately in the final handover report.

## Questions for the independent reviewer

- Are the cost equations dimensionally valid for both tick-value and verified contract-value paths, and are the XAUUSD/BTC/ETH fixture calculations reproducible?
- Does the executable-price basis avoid spread/slippage double-counting? Are account-currency conversion, commission scope, swap treatment and conservative rounding explicit enough to fail closed?
- Is the empirical allowance and uncertainty description statistically defensible without claiming future coverage? Does any breach above 1× suspend immediately, with >2× serving only as severity escalation?
- Can the writer model actually be enforced by OS identities and file/WAL/SHM/parent-directory permissions? Is research strictly read-only, and is same-identity fallback excluded?
- Does backup generation synchronization establish a compatible logical point across three independent SQLite files? Are canonical hashing, HMAC, crash behavior and single-pointer restore publication sufficient under the stated filesystem assumptions?
- Are the 16 blocker entries distinct, testable, correctly mapped and honestly open?
- Are implementation claims separated from design, test evidence and unverified broker assumptions? Are any current references or diagrams contradictory?
- Does the project preserve the 0.5% per-trade pre-trade budget and all capital-protection invariants, while clearly disclosing that actual loss can exceed planned risk under gaps or execution discontinuities?

## Status interpretation

`[IMPLEMENTED]` describes code present in the candidate. `[TESTED]` requires an executed test and retained result. `[VERIFIED]` requires reproducible or independent evidence. `[DESIGN]`, `[ASSUMPTION]`, `[UNVERIFIED]`, `[PARTIAL]`, `[BLOCKED]`, and `[REQUIRED — NOT EXECUTED]` are not implementation or pass claims. The only current blocker register is `B_source_documents/PHASE_2_3_BLOCKERS.md`; any root copy is a synchronized mirror.

No reviewer action changes G1. Only the project owner can authorize a gate transition after independent review.
