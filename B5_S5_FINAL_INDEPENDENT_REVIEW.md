# B-5/S-5 Final Independent Review

**Repository:** `AkshayBorale/Apex_1_trading_bot`
**Branch:** `remediation/b5-s5-reservation-release`
**Review type:** Independent, read-only security and validation review
**Conducted:** read-only detached worktrees; no edits, commits, pushes, merges, deployments; no broker/XM/MT5/VPS access; G1 remains BLOCKED; Phase 2.3 unauthorized.

---

## 1. Exact commit identity

| Item | Value |
|------|-------|
| Target SHA | `0c878f2092574998af27def06f35e1bfe19695a8` |
| Parent SHA | `6e16645f8b7d64b2066493aebab43417e826c4f2` |
| Target commit message | B-5/S-5 validation remediation: update stale schema-version expectations and protected-file baseline |
| Parent commit message | B-5/S-5: add independent security review report |
| Checkout | Detached isolated worktree (now removed); original worktree untouched |
| Verified via | `git rev-parse HEAD` / `HEAD^`; `git cat-file -t` for both SHAs |

## 2. Commit and changed-file assessment

**Diff scope (parent `6e16645` → target `0c878f2`):** 3 files changed, +5/−5. **Only test files were modified; `app/db.py` production code is byte-identical between parent and target.**

| File | Change |
|------|--------|
| `tests/simulation/test_simulation_offline.py` | `app/db.py` protected hash `e7b3b3f7…ec54` → `7898e8b6…d4b`, with comment `# B-5/S-5 approved baseline: v9 migration + fail-closed reservation release` |
| `tests/strategy/test_safety_boundaries.py` | Same `app/db.py` hash update + same B-5/S-5 comment |
| `tests/test_apex_remediation_regressions.py` | Schema-version expectations `8` → `9` (2 `PRAGMA user_version` assertions + 1 `version` assertion) |

**Assessment:** The change is a baseline correction, not a security alteration. The previous independent review (`B5_S5_INDEPENDENT_SECURITY_REVIEW.md`, ACCEPTABLE at `6293526`) noted these test expectations were stale relative to the v9 migration and `db.py` modification; this commit brings them into agreement with the actual production code. No test assertion was weakened, removed, or broadened; no `skip`/`xfail` markers exist in any of the three files.

## 3. Migration-test assessment

`SCHEMA_VERSION = 9` (`app/db.py:284`) matches the updated assertions exactly.

**v9 migration (`app/db.py`, version 8→9 step):** additive, idempotent
```sql
CREATE TABLE IF NOT EXISTS reservation_reconciliation_evidence (
    reference TEXT PRIMARY KEY,
    intent_id TEXT NOT NULL,
    consumed_ts REAL NOT NULL
)
```
- Guarded by `version < 9`; uses `IF NOT EXISTS`; sets `PRAGMA user_version=9`.
- Runs inside the same `BEGIN IMMEDIATE` transaction as the rest of migration; `ROLLBACK` on any exception (transaction behavior preserved).
- Migration ordering (v1→…→v8→v9) preserved; data-preservation assertions retained.

**Migration tests (target):**
| Test | Result |
|------|--------|
| `test_legacy_integer_deal_ledger_migrates_to_text_ids` (asserts `version == 9`) | PASS |
| `test_schema_migrations_preserve_data_and_commit_version` (asserts `user_version == 9`, data preserved, `processed_deals` columns preserved) | PASS |
| `test_migration_failure_rolls_back_schema_and_version` (asserts `user_version == 0`, only `daily_risk_state` after failure) | PASS |
| Group | **3 passed** |

**Parent comparison:** the same 4 schema-version/baseline tests FAIL on parent `6e16645` (4 failed), e.g. `app/db.py was modified — expected e7b3b3f7… but actual 7898e8b6…`. This confirms the target commit corrects stale expectations to match actual (correct) production code, rather than weakening checks.

## 4. Protected-file baseline assessment and independently calculated hashes

Independently computed `sha256sum app/db.py` at target commit:

```
7898e8b6b12eefdec6fce2ab832c9b7fa28acd0a7d02e68849bb5868dfc27d4b  app/db.py
```

This **exactly matches** the updated protected-file baseline in both `test_simulation_offline.py` and `test_safety_boundaries.py`. The baseline update is narrowly scoped: only `app/db.py`'s digest changed, with an explicit B-5/S-5 authorization comment; all other protected files (`config.py`, `models.py`, `risk_engine.py`, `symbol_validator.py`, `market_data/__init__.py`) retain their existing digests and coverage. No protected-file coverage was removed.

**Protected-file integrity suites (target):**
| Suite | Result |
|-------|--------|
| `tests/simulation/test_simulation_offline.py` (`test_protected_files_are_byte_identical`) | 5 passed |
| `tests/strategy/test_safety_boundaries.py` (`test_protected_files_are_byte_identical`, all variants) | 19 passed |
| Combined (all protected-file variants) | **16 test nodes passed** |

## 5. B-5/S-5 security revalidation (production code at target commit)

`app/db.py` is byte-identical between parent `6e16645` and target `0c878f2`, so the production behavior revalidated here is the same B-5/S-5 remediation shipped at `6293526`, re-inspected at this commit.

| Guarantee | Implementation at target | Verdict |
|-----------|--------------------------|---------|
| Fabricated reconciliation references cannot release submitted/open reservations | `release_reservation_after_reconciliation`: if `role == PRODUCTION or expected_role == PRODUCTION`, `ROLLBACK` + `return False` before any mutation. Caller strings/UUIDs/booleans never treated as broker evidence (G1 BLOCKED). | **Holds** |
| Rejected releases preserve reservation and occupied slot | Production path returns `False`/empty before any `DELETE`; reservation row intact; slot stays occupied; second `reserve_apex_position` returns `False` for a different intent while slot occupied. | **Holds** |
| Second reservation cannot be created while slot occupied | `reserve_apex_position` only inserts when `row is None`; occupied slot → returns `False` for a different intent. | **Holds** |
| Replay protection atomic and effective | `reservation_reconciliation_evidence(reference TEXT PRIMARY KEY)` + cross-intent replay check (`prior["intent_id"] != intent_id` → `ValueError`); evidence insert, audit log, reservation delete, and integrity hash all in one `BEGIN IMMEDIATE` transaction. | **Holds** |
| `release_unsubmitted_reservation` restricted to genuinely unsubmitted | `DELETE FROM position_reservations WHERE intent_id=? AND state='reserved'` — `reserved` only. | **Holds** |
| `reconcile_on_restart` fails closed | Production role → `released_reservations = []` (no dispatched claim released). | **Holds** |
| Broker snapshot verification fail-closed | `verify_broker_position_snapshot` raises `ValueError` unconditionally (G1 BLOCKED); no locally constructed HMAC/UUID/Pydantic accepted; no fallback. | **Holds** |
| SHADOW_SIM behavior unchanged | SHADOW_SIM retains the synthetic reconciliation release path; never treated as broker-authenticated. | **Holds** |

**Security-boundary conclusion:** No material security defect. Original fabricated-reference exploit remains blocked; all release paths fail closed in production; replay protection is transactional and atomic; broker verification fails closed for all inputs.

## 6. Concurrency comparison with matched evidence

Two tests flagged as potentially failing:
- `test_wal_concurrent_reads_writes_hold_identity` (trade-accounting / identity path)
- `test_concurrent_reconciliation_releases_the_claim_exactly_once` (reservation-release replay path)

**Method:** 30 repeated runs of each test on target `0c878f2` and on parent `6e16645`, same interpreter (Python 3.9.6, pytest 8.4.2), same machine, matched ordering/load. Run counts, pass/fail, and exception types recorded.

| Test | Target `0c878f2` | Parent `6e16645` | Failure mode |
|------|-----------------|-----------------|--------------|
| `test_wal_concurrent_reads_writes_hold_identity` | 27 passed / 3 failed | 28 passed / 2 failed | `DatabaseIdentityError: content-integrity check failed` (content_integrity.py:366) |
| `test_concurrent_reconciliation_releases_the_claim_exactly_once` | 29 passed / 1 failed | 29 passed / 1 failed | `DatabaseIdentityError: content-integrity check failed` (content_integrity.py:366) |

**Analysis:**
- Failure rates are statistically indistinguishable between target and parent → the flakiness is **not caused by this commit**.
- `app/db.py` is byte-identical between the two commits, so B-5/S-5 changed **no** synchronization, transaction, integrity-publication, or reservation-claim behavior between parent and target.
- The failure is raised by `verify_integrity_baseline` **before any mutation** (`content_integrity.py:366`) — it **fails closed**. No double-release, no unsafe reservation release, no replay bypass was ever observed. The `exactly once` safety property held in every passing run; the single failing run errored out pre-mutation.
- A third concurrency test in the same family, `test_concurrent_duplicate_closed_deal_is_processed_once`, failed once in the full-suite run but passed **10/10 in isolation**, confirming intermittent timing-related flakiness, not a deterministic defect.

**Classification:** Timing-related / environmental flakiness in the content-integrity baseline under concurrent writers (two persistence resources that cannot be committed atomically). Pre-existing, present identically on parent, fails closed, unrelated to the B-5/S-5 reservation-release safety boundary. **Evidence sufficient — not unresolved.**

## 7. Complete validation results (target commit `0c878f2`)

| Check | Command | Result |
|-------|---------|--------|
| Four previously-failing tests individually | `pytest <4 schema/baseline tests>` | **16 passed** (all variants pass on target; all 4 fail on parent) |
| Migration suite | 3 migration tests in `test_apex_remediation_regressions.py` | **3 passed** |
| Protected-file integrity suites | `test_simulation_offline.py`, `test_safety_boundaries.py` | **5 passed + 19 passed** |
| B-5/S-5 regression tests | `tests/test_v040_remediation_regressions.py` | **27 passed, 1 failed** (flaky concurrency test, fails closed; passes 29/30 when repeated) |
| Content-integrity suite | `tests/test_b18_r7_authenticated_content_integrity.py` | **44 passed** |
| Crash-consistency suite | `tests/test_b18_r7_crash_consistency_adversarial.py` | **31 passed** |
| Both concurrency tests repeatedly | 30 runs each on target + 30 each on parent | Matched flakiness on both (see §6); fails closed |
| Full application suite | `python -m pytest -q tests` | **983 passed, 1 failed, 1 skipped** (single failure `test_concurrent_duplicate_closed_deal_is_processed_once`, intermittent timing-related, passes 10/10 in isolation) |
| Compileall | `python -m compileall -q app tests tools` | **PASS** |
| Static audit | `python tools/static_audit.py` | **PASS** (89 app modules; offline boundary and migration call graph clean) |
| `git diff --check` | `git diff --check 6e16645 0c878f2 -- APEX-1M-Foundation-Remediated-v0.3.0` | **CLEAN** |

Commands run from worktree root `APEX-1M-Foundation-Remediated-v0.3.0/` with Python 3.9.6 / pytest 8.4.2 (matches `requirements-ci.txt` pin). No test was edited or skipped to produce these results.

## 8. Confirmed findings and unresolved risks

**Confirmed findings (none security-critical):**
1. Baseline correction is genuine and narrowly scoped: test schema-version expectations and the `app/db.py` digest now match actual production code; no assertion weakened, no check removed, no skip introduced.
2. Concurrency flakiness (`test_wal_concurrent_reads_writes_hold_identity`, `test_concurrent_reconciliation_releases_the_claim_exactly_once`, `test_concurrent_duplicate_closed_deal_is_processed_once`) is timing-related, present identically on parent `6e16645`, and fails closed (`DatabaseIdentityError` raised pre-mutation). Not a security regression; not caused by this commit.

**Unresolved risks (pre-existing, outside B-5/S-5 scope):**
- G1 remains BLOCKED: no genuine broker evidence source exists; production dispatched (`submitted`/`open`) release has no automated broker-authenticated path (by design).
- The content-integrity baseline race under concurrent writes remains an intermittent flakiness in trade-accounting tests; it fails closed and does not affect the reservation-release boundary.

## 9. Final verdict

**Security-boundary acceptance: ACCEPTABLE**
- The B-5/S-5 safety guarantee holds: fabricated reconciliation references cannot release submitted/open reservations in production; rejected releases preserve the reservation and slot; replay protection is atomic and effective; `release_unsubmitted_reservation` is restricted to `reserved`; `reconcile_on_restart` fails closed; broker snapshot verification fails closed; SHADOW_SIM unchanged.

**Overall test-suite validation: essentially green**
- 983 passed / 1 failed / 1 skipped. The single full-suite failure is an intermittent timing-related concurrency failure that fails closed, passes 10/10 in isolation, is present identically on the parent commit, and is not a security defect. compileall PASS, static audit PASS, `git diff --check` CLEAN.

**Final verdict: ACCEPTABLE**

There is no material security defect remaining, and the evidence is sufficient. The commit corrects stale test baselines to match the verified v9 migration and `app/db.py` production code without weakening any security check. G1 remains BLOCKED; no broker integration, DEMO/LIVE execution, merge, or deployment is authorized.

**Report location:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/B5_S5_FINAL_INDEPENDENT_REVIEW.md` (outside the reviewed source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
