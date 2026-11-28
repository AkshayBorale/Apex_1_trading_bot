# GPT Independent Review Package Manifest — Revision 4.3

**Application baseline:** v0.4.0 Offline Release Candidate  
**Documentation:** APEX-PD-001 Revision 4.3  
**Date:** 2026-11-25 (Asia/Kolkata)  
**Gates:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED.

## Package layout

| Directory | Contents |
|---|---|
| `A_review_summary/` | Findings, blocker/requirement traceability, arithmetic, verification and handover reports, project inventory. |
| `B_source_documents/` | Current Revision 4.3 design parts, architecture, schema, capital-protection, trust limits and blocker register. |
| `C_code_test_evidence/` | Byte-identical app/tests and unchanged static audit, plus retained local verification outputs and baseline hash comparison. |
| `D_verification/` | Current HTML, builder, offline audit tools and verification records. |
| `E_reviewer_instructions/` | Review sequence and 64+33 future test matrix; all 97 cases remain unexecuted. |
| `H_historical/` | Prior active Revision 4.2 package snapshot and superseded reports/render artifacts. |

Current package files listed below: 111 (excluding this manifest, SHA256SUMS, and the generated documentation-audit transcript, which is excluded to avoid a self-referential audit log).

| Path | Bytes |
|---|---:|
| `A_review_summary/DOCUMENTATION_ARITHMETIC_AUDIT.md` | 4279 |
| `A_review_summary/DOCUMENTATION_VERIFICATION_REPORT.md` | 2069 |
| `A_review_summary/FIVE_FINDING_TRACEABILITY.md` | 4058 |
| `A_review_summary/MASTER_AUDIT_FINDINGS.md` | 24628 |
| `A_review_summary/MASTER_REMEDIATION_REPORT.md` | 3645 |
| `A_review_summary/MASTER_REQUIREMENTS_TRACEABILITY.md` | 8929 |
| `A_review_summary/PROJECT_INVENTORY.md` | 5549 |
| `A_review_summary/REVIEWER_INSTRUCTIONS_REVISION_4.3.md` | 3031 |
| `A_review_summary/REVIEW_DECISIONS_REQUIRED.md` | 3222 |
| `A_review_summary/REVISION_4.3_FINAL_HANDOVER_REPORT.md` | 24594 |
| `B_source_documents/ARCHITECTURE.md` | 8366 |
| `B_source_documents/CAPITAL_PROTECTION.md` | 5426 |
| `B_source_documents/CHANGELOG.md` | 5270 |
| `B_source_documents/DATABASE_SCHEMA.md` | 4909 |
| `B_source_documents/FUNCTION_CALL_MAP.md` | 3868 |
| `B_source_documents/LIMITATIONS.txt` | 2679 |
| `B_source_documents/MASTER_BLOCKER_REGISTER.md` | 11217 |
| `B_source_documents/PHASE_2_3_BLOCKERS.md` | 453 |
| `B_source_documents/RELEASE_NOTES.md` | 3250 |
| `B_source_documents/part1.md` | 25020 |
| `B_source_documents/part2.md` | 62544 |
| `B_source_documents/part3.md` | 60073 |
| `C_code_test_evidence/BASELINE_SHA256_VERIFICATION.txt` | 113 |
| `C_code_test_evidence/COMPILE_OUTPUT.txt` | 15 |
| `C_code_test_evidence/DOCUMENTATION_ARITHMETIC_OUTPUT.txt` | 716 |
| `C_code_test_evidence/STATIC_AUDIT_OUTPUT.txt` | 111 |
| `C_code_test_evidence/TEST_OUTPUT.txt` | 29532 |
| `C_code_test_evidence/TEST_REPORT.md` | 1992 |
| `C_code_test_evidence/app/__init__.py` | 221 |
| `C_code_test_evidence/app/config.py` | 8106 |
| `C_code_test_evidence/app/db.py` | 60031 |
| `C_code_test_evidence/app/models.py` | 17659 |
| `C_code_test_evidence/app/risk_engine.py` | 25685 |
| `C_code_test_evidence/app/symbol_validator.py` | 5571 |
| `C_code_test_evidence/requirements-ci.txt` | 14 |
| `C_code_test_evidence/requirements.txt` | 14 |
| `C_code_test_evidence/tests/test_apex_remediation_regressions.py` | 33263 |
| `C_code_test_evidence/tests/test_capital_protection_patch.py` | 8747 |
| `C_code_test_evidence/tests/test_risk_and_idempotency.py` | 74744 |
| `C_code_test_evidence/tests/test_v040_remediation_regressions.py` | 22724 |
| `C_code_test_evidence/tools/documentation_arithmetic_audit.py` | 4406 |
| `C_code_test_evidence/tools/revision43_documentation_audit.py` | 7386 |
| `C_code_test_evidence/tools/static_audit.py` | 2453 |
| `D_verification/APEX-PD-001-StageA-rev4.3.html` | 178109 |
| `D_verification/COMPILE_OUTPUT.txt` | 15 |
| `D_verification/DOCUMENTATION_ARITHMETIC_OUTPUT.txt` | 716 |
| `D_verification/DOCUMENTATION_VERIFICATION_REPORT.md` | 1981 |
| `D_verification/HTML_BUILD_OUTPUT.txt` | 159 |
| `D_verification/HTML_VERIFICATION_OUTPUT.txt` | 128 |
| `D_verification/STATIC_AUDIT_OUTPUT.txt` | 111 |
| `D_verification/TEST_OUTPUT.txt` | 29532 |
| `D_verification/build.py` | 8532 |
| `D_verification/documentation_arithmetic_audit.py` | 4406 |
| `D_verification/documentation_audit.py` | 161 |
| `D_verification/revision43_documentation_audit.py` | 7386 |
| `E_reviewer_instructions/FUTURE_ARCHITECTURE_TEST_MATRIX.md` | 16615 |
| `E_reviewer_instructions/MASTER_AUDIT_FUTURE_TEST_MATRIX_ADDENDUM.md` | 6654 |
| `E_reviewer_instructions/REVIEWER_INSTRUCTIONS_REVISION_4.3.md` | 3031 |
| `H_historical/APEX-PD-001-StageA-rev2.html` | 126920 |
| `H_historical/APEX-PD-001-StageA-rev2.pdf` | 1091104 |
| `H_historical/APEX-PD-001-StageA-rev3.html` | 213365 |
| `H_historical/APEX-PD-001-StageA-rev3.pdf` | 1330368 |
| `H_historical/APEX-PD-001-StageA-rev4.1.html` | 213365 |
| `H_historical/APEX-PD-001-StageA-rev4.2.html` | 173498 |
| `H_historical/AUDIT_REPORT.md` | 1518 |
| `H_historical/C_CODE_TEST_EVIDENCE_SHA256SUMS_rev4.1.txt` | 2559 |
| `H_historical/DELIVERABLE_A_HANDOVER_ASSESSMENT.md` | 14442 |
| `H_historical/DELIVERABLE_D_INDEPENDENT_REVIEW_PACKAGE.md` | 12196 |
| `H_historical/README.md` | 382 |
| `H_historical/REMEDIATION_REPORT_V040.md` | 15476 |
| `H_historical/REVISION_4.1_FINAL_HANDOVER_REPORT.md` | 17230 |
| `H_historical/REVISION_4_2_FINAL_HANDOVER_REPORT.md` | 22017 |
| `H_historical/REVISION_4_2_INITIAL_AUDIT.md` | 9284 |
| `H_historical/SECURITY_SCAN_REPORT.md` | 2476 |
| `H_historical/TEST_REPORT.md` | 1992 |
| `H_historical/TEST_REPORT_rev4.1.md` | 3937 |
| `H_historical/rev4.2_active_package_snapshot/A_review_summary/FIVE_FINDING_TRACEABILITY.md` | 3815 |
| `H_historical/rev4.2_active_package_snapshot/A_review_summary/REVIEW_DECISIONS_REQUIRED.md` | 2048 |
| `H_historical/rev4.2_active_package_snapshot/A_review_summary/REVISION_4_2_FINAL_HANDOVER_REPORT.md` | 21676 |
| `H_historical/rev4.2_active_package_snapshot/A_review_summary/REVISION_4_2_INITIAL_AUDIT.md` | 9284 |
| `H_historical/rev4.2_active_package_snapshot/B_source_documents/ARCHITECTURE.md` | 7132 |
| `H_historical/rev4.2_active_package_snapshot/B_source_documents/CAPITAL_PROTECTION.md` | 4884 |
| `H_historical/rev4.2_active_package_snapshot/B_source_documents/DATABASE_SCHEMA.md` | 4680 |
| `H_historical/rev4.2_active_package_snapshot/B_source_documents/PHASE_2_3_BLOCKERS.md` | 6814 |
| `H_historical/rev4.2_active_package_snapshot/B_source_documents/part1.md` | 26541 |
| `H_historical/rev4.2_active_package_snapshot/B_source_documents/part2.md` | 57009 |
| `H_historical/rev4.2_active_package_snapshot/B_source_documents/part3.md` | 57025 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/TEST_OUTPUT.txt` | 29517 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/TEST_REPORT.md` | 2639 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/app/__init__.py` | 221 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/app/config.py` | 8106 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/app/db.py` | 60031 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/app/models.py` | 17659 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/app/risk_engine.py` | 25685 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/app/symbol_validator.py` | 5571 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/requirements-ci.txt` | 14 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/requirements.txt` | 14 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/tests/test_apex_remediation_regressions.py` | 33263 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/tests/test_capital_protection_patch.py` | 8747 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/tests/test_risk_and_idempotency.py` | 74744 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/tests/test_v040_remediation_regressions.py` | 22724 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/tools/documentation_audit.py` | 10966 |
| `H_historical/rev4.2_active_package_snapshot/C_code_test_evidence/tools/static_audit.py` | 2453 |
| `H_historical/rev4.2_active_package_snapshot/D_verification/APEX-PD-001-StageA-rev4.2.html` | 173498 |
| `H_historical/rev4.2_active_package_snapshot/D_verification/build.py` | 7940 |
| `H_historical/rev4.2_active_package_snapshot/D_verification/documentation_audit.py` | 10966 |
| `H_historical/rev4.2_active_package_snapshot/D_verification/documentation_audit.txt` | 1707 |
| `H_historical/rev4.2_active_package_snapshot/D_verification/requirements-ci.txt` | 14 |
| `H_historical/rev4.2_active_package_snapshot/D_verification/requirements.txt` | 14 |
| `H_historical/rev4.2_active_package_snapshot/E_reviewer_instructions/FUTURE_ARCHITECTURE_TEST_MATRIX.md` | 16230 |
| `H_historical/rev4.2_active_package_snapshot/E_reviewer_instructions/REVIEWER_INSTRUCTIONS.md` | 3400 |

The package checksum file covers every current package file except itself and `D_verification/DOCUMENTATION_AUDIT_OUTPUT.txt`. The latter is generated by running `python3 D_verification/revision43_documentation_audit.py` from the package directory; that script independently validates all listed hashes. Historical files are preserved for context and are included in checksums.

## Verification

- Compile: PASS; output in `C_code_test_evidence/COMPILE_OUTPUT.txt`.
- Static boundary audit: PASS; output in `C_code_test_evidence/STATIC_AUDIT_OUTPUT.txt`.
- Existing suite: 247 passed, 0 failed; output in `C_code_test_evidence/TEST_OUTPUT.txt`.
- Decimal cost fixtures: PASS; output in `D_verification/DOCUMENTATION_ARITHMETIC_OUTPUT.txt`.
- HTML structure and corrected ETH values: PASS; see `D_verification/HTML_VERIFICATION_OUTPUT.txt`.
- Protected baseline: 12 SHA-256 values match the pre-edit record; see `C_code_test_evidence/BASELINE_SHA256_VERIFICATION.txt`.
- Package checksums: independently verified by the Revision 4.3 documentation audit.

No Revision 4.3 PDF is included. No production/broker/deployment readiness or architecture-test completion is claimed.
