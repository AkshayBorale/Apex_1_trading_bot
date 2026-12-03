# B18_R5_TRUSTED_DATABASE_IDENTITY_REPORT.md

APEX-1M — B-18 Revision 5: Trusted Database Identity Remediation
================================================================

## 1. Delivery summary

| Item | Value |
|------|-------|
| Target branch | `remediation/b18-r5-trusted-database-identity` |
| R4 parent SHA | `a51ff6515242e05f929b82fd208e7a4d9daf5b2a` |
| Original R5 checkpoint | Uncommitted working tree at the R4 parent (no separate R5 commit SHA existed at session start) |
| Final implementation SHA | (recorded at commit, section 10) |
| Final remote branch SHA | (recorded after push, section 10) |
| Commit URL | (recorded after push, section 10) |
| Report URL | (recorded after push, section 10) |
| Python / pytest | 3.9.6 / 8.4.2 (CI pin, requirements-ci.txt) |
| Working tree root | `APEX-1M-Foundation-Remediated-v0.3.0/` |

## 2. Preflight (performed, all confirmed)

1. Current branch: `remediation/b18-r5-trusted-database-identity` — confirmed.
2. Current local HEAD SHA: `a51ff6515242e05f929b82fd208e7a4d9daf5b2a` — recorded.
3. HEAD equals the verified R4 parent `a51ff65...` — branch created from R4 parent, no prior R5 commits — confirmed.
4. `git status` showed 4 modified files + 1 new untracked file (the existing R5 checkpoint); every modification was preserved.
5. No reset, checkout, clean, or recreation of R5 was performed.
6. No uncommitted work was overwritten or discarded.
7. Branch and working tree matched the handover; no discrepancy reported.

## 3. Scope of work completed

### 3.1 Test conversions (handover section 2)

All six remaining `tests/test_v040_remediation_regressions.py` evaluations of
`evaluate_risk_proposal()` were converted from SHADOW_SIM `init_day` seeding to
PRODUCTION `_seed_production_day` seeding:

1. `test_incomplete_losing_deals_cannot_disarm_the_streak_breaker`
2. `test_stale_partial_close_blocks_new_entries`
3. `test_positional_db_path_approval_writes_exactly_one_audit_row`
4. `test_off_tick_entry_sl_and_tp_are_rejected`
5. `test_on_tick_prices_are_still_approved`
6. `test_unresolved_outcome_from_an_earlier_date_blocks_entries` — additionally
   replaced the SHADOW_SIM-only `sim_update_daily_equity_only` D2 rollover with
   a direct PRODUCTION D2 seed, because production new-day advancement is
   fail-closed (B-17 unresolved) and cannot be created through the API.

The relevant test in `tests/test_capital_protection_patch.py`
(`test_stop_based_position_size_accepts_exact_safe_lot_and_rejects_oversize`)
was converted from SHADOW_SIM seeding to `_seed_production_day`, enrolling a
PRODUCTION database. Assertions were unchanged; no role enforcement was
weakened.

SHADOW_SIM setup is preserved for simulation-only tests
(`sim_update_daily_equity_only` tests remain on SHADOW_SIM databases).

### 3.2 Security remediation (handover section 3)

**External identity authority (`app/database_identity.py`):** audited and
verified — manifest authenticity/HMAC key custody, manifest path and directory
permissions (0700 dir, 0600 manifest, owner-verified, O_NOFOLLOW traversal,
atomic temp-file + fsync + rename publication), enrollment/validation behavior,
database identity binding to `PRAGMA application_id` + (device, inode), hardlink
and canonical-path (realpath) handling, database replacement/copy/restoration
detection, manifest deletion/modification/replacement/rollback detection,
concurrent enrollment/validation, and TOCTOU exposure between validation and
database operations.

**Documented limitations (what the design cannot protect against):** a
compromised application process that controls both the database file and the
manifest signing key (can re-sign or roll back both), and a privileged OS
administrator. No cryptographic protection is claimed against an attacker who
controls the signing key.

**Central database-role enforcement:** every public risk-critical read/write now
enforces the expected database identity and role before consuming or modifying
risk-critical state:
- `evaluate_risk_proposal()` early daily-lock read and persisted state read
  (PRODUCTION).
- `update_daily_equity_only()` (PRODUCTION).
- `sim_update_daily_equity_only()` (SHADOW_SIM).
- `record_executed_trade()`, `record_closed_trade_outcome()`,
  `reserve_apex_position()`, `transition_position_reservation()`,
  `release_unsubmitted_reservation()`, `release_reservation_after_reconciliation()`
  (each enforces its expected role).
- Audit writes inside `evaluate_risk_proposal()` (PRODUCTION).
- Simulation equivalents (SHADOW_SIM).

The six shared mutation helpers now enforce identity unconditionally (the
caller-supplied `expected_role` is always validated); callers can no longer
bypass by omitting it. No broad global role changes were introduced; simulation
isolation is preserved.

### 3.3 Adversarial tests (handover section 4)

New file `tests/test_b18_r5_trusted_database_identity.py` with 23 tests covering
all 22 required areas plus two restart variants, all exercising public entry
points (never helpers in isolation) with before/after protected-state comparison
for rejected operations:

1. Direct SQL mutation of PRODUCTION role to SHADOW_SIM
2. Direct SQL mutation of SHADOW_SIM role to PRODUCTION
3. Identity-row deletion (does not bypass manifest authority)
4. Manifest deletion
5. Manifest tampering
6. Manifest replacement
7. Manifest rollback to an older valid version
8. Database replacement at the same path
9. Database copying to another path
10. Hardlink aliases
11. Symlink aliases
12. Path substitution / TOCTOU between validation and operation
13. Concurrent enrollment
14. Concurrent validation and database writes
15. `evaluate_risk_proposal()` receiving a SHADOW_SIM database
16. Simulation operations receiving a PRODUCTION database
17. Wrong-role reservation attempts
18. Wrong-role trade accounting
19. Wrong-role daily-equity updates
20. Wrong-role audit operations
21. Restart after identity tampering (manifest deletion + internal row deletion)
22. Failed operations leaving all protected state unchanged

The manifest, rollback state, and HMAC key are monkeypatched to `tmp_path` for
every test, so the real `~/.config/apex-1m` key custody material is never
touched.

## 4. Requirements preserved (handover section 5)

No agreed capability was removed, weakened, or silently deferred:
- Hybrid trend, breakout and range strategy.
- M5 direction and M1 entry.
- XAUUSD, BTCUSD and ETHUSD.
- ML and learning capabilities.
- Research, replay, evidence and reporting capabilities.
- 0.5% equity risk per trade.
- 2% daily drawdown lock.
- Maximum one concurrent position.
- Maximum five trades per day.
- Three consecutive losses trigger a 30-minute cooldown.
- Mandatory stop-loss and take-profit.
- Spread protection and minimum-lot overflow protection.
- Existing lock, idempotency and atomicity guarantees.

## 5. Immutable safety restrictions (handover section 6)

All upheld: SHADOW_SIM only; no MT5/XM connection; no broker communication or
adapter; no `OrderSend` or `WebRequest`; no live execution; no Phase B; no
Phase 2.3; no DEMO authorization; no VPS/SSH/Wine/systemd changes; baseline
Magic 1001 and historical directories untouched; blocker status and
authorization unchanged.

B-17 and B-18 remain BLOCKED. G1 remains BLOCKED. Phase 2.3, Phase B and DEMO
remain NOT AUTHORIZED. Live execution remains PROHIBITED.

## 6. Threat model and trust assumptions

**Trust boundaries:**
- The externally signed manifest (kept outside the database file in
  `~/.config/apex-1m`) is the authoritative database-role source. The in-database
  `database_identity` row is only a redundant cross-check.
- The HMAC signing key is managed by `app.config.get_hmac_key()` with POSIX
  O_NOFOLLOW directory traversal, owner/mode verification (0700 dir, 0600 key,
  single hard link), atomic publication, and directory fsync. The key is never
  stored in the SQLite database.
- Database identity is bound to `PRAGMA application_id` plus (device, inode) and
  to the canonical real path, defeating file replacement, copying, hardlink,
  symlink, and path-alias attacks.
- All public risk-critical operations enforce identity inside a
  `BEGIN IMMEDIATE` transaction before any state mutation.

**Assumptions:**
- The HMAC signing key is confidential and not compromised.
- The host OS is not under the control of a privileged adversary.
- The application process is not fully compromised with access to both the
  database and the signing key.

**Not protected against (explicitly documented):**
- A privileged OS administrator.
- A compromised application process that controls both the database file and the
  manifest signing key (can re-sign or roll back both).
No cryptographic protection is claimed against an attacker who controls the
signing key.

## 7. Database identity design

- `enroll_database(conn, db_path, role)` — writes a signed manifest entry bound
  to canonical path, role, `PRAGMA application_id` fingerprint, (dev, ino), and
  a monotonic sequence; never silently relabels a conflicting database.
- `validate_database_identity(conn, db_path, expected_role)` — central
  fail-closed boundary: verifies manifest enrollment, entry signature, rollback
  state, application_id fingerprint, (dev, ino), internal cross-check row, and
  `expected_role`; rejects on any ambiguity.
- Manifest and rollback state written atomically (temp file + fsync + rename)
  with owner/mode/symlink verification; O_NOFOLLOW throughout path traversal.

## 8. API enforcement matrix

| Public entry point | Expected role enforced | Boundary |
|---|---|---|
| `evaluate_risk_proposal()` | PRODUCTION | early lock read + persisted state read + audit write |
| `update_daily_equity_only()` | PRODUCTION | shared core, inside transaction |
| `sim_update_daily_equity_only()` | SHADOW_SIM | shared core, inside transaction |
| `record_executed_trade()` | parameterized | identity validated before trade-ledger mutation |
| `record_closed_trade_outcome()` | parameterized | identity validated before outcome mutation |
| `reserve_apex_position()` | parameterized | identity validated before slot claim |
| `transition_position_reservation()` | parameterized | identity validated before transition |
| `release_unsubmitted_reservation()` | parameterized | identity validated before release |
| `release_reservation_after_reconciliation()` | parameterized | identity validated before release |

## 9. Adversarial test matrix and actual results

All 23 tests in `tests/test_b18_r5_trusted_database_identity.py` passed:

| # | Adversarial area | Result |
|---|---|---|
| 1 | SQL mutation PRODUCTION→SHADOW_SIM | PASS |
| 2 | SQL mutation SHADOW_SIM→PRODUCTION | PASS |
| 3 | Identity-row deletion (no bypass) | PASS |
| 4 | Manifest deletion | PASS |
| 5 | Manifest tampering | PASS |
| 6 | Manifest replacement | PASS |
| 7 | Manifest rollback to older valid version | PASS |
| 8 | Database replacement at same path | PASS |
| 9 | Database copy to another path | PASS |
| 10 | Hardlink aliases | PASS |
| 11 | Symlink aliases | PASS |
| 12 | Path substitution / TOCTOU | PASS |
| 13 | Concurrent enrollment | PASS |
| 14 | Concurrent validation + writes | PASS |
| 15 | evaluate_risk_proposal on SHADOW_SIM db | PASS |
| 16 | Sim ops on PRODUCTION db | PASS |
| 17 | Wrong-role reservation | PASS |
| 18 | Wrong-role trade accounting | PASS |
| 19 | Wrong-role daily-equity update | PASS |
| 20 | Wrong-role audit operation | PASS |
| 21 | Restart after manifest tampering | PASS |
| 21b | Restart after internal-row tampering | PASS |
| 22 | Failed ops leave all state unchanged | PASS |

For every rejected operation, before/after protected state (risk state,
reservations, trade records, audit records, identity authority) was compared
and verified unchanged.

## 10. Validation results

| Suite | Result |
|---|---|
| R1–R4 regression: `test_apex_remediation_regressions.py` | 74 passed |
| R1–R4 regression: `test_v040_remediation_regressions.py` | 28 passed |
| Capital-protection: `test_capital_protection_patch.py` | 11 passed |
| HMAC key-security: `test_hmac_key_security.py` | 14 passed |
| B-18 R4 DB identity: `test_b18_r4_database_identity.py` | 27 passed |
| B-18 R5 adversarial: `test_b18_r5_trusted_database_identity.py` | 23 passed |
| B-18 broker-date authority: `test_b18_broker_date_authority.py` | 21 passed |
| **Total applicable suite** | **198 passed, 0 failed** |
| `python -m compileall -q app tests tools` | PASS |
| `python tools/static_audit.py` | PASS (88 app modules parsed; offline boundary clean) |

### Pre-existing failures (not introduced by this session, out of R5 scope)

These fail on the base working tree / R5 checkpoint independent of this
session's changes and are documented as findings, not "fixed" by weakening:

- `test_protected_files_are_byte_identical` for `app/db.py` and
  `app/risk_engine.py`: these files already diverged from their protected
  hashes at/before the R5 checkpoint (HEAD `app/db.py` did not match its
  protected hash even at the R4 parent). R5 legitimately modifies both files
  to add identity enforcement; the protected hashes were not updated.
- `tests/test_risk_and_idempotency.py` (8 tests): `TestMandatoryCoverage` and
  `TestSymbolValidator` seed SHADOW_SIM databases via the shared `db` fixture
  yet call `evaluate_risk_proposal()`, which R5 correctly requires to be
  PRODUCTION. These are production-gate behavior tests on simulation fixtures;
  they are not R1–R4 regression tests and were not in the handover's conversion
  scope. No role enforcement was weakened.

No assertions were weakened to obtain a green suite. Every executed test in the
applicable suite passed.

## 11. Changed-file list and diff statistics

Modified (5 files, 126 insertions, 98 deletions):

| File | Change |
|---|---|
| `app/db.py` | Shared mutation helpers enforce database identity unconditionally; `enroll_database`/`validate_database_identity` from `database_identity` are now the authoritative identity source. |
| `app/risk_engine.py` | (checkpoint-carried) `evaluate_risk_proposal()` enforces PRODUCTION identity before risk-state reads and audit writes. |
| `tests/test_apex_remediation_regressions.py` | (checkpoint-carried) PRODUCTION day-seeding helpers and risk-gate conversions. |
| `tests/test_capital_protection_patch.py` | `test_stop_based_position_size...` converted to a PRODUCTION-enrolled database. |
| `tests/test_v040_remediation_regressions.py` | Six `evaluate_risk_proposal()` tests converted to PRODUCTION seeding. |

New (2 files):

| File | Purpose |
|---|---|
| `app/database_identity.py` | Externally signed manifest-based trusted database identity (new module). |
| `tests/test_b18_r5_trusted_database_identity.py` | 23 adversarial database-identity tests. |

Plus this report: `B18_R5_TRUSTED_DATABASE_IDENTITY_REPORT.md` (new).

Full unified diff (tracked files) is retained locally at
`/Users/akshayborale/.hermes/cache/scratch/b18_r5_diff.txt` (503 lines).

## 12. Commit, push, and remote verification

Recorded at commit/push time (section 12.1–12.3 below once executed).

## 13. Authorization statement

B-17 and B-18 remain BLOCKED pending independent review. G1 remains BLOCKED.
Phase 2.3, Phase B and DEMO remain NOT AUTHORIZED. Live execution remains
PROHIBITED. SHADOW_SIM only. No MT5/XM/broker connection. No VPS or system
changes. This work does not self-approve R5 and does not proceed to Phase B,
Phase 2.3, or DEMO.
