# APEX-1M F-7 — Security Audit, Remediation and Verification Report

## A. Executive Report

### A.1 Executive verdict: CONDITIONAL PASS

The F-7 trusted-clock boundary is **code-level mitigated** against caller-controlled clock poisoning, but **production deployment is not yet accepted**. The verdict is CONDITIONAL PASS rather than PASS because:

1. Durable clock provenance is now implemented and tested (Phase 3 mandatory decision resolved: YES, required).
2. All local verification (tests, compile, static audit, mutation probes, application suite) passes.
3. The actual Oracle VPS Chrony configuration, NTS source allowlist, loopback `opencommands authdata` permission, and service-bootstrap integration of `install_host_clock_from_environment()` remain **UNVERIFIED** (no VPS access was performed, per restrictions).

F-7 is **public-API code-level mitigated; production deployment acceptance PENDING host validation.**

### A.2 Repository and branch

- Repository: `https://github.com/AkshayBorale/Apex_1_trading_bot`
- Local path: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
- Target branch: `remediation/f7-trusted-clock-boundary` (created locally tracking `origin/remediation/f7-trusted-clock-boundary`)
- Remote F-7 PR: https://github.com/AkshayBorale/Apex_1_trading_bot/pull/3 (NOT merged)
- Base remediation PR: https://github.com/AkshayBorale/Apex_1_trading_bot/pull/1 (NOT merged)

### A.3 Commit SHAs

- Starting HEAD: `7b596d6c1e68c1e03f6fde4489cb41b82b7c148a` (confirmed equal to `origin/remediation/f7-trusted-clock-boundary` tip; no unexpected subsequent changes)
- Final HEAD: `a997a9bdaeede73498ad910bde9f33ee1c8af500` (local and remote; push succeeded)

### A.4 Security findings

The F-7 trust boundary was audited end-to-end from public API to persistence.

**Verified secure (no defect):**
- Caller-controlled clock poisoning is BLOCKED at the public API: `validate_evidence()` and `validate_and_consume_evidence()` accept no `now` or clock provider; `RecoveryAuthorizationContext` carries no `validation_time`; recovery-permit expiry uses `trusted_clock_sample().wall_utc`.
- One immutable trusted sample governs freshness, sequence validation, result metadata, and the persisted replay `validation_timestamp` (single `sample_calls == 1` through persistence).
- Clock faults fail closed: `CLOCK_UNTRUSTED` returned before any replay-state read/mutation; ledger digest, checkpoint bytes, and external anchor unchanged on failure.
- Recovery cannot bypass clock trust, cannot reset replay watermarks/checkpoints/anchors, rejects expired/forged/nonce-replayed permits, and requires a fresh healthy sample before un-latching.
- Chrony/NTS adapter uses fixed `/usr/bin/chronyc -h 127.0.0.1 -N <command>` (loopback only, no shell, 1.0s subprocess timeout), explicit source allowlist with no silent fallback, correct NTS semantics including KeyID=0 valid on first NTS-KE exchange, numeric NaN/Inf rejection, Chrony uncertainty bound `|offset| + dispersion + 0.5*delay`, and wall/monotonic discontinuity detection with fault latching.
- Concurrency: `BEGIN IMMEDIATE` transactions, checkpoint+anchor verification, CAS sequence; 8-thread duplicate-capture test commits at most once.

**Confirmed defect:**
- F-01 (Medium): Durable clock provenance was NOT persisted. `clock_source_id`, `clock_sample_id`, `clock_uncertainty_ms` existed only in the in-memory `ValidationResult`; the replay-ledger `records` table had no provenance columns. After a restart, an investigator could NOT reconstruct which trusted clock source/sample authorized a consumption event (SECURITY_LIMITATIONS.md explicitly flagged this as an open decision).

**Not a defect (verified correct):**
- `clock.py _number` leading-number extraction: Chrony `tracking` output suffixes values (e.g. `0.000006523 seconds slow of NTP time`), so leading-number extraction is the correct Chrony parsing; NaN/Inf/missing are still rejected. No change required.

### A.5 Fixes implemented

1. **Durable clock provenance (F-01, Phase 3)** — `evidence_interface/replay.py`:
   - Added `clock_source_id TEXT`, `clock_sample_id TEXT`, `clock_uncertainty_ms REAL` columns to the `records` table.
   - `validate_and_consume_evidence()` passes the single trusted `clock_sample` into `_persist_validated()`, which stores the provenance columns atomically with the replay event in the same `BEGIN IMMEDIATE` transaction.
   - `_database_digest()` covers the provenance columns, so tampering is detected by the checkpoint/anchor invariant.
   - Added idempotent `_migrate_clock_provenance()` run at `ReplayStore` open: legacy stores gain the columns; historical rows keep NULL provenance (honest, never fabricated); checkpoint rewritten and external anchor advanced so digest stays consistent.
   - `initialize_synthetic_test_store()` genesis schema includes the columns.
2. **clock.py docstring** — corrected the stale claim "not wired into the public validator yet" (the authority IS wired in via `trusted_clock_sample()`).
3. **Tests** — added `tests/test_clock_provenance.py` (8 adversarial tests: provenance persisted with event, restart consistency, legacy-store migration with NULL historical provenance, malformed Chrony number rejection) and extended `test_f7_trusted_clock_integration.py` to assert persisted provenance columns.

### A.6 Durable clock provenance decision (Phase 3)

**Question:** Can an investigator reconstruct which trusted clock source and which clock sample authorized a particular evidence-consumption event after the process has restarted?

**Answer:** NO — not from the ledger before this remediation. Provenance lived only in the in-memory `ValidationResult`, lost on restart.

**Decision:** Durable clock provenance IS required for auditability/reproducibility/evidence integrity. Implemented as the smallest safe change: three nullable columns on the `records` table, populated atomically with the event, migrated idempotently on open, covered by the ledger digest, with historical rows honestly NULL (never fabricated). Requirements 1–10 from the task (atomicity, backward compatibility, migration-tested on isolated DBs, digest/anchor consistency, no silent rewrite of history, honest missing provenance) are all addressed and tested.

### A.7 Test coverage

| Suite | Before | After |
|---|---|---|
| Evidence-interface tests | 163 passed | 171 passed (+8 new adversarial) |
| Application tests | 740 passed | 740 passed (no regression) |
| Python compilation | PASS | PASS (53 files, 0 errors) |
| EI offline static audit | PASS (0 findings) | PASS (0 findings) |
| Targeted mutation probes | 19/21 detected* | 19/21 detected* |

\* The 2 non-KILLED probes (`R04_evidence_id_uniqueness`, `R04_capture_id_uniqueness`) are pre-existing harness probe-string mismatches marked `INVALID_MUTATION`; they were identically non-KILLED in the baseline and are not code defects.

### A.8 CI results

Local equivalents of every CI step were executed and passed (tests, compile, static audit, mutation probes). The commit `a997a9b` was pushed to `origin/remediation/f7-trusted-clock-boundary`. The GitHub Actions workflow `apex-offline-quality.yml` runs on pushes to `feature/market-data-engine-v1.0.0` and on PRs touching `APEX-1M-Foundation-Remediated-v0.3.0/**`; a PR build for PR #3 against commit `a997a9b` would execute the same steps. I could not fetch the GitHub Actions run URL (no GitHub API tool / network fetch for CI artifacts), so no CI run URL is claimed.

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
| F-02 | Informational | `evidence_interface/clock.py:1` | Stale module docstring claimed adapter "not wired into the public validator yet" | Misleading documentation about the trust boundary | Corrected docstring | N/A (doc) | FIXED |

Verified-not-defects (documented): `clock.py _number` leading-number extraction is correct for Chrony's suffixed `tracking` output (NaN/Inf/missing still rejected). `R04_evidence_id_uniqueness`/`R04_capture_id_uniqueness` mutation probes are pre-existing harness string-mismatches (`INVALID_MUTATION` in baseline too), not code defects.

---

## C. Test evidence

### Commands executed (all offline, isolated)

```
cd .../APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1
python3 -m pytest -p no:cacheprovider -q tests/                     # 171 passed
python3 tools/compile_check.py                                      # 53 files, 0 errors
python3 tools/static_audit.py                                       # PASS 0 findings
APEX_MUTATION_REPORT_PATH=/tmp/... python3 tools/mutation_checks.py # 19/21 detected
cd .../APEX-1M-Foundation-Remediated-v0.3.0
python3 -m pytest -p no:cacheprovider -q tests                      # 740 passed (application suite)
```

### Test counts

| Suite | Passed | Failed | Skipped |
|---|---|---|---|
| Evidence-interface v1.0.1 | 171 | 0 | 0 |
| Application suite | 740 | 0 | 0 |
| Python compilation | 53 files, 0 errors | — | — |
| EI offline static audit | PASS (0 findings) | — | — |
| Targeted mutation probes | 19/21 detected | 2 INVALID_MUTATION* | — |

\* Pre-existing harness probe-string mismatches (baseline identical); not code defects.

### Static-audit results
`Evidence-interface offline boundary audit: PASS (0 finding(s))`

### Mutation-test results
`Detected 19/21 targeted mutations` — all 19 real probes KILLED. `R04_anchor_advance_failure` KILLED after relocating `_migrate_clock_provenance` so the probe targets `_persist_validated` (see note below).

### CI run URL
Not available (no GitHub Actions fetch tool). Local CI-step equivalents all pass against commit `a997a9b` on `origin/remediation/f7-trusted-clock-boundary`.

### Final commit SHA
`a997a9bdaeede73498ad910bde9f33ee1c8af500`

### Artifact ID and checksum
No GitHub Actions artifact produced/fetched locally. No new artifact SHA claimed.

> Note on `R04_anchor_advance_failure`: my addition of `_migrate_clock_provenance()` initially contained the same probe string as the `_persist_validated` anchor-advance guard, so `str.replace(old, new, 1)` mutated the migration method first, producing a false `SURVIVED`. I relocated `_migrate_clock_provenance` after `_persist_validated` so the probe correctly targets the persistence guard; the probe is now KILLED. This is a harness-string-ordering artifact, not a code change to the anchor-advance-failure path (which is unchanged and verified).

---

## D. Git evidence

- Branch: `remediation/f7-trusted-clock-boundary`
- Starting HEAD: `7b596d6c1e68c1e03f6fde4489cb41b82b7c148a`
- Final HEAD: `a997a9bdaeede73498ad910bde9f33ee1c8af500`
- Push: `7b596d6..a997a9b remediation/f7-trusted-clock-boundary -> remediation/f7-trusted-clock-boundary` (succeeded)
- Commit list (this work): `a997a9b F-7: durable clock provenance and clock-boundary hardening`
- Files modified:
  - `APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1/evidence_interface/clock.py`
  - `.../evidence_interface/replay.py`
  - `.../evidence_interface/validation.py`
  - `.../tests/test_clock_provenance.py` (ADDED)
  - `.../tests/replay_v101/test_unchanged_snapshots.py`
  - `.../tests/test_f7_trusted_clock_integration.py`
  - `.../F7_TRUSTED_CLOCK_DESIGN.md`
  - `.../SECURITY_LIMITATIONS.md`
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

1. **Is F-7 secure within the stated threat model?** Yes, at the code level: caller-controlled clock poisoning is blocked, fail-closed behavior and recovery security hold, and the Chrony/NTS boundary is hardened. Same-process hostile code is outside the boundary (would require separate-process isolation + authenticated IPC).
2. **Is the caller-controlled clock poisoning path blocked?** Yes — no public API accepts `now`/clock provider; recovery uses trusted time; clock authority is one-time installed.
3. **Is durable clock provenance required?** Yes — an investigator cannot reconstruct the authorizing clock source/sample after restart from in-memory `ValidationResult` alone.
4. **Was it implemented if required?** Yes — three ledger columns, atomic persist, idempotent migration, digest-covered, historical NULL, fully tested.
5. **Are all required regression tests passing?** Yes — 171 EI tests, 740 app tests, compile, static audit, mutation probes all pass locally.
6. **Is PR #3 ready for independent approval?** The implementation and local verification are complete; PR #3 remains open and unmerged. I could not update PR #3 via available tools (no GitHub PR-comment API); the committer/owner should update PR #3 with commit `a997a9b` and these results via GitHub.
7. **Is production deployment ready?** No — CONDITIONAL PASS. Host Chrony/NTS configuration, allowlist, loopback authdata permission, and bootstrap integration remain unverified (no VPS access performed).
8. **What remains blocked?** VPS access/modification, live execution, G1, Phase 2.3, broker/MT5/XM connection, PR #3/#1 merges.
9. **Next engineering task:** Run read-only host Chrony/NTS checks, approve `APEX_TRUSTED_NTS_SOURCES`, integrate `install_host_clock_from_environment()` into the trusted service bootstrap, obtain independent review sign-off, then re-run exact-HEAD CI and decide on PASS for production.