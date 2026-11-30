# INT-001 Remediation Round 6 — Terminal Outcome Classification

**Work order:** INT-001 — End-to-End Product Integration  
**Base commit:** `ec6e03ccab9abc982f7f06a6f776ed34c35e9dd3` (R5 merge)  
**Branch:** `fix/int001-r6-outcome-classification`  
**Execution mode:** SHADOW_SIM only  
**Status:** MERGED — exact-head CI passed and independent adversarial review approved with non-blocking comments. This is an INT-001 code-remediation milestone, not final product acceptance.

## 1. Findings addressed

### R6-1 — Portfolio preflight outcomes were discarded

The previous `run_portfolio()` loop used `continue` for snapshot rejection, valid strategy `NO_TRADE`, candidate cardinality failure, missing forward bars and metadata failure. It then emitted a generic market-data failure for each symbol without an eligible signal. This could misclassify valid `NO_TRADE` as `DATA_REJECTED`, erase the actual failure stage and hide the reason.

R6 records a terminal `PipelineResult` per symbol at the point of preflight failure and returns that exact result. A no-trade symbol remains a valid `NO_TRADE` outcome. If every symbol exits before simulation, the method returns those recorded outcomes; if other symbols remain eligible, they still proceed through the one shared simulation run.

### R6-2 — Single-symbol false completion

The previous `_completed_result()` always assigned `SIMULATION_COMPLETED`, even when the simulation returned no trade and a rejection. R6 maps the recorded rejection to the pipeline lifecycle state. `SIMULATION_COMPLETED` is now used only when that symbol has an actual simulated trade.

The mapping distinguishes portfolio gates (`STRATEGY_EVALUATED`), approval failures (`APPROVAL_REJECTED`) and other simulation failures (`SIMULATION_REJECTED`).

## 2. Regression tests added

- Portfolio `NO_TRADE` remains `NO_TRADE`.
- Portfolio snapshot failure remains `DATA_REJECTED` with its actual reason.
- A no-trade symbol does not suppress a sibling symbol's successful simulation.
- A single-symbol approval-equity mismatch is reported as `APPROVAL_REJECTED`, not `SIMULATION_COMPLETED`.

Tests use real market-data, strategy and simulation components; failure injection is limited to the specific boundary under test.

## 3. Documentation reconciliation

- The implementation design now explicitly marks its original pre-issued approval diagram as historical and records the R4 engine-owned deferred approval factory as current.
- The interface contract records current approval ownership and terminal-outcome semantics.
- The implementation report no longer claims that no commit was made and records exact R5 CI evidence and the R6 pending checkpoint.
- The test report records R5 exact-head CI and explicitly marks R6 verification pending.
- The changelog records R5 and R6 without claiming R6 acceptance.

## 4. Verification

R5 baseline CI on exact PR head `5ae86cf65b7c91fd1ec579d84f29da04c71e364e`, run #192:
- Application: **795 passed, 1 skipped**.
- Evidence-interface: **134 passed**.
- Compilation and both offline-boundary audits: PASS.
- Mutation checks: **21/21** detected.
- Release-candidate job: SKIPPED.

R6 exact-head verification:
- Reviewed PR head: `7c3b05ca7ee87e07565e2e4983531c2ec4ca37ed`.
- GitHub Actions run #193: SUCCESS — [run 193](https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46478995477).
- Application suite: **799 passed, 1 skipped**.
- Evidence-interface v1.0.1 suite: **134 passed**.
- Compilation: PASS.
- Application static offline-boundary audit: PASS (86 modules).
- Evidence-interface offline-boundary audit: PASS (0 findings).
- Mutation checks: **21/21** targeted mutations detected.
- Release-candidate job: SKIPPED.
- Independent read-only adversarial review: **APPROVE WITH NON-BLOCKING COMMENTS**; no blocking findings.
- PR #7 merged into `remediation/int001-r3-sequential-risk-verification` at merge commit `8bec48f3d27bc4907d5058df915ab99021e34f7f`.

No release, G1 acceptance, profitability, or deployment is claimed.

## 5. Safety boundaries

No MT5/XM connectivity, broker communication, `OrderSend`, `WebRequest`, order submission, live execution, network integration, VPS, systemd, firewall or Chrony changes. No protected Foundation risk/database code is intentionally changed. No strategy profitability or broker-faithful economics are inferred.

G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. R6 passed exact-head CI and independent adversarial review and was merged. Final INT-001 acceptance remains separate and pending.
