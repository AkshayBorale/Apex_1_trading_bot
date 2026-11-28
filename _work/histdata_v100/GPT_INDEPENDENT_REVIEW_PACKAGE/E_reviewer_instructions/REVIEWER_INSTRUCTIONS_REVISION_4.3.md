# Independent Reviewer Instructions — APEX-1M Revision 4.3

**Application baseline:** v0.4.0 Offline Release Candidate.  
**Documentation:** Revision 4.3.  
**Mode/gates:** SHADOW_SIM only; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED.

## Review order

1. Read `REVISION_4.3_FINAL_HANDOVER_REPORT.md` for the current result and boundaries.
2. Review all 43 entries in `MASTER_AUDIT_FINDINGS.md`, then `MASTER_REQUIREMENTS_TRACEABILITY.md` and `MASTER_BLOCKER_REGISTER.md`.
3. Independently recalculate `DOCUMENTATION_ARITHMETIC_AUDIT.md`. The corrected ETH values are tick value `0.01 EUR/tick/unit`, both risk paths €1.00, price risk $1.08, total `$2.02532`, upward cent rounding `$2.03`.
4. Inspect source parts 1–3 and `ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `CAPITAL_PROTECTION.md`. Treat `[DESIGN]` as proposed only and `[REQUIRED — NOT EXECUTED]` as unrun.
5. Review the verification report and exact output files. The existing application tests exercise v0.4.0 offline code, not proposed architecture.
6. Check `LIMITATIONS.txt` and all historical materials under `H_historical/` before citing older values or statuses.

## Important evidence limits

- The referenced APEX-TA-001 revision 19 and First Product Implementation Master Specification were absent from the supplied project tree. Their clauses and section references cannot be independently reviewed.
- The v0.4.0 API uses caller-supplied dates, equity, positions, P&L and costs. A non-empty `reconciliation_reference` is not authenticated evidence.
- Runtime accepts only equal profit/account currency and does not reject a tick/contract mismatch using a tolerance. The EUR-quoted ETH example is a design arithmetic fixture, not an executable runtime path.
- v0.4.0 shares account and position snapshot timestamps and applies the proposal asset's age limit; this does not prove independent freshness by symbol and source type.
- Target-host writer ACLs, broker metadata/semantics, trust roots, Linux RSS, backup/restore, SAST, key custody and PDF layout remain unverified. No Revision 4.3 PDF was generated.
- The 64-case prior architecture matrix and 33-case Revision 4.3 addendum are all `[REQUIRED — NOT EXECUTED]`.

## Reproducible offline checks

From the project root:

```text
python3 tools/documentation_arithmetic_audit.py
python3 tools/documentation_audit.py
python3 tools/static_audit.py
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v --ignore=GPT_INDEPENDENT_REVIEW_PACKAGE
```

The current pytest output is the retained evidence in `TEST_OUTPUT.txt`. Use SHA-256 manifests to verify file integrity; a matching checksum proves byte identity only, not correctness or approval.

## Decision requested from reviewers

Return finding IDs, severity, exact evidence, and whether each proposed correction is accepted, needs revision, or remains blocked. Do not treat this review as owner approval, implementation authorization, broker authorization or gate transition. The project owner alone decides any future scope or gate status.
