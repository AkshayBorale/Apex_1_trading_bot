> **Historical snapshot — v1.0.0 only.** The local macOS paths and test results below are retained as historical provenance. They are not current v1.0.1 acceptance evidence and must not be used to claim current verification. See `TEST_RESULTS.md` for the latest exact-commit CI snapshot.

# Independent verification

Every command is recorded separately. Full stdout is stored in the matching `*_*.txt` report and JSON. Test counts are parsed from the actual pytest output.

| Gate | Result | Exit | Command |
|---|---|---:|---|
| stage2_unit | 37 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tests/unit` |
| stage2_security | 12 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tests/security` |
| stage2_adversarial | 9 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tests/adversarial` |
| stage2_property | 3 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tests/property` |
| stage2_recovery | 17 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tests/recovery` |
| stage2_integration | 10 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tests/integration` |
| stage2_all | 88 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tests` |
| stage2_static | Stage 2 AST static audit: PASS (0 finding(s)) | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tools/static_audit.py` |
| stage2_compile | Compiled 40 Python files; 0 error(s) | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tools/compile_check.py` |
| stage2_mutation | Mutation probes: 3/3 detected | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tools/mutation_checks.py` |
| application_tests | 247 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q tests --ignore=trust-validation-harness-v0.1.0 --ignore=trust-validation-harness-v0.1.1 --ignore=trust-validation-harness-v0.1.2 --ignore=trust-validation-harness-v0.1.2.zip-smoke --ignore=design` |
| harness_v010 | 191 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q trust-validation-harness-v0.1.0/tests` |
| harness_v011 | 32 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q trust-validation-harness-v0.1.1/tests` |
| application_static_audit | STATIC AUDIT: PASS (6 app modules parsed; offline boundary and migration call graph clean) | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 tools/static_audit.py` |
| documentation_audit | RESULT: PASS — 12/12 checks passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 tools/documentation_audit.py` |
| arithmetic_audit | PASS: 3 Decimal fixtures; dual price-risk paths agree; conservative cent ceilings verified | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 tools/documentation_arithmetic_audit.py` |
| harness_v012 | 90 passed | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider -q /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/reports/harness-v012-7mdxq50g/trust-validation-harness-v0.1.2/tests` |
| protected_hashes | Protected baseline: 413/413 hashes match; Git out-of-scope changes: 0 | 0 | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/tools/verify_protected.py` |
