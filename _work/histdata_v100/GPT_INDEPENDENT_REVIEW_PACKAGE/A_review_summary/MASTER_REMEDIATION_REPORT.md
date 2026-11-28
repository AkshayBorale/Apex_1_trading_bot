# APEX-1M Master Remediation Report — Revision 4.3

**Date:** 2026-11-25 (Asia/Kolkata)  
**Application baseline:** v0.4.0 Offline Release Candidate  
**Documentation target:** Revision 4.3  
**Operating boundary:** SHADOW_SIM only; no broker connection; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED.

## Summary of work

The full project tree was inventoried and source documents, reports, package copies, rendered HTML/PDF inventory, code/test claims, and security boundaries were re-audited. The most consequential discovered error is the ETH cost fixture: its tick value was 10× too low, and the Revision 4.2 handover repeated the understated $1.05332/$1.06 result. Correct metadata gives €1.00 price risk by both methods, $1.08 after the one FX conversion, $2.02532 total and $2.03 rounded upward.

The audit also found that the prior handover understated the trust gap. The current code accepts caller-provided broker dates, account/drawdown values and positions; a non-empty `reconciliation_reference` is not authenticated; the symbol validator rejects cross-currency profit/account combinations; and the sizing path uses the larger of tick/contract risks without refusing a dimensional mismatch. The three-database writer/backup design remains unimplemented and unverified. These have been recorded as implementation or evidence blockers without changing app/tests.

## Corrections made

- Corrected ETH tick value and full arithmetic, added dimensional identity, and added a deterministic Decimal audit for XAU, BTC and ETH.
- Added source design clauses for authenticated evidence scope, completeness, replay resistance, broker-date progression, restart lock persistence, drawdown authority, and missing/inconsistent snapshot failure.
- Reconciled current source wording so local HMAC/sealer signatures are not described as broker-origin proof.
- Established `MASTER_BLOCKER_REGISTER.md` as the only current blocker source, expanded objective closure criteria and retained prior ID mapping. `PHASE_2_3_BLOCKERS.md` now redirects.
- Added master findings, requirement traceability, arithmetic report, future test addendum, reviewer limitations and Revision 4.3 verification/handover artifacts.
- Clarified directory name v0.3.0 as historical packaging provenance and app baseline v0.4.0 as current; added explicit historical labels to prior reports.
- Changed the HTML builder to emit `rev4.3` and avoid repeating the document identity block for each source part.

## Status by finding

The complete 43-row finding set, exact locations, evidence, impact, correction, dependencies and status are in `MASTER_AUDIT_FINDINGS.md`. Documentation-safe corrections are made in current sources and package. Findings requiring broker evidence, owner decisions, implementation, independent security review, Linux/target-host access or PDF tooling remain open in `MASTER_BLOCKER_REGISTER.md` or as explicit verification limitations.

## Protected baseline and gates

The SHA-256 of all application Python files, all existing application test files, `tools/static_audit.py`, and the existing v0.4.0 ZIP was compared to pre-edit hashes. No app code or application tests were intentionally changed. No order-routing, network or broker function was added. No tests from the prior 64-case architecture matrix or the new 33-case addendum were executed. Only offline documentation arithmetic/consistency checks and the explicitly requested unchanged baseline compile/static/test verification are run.

G1 remains **BLOCKED**. Phase 2.3 remains **NOT AUTHORIZED**. This package does not claim production, broker, demo, implementation or deployment readiness.
