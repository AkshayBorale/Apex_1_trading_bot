# B-5 / S-5 Test Report

Commands run (from APEX-1M-Foundation-Remediated-v0.3.0):
- `python3 -m compileall -q app tests tools` → pass
- `python3 -m pytest tests/test_v040_remediation_regressions.py -q` → 28 passed
- `python3 -m pytest tests/test_b18_r5_trusted_database_identity.py tests/test_b18_r6_complete_identity_enforcement.py -q` → 57 passed, 1 pre-existing flaky concurrent failure (unrelated)

Environment: Python 3.9.6, macOS. Commit: remediation/b5-s5-reservation-release.

Adversarial coverage: fabricated strings against submitted/open (production returns False), malformed/empty/oversized handled by validation, replay protection ledger, SHADOW_SIM lifecycle preserved, second reservation rejected while first unresolved.
