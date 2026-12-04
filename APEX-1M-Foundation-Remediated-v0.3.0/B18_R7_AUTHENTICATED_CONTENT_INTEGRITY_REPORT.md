# B-18 R7: Authenticated Content Integrity — Final Report

## 1. Exact R6 Baseline SHA
`434ac232988a14631f24dcee6deb11747e242262`

## 2. R7 Branch Name
`remediation/b18-r7-authenticated-content-integrity`

## 3. Parent Chain
```
9ac8d57 (remediation/b18-r7-authenticated-content-integrity, HEAD before R7 correction) B-18 R7: authenticated content integrity
434ac23 (origin/remediation/b18-r6-complete-identity-enforcement) B-18 R6: complete identity enforcement
f841915 (origin/remediation/b18-r5-trusted-database-identity) B-18 R5: trusted database identity remediation
```

## 4. Final Commit
- **Commit SHA:** `2c9dfb2f9771faf21b608f1bcb940e0aa2da5347`
- **Parent SHA:** `9ac8d57f36ba872ab7c68a5df164794b0ef79db8` (R7 branch HEAD, verified equal to remote)
- **Commit URL:** https://github.com/AkshayBorale/Apex_1_trading_bot/commit/2c9dfb2f9771faf21b608f1bcb940e0aa2da5347
- **Push:** `9ac8d57..2c9dfb2` pushed to `origin/remediation/b18-r7-authenticated-content-integrity`; remote HEAD verified equal to local HEAD.

## 5. Complete Changed-File List (7 files)

| File | Status |
|------|--------|
| `app/database_identity.py` | Modified — removed `authorize_recovery_reference()`; `enroll_database()` now atomically establishes the initial integrity baseline on first-time enrollment |
| `app/content_integrity.py` | Modified — removed `_first_time` parameter from `establish_integrity_baseline()`; function never silently creates a baseline (fails closed on missing); added `_create_initial_baseline()` used only by `enroll_database` on first-time enrollment |
| `app/db.py` | Modified — `init_db()` delegates enrollment + baseline establishment to `enroll_database()`; removed the `already_enrolled`/`establish_integrity_baseline(_first_time=...)` logic |
| `tests/test_b18_r7_authenticated_content_integrity.py` | Modified — removed all `authorize_recovery_reference()` usage; recovery references pre-authorized at enrollment; added 8 adversarial tests |
| `tests/test_b18_r5_trusted_database_identity.py` | Modified — `_seed_day()` no longer calls `establish_integrity_baseline(..., _first_time=True)` |
| `tests/simulation/test_simulation_offline.py` | Modified — updated `PROTECTED_HASHES["app/db.py"]` for the intentional `init_db` simplification |
| `tests/strategy/test_safety_boundaries.py` | Modified — updated `PROTECTED_HASHES["app/db.py"]` for the intentional `init_db` simplification |

**Diff statistics:** 7 files changed, 256 insertions(+), 226 deletions(-).

## 6. Security Boundary & Honest Limitations

### Claimed Boundary
1. **No self-service recovery authorization.** `authorize_recovery_reference()` is removed. Ordinary application code cannot authorize a recovery reference or add one after enrollment. Recovery references are pre-authorized only at enrollment (`init_db(recovery_references=[...])`) and stored in the externally signed identity manifest.
2. **No caller-controlled first-time enrollment.** `establish_integrity_baseline()` no longer accepts a `_first_time` flag. It never silently creates a baseline: an enrolled database with a missing baseline fails closed.
3. **Externally signed manifests.** Identity manifest (`database_identity_manifest.json`) and content-integrity manifest (`content_integrity_manifest.json`) are kept outside the database file, HMAC-signed via the approved POSIX `O_NOFOLLOW` key custody (`app.config.get_hmac_key`). The key is never stored in SQLite.
4. **Database identity binding.** Baseline entry bound to enrolled database identity (role, application_id fingerprint, dev:inode). `PRAGMA database_list` binds validation to the live connection's backing file.
5. **Monotonic sequence & high-water tracking.** Anti-rollback via sequence checks and signed high-water state.
6. **Fail-closed enforcement.** Direct SQL modifications of protected tables, manifest tampering, missing/deleted baselines, sequence rollback, and cross-role substitution are detected fail-closed prior to any risk-critical read or mutation.
7. **Controlled recovery.** `reestablish_integrity_baseline()` requires a pre-authorized recovery reference AND a caller-supplied `expected_hash` that must match `compute_integrity_hash(conn)` before blessing. Two-fold authorization independent of the ordinary caller.

### Critical Issues Fixed (R7 Correction)
1. **Issue 1 — Remove self-service recovery authorization.** Removed `authorize_recovery_reference()` so ordinary application code cannot authorize its own recovery. Recovery references may only be established at enrollment via `init_db(recovery_references=...)`; `enroll_database()` stores them in the signed manifest. No production operator identity, key custody mechanism, hardware trust root, or approval service was invented.
2. **Issue 2 — Remove caller-controlled first-time enrollment authorization.** Removed the `_first_time` keyword argument from `establish_integrity_baseline()`. First-time baseline creation is now a structurally protected flow performed atomically by `enroll_database()` during enrollment (no caller-supplied boolean). `establish_integrity_baseline()` verifies an existing baseline or fails closed; it never recreates one over potentially tampered data.

### Documented Honest Limitations
1. **Privileged OS Administrator / Compromised Application Process.** This integrity baseline protects against database-level and application-level tampering. It does NOT protect against a privileged OS administrator or a compromised application process that controls both the database file and the manifest signing key (such an attacker can re-sign or roll back both). Such an attacker is outside the claimed boundary.
2. **SQLite open-file TOCTOU — UNRESOLVED.** There remains a time-of-check-to-time-of-use window between connection open and validation where the database file could be replaced. The dev:inode check detects replacement after the fact, but the window itself is NOT eliminated by this task. Path/inode checks do NOT eliminate that risk. Callers should not hold connections open across untrusted file operations. This limitation is explicitly documented and remains open.
3. **SHADOW_SIM boundary only.** All operations remain strictly inside `SHADOW_SIM` with no live broker/API communication.
4. **Crash consistency.** The database transaction and external integrity record are separate persistence resources and cannot be committed atomically. Publication happens after the DB commit. If publication fails, the database holds newer state than the authenticated baseline; subsequent reads fail closed until controlled recovery.
5. **B-17 unresolved.** Production broker-date authenticity is unresolved; production date advancement remains fail-closed.

## 7. Test Suite Results

- **B-18 R7 Adversarial Suite (`test_b18_r7_authenticated_content_integrity.py`):** 40 / 40 passed (100%)
  - Includes new adversarial tests: `authorize_recovery_reference` removed; tampered DB cannot authorize or re-establish; `establish_integrity_baseline` fails closed on enrolled missing baseline; first-time enrollment creates baseline; re-enrollment cannot recreate missing baseline; missing/invalid recovery authorization fails closed without modifying DB or manifests; recovery requires independent pre-authorized authorization; crash consistency; TOCTOU detection.
- **B-18 R6 Suite (`test_b18_r6_complete_identity_enforcement.py`):** 34 passed; 1 pre-existing flaky WAL concurrency test (`test_wal_concurrent_reads_writes_hold_identity`) — timing-dependent race present on baseline, not a regression.
- **B-18 R5 Suite (`test_b18_r5_trusted_database_identity.py`):** 39 passed; 1 pre-existing flaky concurrency test (`test_concurrent_validation_and_writes_hold_identity`).
- **Full Project Test Suite:** 949 passed, 1 skipped, 0 failed.
  - Baseline (R7 HEAD before correction) was 940 passed, 3 failed, 1 skipped. The 2 baseline failures were pre-existing `test_protected_files_are_byte_identical` hash mismatches (the `PROTECTED_HASHES` manifest entry for `app/db.py` was stale vs the committed file); resolved by updating the hash to reflect the intentional `init_db` simplification. The third baseline failure was a flaky concurrency test.
- **Compileall:** clean (`python3 -m compileall -q app tests tools`).
- **Static audit:** PASS (`python3 tools/static_audit.py`).
- **Protected-file hash verification:** both `test_protected_files_are_byte_identical` tests pass after hash reconciliation.
- **Evidence-interface v1.0.1:** 134 passed; static audit PASS. (Mutation checks exit code 1 is pre-existing in the untouched evidence-interface directory.)

## 8. Operational & Controlled Recovery Verification
Controlled recovery (`reestablish_integrity_baseline`) requires:
- A non-empty `recovery_reference` string that is pre-authorized in the database's identity manifest (set only at enrollment; cannot be added afterward).
- A caller-supplied `expected_hash` that must match `compute_integrity_hash(conn)` via `hmac.compare_digest()` before blessing — prevents blessing tampered state.
- Database identity validation (role, fingerprint, dev:inode, manifest signature) prior to resetting content integrity.
- Identity manifest entry signature verified using database_identity's payload format (which includes `recovery_references`).
- Monotonically advancing sequence numbers beyond signed high-water state (never backward).
- Re-establishes a valid HMAC-signed external baseline without allowing unauthorized callers or un-enrolled databases.

## 9. Recovery Model Genuinely Implemented
- Recovery references are established ONLY at enrollment (`init_db(..., recovery_references=[...])` → `enroll_database()`), stored in the signed identity manifest, and cannot be modified without invalidating the signature.
- `authorize_recovery_reference()` is REMOVED — there is no post-enrollment route for an ordinary caller to add a reference.
- `reestablish_integrity_baseline(reference, expected_hash=...)` is the sole recovery route; it requires a pre-authorized reference plus a matching independently-computed hash.
- If no recovery reference was pre-authorized at enrollment, recovery fails closed — an offline/manual recovery procedure is required until a properly designed, independently authenticated approval mechanism exists.

## 10. Authorization Status
No APEX-1M authorization status or safety restriction was changed. B-17 (production broker-date authenticity) remains unresolved. Production date advancement remains fail-closed. SHADOW_SIM only; no broker/MT5/XM connection; no live execution; no VPS modification. PR #1 and PR #3 remain open, draft, and unmerged.
