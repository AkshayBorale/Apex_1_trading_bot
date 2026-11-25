# Test Results — Trust Validation Harness v0.1.2

**Status:** READY_FOR_INDEPENDENT_REVIEW

SYNTHETIC TEST DATA — NOT BROKER EVIDENCE.

Run ID: `TVH012-20261125T175606Z`; injected synthetic clock: `2026-01-05T12:00:00+00:00`.

## v0.1.2 test counts (JUnit XML)

| Collected | Passed | Failed | Errors | Skipped | Xfailed | Xpassed | Unimplemented | Not executed |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 90 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Per-scenario outcomes, rejection reasons and state assertions are in `reports/test-results.json` and `SCENARIO_TRACEABILITY.md`.

## Commands and results

### v0.1.2_tests

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider --junitxml=/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/trust-validation-harness-v0.1.2/reports/pytest-v0.1.2.xml /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/trust-validation-harness-v0.1.2/tests`
- Exit code: `0`
- Result: ============================== 90 passed in 0.30s ==============================

### v0.1.1_regression

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q trust-validation-harness-v0.1.1/tests`
- Exit code: `0`
- Result: 32 passed in 0.03s

### existing_application_tests

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q --ignore=GPT_INDEPENDENT_REVIEW_PACKAGE --ignore=trust-validation-harness-v0.1.0 --ignore=trust-validation-harness-v0.1.1 --ignore=trust-validation-harness-v0.1.2`
- Exit code: `0`
- Result: 337 passed in 1.87s

### v0.1.2_static_audit

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 trust-validation-harness-v0.1.2/tools/static_audit.py`
- Exit code: `0`
- Result: }

### existing_static_audit

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 tools/static_audit.py`
- Exit code: `0`
- Result: STATIC AUDIT: PASS (6 app modules parsed; offline boundary and migration call graph clean)

### documentation_audit

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 tools/revision43_documentation_audit.py`
- Exit code: `0`
- Result: RESULT: PASS — 12/12 checks passed

### arithmetic_audit

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 tools/documentation_arithmetic_audit.py`
- Exit code: `0`
- Result: PASS: 3 Decimal fixtures; dual price-risk paths agree; conservative cent ceilings verified

### compilation_check

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 trust-validation-harness-v0.1.2/tools/compile_check.py`
- Exit code: `0`
- Result: COMPILE PASS: 30 Python files, 0 errors

### mutation_checks

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 trust-validation-harness-v0.1.2/tools/mutation_checks.py`
- Exit code: `0`
- Result: }

### protected_hash_verification

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 trust-validation-harness-v0.1.2/tools/verify_hashes.py`
- Exit code: `0`
- Result: }

### isolation verification

- Result: `PASS`; Git `PASS`; baseline hashes `288/288` matched.
- This run invokes isolation once, after the independent hash comparison.
- No file was restored.


### ZIP extraction smoke test

- Command: `python3 -m pytest -p no:cacheprovider --junitxml=<extracted-package>/reports/pytest-zip-smoke.xml <extracted-package>/tests`
- Result: `90 passed`; this ran from the extracted archive package.
- Hash command: `python3 <extracted-package>/tools/verify_hashes.py`
- Result: `PASS`; 288/288 baseline entries matched, 0 missing, 0 mismatches.
- Isolation command: `python3 <extracted-package>/tools/verify_isolation.py --no-git`
- Result: `PASS`; Git `UNAVAILABLE`, baseline `PASS` (the package-only extraction does not include a Git checkout).
- Manifest: both detached SHA-256 entries verified with `shasum -a 256 -c reports/CHANGE_MANIFEST.sha256`.

The inner C15 probe injected `RuntimeError` during pytest setup. Its nested runner recorded one error and zero failures/passes; the exception was not counted as a successful security rejection.
