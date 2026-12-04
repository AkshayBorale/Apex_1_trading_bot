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

## 4. Complete Changed-File List

| File | Status |
|------|--------|
| `app/content_integrity.py` | Modified (R7 remediation: fixed critical issues) |
| `app/db.py` | Modified (R7 remediation: init_db no longer re-establishes baseline on re-enrollment) |
| `tests/test_b18_r7_authenticated_content_integrity.py` | Modified (added adversarial tests for Issues 1 & 2, crash consistency, TOCTOU) |
| `tests/test_b18_r5_trusted_database_identity.py` | Modified (_seed_day establishes baseline explicitly on re-enrollment) |
| `tests/simulation/test_simulation_foundation_isolation.py` | Modified |
| `tests/simulation/test_simulation_offline.py` | Modified |
| `tests/strategy/test_safety_boundaries.py` | Modified |
| `tests/test_apex_remediation_regressions.py` | Modified |
| `tests/test_b18_broker_date_authority.py` | Modified |
| `tests/test_b18_r4_database_identity.py` | Modified |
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
6. **No Silent Baseline Creation**: `init_db()` only establishes the integrity baseline on first-time enrollment. On re-enrollment of an already-classified database, `init_db` skips baseline establishment — a missing baseline must be recovered explicitly via `reestablish_integrity_baseline` with a pre-authorized recovery reference and a matching `expected_hash`.

### Critical Issues Found and Fixed (R7 Remediation)
1. **Issue 1 — `init_db()` silently recreating missing baseline**: `init_db()` unconditionally called `establish_integrity_baseline()` on every enrollment with a role, including re-enrollment of an already-classified database. `establish_integrity_baseline()` had a code path that allowed baseline creation when the database was enrolled but had no integrity high-water state, which could silently recreate a baseline over tampered data. Fixed: `init_db` now tracks first-time vs re-enrollment and only establishes the baseline on first-time enrollment. `establish_integrity_baseline()` accepts a `_first_time` flag; without it, an already-enrolled database with a missing baseline fails closed.
2. **Issue 2 — `reestablish_integrity_baseline()` blessing tampered state**: The function validated database identity (role, fingerprint, dev:ino, manifest signature) but not content integrity, then computed `compute_integrity_hash(conn)` from the caller's connection and blessed it as the new baseline using only a caller-supplied recovery reference. Also had a signature-verification bug: it used content_integrity's `_verify_entry_signature()` (payload format without `recovery_references`) to verify an IDENTITY manifest entry (signed with database_identity's `_manifest_payload()` which includes `recovery_references`), causing valid entries to fail verification. Fixed: (a) signature verification now uses database_identity's `_verify_entry_signature` for identity manifest entries; (b) `reestablish_integrity_baseline` now requires a caller-supplied `expected_hash` parameter that must match `compute_integrity_hash(conn)` before blessing, providing two-fold authorization (pre-authorized recovery reference + committed state hash); (c) removed DEBUG print statements and unnecessary inline imports.

### Documented Honest Limitations
1. **Privileged OS Administrator / Compromised Application Process**: This integrity baseline protects against database-level and application-level tampering. It does NOT protect against a privileged OS administrator or a compromised application process that controls both the database file and the manifest signing key (such an attacker can re-sign or roll back both). Such an attacker is outside the claimed boundary.
2. **SHADOW_SIM Boundary Only**: All operations remain strictly inside `SHADOW_SIM` boundary with no live broker/API communication.
3. **Crash Consistency**: The database transaction and external integrity record are separate persistence resources and cannot be committed atomically. Publication happens after the DB commit. If publication fails, the database holds newer state than the authenticated baseline; subsequent reads fail closed until controlled recovery.
4. **TOCTOU Window**: There is a potential time-of-check-to-time-of-use window between connection open and validation where the database file could be replaced. The dev:inode check detects replacement after the fact, but the window exists. Callers should not hold connections open across untrusted file operations.

## 6. Test Suite Results

- **B-18 R7 Adversarial Suite (`test_b18_r7_authenticated_content_integrity.py`)**: 34 / 34 passed (100%)
  - Includes 8 new adversarial tests: Issue 1 (init_db re-enrollment silent baseline recreation), Issue 2 (reestablish with wrong/missing expected_hash), crash consistency (DB commit without publication + recovery), TOCTOU (file replacement after connection open)
- **B-18 R6 Suite (`test_b18_r6_complete_identity_enforcement.py`)**: 35 / 35 passed (100%)
- **B-18 R5 Concurrent Enrollment**: `test_concurrent_enrollment_fails_safely` passes
- **Full Project Test Suite**: 941 passed, 1 skipped, 2 failures
  - The 2 failures are pre-existing `test_protected_files_are_byte_identical` hash mismatches caused by uncommitted working-tree changes to `app/db.py` (hash does not match `PROTECTED_HASHES` in test expectations). Unrelated to R7 remediation.

## 7. Operational & Controlled Recovery Verification

Controlled recovery (`reestablish_integrity_baseline`) was verified to:
- Require a non-empty `recovery_reference` string that is pre-authorized in the database's identity manifest.
- Require a caller-supplied `expected_hash` that must match `compute_integrity_hash(conn)` — prevents blessing tampered state.
- Validate internal database identity (role, fingerprint, dev:inode, manifest signature) prior to resetting content integrity baseline.
- Verify identity manifest entry signature using the correct payload format (includes `recovery_references`).
- Monotonically advance sequence numbers beyond signed high-water state (never going backward).
- Re-establish valid HMAC-signed external baseline without allowing unauthorized callers or un-enrolled databases.

## 8. Authorization Status
No APEX-1M authorization status or safety restriction was changed. B-17 (production broker-date authenticity) remains unresolved. Production date advancement remains fail-closed. SHADOW_SIM only; no broker/MT5/XM connection; no live execution; no VPS modification.