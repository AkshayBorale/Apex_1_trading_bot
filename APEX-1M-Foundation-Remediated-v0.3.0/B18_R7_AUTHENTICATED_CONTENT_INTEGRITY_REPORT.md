# B-18 R7: Authenticated Content Integrity — Final Report

## 1. Exact R6 Baseline SHA
`434ac232988a14631f24dcee6deb11747e242262`

## 2. R7 Branch Name
`remediation/b18-r7-authenticated-content-integrity`

## 3. Parent Chain
```
434ac23 (HEAD -> remediation/b18-r7-authenticated-content-integrity) B-18 R6: complete identity enforcement
f841915 (origin/remediation/b18-r5-trusted-database-identity) B-18 R5: trusted database identity remediation
a51ff65 (origin/remediation/b18-r4-database-identity-enforcement) docs: record accurate R4 commit SHA
aae0316 B-18 R4: enforce persistent database-role boundary
f18560b (origin/remediation/b18-r3-synthetic-authority-isolation) B-18 R3: structurally isolate synthetic date authority
```

## 4. Complete Changed-File List (14 files)

| File | Status |
|------|--------|
| `app/content_integrity.py` | Added (new) |
| `app/db.py` | Modified |
| `tests/test_b18_r7_authenticated_content_integrity.py` | Added (new) |
| `tests/simulation/test_simulation_foundation_isolation.py` | Modified |
| `tests/simulation/test_simulation_offline.py` | Modified |
| `tests/strategy/test_safety_boundaries.py` | Modified |
| `tests/test_apex_remediation_regressions.py` | Modified |
| `tests/test_b18_broker_date_authority.py` | Modified |
| `tests/test_b18_r4_database_identity.py` | Modified |
| `tests/test_b18_r5_trusted_database_identity.py` | Modified |
| `tests/test_b18_r6_complete_identity_enforcement.py` | Modified |
| `tests/test_capital_protection_patch.py` | Modified |
| `tests/test_risk_and_idempotency.py` | Modified |
| `tests/test_v040_remediation_regressions.py` | Modified |

## 5. Security Boundary & Honest Limitations

### Claimed Boundary
1. **External Manifest Custody**: Canonical protected-state digest is independently authenticated and stored OUTSIDE the SQLite database in a signed manifest (`~/.config/apex-1m/content_integrity_manifest.json`), HMAC-signed via approved POSIX O_NOFOLLOW key custody (`app.config.get_hmac_key`).
2. **Database Identity Binding**: Baseline entry is cryptographically bound to the enrolled database identity (role, application_id fingerprint, dev:inode).
3. **Monotonic Sequence & High-Water Tracking**: Anti-rollback protection via sequence checks and signed high-water state.
4. **Fail-Closed Enforcement**: Direct SQL modifications of protected tables (`daily_risk_state`, `position_reservations`, `executed_trades`, `processed_deals`, `logical_trade_outcomes`, `order_intents`), manifest tampering, missing/deleted baselines, sequence rollback, and cross-role substitution are all detected fail-closed prior to any risk-critical read or mutation.
5. **Crash Consistency Model**: DB commit and external publication are separate resources. Publication occurs post-DB commit. If publication fails, subsequent reads fail closed until controlled recovery with audit reference (`reestablish_integrity_baseline`) is performed.
6. **No Silent Baseline Creation**: A missing or invalid baseline for an enrolled database never silently re-initializes. Recovery requires explicit out-of-band audit references.

### Documented Honest Limitations
1. **Privileged OS Administrator / Compromised Application Process**: This integrity baseline protects against database-level and application-level tampering. It does NOT protect against a privileged OS administrator or a compromised application process that controls both the database file and the manifest signing key (such an attacker can re-sign or roll back both). Such an attacker is outside the claimed boundary.
2. **SHADOW_SIM Boundary Only**: All operations remain strictly inside `SHADOW_SIM` boundary with no live broker/API communication.

## 6. Test Suite Results

- **B-18 R7 Adversarial Suite (`test_b18_r7_authenticated_content_integrity.py`)**: 27 / 27 passed (100%)
- **B-18 R6 Suite (`test_b18_r6_complete_identity_enforcement.py`)**: 35 / 35 passed (100%)
- **Combined B-18 Security Test Suite**: 62 / 62 passed (100%)
- **Full Project Test Suite**: 936 passed, 1 skipped (0 failures)

## 7. Operational & Controlled Recovery Verification
Controlled recovery (`reestablish_integrity_baseline`) was verified to:
- Require a non-empty `recovery_reference` string for audit logging.
- Validate internal database identity prior to resetting content integrity baseline.
- Monotonically advance sequence numbers beyond signed high-water state (never going backward).
- Re-establish valid HMAC-signed external baseline without allowing unauthorized callers or un-enrolled databases.
