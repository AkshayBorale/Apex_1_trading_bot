## INT-001 R7 — portfolio per-symbol fault isolation — 2026-11-30 (merged)

- Merged PR #8 at `330d08a8d030d4e4ea26f0036bf3154df25bd4c2`; exact reviewed PR head: `dbbfc6087724a5866b90fd186335cb850990edfc`.
- Corrected-head GitHub Actions run #197 succeeded: application suite **801 passed, 1 skipped**; evidence-interface v1.0.1 suite **134 passed**; compilation and both offline-boundary audits passed; **21/21** mutation probes detected. Release-candidate job skipped.
- Independent Hermes read-only re-review of the exact corrected head: **APPROVE WITH NON-BLOCKING COMMENTS**. B-1 resolved; one non-blocking observation notes the broad strategy-evaluation exception boundary.
- PR #8 is merged. The CI evidence above is for the exact PR head; a separate post-merge workflow run on the merge commit is **not verified**.
- SHADOW_SIM/offline-only remains unchanged. G1 remains BLOCKED; Phase 2.3 remains NOT AUTHORIZED. Final INT-001 acceptance and strategy/demo validation remain pending.

## INT-001 R7 — portfolio per-symbol fault isolation — 2026-11-30 (merged; historical detail)

- Read-only audit found that `run_portfolio()` raised before result assembly for an unconfigured symbol, contradicting its documented one-result-per-requested-symbol contract.
- Read-only audit also found that an exception from `StrategyEngine.evaluate_engine_snapshot()` escaped the per-symbol loop and aborted the entire portfolio.
- Move unconfigured-symbol rejection into per-symbol preflight and preserve it as `DATA_REJECTED`.
- Convert strategy-evaluation exceptions into explicit per-symbol `STRATEGY_EVALUATED` rejection results while allowing eligible siblings to continue.
- Add regressions for both cases. Hermes read-only review found a stale legacy test still expecting an exception; updated it to assert per-symbol `DATA_REJECTED`, no trades for the invalid symbol, preserved result order and successful XAUUSD sibling. Correction commit: `0ef7e024f0f70bfb3de2e024bec43fe6e43c937f`.
- Hermes' pre-correction run: 19 focused orchestrator tests passed; pipeline 60 passed / 1 failed / 1 skipped; full application 800 passed / 1 failed / 1 skipped; compileall and static audit passed. At that pre-correction stage, corrected-head CI and independent re-review were still pending; both were subsequently completed successfully as recorded above.

## INT-001 R6 — terminal outcome classification — 2026-11-30 (merged)

- Merged PR #7 at `8bec48f3d27bc4907d5058df915ab99021e34f7f` (PR head `7c3b05ca7ee87e07565e2e4983531c2ec4ca37ed`).
- Preserve per-symbol pre-simulation outcomes in `run_portfolio()`; valid `NO_TRADE` results and market-data/strategy/simulation rejections are no longer silently discarded or rewritten as generic failures.
- Keep mixed portfolios independent: a symbol with `NO_TRADE` does not prevent an eligible sibling from entering the shared simulation.
- Classify a single-symbol simulation as `SIMULATION_COMPLETED` only when it contains an actual trade; otherwise map the recorded rejection to the appropriate pipeline state.
- Exact-head CI run #193: **799 passed, 1 skipped** application tests; **134 passed** evidence-interface tests; compilation and both offline audits passed; **21/21** mutation probes detected. Release-candidate job skipped.
- Independent adversarial review: **APPROVE WITH NON-BLOCKING COMMENTS**, no blocking findings.
- SHADOW_SIM/offline-only remains unchanged. G1 remains BLOCKED; Phase 2.3 remains NOT AUTHORIZED.


## INT-001 R5 — typed synthetic approval failure and design reconciliation — 2026-11-30

- Merged PR #6 at `ec6e03ccab9abc982f7f06a6f776ed34c35e9dd3`.
- Fixed the missing `SyntheticApprovalRejectionError` import and added portfolio/single-symbol builder-failure regressions.
- Marked the R3 pre-computed equity trajectory superseded and documented the R4 engine-owned deferred approval factory.
- Exact PR-head CI run #192 (`5ae86cf65b7c91fd1ec579d84f29da04c71e364e`): **795 passed, 1 skipped** application tests; **134 passed** evidence-interface tests; compilation and both offline audits passed; **21/21** mutation probes detected. Release-candidate job skipped.
- SHADOW_SIM/offline-only remains unchanged. G1 remains BLOCKED; Phase 2.3 remains NOT AUTHORIZED.

## INT-001 R4 — engine-owned sequential portfolio approvals — 2026-11-30

- Merged PR #4 (`01b52583c5c739597cae7d95c2e5fdc8cc33d303`) into `remediation/int001-r3-sequential-risk-verification`; merge commit `8f738e9a601ea3bcd8864e4d74bbd515e8a279fa`.
- Removed the orchestrator's duplicate `_project_equity_trajectory()` / `_compute_equity_at()` simulation logic.
- Added optional `approval_factory` to `TradeSimulationEngine.run()`. The engine invokes it only after portfolio gates and supplies the actual entry timestamp and engine-computed entry equity.
- Factory-issued approvals are restricted to `RiskApproval` with `RESEARCH_SYNTHETIC` origin. Exceptions and invalid outputs fail closed as visible signal rejections; externally supplied approval mappings remain supported.
- Added `tests/pipeline/test_portfolio_sequential_approval_issuance.py` for sequential equity carry-forward, exact approval timestamp/equity, factory exception isolation, stale-signal non-invocation, invalid factory output, and origin restrictions.
- PR #4 CI run #175: **793 passed, 1 skipped** (application); **134 passed** (evidence-interface); compileall PASS; static audit PASS (86 modules); **21/21** mutation probes detected.
- R3's equity-projection report is retained as historical context and explicitly marked superseded. See `INT001_REMEDIATION_ROUND4_REPORT.md`.
- SHADOW_SIM/offline-only remains unchanged. No broker/MT5/XM connectivity or live execution added. G1 remains BLOCKED; Phase 2.3 remains NOT AUTHORIZED; final INT-001 acceptance and strategy/demo validation remain pending.

---

## INT-001 shadow simulation pipeline — 2026-11-30 (commit `116835e076b53018630b34b2a1fcb0`)

- Added `app/pipeline/` orchestration package: `orchestrator.py`, `models.py`, `errors.py`, `config.py`, `approval.py`, `__init__.py` — thin offline Market Data → Strategy → synthetic research approval → Trade Simulation → reporting layer; SHADOW_SIM only, no fallback. Orchestrator captures `summarize()` output into `PipelineResult.report` (SYNTHETIC / HYPOTHETICAL) and enforces `symbol in config.symbols`.
- Added `tests/pipeline/` suite (39 tests, 1 legitimate skip): orchestrator wiring and identity chain, rejection matrix, determinism, Foundation DB isolation, execution-mode enforcement, plus a real positive end-to-end test (`TestPositiveEndToEnd`: genuine SELECTED through real `StrategyEngine.evaluate_engine_snapshot`, pipeline-issued signal and RESEARCH_SYNTHETIC approval, ≥1 terminal trade, identity chain, structured report).
- Added `tests/pipeline/test_pipeline_portfolio.py` — portfolio-wide risk state: `run_portfolio()` submits all selected signals across symbols to a single `TradeSimulationEngine.run()` (shared risk ledger); tests prove one concurrent position across symbols, shared daily trade cap, and order-independent risk outcomes.
- No component API altered; `app/db.py`, `app/risk_engine.py`, `app/config.py`, `app/models.py`, `app/symbol_validator.py`, `app/market_data/*`, `app/strategy/*`, `app/simulation/*` unchanged.
- Zero broker/MT5/XM/network/order-submission code; pipeline never imports `app.risk_engine` or `app.db`; `OPERATIONAL_FOUNDATION` never issued; no new database tables.
- Full suite: 779 passed, 1 skipped (skip = no market data for `UNKNOWN`, retained, not removed to improve count); compileall clean; `tools/static_audit.py` PASS (86 modules).
- Deterministic replay and Foundation DB isolation verified with recorded evidence (`INT001_REPLAY_DETERMINISM_REPORT.md`, `INT001_DATABASE_ISOLATION_REPORT.md`).
- Remediation Round 1 (positive end-to-end test, portfolio-wide risk state, skip-accounting fix, reporting capture, documentation reconciliation) on branch `remediation/int001-p1-portfolio-risk` at commit `e4afeb9`; nothing on commit `116835e` was amended or force-pushed.
- Remediation Round 2 (portfolio-level verification): added `run_portfolio(symbol_times)` with per-symbol evaluation times, shared risk ledger across symbols, real positive integration tests for concurrent position limit, deterministic ordering, reversed order invariance, unconfigured symbol rejection, equity-check constraint documentation, drawdown-lock defense-in-depth documentation, shared report across portfolio results. Added `tests/pipeline/test_pipeline_portfolio_verification.py` (7 tests). Fixed adversarial test data (3 formerly-skipped tests now execute). Full suite: **786 passed, 1 skipped**; compileall clean; static audit PASS.
- SHADOW_SIM-only unchanged. G1 remains BLOCKED; Phase 2.3 remains NOT AUTHORIZED. Acceptance pending project lead review; PR #1 and PR #3 remain open, draft, and unmerged.

## R-1 remediation follow-up — 2026-11-29

- Removed the importable replay-persistence sentinel after independent review demonstrated it could be imported by any same-process module and used to persist forged evidence.
- Made the process-integrity trust boundary explicit in the v1.0.1 security limitations: Python private methods are not privilege separation; untrusted plugins/extensions must not share this process.
- Corrected replay test submissions to use the validated ingestion API with the expected capture identity and preserve the full validation failure set.
- Added synthetic regressions for forged Ed25519 signatures, unknown signing key IDs, invalid HMAC, D_CALLER evidence, untrusted collector identity, and a valid signed control. Each checks the replay high-watermark.
- Migrated the manual volume-boundary test to the validated ingestion path.
- Added the v1.0.1 evidence-interface test suite to the offline GitHub Actions workflow. Exact-commit GitHub Actions run `46208802806` on source commit `7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7` passed: application suite 740/740 and evidence-interface suite 119/119, plus compileall and offline runtime-boundary audit. The later release-candidate job was interrupted by a documentation push; no release or G1 approval is claimed.
- SHADOW_SIM-only remains unchanged. G1 remains BLOCKED; Phase 2.3 remains NOT AUTHORIZED.

# Changelog

## Documentation Revision 4.3 — 2026-11-25

- Complete documentation/design audit; corrected the ETH illustrative price-risk mismatch. Tick value is now `0.01 EUR/tick/unit`, both price-risk paths equal `1.00 EUR`, and the full example is `$2.02532` rounded upward to `$2.03`.
- Added deterministic `Decimal` arithmetic checks for XAU, BTC and ETH fixtures without adding application dependencies or editing application tests.
- Added master findings, blocker, requirements traceability, arithmetic, verification and handover records; reconciled the blocker source of truth and historical report labels.
- Made explicit that caller-provided reconciliation references, dates, equity, P&L and snapshots do not establish broker evidence. Added design requirements and implementation blockers; no code changes or authorization.
- Kept application v0.4.0, SHADOW_SIM-only boundary, G1 BLOCKED and Phase 2.3 NOT AUTHORIZED. The folder name v0.3.0 is documented as historical provenance.

## 0.4.0 — consolidated independent-audit remediation

Closes all nine confirmed v0.3.0 audit findings in one cycle.

- Book a closing deal whose logical trade was opened on an earlier broker date; reject a close that
  predates its entry; persist logical-trade entry provenance. (P1-1)
- Add `release_reservation_after_reconciliation` and restart support for broker-confirmed-absent claims so a
  dispatched reservation can no longer deadlock the single slot; release stays audit-linked and
  evidence-gated, never time-based. (P1-2)
- Correct the SELL `pnl_realized_estimate()` sign and reject malformed SL/TP geometry. (P2-1)
- Bound day-start drawdown denominators against observed equity and reject an APEX allocation jump at
  rollover. (P2-2)
- Restrict unauthorized rollover gaps to weekends, require an explicit authorization for weekday gaps, and
  archive the outgoing broker day losslessly. (P2-3)
- Count unresolved net-negative partial closes toward the loss-streak breaker and block new entries when
  they exceed the reconciliation window or cross a broker date. (P2-4)
- Require an explicit, auditable `db_path` for any approval and bind it from positional or keyword calls.
  (P2-5)
- Require entry/SL/TP prices to align to the broker tick grid. (P2-6)
- Use the hardened connection factory (WAL, `synchronous=FULL`, foreign keys, bounded cache) for restart
  reconciliation. (P2-7)
- Schema version 8: `daily_risk_state_history` and logical-trade provenance timestamps; three new protected
  constants. No existing limit relaxed; no test skipped or weakened.
- Update architecture, capital, schema, function map, audit, security, phase-blocker and test documentation.
- No XM/MT5, network, VPS, baseline EA, demo/live, or order routing work performed.

## 0.3.0 — consolidated offline remediation

- Reject broker-date rollback without mutating daily risk state; carry loss streak and active cooldown across broker-day rollover and reset the streak on breakeven.
- Fail closed on malformed risk collections, position snapshots, symbol asset arguments and proposal identity; protect all stale-age limits.
- Make migrations the sole schema mutation path and move SQLite schema through version 7.
- Correct close-deal accounting: unknown gross/components remain NULL; typed signed components reconcile exactly to net and persist currency/unit.
- Add atomic portfolio slot reservation with proposal fingerprint, lease/transition/restart behavior and concurrency regressions.
- Define mid-price entry/SL/TP semantics; add spread once to conservative sizing; align volume grid to broker minimum.
- Add position and proposal validation, estimate-only realized PnL naming, audit intent linkage, HMAC chain verification and append-only triggers.
- Add dependency-free static boundary scanner, pinned CI pytest dependency and offline quality workflow.
- Update architecture, capital, schema, audit, test, security and release documentation.
- No XM/MT5, network, VPS, baseline EA, demo/live, or order routing work performed.

## 0.2.2 — strict numeric input types

- Reject bool and non-real coercible values before numeric conversion at broker property, risk gate, database mutation, and model snapshot boundaries.
- Reject Boolean position magic identifiers before any integer coercion in the risk gate.
- Add parameterized regressions for broker properties, risk context/proposal, database inputs and model boundaries.

## 0.2.1 — broker-driven Gold contract economics

- Removed the fixed XAU contract-size assumption and propagated broker-validated contract size into risk sizing.

## 0.2.0 — controlled offline remediation

- Added broker symbol identity binding, immutable risk policy, transactional migrations, logical close-deal identity, portable RSS test and required documentation.

## Revision 4.2 — 2026-11-25

Documentation/design correction: cost units and examples recalculated; q99×2.58 claim removed; any statistical allowance breach now suspends immediately; one OS-enforced writer per database with read-only research; single-file fallback and unsupported wall-clock claims withdrawn; backup/restore uses a canonical external manifest and one active-generation pointer. v0.4.0 application and tests unchanged. G1 remains blocked.
