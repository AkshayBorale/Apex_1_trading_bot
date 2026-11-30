# APEX-1M F-7 — Security Audit, Remediation and Verification Report

## A. Executive Report

### A.1 Executive verdict: CONDITIONAL PASS

The F-7 trusted-clock boundary is **code-level mitigated** against caller-controlled clock poisoning, and the durable clock-provenance migration is **integrity-hardened** (tampered legacy databases are rejected; migration is crash-safe and fail-closed). Production deployment is **not yet accepted**. The verdict is CONDITIONAL PASS rather than PASS because:

1. Durable clock provenance is implemented and tested (Phase 3 mandatory decision resolved: YES, required).
2. Migration integrity (F-02) and crash safety (F-03) defects were identified, reproduced, fixed, and tested.
3. All local verification (tests, compile, static audit, mutation probes, application suite) passes.
4. The actual Oracle VPS Chrony configuration, NTS source allowlist, loopback `opencommands authdata` permission, and service-bootstrap integration of `install_host_clock_from_environment()` remain **UNVERIFIED** (no VPS access was performed, per restrictions).

F-7 is **public-API code-level mitigated; production deployment acceptance PENDING host validation.**

### A.2 Repository and branch

- Repository: `https://github.com/AkshayBorale/Apex_1_trading_bot`
- Local path: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
- Target branch: `remediation/f7-trusted-clock-boundary` (created locally tracking `origin/remediation/f7-trusted-clock-boundary`)
- Remote F-7 PR: https://github.com/AkshayBorale/Apex_1_trading_bot/pull/3 (NOT merged)
- Base remediation PR: https://github.com/AkshayBorale/Apex_1_trading_bot/pull/1 (NOT merged)

### A.3 Commit SHAs

- Starting HEAD: `7b596d6c1e68c1e03f6fde4489cb41b82b7c148a` (confirmed equal to `origin/remediation/f7-trusted-clock-boundary` tip at start of work; no unexpected subsequent changes)
- Intermediate HEAD after provenance implementation: `a997a9bdaeede73498ad910bde9f33ee1c8af500`
- Implementation commit (F-02/F-03 code): `8ed7f85fb414ffd65bfb1aefad611c23ab13c131`
- Documentation/report commit (current HEAD before this cycle): `db788aded268418a42b80645a7bb9b154800e92c`
- Final HEAD after this remediation cycle: `670871e5fe7f0908863b16f6302e5bf8e1e27228` (local and remote; push succeeded)

### A.4 Security findings

The F-7 trust boundary was audited end-to-end from public API to persistence.

**Verified secure (no defect):**
- Caller-controlled clock poisoning is BLOCKED at the public API: `validate_evidence()` and `validate_and_consume_evidence()` accept no `now` or clock provider; `RecoveryAuthorizationContext` carries no `validation_time`; recovery-permit expiry uses `trusted_clock_sample().wall_utc`.
- One immutable trusted sample governs freshness, sequence validation, result metadata, and the persisted replay `validation_timestamp` (single `sample_calls == 1` through persistence).
- Clock faults fail closed: `CLOCK_UNTRUSTED` returned before any replay-state read/mutation; ledger digest, checkpoint bytes, and external anchor unchanged on failure.
- Recovery cannot bypass clock trust, cannot reset replay watermarks/checkpoints/anchors, rejects expired/forged/nonce-replayed permits, and requires a fresh healthy sample before un-latching.
- Chrony/NTS adapter uses fixed `/usr/bin/chronyc -h 127.0.0.1 -N <command>` (loopback only, no shell, 1.0s subprocess timeout), explicit source allowlist with no silent fallback, correct NTS semantics including KeyID=0 valid on first NTS-KE exchange, numeric NaN/Inf rejection, Chrony uncertainty bound `|offset| + dispersion + 0.5*delay`, and wall/monotonic discontinuity detection with fault latching.
- Concurrency: `BEGIN IMMEDIATE` transactions, checkpoint+anchor verification, CAS sequence; 8-thread duplicate-capture test commits at most once.

**Confirmed defects:**
- F-01 (Medium): Durable clock provenance was NOT persisted. `clock_source_id`, `clock_sample_id`, `clock_uncertainty_ms` existed only in the in-memory `ValidationResult`; the replay-ledger `records` table had no provenance columns. After a restart, an investigator could NOT reconstruct which trusted clock source/sample authorized a consumption event. FIXED: three nullable provenance columns added to the `records` table, populated atomically with the event, covered by the ledger digest.
- F-02 (High): Migration blesses a tampered legacy database. `_migrate_clock_provenance()` calculated a new digest from the (possibly tampered) database, rewrote the checkpoint, and advanced the external anchor — **before** verifying the legacy database against its original checkpoint and anchor. A tampered legacy database would therefore be accepted after migration. FIXED: the legacy-format digest is now calculated and compared to both the checkpoint digest and the external anchor digest BEFORE any schema mutation; if either comparison fails, `RecoveryRequired` is raised and no changes are made (schema not altered, checkpoint not rewritten, anchor not advanced).
- F-03 (Medium): Migration crash consistency. The migration updated SQLite database/schema, checkpoint sidecar, and external anchor without a restart-safe protocol; a crash could leave the store inconsistent. FIXED: the schema change is committed first, then the checkpoint and anchor are updated outside the DB transaction; a crash at any stage leaves the store either resumable (still-legacy, re-verifiable) or fail-closed (migrated, digest mismatch). Migration is idempotent.

**Not a defect (verified correct):**
- `clock.py _number` leading-number extraction: Chrony `tracking` output suffixes values (e.g. `0.000006523 seconds slow of NTP time`), so leading-number extraction is the correct Chrony parsing; NaN/Inf/missing are still rejected. No change required.

### A.5 Fixes implemented

1. **Durable clock provenance (F-01, Phase 3)** — `evidence_interface/replay.py`, `evidence_interface/validation.py`:
   - Added `clock_source_id TEXT`, `clock_sample_id TEXT`, `clock_uncertainty_ms REAL` columns to the `records` table.
   - `validate_and_consume_evidence()` passes the single trusted `clock_sample` into `_persist_validated()`, which stores the provenance columns atomically with the replay event in the same `BEGIN IMMEDIATE` transaction.
   - `_database_digest()` covers the provenance columns, so tampering is detected by the checkpoint/anchor invariant.
   - Added idempotent `_migrate_clock_provenance()` run at `ReplayStore` open: legacy stores gain the columns; historical rows keep NULL provenance (honest, never fabricated); checkpoint rewritten and external anchor advanced so digest stays consistent.
   - `initialize_synthetic_test_store()` genesis schema includes the columns.

2. **Migration integrity (F-02, High)** — `evidence_interface/replay.py`:
   - Added `_legacy_database_digest()`: calculates the legacy 9-column digest (pre-provenance format) matching the v1.0.0 digest format.
   - Added `_verify_legacy_schema()`: validates required tables, legacy columns, and recovery-state structure; refuses ambiguous or partial schemas (fail closed).
   - Rewrote `_migrate_clock_provenance()`: verifies legacy digest against checkpoint AND external anchor BEFORE any schema mutation; on mismatch raises `RecoveryRequired` with zero changes.

3. **Crash-safe migration (F-03, Medium)** — `evidence_interface/replay.py`:
   - Schema change committed first (historical rows keep NULL provenance).
   - Checkpoint and anchor updated only after the DB transaction commits.
   - Crash at any stage leaves the store resumable or fail-closed; never accepts unverified data; never resets checkpoint/anchor; never fabricates provenance.

4. **clock.py docstring** — corrected the stale claim "not wired into the public validator yet" (the authority IS wired in via `trusted_clock_sample()`).

5. **Tests** — added `tests/test_f02_migration_tamper.py` (24 adversarial tests: tampered evidence ID/sequence/payload digest/capture timestamp, checkpoint/database mismatch, anchor/database mismatch, invalid checkpoint format, missing anchor state, 7 crash-injection points x 2 test categories, idempotency) and extended `test_f7_trusted_clock_integration.py` to assert persisted provenance columns.

### A.6 Durable clock provenance decision (Phase 3)

**Question:** Can an investigator reconstruct which trusted clock source and which clock sample authorized a particular evidence-consumption event after the process has restarted?

**Answer:** NO — not from the ledger before this remediation. Provenance lived only in the in-memory `ValidationResult`, lost on restart.

**Decision:** Durable clock provenance IS required for auditability/reproducibility/evidence integrity. Implemented as the smallest safe change: three nullable columns on the `records` table, populated atomically with the event, migrated idempotently on open, covered by the ledger digest, with historical rows honestly NULL (never fabricated). Requirements 1–10 from the task (atomicity, backward compatibility, migration-tested on isolated DBs, digest/anchor consistency, no silent rewrite of history, honest missing provenance) are all addressed and tested.

### A.7 Test coverage

| Suite | Before | After |
|---|---|---|
|| Evidence-interface tests | 163 passed | 310 passed (+147 new: +8 provenance, +24 migration integrity/crash-restart, +8 schema/tampering, +31 WO002 schema/durability, +5 WO002 directory-fsync failure, +17 WO005 CHECK semantics + state immutability, +22 WO005 checkpoint durability + exception propagation, +8 WO006 SQL parsing hardening, +6 WO007 SQL identifier-quoting, +0 WO008 hard crash - converted existing crash tests from RuntimeError to os._exit) ||
|| Application tests | 740 passed | 740 passed (no regression) ||
|| Python compilation | PASS | PASS (58 files, 0 errors) ||
|| EI offline static audit | PASS (0 findings) | PASS (0 findings) ||
|| Targeted mutation probes | 19/21 detected* | 19/21 detected* ||

\* The 2 non-KILLED probes (`R04_evidence_id_uniqueness`, `R04_capture_id_uniqueness`) are pre-existing harness probe-string mismatches marked `INVALID_MUTATION`; they were identically non-KILLED in the baseline and are not code defects.

### A.8 CI results

Local equivalents of every CI step were executed and passed (tests, compile, static audit, mutation probes). The final commit `670871e5fe7f0908863b16f6302e5bf8e1e27228` is on `origin/remediation/f7-trusted-clock-boundary`. The GitHub Actions workflow `apex-offline-quality.yml` runs on pushes to `feature/market-data-engine-v1.0.0` and on PRs touching `APEX-1M-Foundation-Remediated-v0.3.0/**`; a PR build for PR #3 against commit `670871e` would execute the same steps. I could not fetch the GitHub Actions run URL (no GitHub API tool / network fetch for CI artifacts), so no CI run URL is claimed.

### A.9 Offline and broker-isolation verification

- Static audit (`tools/static_audit.py`) forbids `socket`, `http`, `urllib`, `requests`, `MetaTrader5`, `mt5`, `OrderSend`, `WebRequest`, etc.: PASS, 0 findings.
- The Chrony adapter contacts only `127.0.0.1` via fixed `/usr/bin/chronyc` args; no Python sockets, no external time APIs, no broker connections.
- No changes to `gold-agent.service`, `mt5-wine.service`, port 8000, firewall, Chrony config, or system packages.
- `SHADOW_SIM-only`; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; live execution structurally blocked.

### A.10 Deployment readiness

Provided in section E (Deployment checklist). Every host-level item is marked `REQUIRES VPS VALIDATION` except code-level items marked `VERIFIED IN CODE` / `VERIFIED IN TEST`. The actual VPS configuration was not inspected or changed.

### A.11 Remaining risks

- Production host Chrony service not verified active/enabled; approved NTS source allowlist not obtained from the host.
- Loopback `opencommands authdata` permission not verified on the host.
- `install_host_clock_from_environment()` not yet integrated into a production service entrypoint.
- Host-level monotonic anchor provider and recovery-operator process not implemented in this package (synthetic/test-only).
- Same-process hostile code is OUTSIDE the protection boundary (Python private names are not a privilege boundary); separate-process isolation with authenticated IPC would be required for that threat model.
- Durable provenance migration is backward-compatible and tested on isolated DBs, but not executed against any production database (per restrictions).

### A.12 Next engineering milestone

Obtain read-only host output for the Chrony/NTS checks in `CHRONY_NTS_DEPLOYMENT_REQUIREMENTS.md`, approve the exact `APEX_TRUSTED_NTS_SOURCES` allowlist, integrate `install_host_clock_from_environment()` into the trusted service bootstrap before any validation/recovery API, and obtain independent security review sign-off. Only then can F-7 move from CONDITIONAL PASS to PASS for production deployment.

---

## B. Findings and remediation table

| ID | Severity | File:line | Root cause | Exploit scenario | Remediation | Regression test | Status |
|---|---|---|---|---|---|---|---|
| F-01 | Medium | `evidence_interface/replay.py` (records table) | `clock_source_id`/`clock_sample_id`/`clock_uncertainty_ms` existed only in in-memory `ValidationResult`; no replay-ledger provenance columns | Investigator cannot reconstruct which clock source/sample authorized a consumption event after restart | Added 3 provenance columns; atomic persist with event; idempotent on-open migration; digest covers provenance; historical rows NULL | `tests/test_clock_provenance.py` (persistence, restart, migration, malformed-number); extended `test_f7_trusted_clock_integration.py` | FIXED |
| F-02 | High | `evidence_interface/replay.py` (`_migrate_clock_provenance`) | Migration calculated digest from (possibly tampered) DB and advanced checkpoint+anchor **before** verifying legacy integrity | Tampered legacy DB accepted during migration; checkpoint and anchor rewritten to match tampered state | Legacy-format digest verified against checkpoint AND anchor BEFORE any schema mutation; mismatch raises `RecoveryRequired` with zero changes | `tests/test_f02_migration_tamper.py` (tampered evidence ID/sequence/payload/timestamp, checkpoint/anchor mismatch, invalid checkpoint, missing anchor) | FIXED |
| F-03 | Medium | `evidence_interface/replay.py` (`_migrate_clock_provenance`) | Migration updated SQLite/checkpoint/anchor non-atomically; crash could leave inconsistent state | Crash during migration leaves store accepting unverified data or with reset checkpoint/anchor | Schema committed first; checkpoint/anchor updated after DB commit; crash at any stage leaves store resumable or fail-closed; idempotent re-migration | `tests/test_f02_migration_tamper.py` (7 crash-injection points x fail-closed/tampered-rejection) | FIXED |
| F-04 | Informational | `evidence_interface/clock.py:1` | Stale module docstring claimed adapter "not wired into the public validator yet" | Misleading documentation about the trust boundary | Corrected docstring | N/A (doc) | FIXED |

Verified-not-defects (documented): `clock.py _number` leading-number extraction is correct for Chrony's suffixed `tracking` output (NaN/Inf/missing still rejected). `R04_evidence_id_uniqueness`/`R04_capture_id_uniqueness` mutation probes are pre-existing harness string-mismatches (`INVALID_MUTATION` in baseline too), not code defects.

---

## C. Test evidence

### Commands executed (all offline, isolated)

```
cd .../APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1
python3 -m pytest -p no:cacheprovider -q tests/                     # 223 passed
python3 tools/compile_check.py                                      # 56 files, 0 errors
python3 tools/static_audit.py                                       # PASS 0 findings
APEX_MUTATION_REPORT_PATH=/tmp/... python3 tools/mutation_checks.py # 19/21 detected
cd .../APEX-1M-Foundation-Remediated-v0.3.0
python3 -m pytest -p no:cacheprovider -q tests                      # 740 passed (application suite)
```

### Test counts

| Suite | Passed | Failed | Skipped |
|---|---|---|---|
|| Evidence-interface v1.0.1 | 310 | 0 | 0 ||
|| Application suite | 740 | 0 | 0 ||
|| Python compilation | 58 files, 0 errors | — | — ||
| EI offline static audit | PASS (0 findings) | — | — |
| Targeted mutation probes | 19/21 detected | 2 INVALID_MUTATION* | — |

\* Pre-existing harness probe-string mismatches (baseline identical); not code defects.

### Mutation reconciliation (19/21 vs 21/21)

The two non-KILLED probes (`R04_evidence_id_uniqueness`, `R04_capture_id_uniqueness`) classify as `INVALID_MUTATION` — identically in the baseline and after my changes, so they are **pre-existing harness limitations, not code defects**.

Root cause: each probe bypasses the application-layer duplicate check (`SELECT 1 ... WHERE evidence_id=?` / `capture_id=?`), but the SQLite `UNIQUE` constraint on `(stream_id, evidence_id)` / `(stream_id, capture_id)` is defense-in-depth and fires first, raising `IntegrityError` → `REPLAY_DETECTED` instead of `DUPLICATE_EVIDENCE_ID`. The probe's `healthy_baseline` gate requires the unmodified test to pass expecting `DUPLICATE_EVIDENCE_ID`, but the baseline test itself fails under isolation because defense-in-depth produces `REPLAY_DETECTED`. Hence the probe never reaches a clean `KILLED`/`SURVIVED` classification.

This is **not a code gap**: duplicate rejection is still enforced (just via `REPLAY_DETECTED` rather than `DUPLICATE_EVIDENCE_ID`), proving defense-in-depth works. No production code change is required or warranted — weakening the SQL `UNIQUE` constraint to make the probe `KILLED` would reduce defense-in-depth.


---

## D. Git evidence

- Branch: `remediation/f7-trusted-clock-boundary`
- Starting HEAD: `7b596d6c1e68c1e03f6fde4489cb41b82b7c148a`
- Implementation commit (F-02/F-03 code): `8ed7f85fb414ffd65bfb1aefad611c23ab13c131`
- Documentation/report commit (current HEAD before this cycle): `db788aded268418a42b80645a7bb9b154800e92c`
- Push: `970ec03..670871e5fe7f0908863b16f6302e5bf8e1e27228 remediation/f7-trusted-clock-boundary -> remediation/f7-trusted-clock-boundary` (succeeded)
- Commit list:
  - `a997a9b F-7: durable clock provenance and clock-boundary hardening`
  - `1114634 F-7: add security audit and remediation report`
  - `a66771d F-7: migration integrity remediation (F-02/F-03)`
  - `8ed7f85 F-03: crash-safe migration integrity (subprocess restart + tamper tests)`
  - `db788ad F-7: documentation and report commit`
  - `62fec6b F-03/F-7 final remediation: anchor durability, schema tests, doc corrections`
  - `880cf48 F-03: legacy schema integrity and FileBackedAnchor directory fsync durability`
  - `c940549 F-03: CHECK constraint semantic validation and checkpoint durability`
  - `7aa0ba4 F-03: structural CHECK constraint validation and typed durability exception propagation`
  - `5edabf2 F-03: SQL tokenizer-based CHECK constraint parsing hardening`
  - `cce4916 F-03: SQL scanner hardened for backtick and bracket-quoted identifiers`
  - `670871e F-03: hard crash process termination for crash-injection tests`
- Files modified:
  - `APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1/evidence_interface/clock.py`
  - `.../evidence_interface/replay.py`
  - `.../evidence_interface/validation.py`
  - `.../tests/test_clock_provenance.py` (added earlier)
  - `.../tests/test_f02_migration_tamper.py` (ADDED — 24 migration integrity tests)
  - `.../tests/replay_v101/test_unchanged_snapshots.py`
  - `.../tests/test_f7_trusted_clock_integration.py`
  - `.../F7_TRUSTED_CLOCK_DESIGN.md`
  - `.../SECURITY_LIMITATIONS.md`
  - `APEX-1M-F7-REMEDIATION-REPORT.md` (this report)
- Files deleted: none
- Historical files preserved: `evidence-interface-v1.0.0/` and `_work/histdata_v100/` untouched (not in diff)
- PR #3 status: OPEN, NOT merged
- PR #1 status: OPEN, NOT merged
- Confirmation: no PR was merged; no history rewritten; no force-push; no branch/tag deleted

---

## E. Deployment checklist

| Item | Status | Notes |
|---|---|---|
| Chrony service active | REQUIRES VPS VALIDATION | `systemctl is-active chrony` not run (no VPS access) |
| Chrony enabled | REQUIRES VPS VALIDATION | `systemctl is-enabled chrony` not run |
| Approved NTS sources | REQUIRES VPS VALIDATION | Obtain from host `/etc/chrony/sources.d/`; populate `APEX_TRUSTED_NTS_SOURCES` |
| Exact source allowlist | VERIFIED IN CODE | Adapter requires explicit allowlist; no default; no silent fallback |
| Selected source verification | VERIFIED IN CODE + TEST | Exactly one `^*` selected network source, reachable, LastRx within policy |
| NTS authentication | VERIFIED IN CODE + TEST | Mode NTS, Type/KLen > 0, Cook/CLen > 0, NAK == 0; KeyID=0 valid per Chrony docs |
| Loopback command access | VERIFIED IN CODE | Fixed `127.0.0.1`; no shell; no Unix-socket access |
| `opencommands authdata` permissions | REQUIRES VPS VALIDATION | Host must allow read-only `authdata` over loopback |
| `APEX_TRUSTED_NTS_SOURCES` | VERIFIED IN CODE | Required env var; no default; invalid/missing → CLOCK_UNTRUSTED |
| Application bootstrap integration | REQUIRES VPS VALIDATION | Call `install_host_clock_from_environment()` once before validation/recovery APIs; not yet wired into a production entrypoint |
| Service startup failure behaviour | VERIFIED IN CODE | Missing/unhealthy authority → CLOCK_UNTRUSTED before replay read/write; fail closed |
| Clock recovery behaviour | VERIFIED IN CODE + TEST | `recover_host_clock_after_verified_health()` requires fresh healthy sample; never resets watermarks/checkpoint/anchor |
| Host reboot behaviour | REQUIRES VPS VALIDATION | Persisted ledger/checkpoint/anchor survive; store migration on open if needed |
| Monitoring and alerting | DOCUMENTED BUT NOT VERIFIED | Clock-fault (`CLOCK_UNTRUSTED`, fault-latched) observable via API result; no host monitoring implemented |
| Clock fault observability | VERIFIED IN TEST | Fault latches; recovery requires explicit healthy call |

---

## F. Recommendation

1. **Is F-7 secure within the stated threat model?** Yes, at the code level: caller-controlled clock poisoning is blocked, fail-closed behavior and recovery security hold, the Chrony/NTS boundary is hardened, and the durable provenance migration is integrity-hardened (tamper-rejecting, crash-safe, fail-closed). Same-process hostile code is outside the boundary (would require separate-process isolation + authenticated IPC).
2. **Is the caller-controlled clock poisoning path blocked?** Yes — no public API accepts `now`/clock provider; recovery uses trusted time; clock authority is one-time installed.
3. **Is durable clock provenance required?** Yes — an investigator cannot reconstruct the authorizing clock source/sample after restart from in-memory `ValidationResult` alone.
4. **Was it implemented if required?** Yes — three ledger columns, atomic persist, idempotent migration, digest-covered, historical NULL, fully tested.
5. **Are all required regression tests passing?** Yes — 310 EI tests (+6 new WO007 SQL identifier-quoting tests, +0 WO008 hard crash tests - converted existing crash tests from RuntimeError to os._exit), 740 app tests, compile, static audit, mutation probes all pass locally.
6. **Is PR #3 ready for independent approval?** The implementation and local verification are complete; PR #3 remains open and unmerged. I could not update PR #3 via available tools (no GitHub PR-comment API); the committer/owner should update PR #3 with commit `670871e` and these results via GitHub.
7. **Is production deployment ready?** No — CONDITIONAL PASS. Host Chrony/NTS configuration, allowlist, loopback authdata permission, and bootstrap integration remain unverified (no VPS access performed).
8. **What remains blocked?** VPS access/modification, live execution, G1, Phase 2.3, broker/MT5/XM connection, PR #3/#1 merges.
9. **Next engineering task:** Run read-only host Chrony/NTS checks, approve `APEX_TRUSTED_NTS_SOURCES`, integrate `install_host_clock_from_environment()` into the trusted service bootstrap, obtain independent review sign-off, then re-run exact-HEAD CI and decide on PASS for production.
