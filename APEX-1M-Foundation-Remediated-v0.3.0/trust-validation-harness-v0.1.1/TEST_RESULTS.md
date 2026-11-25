# Test results — v0.1.1

**Overall:** PASS

## Dynamic pytest counts

| Total | Passed | Failed | Errors | Skipped | Xfailed | Xpassed | Not collected |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 32 | 32 | 0 | 0 | 0 | 0 | 0 | 0 |

Counts were parsed from the executed pytest JUnit XML report. Skipped and non-collected tests are not counted as passed.

## Verification commands

### harness_tests

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider --junitxml=/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/trust-validation-harness-v0.1.1/reports/pytest-results.xml /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/trust-validation-harness-v0.1.1/tests`
- Exit code: `0`
- Result: ============================== 32 passed in 0.04s ==============================

### existing_application_tests

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q --ignore=GPT_INDEPENDENT_REVIEW_PACKAGE --ignore=trust-validation-harness-v0.1.1 --ignore=trust-validation-harness-v0.1.0`
- Exit code: `0`
- Result: 247 passed in 1.46s

### harness_static_audit

- Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 trust-validation-harness-v0.1.1/tools/static_audit.py`
- Exit code: `0`
- Result: PASS; 14 files; 0 violations

### static_audit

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

### isolation

- Command: `python3 trust-validation-harness-v0.1.1/tools/run_all.py` (the runner calls the verifier once)
- Result: `PASS`; protected `196` hashes; historical `57` hashes.
- No protected file was restored.
