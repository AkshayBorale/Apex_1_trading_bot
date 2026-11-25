# APEX-1M Foundation — Revision 4.2 Initial Audit

**Audit state:** Initial inventory and correction plan, saved before Revision 4.2 edits.  
**Project version observed:** v0.4.0 Offline Release Candidate.  
**Current documentation observed:** Revision 4.1 sources in `deliverables/stage-a/src/`; Revision 4 and older claims remain in handover/review artifacts.  
**Working directory:** `/Users/akshayborale/Documents/APEX-1M-Foundation-Remediated-v0.3.0`  
**Audit date:** 2026-11-25 (client date, Asia/Calcutta).

## Inventory method and baseline

The active directory is the expected project directory. It contains no usable Git repository metadata (`git status` reports “not a git repository”), so this audit uses direct filesystem inspection and file hashes. The v0.4.0 application and tests are treated as a protected baseline. No application, test, configuration, migration, risk-engine, or static-audit file is planned for modification.

`pytest --collect-only -q --ignore=GPT_INDEPENDENT_REVIEW_PACKAGE` collected **247 tests** (collection only; no tests executed in this phase). Application modules are `app/config.py`, `app/db.py`, `app/models.py`, `app/risk_engine.py`, and `app/symbol_validator.py`. The test suite is the four files under `tests/`; the only tool present is `tools/static_audit.py`. There are no migration files in the project inventory. Database design is documented in `DATABASE_SCHEMA.md`; no runtime database file is present in the project file inventory.

## Relevant file inventory

| Area | Files observed |
|---|---|
| Source design | `deliverables/stage-a/src/part1.md`, `part2.md`, `part3.md` |
| Architecture and protections | `ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `CAPITAL_PROTECTION.md`, `PHASE_2_3_BLOCKERS.md` |
| Project and review reports | `AUDIT_REPORT.md`, `CODEX_INITIAL_AUDIT.md`, `CODEX_REMEDIATION_REPORT.md`, `CLAUDE_HANDOVER_CHECKPOINT.md`, `DELIVERABLE_A_HANDOVER_ASSESSMENT.md`, `DELIVERABLE_D_INDEPENDENT_REVIEW_PACKAGE.md`, `REMEDIATION_REPORT_V040.md`, `REVISION_4.1_FINAL_HANDOVER_REPORT.md`, `SECURITY_SCAN_REPORT.md`, `TEST_REPORT.md`, `GPT_REVIEW_MANIFEST.md`, `CHANGELOG.md`, `RELEASE_NOTES.md`, `FUNCTION_CALL_MAP.md` |
| Build and verification | `deliverables/stage-a/build.py`, `requirements.txt`, `requirements-ci.txt`, `tools/static_audit.py`, root `TEST_OUTPUT.txt` |
| Existing code/tests (protected) | `app/*.py`, `tests/*.py`, root `__init__.py` |
| Rendered documents | `deliverables/stage-a/APEX-PD-001-StageA-rev4.1.html`, `deliverables/stage-a/APEX-PD-001-StageA-rev3.html`, `deliverables/stage-a/APEX-PD-001-StageA-rev2.html`, `deliverables/stage-a/APEX-PD-001-StageA-rev3.pdf`, `deliverables/stage-a/APEX-PD-001-StageA-rev2.pdf` |
| Existing review package | `GPT_INDEPENDENT_REVIEW_PACKAGE/` with source, test/code evidence, verification, reviewer instructions, summary files and checksum manifests; it contains rev4.1 and rev3 HTML copies |
| Other artifacts | `dist/APEX-1M-Foundation-Remediated-v0.4.0.zip`, root `SHA256SUMS.txt`, `.github/`, `.freebuff/`, `.DS_Store` |

## Exact duplicate copies

SHA-256 comparison found identical copies at these paths:

- `CAPITAL_PROTECTION.md` = `GPT_INDEPENDENT_REVIEW_PACKAGE/B_source_documents/CAPITAL_PROTECTION.md`
- `DATABASE_SCHEMA.md` = `GPT_INDEPENDENT_REVIEW_PACKAGE/B_source_documents/DATABASE_SCHEMA.md`
- `DELIVERABLE_A_HANDOVER_ASSESSMENT.md` = `GPT_INDEPENDENT_REVIEW_PACKAGE/A_review_summary/DELIVERABLE_A_HANDOVER_ASSESSMENT.md`
- `DELIVERABLE_D_INDEPENDENT_REVIEW_PACKAGE.md` = `GPT_INDEPENDENT_REVIEW_PACKAGE/A_review_summary/DELIVERABLE_D_INDEPENDENT_REVIEW_PACKAGE.md`
- `PHASE_2_3_BLOCKERS.md` = `GPT_INDEPENDENT_REVIEW_PACKAGE/B_source_documents/PHASE_2_3_BLOCKERS.md`
- `REMEDIATION_REPORT_V040.md` = `GPT_INDEPENDENT_REVIEW_PACKAGE/B_source_documents/REMEDIATION_REPORT_V040.md`
- Each of `part1.md`, `part2.md`, and `part3.md` under `deliverables/stage-a/src/` equals its counterpart under `GPT_INDEPENDENT_REVIEW_PACKAGE/B_source_documents/`.
- `TEST_OUTPUT.txt`, `TEST_REPORT.md`, and each protected file under `app/`, `tests/`, and `tools/` equal their corresponding `C_code_test_evidence/` copies.
- `requirements.txt` and `requirements-ci.txt` equal their package verification copies.
- The three files `deliverables/stage-a/APEX-PD-001-StageA-rev3.html`, `deliverables/stage-a/APEX-PD-001-StageA-rev4.1.html`, and `GPT_INDEPENDENT_REVIEW_PACKAGE/D_verification/APEX-PD-001-StageA-rev4.1.html` have the same digest, despite two filenames claiming different revisions.

## Outdated or conflicting claims found

- The requested current source baseline is Revision 4.1, not 4.2. The review package duplicates it.
- Active documents still carry Revision 3/4 labels, “8 blockers” and “18 blockers” counts, and inconsistent blocker ranges. `part1.md` has B-1 through B-18; `PHASE_2_3_BLOCKERS.md` says 8; reports list overlapping B-7/B-13 and B-8/B-14.
- Revision 4.1 cost content needs recalculation, including the BTC commission example, BTC swap, and ETH spread conversion; it also uses a statistical q99 × 2.58 formulation without justified coverage.
- Cost breach descriptions conflict: rolling 5% of 50 trades, immediate contractual-bound suspension, and suspension above twice a statistical allowance leave an unhandled interval.
- Writer descriptions conflict across prose, process diagram, lock table and same-identity mode; research appears writable in places despite a single learning lock owner.
- Historical/active text refers to single-file fallback and hard 20 ms lock-hold caps. The progress-handler mechanism is not a wall-clock bound.
- Backup text describes sequential generation markers, hashing with digest-bearing metadata, and individual file renames as grouped atomic publication.
- Review-package instructions, manifests, reports, source copies, HTML, and checksum files are not synchronized to Revision 4.2.
- The package includes `REMEDIATION_REPORT_V040.md` although the requested package tree omits it; this requires explicit inclusion/exclusion traceability.
- Current test count is confirmed by collection as 247. No test execution is claimed in this initial audit. The existing historical test report is not treated as current execution evidence.
- The local `dist/` v0.4.0 ZIP is an existing artifact; it will be left untouched and not represented as an owner-created Revision 4.2 archive.

## Planned correction plan

1. Correct and fully unit-label cost normalization, illustrative XAUUSD/BTC/ETH arithmetic, and statistical uncertainty in `part2.md`.
2. Establish one conservative cost-breach decision table and align all mentions in source documents, architecture, protection docs, test matrix and review instructions.
3. Define one OS-enforced writer per database and make research a read-only job submitter in `part3.md`, architecture/schema docs and diagrams.
4. Withdraw operative single-file fallback and hard 20 ms wall-clock claims; define measurable latency objectives and fail-closed behavior.
5. Replace ambiguous backup hashing/atomicity language with canonical manifest bytes, staged generation verification, a single active-generation publication pointer, and explicit filesystem assumptions.
6. Inspect and consolidate blocker requirements into one traceable authoritative register, including mapping old IDs to new IDs.
7. Update current project documents and review-package copies; retain clearly marked historical artifacts and preserve the v0.4.0 code and tests byte-for-byte.
8. Add a documentation-only checker and future architecture test matrix; run the requested compile/static-audit/pytest verification without changing code or tests.
9. Rebuild the Rev 4.2 HTML, assemble the required review package, generate package-relative SHA-256 manifests, and verify inventory/hashes.
10. Record unmet acceptance criteria as unresolved and keep G1 BLOCKED.

## Planned files to modify or create

**Create:** `REVISION_4_2_INITIAL_AUDIT.md` (this file), `tools/documentation_audit.py`, `FUTURE_ARCHITECTURE_TEST_MATRIX.md`, `REVISION_4_2_FINAL_HANDOVER_REPORT.md`, `FIVE_FINDING_TRACEABILITY.md`, `REVIEW_DECISIONS_REQUIRED.md`, and the updated files in the `GPT_INDEPENDENT_REVIEW_PACKAGE/` structure requested by the owner.

**Update after this audit is saved:** the three source parts; `ARCHITECTURE.md`; `DATABASE_SCHEMA.md`; `CAPITAL_PROTECTION.md`; `PHASE_2_3_BLOCKERS.md`; `DELIVERABLE_A_HANDOVER_ASSESSMENT.md`; `DELIVERABLE_D_INDEPENDENT_REVIEW_PACKAGE.md`; `REMEDIATION_REPORT_V040.md` (as a historically titled report with an appended Revision 4.2 status addendum); `TEST_REPORT.md`; `GPT_REVIEW_MANIFEST.md`; reviewer instructions; `CHANGELOG.md`; `RELEASE_NOTES.md`; `deliverables/stage-a/build.py`; the generated current HTML; package source/evidence copies and package checksum manifests.

**Protected from edits:** `app/`, `tests/`, existing migration implementation (none found), existing configuration/risk engine/static audit, v0.4.0 release candidate, and the existing v0.4.0 ZIP.

## Gate and authorization

G1 remains **[BLOCKED]**. This is a documentation/design correction and offline verification only. No implementation, broker integration, terminal access, deployment, installation, Phase 2.3 progression, or trading action is authorized.
