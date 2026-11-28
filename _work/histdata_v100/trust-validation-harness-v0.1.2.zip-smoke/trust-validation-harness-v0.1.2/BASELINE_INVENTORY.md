# Baseline Inventory — Trust Validation Harness v0.1.2

**Phase 0 completed before v0.1.2 implementation.** `baseline-manifest.json` is machine-readable and records path, expected/actual SHA-256, classification, source version and verification status. All protected and historical entries match.

- Project revision: `cab784cb213a55789d287deed357c72f54d633d7`; APEX application v0.4.0; documentation Revision 4.3.
- Trust Boundary Design: v1.0.0; all eight required design documents inspected.
- v0.1.0 location: `trust-validation-harness-v0.1.0/`; 57 files; aggregate SHA-256 `82d3435abf240ef50358b99fc00eeb7a45f018ac38e45cd402f4c83320f36f54`.
- v0.1.1 location: `trust-validation-harness-v0.1.1/`; 35 files; aggregate SHA-256 `bf55acef6a05b346b0c6ce583cc8e02fa372b82041d5a1adc664775050c76f6e`.
- Aggregate definition: SHA-256 over sorted `relative-path + NUL + file-SHA256 + LF` rows.
- Actual baseline runs: application 247 passed; v0.1.0 191 passed; v0.1.1 32 passed; static audit PASS; documentation audit 12/12; arithmetic audit three Decimal fixtures PASS.
- Protected files: 6 application source, 4 application test, 4 audit/tool files, plus remaining protected project files; 196 total.
- Pre-existing sibling release archive SHA-256 `7e23025fd709ae3b80d708e9884630a75bd89797eef2465344453dba1a972283`; external `../.DS_Store` SHA-256 `ca890e91d31fa5b21d194454e515761da818119b8141a1f5b1298bb8a42878e6`. Both are outside this task's write scope and remain untouched.
- Git status before v0.1.2: only pre-existing untracked artifacts/packages; no tracked changes. Full protected/hash details are in `baseline-manifest.json`.
- Mismatches: **0**. No stop condition triggered.

## Baseline commands and actual results

| Scope | Command | Exit/result |
|---|---|---|
| v0.1.0 | `python3 -m pytest -p no:cacheprovider trust-validation-harness-v0.1.0/tests -q` | 0; 191 passed |
| v0.1.1 | `python3 -m pytest -p no:cacheprovider trust-validation-harness-v0.1.1/tests -q` | 0; 32 passed |
| Application | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q --ignore=GPT_INDEPENDENT_REVIEW_PACKAGE --ignore=trust-validation-harness-v0.1.1 --ignore=trust-validation-harness-v0.1.0` | 0; 247 passed |
| Static | `python3 tools/static_audit.py` | 0; PASS (6 app modules) |
| Documentation | `python3 tools/revision43_documentation_audit.py` | 0; PASS 12/12 |
| Arithmetic | `python3 tools/documentation_arithmetic_audit.py` | 0; PASS (3 fixtures) |
| v0.1.1 checksum | `shasum -a 256 -c trust-validation-harness-v0.1.1/reports/CHANGE_MANIFEST.sha256` | 0; OK |

**Baseline status: PASS.**
