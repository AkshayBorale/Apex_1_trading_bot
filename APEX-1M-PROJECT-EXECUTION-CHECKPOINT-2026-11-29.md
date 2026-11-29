# APEX-1M Project Execution Checkpoint
Date: 2026-11-29
Project lead: ChatGPT (project planning and review)
Repository: https://github.com/AkshayBorale/Apex_1_trading_bot
Checkpoint branch: remediation/f7-trusted-clock-boundary

## 1. Product goal

Build APEX-1M as an intelligent, risk-controlled, multi-asset algorithmic trading research and execution product. The intended instruments are XAUUSD, BTCUSD and ETHUSD. The product must identify and rank opportunities, recognize market regimes, size positions according to risk, reject unsuitable conditions, simulate trades accurately, preserve auditable decision evidence, and demonstrate repeatable performance across market conditions.

This is not merely an indicator or signal generator. The intended end-to-end workflow is:

Market data -> market intelligence/regime -> strategy decision -> risk approval/rejection -> execution simulation -> evidence and learning -> performance reporting.

Target strategy configuration:
- Hybrid trend + breakout + range.
- M5 directional context and M1 entry.
- 0.5% equity risk per trade.
- Minimum intended risk/reward 1:2.
- Maximum 5 trades/day.
- Maximum 1 concurrent position.
- Daily drawdown lock 2%.
- Three consecutive losses trigger a 30-minute cooldown.
- No martingale or grid.

These are product requirements, not claims of proven profitability.

## 2. Current verified repository snapshot

As inspected on 2026-11-29:
- PR #1 is open, draft and unmerged: https://github.com/AkshayBorale/Apex_1_trading_bot/pull/1
- PR #3 is open, draft and unmerged: https://github.com/AkshayBorale/Apex_1_trading_bot/pull/3
- PR #3 head at inspection: cad418bc6a310273c16a427c889dfc6a9167a858
- F-7 migration implementation commit: a66771d1dfa6111c7cf6d08c9753b742883873b9
- GitHub Actions run #145 on cad418b completed successfully: https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46274374019
- PR #3 report records 195 evidence-interface tests, 740 application tests, compile/static audits passing, and 19/21 mutation probes detected. Prior CI evidence has a different mutation count; reconcile before acceptance.
- F-7 report status is CONDITIONAL PASS for code-level mitigation; production deployment acceptance remains pending host validation.
- The latest cad418b change corrects report commit SHAs; it does not change runtime functionality.

Do not infer that every product module is freshly accepted from these results. Module implementation and integration status must be audited against current branch code and exact-commit evidence.

## 3. F-03 verification gaps requiring closure

Code review of tests/test_f02_migration_tamper.py identified these concrete test-quality gaps:
1. Crash tests use in-memory MemoryAnchor rather than a persistent anchor surviving process restart.
2. One crash/reopen test catches arbitrary exceptions rather than asserting the precise expected outcome.
3. The test named test_tampered_payload_digest_rejected modifies content_hash, not payload_sha256.
4. Crash tests do not comprehensively assert database digest, checkpoint digest, anchor digest and generation for each crash point.
5. Schema verification should explicitly cover records, recovery_state and recovery_nonces structures and constraints.
6. Migration intermediate crash states need a precise, safe recovery procedure. Do not blindly reset or rewrite checkpoint/anchor.

These gaps prevent independent acceptance of F-03. They do not alone prove a production exploit or that the migration implementation is defective.

## 4. Execution roadmap

### M0 — Foundation closure
- Close F-03 test/recovery evidence gaps.
- Reconcile F-7 report, mutation counts and exact-commit CI evidence.
- Obtain independent security review.
- Freeze accepted foundation components; reopen only for reproducible defects.
- Keep production-host deployment readiness separate from offline code acceptance.

### M1 — Market data acceptance
- Audit MD-01 timestamp/data trust boundaries and establish its exact status.
- Validate XAUUSD, BTCUSD and ETHUSD normalization.
- Test missing, delayed, duplicate and out-of-order ticks.
- Establish deterministic replay and dataset provenance.

### M2 — End-to-end SHADOW_SIM integration
- Connect validated market data to strategy.
- Produce BUY, SELL or NO-TRADE decisions with explanations.
- Apply position sizing, stop-loss, take-profit and risk gates.
- Simulate entry, exits, costs and trade lifecycle.
- Persist complete decisions and results in the evidence layer.
- Produce machine-readable and human-readable reports.

Acceptance: one reproducible, fully auditable simulated trade lifecycle with risk controls enforced and no broker connectivity. Extend to all three assets after one instrument's vertical slice is accepted.

### M3 — Historical validation
- Run historical backtests with spread, commission and slippage modelling.
- Report expectancy, win rate, profit factor, drawdown, trade frequency and exposure.
- Segment by instrument and market regime.
- Prevent look-ahead/data leakage and preserve out-of-sample evaluation.

### M4 — Intelligence and learning
- Integrate local ML models only after deterministic baseline strategy validation.
- Evaluate regime classification and signal-quality scoring.
- Compare models against simple baselines and out-of-sample data.
- Keep model decisions explainable and auditable.

### M5 — Demo readiness
- Separate operational-readiness review and explicit authorization required.
- No MT5/XM connectivity or demo deployment until explicitly authorized.

## 5. Project execution rules

1. One focused remediation cycle per blocker, followed by independent review.
2. Do not reopen accepted code without reproducible evidence.
3. Every test result and report must identify the exact commit it validates.
4. Never silently waive security findings.
5. Documentation must match implementation and actual test evidence.
6. Begin integration as soon as critical interfaces are accepted; do not wait for cosmetic/non-critical cleanup.
7. Preserve historical evidence; no blind deletion or cleanup.
8. Distinguish three statuses: IMPLEMENTED (code exists), VERIFIED (tests/evidence support it), ACCEPTED (milestone acceptance criteria satisfied).
9. Do not claim an overall completion percentage without a weighted, verified baseline.

## 6. Immediate work orders

### Work order A — F-03/F-7 closure
- Add a file-backed external anchor for migration tests.
- Run genuine subprocess termination/restart tests against the same DB, checkpoint and anchor.
- Exercise all seven migration crash-injection points.
- Assert exact expected exceptions or successful resumptions; no generic exception swallowing.
- Assert database/checkpoint/anchor digest and generation consistency after every crash.
- Add a true payload_sha256 tampering test.
- Validate records, recovery_state and recovery_nonces schema constraints.
- Document safe recovery for every intermediate state; never blindly reset anchor/checkpoint.
- Reconcile mutation probe count discrepancy.
- Obtain exact-commit CI and independent review.
- Keep PR #1 and PR #3 draft and unmerged.

### Work order B — end-to-end product integration preparation
- Audit current market-data, strategy, risk, simulation and evidence interfaces.
- Select one validated historical dataset for a first vertical slice.
- Define deterministic input/output contracts and a reproducible test fixture.
- Implement one complete SHADOW_SIM trade lifecycle after the interface audit.
- Produce trade-level evidence and performance report.

## 7. Non-negotiable safety and repository constraints

- SHADOW_SIM only.
- No MT5/XM or broker connection.
- No OrderSend or broker-facing WebRequest.
- No live execution.
- G1 remains BLOCKED.
- Phase 2.3 remains NOT AUTHORIZED.
- Do not touch VPS, Oracle services, systemd, firewall or Chrony configuration without explicit authorization.
- Existing gold-agent.service on port 8000 and mt5-wine.service Magic=1001 must remain untouched.
- Do not merge PR #1 or PR #3 without explicit user approval.
- No force push or history rewrite.
- Preserve _work/histdata_v100/ (1,610 tracked paths) and evidence-interface-v1.0.0/ (99 tracked paths) until a content/reference audit and explicit approval.

## 8. Next milestone and definition of success

The next major product milestone is the first complete, reproducible, auditable end-to-end SHADOW_SIM trade—not another broad foundation audit.

Success means APEX-1M can analyze validated market data, decide when to trade or abstain, enforce risk limits, simulate execution and costs, persist complete evidence, and report outcomes reproducibly. Profitability must be established through rigorous historical and out-of-sample validation; it is not assumed.

Checkpoint is a planning and status record. It does not authorize merges, deployment, broker connectivity, VPS changes or live execution.
