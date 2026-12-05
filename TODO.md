# APEX-1M — Master Engineering Backlog

Statuses: `[x]` verified complete; `[ ]` not complete; `[~]` in progress; `[!]` blocked/authorization gate. This is a planning index, not proof of completion. Reconcile against current source, tests, PRs, CI, and blocker register.

## Recorded checkpoint (verify live)
- Candidate: `phase0/canonical-candidate-v1`
- SHA: `6322fe528dee9a74f1aa8adff8d975fd79063f4a`
- PR #21: https://github.com/AkshayBorale/Apex_1_trading_bot/pull/21 (recorded open/unmerged)
- CI run #241: https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/47560169776 (recorded required checks successful; packaging skipped)
- Independent review and formal owner acceptance were not recorded; Phase 0 not complete at checkpoint.
- Blocker register was recorded as Revision 4.3 with 26 blocked items; re-read actual file.

## P0 — Canonical foundation acceptance
- [ ] P0-001 Re-verify blocker register, candidate branch/SHA, PR #21, workflow definitions, exact-head CI.
- [ ] P0-002 Obtain independent adversarial review of exact candidate SHA. Hermes cannot review its own work as independent.
- [ ] P0-003 Triage findings with severity, evidence, reproduction, and remediation.
- [ ] P0-004 Fix approved findings without weakening invariants; rerun gates on exact resulting SHA.
- [ ] P0-005 Reconcile stale report/PR references and accurately state packaging status.
- [ ] P0-006 Obtain owner acceptance naming exact SHA, conditions, and residual risks.
- [ ] P0-007 Mark Phase 0 complete only after all preceding items pass.

## REL — Reliability and trust
- [x] REL-001 Verify DB identity/migration invariants and adversarial tests.
- [ ] REL-002 Complete HMAC key-custody remediation with fail-closed evidence.
- [ ] REL-003 Define trust roots and broker-origin authenticity boundaries.
- [ ] REL-004 Define external audit-chain head anchoring and verification.
- [ ] REL-005 Test crash consistency, WAL recovery, backup/restore, filesystem durability.
- [ ] REL-006 Validate OS identity/ACL isolation and least privilege.
- [ ] REL-007 Run external SAST/dependency audit and triage.
- [ ] REL-008 Measure Linux RSS/resource use under representative workloads.
- [ ] REL-009 Validate independent evidence freshness/provenance.
- [ ] REL-010 Reconcile single-DB implementation vs proposed multi-DB topology; no migration without approved design/recovery plan.

## MD — Historical data and market data
- [ ] MD-001 Define data sources, rights, provenance, and acquisition records.
- [ ] MD-002 Define canonical symbol identity and broker mapping for XAUUSD/BTCUSD/ETHUSD.
- [ ] MD-003 Establish timestamp/timezone authority and broker-date validation.
- [ ] MD-004 Create immutable dataset manifests, hashes, schema versions, provenance.
- [ ] MD-005 Audit gaps, duplicates, ordering, malformed records, and sessions.
- [ ] MD-006 Validate tick-to-bar and M1/M5 construction independently.
- [ ] MD-007 Establish chronological development/validation/untouched holdout and leakage checks.
- [ ] MD-008 Qualify spread/session realism; label synthetic data accurately.
- [ ] MD-009 Publish qualification report with limitations.

## STR — Strategy and portfolio
- [ ] STR-001 Verify all five strategy families remain implemented.
- [ ] STR-002 Validate M5 context/M1 entry and missing/boundary cases.
- [ ] STR-003 Define entry, invalidation, stop, target, rejection semantics per strategy.
- [ ] STR-004 Validate regimes, sideways avoidance, and transitions.
- [ ] STR-005 Validate per-symbol and shared portfolio equity/exposure/daily limits.
- [ ] STR-006 Run ablations and parameter sensitivity without holdout optimization.
- [ ] STR-007 Verify no lookahead, leakage, duplicate entries, or scope cuts.
- [ ] STR-008 Publish research report with costs, sample sizes, uncertainty, limitations.

## SIM — Risk, simulation, evidence
- [ ] SIM-001 Independently verify risk controls and fail-closed behaviour.
- [ ] SIM-002 Validate sizing dimensions, tick value, contract size, min lot, volume step, FX conversion.
- [ ] SIM-003 Qualify commissions, swap, spread, slippage, adverse costs, broker assumptions.
- [ ] SIM-004 Validate stop/target ambiguity, gaps, partial fills/closes, rejected fills where supported.
- [ ] SIM-005 Produce deterministic reports with run manifests and source/dataset provenance.
- [ ] SIM-006 Add adverse-cost/sensitivity scenarios and quantify net expectancy impact.
- [ ] SIM-007 Report drawdown, expectancy, R-multiples, profit factor, recovery, stratified results.
- [ ] SIM-008 Distinguish hypothetical simulation from broker execution evidence.

## ML — Learning and model governance
- [ ] ML-001 Inventory features, classifiers, persistence; classify implemented/partial/design-only.
- [ ] ML-002 Define versioned feature schema and point-in-time correctness.
- [ ] ML-003 Define leakage-safe chronological splits and untouched holdout.
- [ ] ML-004 Implement reproducible training/evaluation after design approval.
- [ ] ML-005 Establish baselines, ablations, calibration, uncertainty.
- [ ] ML-006 Evaluate net-of-cost outcomes and statistical robustness.
- [ ] ML-007 Implement drift monitoring and model provenance.
- [ ] ML-008 Implement guarded promotion/rollback and deterministic fallback.

## REP — Reporting
- [ ] REP-001 Decide dashboard/export stack via architecture decision record.
- [ ] REP-002 Define report schema/versioning/provenance.
- [ ] REP-003 Implement reproducible strategy/simulation/risk/evidence exports.
- [ ] REP-004 Validate report arithmetic against source records.
- [ ] REP-005 Expose assumptions, costs, sample size, uncertainty, limitations.

## PERF — Performance/reliability
- [ ] PERF-001 Define representative workload and budgets.
- [ ] PERF-002 Measure CPU, RSS, storage, DB latency, replay throughput.
- [ ] PERF-003 Profile before optimizing.
- [ ] PERF-004 Add load/stress/long-run evidence.
- [ ] PERF-005 Prove optimizations preserve determinism and risk semantics.

## XM — Future readiness (NOT AUTHORIZED)
- [!] XM-001 Explicit owner authorization for separately scoped read-only broker diagnostic phase.
- [!] XM-002 Authoritatively verify symbol identity and contract economics.
- [!] XM-003 Verify costs, FX, slippage, partial-close, and execution semantics.
- [!] XM-004 Validate account-wide and APEX-isolated equity/drawdown.
- [!] XM-005 Establish authenticated complete broker reconciliation.
- [!] XM-006 Close applicable security/trust/key/OS/recovery/resource blockers.
- [!] XM-007 Independent Demo-readiness review and runbook.
- [!] XM-008 Explicit owner Demo authorization with exact scope and rollback.
- [!] XM-009 Keep live execution separately prohibited pending distinct future approval.

Never close blockers by editing a register alone. The current authoritative blocker register wins; map every blocker to evidence and acceptance criteria.

## Autonomous selection rule
Work one task at a time. After its tests, audits, diff review, evidence, TODO update, checkpoint update, PROGRESS.md update, and authorized local commit/push, continue to the next eligible task without waiting for another prompt. Skip tasks whose dependencies or authorization are unmet; record them as blocked. Do not bypass gates.
