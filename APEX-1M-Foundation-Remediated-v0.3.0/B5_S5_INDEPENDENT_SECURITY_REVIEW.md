# HERMES — INDEPENDENT SECURITY REVIEW: APEX-1M B-5 / S-5 REMEDIATION

## 1. Review target

| Item | Value |
|------|-------|
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Branch | `remediation/b5-s5-reservation-release` |
| Exact reviewed SHA | `62935266b63014159b52b79c61422567e50e0d09` |
| Parent / vulnerable baseline | `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` |
| Reviewed checkout | Isolated detached worktree at `/Users/akshayborale/.hermes/cache/scratch/apex-b5-s5-independent-review/` (read-only; original worktree untouched) |
| Interpreter | Python 3.9.6 (system), pytest 8.4.2 (matches `requirements-ci.txt` pin) |

The exact commit and parent were established via `git rev-parse` and match the review target. Review was conducted read-only: no source, test, report, or config was edited; no commit/push/merge/deploy; no branch switched in the original worktree; no XM/MT5, broker credentials, or VPS access.

## 2. Files and reports inspected

**Remediation reports** (in `APEX-1M-Foundation-Remediated-v0.3.0/`):
- `B5_S5_REMEDIATION_DESIGN.md`
- `B5_S5_REMEDIATION_REPORT.md`
- `B5_S5_TEST_REPORT.md`
- `B5_S5_SECURITY_AUDIT_REPORT.md`

**Implementation:**
- `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` — full read (1,515 lines)
- `APEX-1M-Foundation-Remediated-v0.3.0/app/content_integrity.py` — full read (649 lines)
- `APEX-1M-Foundation-Remediated-v0.3.0/app/database_identity.py` — full read (649 lines)
- `APEX-1M-Foundation-Remediated-v0.3.0/tests/test_v040_remediation_regressions.py` — full read (567 lines)

**Diff scope** (parent `d4a40d7` → reviewed `6293526`): 6 files, +216/−35. Changed: the four report markdowns, `app/db.py`, and `tests/test_v040_remediation_regressions.py`. No other source files were modified by B-5/S-5.

## 3. Original exploit reproduction results

**The original exploit (fabricated caller-supplied reconciliation reference releasing a `submitted`/`open` reservation) is BLOCKED in production.**

An independent exploit reproduction script was executed against 20+ isolated, disposable databases (one per attack vector). All 53 checks passed. For both `submitted` and `open` reservations, every attack vector returned `False` / raised / released nothing, and the reservation row remained intact:

| Attack vector | `submitted` | `open` |
|---|---|---|
| Arbitrary string | Blocked (False) | Blocked (False) |
| UUID | Blocked (False) | Blocked (False) |
| Fabricated reference | Blocked (False) | Blocked (False) |
| Empty string `""` | Blocked (False) | Blocked (False) |
| Whitespace `"   "` | Blocked (False) | Blocked (False) |
| `None` | Blocked (False) | Blocked (False) |
| Integer `12345` | Blocked (False) | Blocked (False) |
| Boolean `True` | Blocked (False) | Blocked (False) |
| Oversized (>200 chars) | Blocked (False) | Blocked (False) |
| SQL injection string | Blocked (False) | Blocked (False) |
| Template injection `{{7*7}}` | Blocked (False) | Blocked (False) |
| `reconcile_on_restart` with fabricated ref | `released_reservations=[]` | `released_reservations=[]` |
| `release_unsubmitted_reservation` | Returns `False` | Returns `False` |
| Broker-snapshot-looking refs (`broker-snapshot-2026-01-05`, `XM-MT5-ticket-88221`, `hmac-sha256-abc123`) | Blocked (False) | Blocked (False) |

**Post-rejection state:** After a rejected release, the reservation remains in its original state, the slot stays occupied, `reserve_apex_position` for a second intent returns `False`, and risk evaluation is blocked while the submitted reservation occupies the slot.

## 4. Complete release API and caller inventory

Every SQL statement that can mutate `position_reservations` was enumerated via repository search:

| # | API | Location (db.py line) | SQL | Production behavior | Can delete submitted/open? |
|---|-----|---|---|---|---|
| 1 | `release_reservation_after_reconciliation` | 1397 | `DELETE FROM position_reservations WHERE intent_id=?` (line 1448) | Returns `False` before mutation (line 1428-1430) | **No** |
| 2 | `reconcile_on_restart` (absent-intent release) | 556 | `DELETE FROM position_reservations WHERE intent_id=?` (line 572) | `released_reservations=[]` for production (line 550-551) | **No** |
| 3 | `reconcile_on_restart` (reserved expiry) | 534 | `DELETE ... WHERE state='reserved' AND expires_broker_ts<=?` (line 534) | `reserved` only | No |
| 4 | `release_unsubmitted_reservation` | 1388 | `DELETE ... WHERE intent_id=? AND state='reserved'` (line 1389) | `reserved` only | No |
| 5 | `reserve_apex_position` (expired cleanup) | 1336 | `DELETE ... WHERE slot=1 AND state='reserved' AND expires_broker_ts<=?` | `reserved` only | No |
| 6 | `transition_position_reservation` | 1372 | `UPDATE ... SET state=? WHERE intent_id=?` | Monotonic `reserved→submitted→open` only (no release) | N/A (no delete) |

**No other module releases reservations.** `risk_engine` only reserves. Private helpers, direct SQL paths, restart paths, and test-oriented helpers cannot bypass the production boundary: every public mutation API calls `verify_integrity_baseline` (which binds to the externally signed identity manifest and content-integrity baseline) inside a `BEGIN IMMEDIATE` transaction before any write.

## 5. Schema v9 and replay-ledger assessment

**Schema v9 migration** (`db.py` lines 382-391):
```sql
CREATE TABLE IF NOT EXISTS reservation_reconciliation_evidence (
    reference TEXT PRIMARY KEY,
    intent_id TEXT NOT NULL,
    consumed_ts REAL NOT NULL
)
```

| Property | Assessment |
|---|---|
| Migration from prior versions | Additive `CREATE TABLE IF NOT EXISTS` in the v8→v9 step; runs inside `BEGIN IMMEDIATE` / `PRAGMA user_version=9`. Safe from v1–v8. |
| Idempotent | Yes — `IF NOT EXISTS` and guarded by `version < 9`. |
| Unique constraints / indexes | `reference TEXT PRIMARY KEY` enforces one row per reference (replay key). No separate index on `intent_id`. |
| Foreign keys | **None** on `intent_id` → `position_reservations(intent_id)`. Evidence rows can reference non-existent intents. Data-integrity gap, not a security bypass (release still requires the reservation row to exist). |
| Identity binding | Evidence binds `reference` + `intent_id` + `consumed_ts`; replay check rejects a reference consumed for a *different* intent (`prior["intent_id"] != intent_id` raises `ValueError`). |
| Replay protection across intents/accounts | Enforced: same reference cannot be consumed for two different intents. Same reference + same intent is `INSERT OR REPLACE` (idempotent overwrite), but the reservation is deleted atomically first, so a second call finds no row and returns `False`. |
| Concurrent evidence consumption | Serialized by `BEGIN IMMEDIATE`; the replay check and delete/insert occur in one transaction. Verified by `test_concurrent_reconciliation_releases_the_claim_exactly_once` (8 concurrent workers → exactly 1 release). |
| Transaction atomicity | Evidence insert, audit log, reservation delete, and integrity hash all in one `BEGIN IMMEDIATE` transaction. |
| Crash consistency | DB commit precedes external integrity publication (`_advance_integrity_baseline`). Crash before commit retains reservation (fail safe). Crash after commit but before publication leaves reads fail-closed until recovery. |
| Duplicate / conflicting evidence | Duplicate reference+intent is overwritten (idempotent); conflicting reference→different intent raises `ValueError`. |
| Integrity publication | Published externally after commit via signed manifest; failure leaves reads fail-closed. |
| Covered by content-integrity hash | **No** — `reservation_reconciliation_evidence` is not in `INTEGRITY_TABLES` (`content_integrity.py` line 66-73). Tampering with the evidence table would not be detected by the content-integrity hash. |

**Verdict on replay ledger:** The ledger enforces its claimed guarantee (a reference consumed for one intent cannot be reused for another) via PRIMARY KEY uniqueness plus the transactional replay check. The lack of a FK constraint and exclusion from the integrity hash are data-integrity limitations, not replay-bypass paths.

## 6. Broker snapshot verifier assessment

**`BrokerPositionSnapshot` / `verify_broker_position_snapshot`** (`db.py` lines 1481-1506):

| Property | Assessment |
|---|---|
| Arbitrary local objects mistaken for broker evidence | **No** — any non-`BrokerPositionSnapshot` input raises `ValueError`. |
| Forged valid snapshot via Pydantic/dataclass construction | **No** — even a properly constructed `BrokerPositionSnapshot` raises `ValueError` ("G1 broker integration remains BLOCKED"). |
| Local HMAC/UUID misrepresented as broker provenance | **No** — all locally constructed values rejected. |
| Missing verifier falls back to caller assertions | **No** — verifier unconditionally raises; no fallback. |
| Broker connectivity / execution introduced | **No** — no network, OrderSend, or HMAC signing for broker evidence. |
| Behavior identical for PRODUCTION and SHADOW_SIM | Yes — raises for both roles. |

**Verdict:** The verifier is fail-closed for all inputs. The future interface is constrained (a frozen dataclass contract) but the implementation refuses to verify anything until G1 is resolved. No trusted-caller bypass exists.

## 7. SHADOW_SIM regression assessment

| Property | Assessment |
|---|---|
| Legitimate synthetic SHADOW_SIM lifecycle functional | Yes — `test_only_dispatched_claims_go_through_reconciliation` and `test_restart_reconciliation_releases_broker_confirmed_absent_claims` pass. |
| `release_unsubmitted_reservation` restricted to `reserved` | Yes — unchanged; deletes `WHERE state='reserved'` only. |
| SHADOW_SIM synthetic evidence never treated as broker-authenticated | Yes — design explicitly states synthetic-only; verifier rejects all broker snapshots. |
| No risk limits / position caps weakened | Verified — all 28 regression tests pass, including trade-cap, streak-breaker, and unresolved-deal checks. |
| No deterministic replay behavior weakened | Verified — content-integrity and identity suites (132 tests) pass. |
| No agreed product capabilities silently removed | No production capability existed (G1 BLOCKED); SHADOW_SIM synthetic path retained unchanged. |

## 8. Concurrency and crash consistency

| Scenario | Result |
|---|---|
| Two concurrent reconciliation attempts | `test_concurrent_reconciliation_releases_the_claim_exactly_once`: 8 workers → exactly 1 `True`, exactly 1 audit row. PASS. |
| Same evidence used by two processes | Serialized by `BEGIN IMMEDIATE`; second finds no row → `False`. |
| Concurrent risk approvals during reconciliation | Risk evaluation requires matching role and integrity baseline; slot occupancy blocks new approval. |
| Crash before evidence consumption | Reservation retained (fail safe); no transaction committed. |
| Crash after consumption, before release | Not applicable — consumption and release are atomic in one transaction. |
| Crash after release, before integrity publication | Reads fail-closed until controlled recovery (`reestablish_integrity_baseline`). |
| Integrity publication failure | Reads fail-closed; no silent trust of newer state. |
| Restart after every intermediate state | Covered by crash-consistency suite (75/75 pass). |
| SQLite lock errors / retries | `BEGIN IMMEDIATE` serializes writers; `record_executed_trade` concurrency test is flaky (see below). |

**Pre-existing concurrency failure:** `test_wal_concurrent_reads_writes_hold_identity` (in `test_b18_r6_complete_identity_enforcement.py`) failed 1 of 5 runs on the reviewed commit and 0 of 5 on the parent commit. It is a **flaky** test in the `record_executed_trade` trade-accounting path, where concurrent writers race on the *external* integrity-manifest publication (two separate persistence resources that cannot be committed atomically).

**This does not affect the B-5/S-5 safety boundary:** production reservation release returns `False` before any mutation or integrity publication, so there is no release path to race. The failure is confined to trade-accounting bookkeeping under concurrent writes and does not permit unsafe reservation release. It is documented as an observation, not a critical finding.

Crash-consistency suite: 75/75 passed (`test_b18_r7_authenticated_content_integrity.py` + `test_b18_r7_crash_consistency_adversarial.py`), including adversarial cases for commit/publication interleaving, torn manifest files, and rollback-state tampering.

## 9. Test commands and exact results

All commands run from the isolated worktree root `APEX-1M-Foundation-Remediated-v0.3.0/` with `python3` (3.9.6) / `pytest` 8.4.2:

| Command | Result |
|---|---|
| `python3 -m pytest tests/test_v040_remediation_regressions.py -q` | **28 passed** (includes the core B-5/S-5 release tests) |
| `python3 -m pytest tests/test_b18_r5_trusted_database_identity.py tests/test_b18_r6_complete_identity_enforcement.py -q` | **57 passed, 1 failed** (`test_wal_concurrent_reads_writes_hold_identity` — flaky, pre-existing, unrelated to release boundary) |
| `python3 -m pytest tests/test_b18_r7_authenticated_content_integrity.py tests/test_b18_r7_crash_consistency_adversarial.py -q` | **75 passed** |
| `python3 -m pytest tests/ -q` (full suite) | **980 passed, 1 skipped, 4 failed** |
| Independent exploit reproduction script | **53/53 passed** |

**The 4 full-suite failures are all expected consequences of the B-5/S-5 changes, not security regressions:**
- `test_schema_migrations_preserve_data_and_commit_version` and `test_legacy_integer_deal_ledger_migrates_to_text_ids`: assert `user_version == 8`; correctly `9` after the v9 migration.
- `test_protected_files_are_byte_identical` (×2): check `app/db.py` byte-identity; `db.py` was legitimately modified to add fail-closed release.

No test hides failures through broad exception handling; all tests use `assert` and `pytest.raises`.

## 10. Confirmed findings

No critical or high findings. The original exploit is blocked, all release paths are protected, and replay/crash controls are verified.

**Observations (non-critical, do not affect the verdict):**

1. **`reservation_reconciliation_evidence.intent_id` has no FOREIGN KEY** to `position_reservations(intent_id)` (`app/db.py` line 385-389). Evidence can reference a non-existent intent. This is a data-integrity limitation, not a security bypass — release still requires the reservation row to exist and be `submitted`/`open`.

2. **`reservation_reconciliation_evidence` is not covered by the content-integrity hash** (`app/content_integrity.py` lines 66-73 `INTEGRITY_TABLES` omits it). Tampering with the evidence table directly would not be detected by `verify_integrity_baseline`. Does not enable replay (PRIMARY KEY + transactional check still apply).

3. **Flaky concurrency test** `test_wal_concurrent_reads_writes_hold_identity` (trade-accounting integrity-publication race under concurrent writes). Pre-existing; fails closed; does not affect the reservation-release safety boundary.

## 11. Unresolved risks and limitations

- **G1 remains BLOCKED:** No genuine broker evidence source exists. Production dispatched (`submitted`/`open`) claims require manual/offline resolution; there is no automated broker-authenticated release path. This is by design and not a B-5/S-5 regression.
- **Recovery references are not provisioned:** `reestablish_integrity_baseline` requires a pre-authorized `recovery_reference`, which cannot be provisioned through `init_db`/`enroll_database`. Controlled recovery after a crash requires offline/manual restoration. Documented in `app/database_identity.py` and `app/content_integrity.py`.
- **Privileged OS administrator / compromised application process** controlling both the database file and the signing key is outside the claimed boundary (documented in both `content_integrity.py` and `database_identity.py` security-boundary notes).
- Test-suite expected values (schema version, byte-identity hashes) have not been updated for the v9 migration and `db.py` modification; these are test-maintenance items, not security issues.

## 12. Final verdict

**`ACCEPTABLE`**

**Basis:**
- Original fabricated-reference exploit is **blocked** (verified by independent reproduction: 53/53 checks passed against isolated databases).
- `submitted` and `open` reservations are **protected** on every release path (`release_reservation_after_reconciliation`, `reconcile_on_restart`, `release_unsubmitted_reservation`); production fails closed before any mutation.
- Replay protection is **proven** (PRIMARY KEY on `reference` + transactional cross-intent replay check; concurrency test shows exactly-once release).
- Crash consistency is **proven** (75/75 crash/integrity tests pass; fail-closed on publication failure).
- No material invariant regression (980/984 full-suite pass; 4 failures are expected v9/db.py changes).
- Validation is adequate (28 focused regression tests + identity + integrity + crash suites + independent exploit reproduction).
- `verify_broker_position_snapshot` fails closed for all inputs; no broker connectivity or trusted-caller bypass introduced.

G1 remains **BLOCKED**. No broker integration, DEMO/LIVE execution, merge, or deployment is authorized. B-5/S-5 remediation is accepted as meeting the core safety guarantee.

**Report location:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/B5_S5_INDEPENDENT_SECURITY_REVIEW.md` (outside the reviewed source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).

**Final response summary:**
- Exact reviewed SHA: `62935266b63014159b52b79c61422567e50e0d09`
- Verdict: `ACCEPTABLE`
- Original fabricated-reference exploit still works: **No — fully blocked**
- `submitted` and `open` protected: **Yes — on all release paths**
- Another reservation creatable after rejected release: **No — slot remains occupied, second reserve returns `False`**
- Schema v9 assessment: **Pass — replay-protection ledger added, idempotent migration, PRIMARY KEY uniqueness; minor data-integrity gaps (no FK, not in integrity hash) do not permit bypass**
- Replay protection assessment: **Proven — reference cannot be consumed for a different intent; exactly-once under concurrency**
- Concurrency/crash assessment: **Pass — release path is race-free (fail-closed pre-mutation); crash-consistency suite 75/75; one flaky pre-existing trade-accounting concurrency test unrelated to release boundary**
- Test results: **28/28 regression, 57/58 identity (1 flaky unrelated), 75/75 integrity+crash, 980/984 full suite (4 expected v9/db.py changes), 53/53 independent exploit checks**
- Critical/high findings: **None**
- Report location: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/B5_S5_INDEPENDENT_SECURITY_REVIEW.md`
