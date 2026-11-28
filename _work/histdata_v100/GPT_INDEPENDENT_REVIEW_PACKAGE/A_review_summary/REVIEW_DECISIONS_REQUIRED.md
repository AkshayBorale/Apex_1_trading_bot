# Revision 4.3 — Decisions for Independent Review and Project Owner

All items remain open. Review package completion does not approve them or transition G1.

| ID | Decision | Evidence needed before decision | Decision authority | Status |
|---|---|---|---|---|
| R-1 | Accept/reject the unit model and corrected illustrative arithmetic | Independently reproduce XAU/BTC/ETH totals; ETH `TV=.01 EUR/tick/unit`, both paths €1, total $2.02532, ceiling $2.03; confirm commission basis and FX once-only treatment | Independent reviewer | [REQUIRED — NOT EXECUTED] |
| R-2 | Accept/revise the empirical statistical allowance method and minimum evidence criteria | Statistical review of dependence, quantile convention, confidence statement, regime scope, sample sufficiency and refresh policy | Independent reviewer | [REQUIRED — NOT EXECUTED] |
| R-3 | Accept/revise the immediate cost breach policy | Confirm 1× suspension, >2× escalation only, contractual halt and controlled reactivation | Independent reviewer | [REQUIRED — NOT EXECUTED] |
| R-4 | Confirm feasibility of one OS identity/ACL writer boundary per database | Target OS/filesystem design plus adversarial permission tests; if not feasible, architecture remains blocked | Independent security/database reviewer | [BLOCKED] |
| R-5 | Accept/revise backup logical snapshot and active pointer protocol | SQLite backup coordination review, canonical manifest parser review, HMAC key custody, flush/rename semantics and crash matrix | Independent database/recovery reviewer | [REQUIRED — NOT EXECUTED] |
| R-6 | Accept consolidated blocker register and legacy mappings | Review `MASTER_BLOCKER_REGISTER.md`, legacy ID mapping and closure criteria | Independent reviewer | [REQUIRED — NOT EXECUTED] |
| R-7 | Decide whether G1 may transition after independent review | Written review result and dated owner decision naming exact scope and conditions | Project owner only | [BLOCKED] |
| R-8 | Choose/approve evidence trust root and authenticity model | Exact source identities, key enrollment/rotation/revocation, broker-origin limits, anti-replay, completeness and point-of-use binding; supply missing APEX-TA-001 or approve replacement | Project owner / security reviewer | [BLOCKED] |
| R-9 | Approve broker-date and drawdown authority semantics | Broker time/offset/calendar evidence, future-date rejection, coherent account/position/deal snapshots, denominator provenance, restart behavior | Project owner / independent risk reviewer | [BLOCKED] |
| R-10 | Approve statistical sample and validation thresholds | Pre-result minimum N/window, quantile and confidence method, dependence and regime handling, holdout policy, deflated hurdle, correlation/sensitivity failure actions | Project owner / research reviewer | [BLOCKED] |
| R-11 | Confirm whether absent project specifications are supplied or superseded | Provide the referenced First Product Implementation Master Specification and APEX-TA-001 revision 19 by exact hash, or approve replacements | Project owner | [BLOCKED] |

No item authorizes implementation, broker diagnostics, Phase 2.3, deployment, or trading. The separate user-provided authorization boundaries remain controlling.
