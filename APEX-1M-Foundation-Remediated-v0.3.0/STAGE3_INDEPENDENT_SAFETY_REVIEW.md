# APEX-1M Stage 3 — Independent Safety Review (working review)

**Review status:** Preliminary source-level review; NOT an independent approval  
**Reviewed branch:** `feature/market-data-engine-v1.0.0`  
**Reviewed commit:** `670798b0faa203546d7856b50ef7e73790701c18`  
**Baseline:** Application v0.4.0 source tree; release candidate v1.0.4-rc1  
**Execution boundary:** SHADOW_SIM only  
**Gate:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED  
**Master blocker register:** Revision 4.3 (26 blockers; all remain open)

## 1. Executive assessment

The current branch has a passing offline CI result recorded for the reviewed commit (726 application tests, compile check, and static offline-boundary audit), and the v1.0.4-rc1 package was produced with archive/member integrity checks. Those results demonstrate reproducible offline packaging and test execution; they do **not** establish broker evidence authenticity, production-host security, restart reconciliation correctness against a real broker, or permission to advance a gate.

This source-level review found several concrete implementation/control gaps that correspond to existing blocker-register items. No blocker is closed by this review. The current release candidate remains unsuitable for broker execution or deployment.

## 2. Scope and limitations

Reviewed current-branch source and policy documents:
- `app/risk_engine.py`
- `app/symbol_validator.py`
- `app/config.py`
- `app/db.py` (schema and persistence design)
- `CAPITAL_PROTECTION.md`
- `MASTER_BLOCKER_REGISTER.md`
- `.github/workflows/apex-offline-quality.yml`

This was a read-only source review using the GitHub repository contents and branch metadata. It did not run a fresh local test suite, SAST/dependency scanner, Linux host hardening test, broker diagnostic, filesystem durability test, or independent reviewer sign-off. It did not inspect secrets or external infrastructure. The previously recorded CI result is cited as project evidence, not represented as a new test run in this review.

## 3. Confirmed source observations

| Finding | Source evidence | Register mapping | Assessment |
|---|---|---|---|
| HMAC key directory hardening is not fail-closed | `app/config.py::_get_hmac_key_path` creates the directory and attempts `chmod(0700)`, but catches and ignores `OSError`. Existing directory ownership/mode and symlink state are not validated before key use. | B-25 | **Confirmed code gap.** Key custody remains unsafe/unverified; do not treat local HMAC as a trusted external attestation. |
| Tick/contract economics are not cross-validated | `app/symbol_validator.py::validate_symbol_properties` checks positivity, finiteness and volume grid, but does not compare tick value against tick size × contract units with a defined currency/unit tolerance. `app/risk_engine.py` calculates both contract-based and tick-based losses and takes the larger value, without rejecting a material metadata mismatch. | B-23 | **Confirmed code gap.** Conservative max sizing does not prove metadata consistency or correct units. |
| Broker evidence is not authenticated at the risk boundary | `app/risk_engine.py::evaluate_risk_proposal` accepts caller-provided account, position, tick, M1-bar, date and broker-property fields. The scalar timestamp checks establish ordering/age relative to another caller-provided timestamp, not broker-origin identity, completeness, sequence or anti-replay. | B-5, B-6, B-17, B-26 | **Confirmed trust gap.** Caller data must not be described as authenticated broker evidence. |
| Broker date remains caller-selected input | `broker_trade_date` is an explicit public risk API argument and is passed into persisted-state lookup and drawdown-lock logic. Canonical date-format validation does not establish that the date came from a trusted broker clock/calendar. | B-18 | **Confirmed trust gap.** Date syntax validation is not broker-date authenticity. |
| Symbol metadata trust is not established | `validate_symbol_properties` validates values supplied in a dictionary; it does not acquire or authenticate those values. It also requires profit currency to equal account currency, so cross-currency conversion is unsupported. | B-3, B-17, B-24 | **External evidence and policy gap.** No XM symbol assumptions should be treated as verified. |
| Branch governance is weak | GitHub branch metadata for the reviewed branch reports `protected=false` and disabled protection. The reviewed head commit reports verification reason `unsigned`. | B-1, B-8 (governance evidence) | **Confirmed repository-control gap.** This is not a runtime exploit, but weakens independent change/release assurance. |
| Database deployment durability is unproven | `app/db.py::ApexDB` requests WAL and `synchronous=FULL`; source configuration alone does not prove target filesystem flush/rename semantics, OS ACLs, backup isolation, or crash recovery on the intended host. | B-11, B-14, B-15, B-16 | **Not closed by source review.** Target-host evidence and fault-injection remain required. |

## 4. Risk-engine observations

The current risk API does implement meaningful fail-closed checks in code: explicit context requirements, finite numeric validation, future timestamp rejection relative to the supplied broker timestamp, stale-snapshot windows, persisted daily-state checks, drawdown limits, loss-streak and trade-count gates, spread guard, volume-grid validation, fixed risk-budget calculation, and atomic position reservation.

However, those checks operate on values passed to the API. A caller can provide internally consistent but false account equity, timestamps, broker date, symbol metadata, position lists, cost assumptions, and day-start values unless a separate trusted evidence layer verifies them. The current API boundary does not itself establish that trust. Therefore these checks are useful defensive validation, not proof of broker-state authenticity.

The reservation mechanism and audit persistence also do not remove the restart-reconciliation blocker: a non-empty evidence reference is not equivalent to authenticated, complete, account/intent-bound broker evidence. See the explicit limitation in `CAPITAL_PROTECTION.md`.

## 5. Priority actions

### P0 — before any further release consideration
1. **B-5/B-17/B-26:** Define and implement a trusted evidence verification boundary. Bind account identity, broker/source identity, intent, per-surface timestamps, query interval, sequence/high-water mark, completeness and anti-replay at point of use. Missing or ambiguous evidence must retain reservations and reject new risk.
2. **B-6/B-18:** Derive account/day-start denominators and broker trading date from accepted trusted evidence; persist them with provenance. Caller-selected date/equity must never authorize a lock reset or denominator.
3. **B-23:** Define dimensional units and tolerance for contract/tick economics; reject deliberately mismatched, swapped-unit and wrong-currency metadata before sizing.
4. **B-25:** Replace best-effort permission changes with verified ownership/mode/no-symlink checks and fail-closed behavior. Add adversarial permission, symlink, and pre-existing unsafe-directory tests.
5. **B-11/B-15/B-16:** Run backup, ACL, WAL/SHM, fsync, crash/restart and recovery tests on the actual target OS/filesystem under distinct identities.
6. **Governance:** Enable appropriate branch protection and required checks/review for the feature branch and require signed/verified release provenance where supported. Do not weaken the existing main-branch boundary.

### P1 — external evidence and independent review
- Obtain authorized refusal-first read-only broker diagnostic scope before collecting any broker metadata.
- Retain source-origin and timestamp evidence for XM symbol identity, currencies, contract/tick economics, volume grid, stops, commissions, swaps, fees, FX sides, slippage and partial-close semantics.
- Complete external SAST/dependency review and independent HMAC key-custody/chain-anchor review.
- Obtain independent reviewer assessment against a pinned commit and dated owner decision.

### P2 — research and simulation
- Freeze dataset provenance, train/OOS/holdout partitions, trial registry and owner-approved statistical plan before inspecting outcomes.
- Validate simulation limitations and conservative adverse-cost assumptions; virtual fills must not be represented as broker fills.

## 6. Blocker disposition

**No blocker is closed by this report.** All 26 items in Master Blocker Register Revision 4.3 remain open. Suggested evidence labels for subsequent work:
- `OPEN — CODE`: implementation or adversarial test remains.
- `OPEN — EXTERNAL`: broker, host, filesystem, scanner or third-party evidence remains.
- `OPEN — OWNER`: policy, trust-root, scope or gate decision remains.
- `CLOSED`: only after the register's objective closure criteria are met and evidence is independently reproducible.

## 7. Explicit non-authorization

This report does not authorize:
- G1 acceptance or Phase 2.3;
- live or demo broker execution;
- XM/MT5 connectivity, order routing, `OrderSend`, or broker communication;
- VPS/service changes;
- merging or pushing to `main`;
- changing historical archives, manifests, or baseline evidence.

The only permitted operating mode remains offline SHADOW_SIM. This report is a working engineering review, not a signed independent review or release approval.
