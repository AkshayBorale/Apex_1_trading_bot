# APEX-1M Remediation Checkpoint — 2026-11-29

## Repository state

- Repository: `AkshayBorale/Apex_1_trading_bot`
- Active remediation PR: [PR #1](https://github.com/AkshayBorale/Apex_1_trading_bot/pull/1)
- PR state at checkpoint: open, draft, unmerged
- Branch: `remediation/f4-structured-mutation-classifier`
- Previous verified code HEAD: `e46d438b0a7dd32de9697caab49b17e5b70b94c0`
- Current PR head at latest checkpoint refresh: `57e42155a081bafa09d01cf344771a1b48ef67b8`
- Base branch: `feature/market-data-engine-v1.0.0`
- Previous exact-HEAD CI: [run #85](https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46264130745), successful
- Previous evidence: 740 application tests; 138 v1.0.1 tests; 21/21 mutation probes; both static audits and compilation passed.
- Previous CI artifact: ID `15311218443`; SHA-256 `af5fa114dabd52d259efde024957c388e1f5ceb6635557d19573a58cf33dc9b2`.

Run #86 also passed on checkpoint commit `c674158574019ec616d5f46a55fdddee5408a334`: 740 application tests, 138 v1.0.1 tests, 21/21 mutation probes, static audits/compile pass. Artifact ID `15311811062`; SHA-256 `e72290dff679cd1f5cc0ba0855b1364bf93d70641a74ec3b094b8f1868d933ad`. The subsequent F-7 design note and verification-report refresh commits are documentation-only; no runtime or test code changed after the successful run #86 tested commit.

## Finding status

### F-4 — mutation classifier

Implemented in PR #1. Mutation outcomes use JUnit testcase-level evidence; a mutation is KILLED only when the exact intended testcase has the expected single assertion failure. Baseline health, setup errors, unrelated failures, skips and missing XML are checked explicitly. Negative controls are included.

### F-7 — caller-supplied clock poisoning

**Reproduced; not mitigated.** The test demonstrates that a caller-supplied 2099 timestamp can advance the validation-time watermark and cause later legitimate records to fail as rollback.

The current v1.0.1 API still accepts caller-supplied `now` in `validate_evidence()` and `validate_and_consume_evidence()`. `freshness_failures()` and `sequence_failures()` rely on that value. `SECURITY_LIMITATIONS.md` correctly records that this is not an independent clock guarantee.

A design-only specification has now been added at `design/evidence-interface-v1.0.1/F7_TRUSTED_CLOCK_DESIGN.md`. The v1.0.1 `reports/TEST_RESULTS.md` was refreshed to identify run #86 and its artifact. It records the required trusted-adapter contract, fail-closed behavior, monotonic/restart semantics, and adversarial test matrix. It explicitly does not claim mitigation.

A call-site inventory was performed across all 19 v1.0.1 Python test modules. The clock flows through `validate_evidence()`, `validate_and_consume_evidence()`, `freshness_failures()`, `sequence_failures()`, and `ReplayStore._persist_validated(validated_at=...)`. The same immutable trusted sample must be used end-to-end.

Next engineering task: approve and implement a trusted clock boundary before changing runtime code. The clock must not be sourced from evidence or an untrusted caller; enforce timezone validity, bounded skew, monotonicity, and fail-closed handling for discontinuity/implausible values. Add deterministic tests for future poisoning, past/future skew, rollback, discontinuity, and safe recovery after clock faults. Review all public call sites and persistence timestamp paths so the same trusted instant is used consistently. Do not call F-7 fixed until independent review and exact-HEAD CI pass.

## Repository cleanup inspection

No deletion was performed.

- `_work/histdata_v100/`: 1,610 tracked paths. This is a substantial archive containing source, tests, datasets/CSV, JSON manifests, XML evidence, ZIP packages, PDFs, review packages and handover records. Blind deletion risks loss of unique historical evidence.
- `APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/`: 99 tracked paths, including the v1.0.0 implementation, tests, fixtures, reports, and a packaged ZIP.

Recommendation: preserve these paths pending a content/reference audit and explicit owner approval. Prefer marking the old implementation as historical/superseded or moving it into a deliberate archive only after confirming every unique artifact is retained. Do not remove either directory based solely on duplicate counts.

## Safety and release boundaries

- Offline synthetic evidence interface only.
- SHADOW_SIM only.
- No MT5/XM connection, broker communication, order submission, or live execution.
- G1 remains BLOCKED.
- Phase 2.3 remains NOT AUTHORIZED.
- No merge or release acceptance implied by this checkpoint.

## Next sequence

1. Approve the deployment trusted-time source and host-adapter trust boundary. The repository currently has no production trusted-time provider; a fake or arbitrary caller-supplied clock would not mitigate F-7.
2. Implement the clock abstraction/adapter contract and fail-closed behavior in a separate, reviewable change.
3. Add adversarial clock tests and regression tests for replay persistence/watermark consistency.
4. Run full offline tests, mutation probes, static audits, and compile checks; capture exact-HEAD artifacts.
5. Obtain independent review before changing the F-7 status.
6. Conduct a path/reference/content audit of the two historical directories; request explicit deletion approval only if archival alternatives are insufficient.
7. Keep PR #1 draft and unmerged until findings and evidence are reviewed.

