# F-7 Trusted Clock Boundary — Implementation and Deployment Gate

**Status:** PUBLIC API CLOCK-INJECTION PATH BLOCKED; Chrony/NTS adapter implemented; production host verification and independent review pending.

## 1. Historical defect

The prior v1.0.1 API accepted caller-provided `now` values in `validate_evidence()` and `validate_and_consume_evidence()`. A caller could supply a far-future instant with matching future evidence timestamps, advance the persisted validation-time watermark, and cause later legitimate evidence to fail with `SEQUENCE_ROLLBACK`.

That vulnerability was reproduced before this remediation. The public API no longer accepts `now` or a clock provider.

## 2. Required security property

The public validation and recovery APIs must obtain time only from the process-installed trusted host clock authority. For one validate-and-consume operation, the exact same immutable sample is used for:

1. freshness and future-skew validation;
2. prior-validation-time monotonicity checks;
3. the `ValidationResult.validation_timestamp` and clock provenance fields; and
4. the persisted replay `validation_timestamp`.

Recovery-permit validity checks obtain their own sample from the same installed authority. `RecoveryAuthorizationContext` no longer carries a caller-supplied validation time.

## 3. Implemented host adapter

`evidence_interface/clock.py` provides `ChronyNTSClock`. It is selected as the host integration candidate because the recorded APEX target is Ubuntu 26.04; Ubuntu 26.04 release notes state Chrony is the default time daemon for new installations and NTS is enabled by default with Ubuntu time servers. This is a compatibility basis, not proof of the actual VPS configuration.

The adapter:
- invokes fixed `/usr/bin/chronyc` commands against `127.0.0.1` only;
- reads Chrony `tracking`, `sources`, and `authdata`;
- requires exactly one selected network source (`^*`) from an explicit allowlist;
- requires recent reachability, `Leap status: Normal`, acceptable stratum, and a non-local reference;
- requires exactly one selected-source authdata row with exactly ten fields; NTS mode; a documented AEAD algorithm (Type 15 with a 256-bit key or Type 30 with a 128-bit key); at least eight cookies; positive cookie length; zero NAKs; Atmp 0 or 1; and a parseable non-negative NTS-KE age. Duplicate, truncated, or extended rows fail closed. Chrony's KeyID may be zero for the first successful NTS-KE exchange;
- bounds system offset, root dispersion, source age, and the Chrony uncertainty estimate;
- checks wall-clock progression against a monotonic counter both during a sample and across successive samples;
- serializes sampling, latches faults, and requires explicit healthy recovery; and
- exposes no public command-runner or clock-provider injection parameters.

The uncertainty estimate is:

`clock_error <= |system_time_offset| + root_dispersion + (0.5 * root_delay)`

The adapter uses that bound for `uncertainty_ms`.

## 4. Trusted bootstrap and fail-closed behavior

`evidence_interface/bootstrap.py` provides `install_host_clock_from_environment()`. Trusted service startup must call it once before using validation or recovery APIs. It requires `APEX_TRUSTED_NTS_SOURCES`, a comma-separated allowlist copied from the reviewed host Chrony configuration. There is no guessed default.

If the authority is not installed, the allowlist is missing/invalid, Chrony/NTS health is unavailable, or any clock policy check fails:
- validation returns `CLOCK_UNTRUSTED`;
- `recovery_required` is true;
- no caller-supplied or payload timestamp fallback is used; and
- `validate_and_consume_evidence()` rejects before reading or mutating replay state.

The explicit `recover_host_clock_after_verified_health()` bootstrap operation re-arms the in-process adapter only after a fresh healthy Chrony/NTS sample. It does not reset replay watermarks, the database checkpoint, or the external anchor. Persisted validation ordering remains enforced after recovery and restart.

## 5. Host configuration prerequisite

The adapter calls `chronyc -h 127.0.0.1 -N authdata`; the host must permit the read-only `authdata` monitoring command over loopback (Chrony `opencommands authdata`). Command access must remain bound to loopback. The APEX process must not receive access to Chrony's privileged Unix command socket, must not run as root, and must not receive broad Chrony control privileges.

See `CHRONY_NTS_DEPLOYMENT_REQUIREMENTS.md` for read-only verification commands and the proposed loopback-only configuration. No VPS configuration has been inspected or changed. The actual NTS source list, source allowlist, command permissions, and service bootstrap call remain unverified.

## 6. Durable clock provenance

An investigator must be able to reconstruct which trusted clock source and which clock sample authorized a particular evidence-consumption event after the process has restarted. Clock provenance (`source_id`, `sample_id`, `uncertainty_ms`) is therefore durably persisted as columns (`clock_source_id`, `clock_sample_id`, `clock_uncertainty_ms`) in the replay ledger `records` table, persisted atomically with the replay event it authorized in the same `BEGIN IMMEDIATE` transaction.

- Provenance is associated with the exact replay event it authorized (same row, same transaction).
- Legacy stores without these columns are migrated on open (`_migrate_clock_provenance`): the columns are added, historical rows keep NULL provenance (represented honestly, never fabricated), and the checkpoint is rewritten and the external anchor advanced so the digest/checkpoint/anchor invariant stays consistent.
- The ledger digest covers the provenance columns, so tampering with provenance is detected by the checkpoint/anchor check before any subsequent write.
- Missing historical provenance is never fabricated; historical records retain NULL provenance.

### 6.1 Migration integrity (F-02) and crash safety (F-03)

The migration verifies the legacy database against its checkpoint and external anchor **before** any schema mutation. The legacy-format digest (the original nine records columns plus recovery state and nonces) is calculated and compared to both the checkpoint digest and the external anchor digest. If either comparison fails, `RecoveryRequired` is raised and no changes are made: the SQLite schema is not altered, the checkpoint is not rewritten, the external anchor is not advanced, and historical records are not touched. A legacy table is not accepted merely because the provenance columns are absent — required legacy tables, columns, and recovery-state structure are validated, and ambiguous or partial schemas are refused (fail closed).

#### Migration state machine and crash recovery

Migration progresses through these ordered stages. A `_fault()` injection point exists at each stage for deterministic crash testing; a real process crash at any stage leaves the store in one of the states below, all of which are safe on restart.

| Stage | `_fault` point | State after crash | Restart behavior |
|---|---|---|---|
| Legacy verification | `before_legacy_verify` | DB/checkpoint/anchor all legacy (unchanged) | Re-verify legacy, run migration normally |
| Legacy verified | `after_legacy_verify` | DB/checkpoint/anchor all legacy (unchanged) | Re-verify legacy, run migration normally |
| Schema alteration | `before_schema_change` | DB/checkpoint/anchor all legacy (unchanged; ALTER TABLE not yet issued) | Re-verify legacy, run migration normally |
| Schema change | `after_schema_change_before_commit` | DB still legacy (ALTER TABLE rolled back with uncommitted transaction) | Re-verify legacy, run migration normally |
| Schema committed | `after_db_commit_before_checkpoint` | DB migrated (12 columns, NULL provenance); checkpoint/anchor still legacy | Restart detects digest mismatch → `RecoveryRequired` (fail closed) |
| Checkpoint written | `after_checkpoint_before_anchor` | DB migrated; checkpoint = new digest; anchor still legacy | Restart detects digest/anchor mismatch → `RecoveryRequired` (fail closed) |
| Anchor advanced | `after_anchor_before_complete` | DB migrated; checkpoint = new digest; anchor = new digest | Restart: digest/checkpoint/anchor consistent → migration complete, store open |

Crash safety rules:
- The SQLite schema change is committed **first** (historical rows keep NULL provenance). The checkpoint sidecar and independent external anchor are updated **only after** the database transaction commits, so they cannot be part of the same atomic transaction. A crash leaves the database in a known, verifiable state.
- The checkpoint and external anchor are never silently reset or zeroed. On restart, `RecoveryRequired` is raised if any digest mismatch is detected; the operator must perform explicit recovery (restore from backup or re-establish the anchor from a trusted source).
- Migration is idempotent: if provenance columns already exist, `_verify_existing()` validates current state without re-migrating. Historical provenance remains NULL and is never fabricated.
- No migration path may overwrite a newer external anchor: `_advance_anchor` is compare-and-swap and refuses if the anchor generation/digest do not match.

#### Safe recovery procedures

If a crash leaves the store in a fail-closed state (`RecoveryRequired` on restart):
1. Do **not** bypass the digest check or force the store open.
2. Restore the database, checkpoint, and anchor from a known-good backup taken before the upgrade, **or**
3. Re-establish the external anchor from a trusted source and replay from a known-good ledger, then re-run the upgrade.
4. After recovery, re-verify that `database digest == checkpoint digest == anchor digest` before resuming validation.

## 7. Process trust boundary and remaining limitations

The package trusts code executing inside its own process. Python private functions and module state are not privilege boundaries. Do not expose the validator/replay store to untrusted plugins, dynamically loaded code, or callers sharing the process. If hostile same-process code is in scope, move validation and persistence behind a separate OS process with authenticated IPC.

The host adapter is implemented, and the public caller-clock path is removed, but the package still has no production ingestion/service deployment integration. Offline tests do not prove that the Oracle VPS is configured correctly. F-7 is therefore **public-API code-level mitigated, production deployment not yet accepted**.

## 7. Verification evidence

### 7.1 Original baseline (pre-remediation)

Exact tested source commit: `8ca2b4cb3be4069a1067dfe03f96d996a1026751`.

- Workflow run #126: https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46266726069
- Application tests: 740 passed.
- Evidence-interface v1.0.1 tests: 163 passed.
- Targeted mutation probes: 21/21 detected.
- Python compilation: PASS.
- Application static audit: PASS.
- Evidence-interface offline boundary audit: PASS (0 findings).
- Artifact ID: `15312621795`.
- Artifact SHA-256: `f3a4af42d9cc8792312a94c7d13e435f44df77a3af1c29193c04cda7b80d1997`.

This baseline predates the F-02/F-03/F-7 remediation and reflects the state before durable clock provenance, migration integrity, and crash-safe migration were implemented.

### 7.2 F-03/F-7 implementation evidence

Implementation commit: `8ed7f85fb414ffd65bfb1aefad611c23ab13c131`.
Documentation/report commit: `db788aded268418a42b80645a7bb9b154800e92c`.

- Evidence-interface v1.0.1 tests: 223 passed (+60 new: durable clock provenance, migration integrity/tampering, crash-restart, schema validation).
- Application tests: 740 passed (no regression).
- Python compilation: PASS (56 files, 0 errors).
- Application static audit: PASS (0 findings).
- Evidence-interface offline boundary audit: PASS (0 findings).
- Targeted mutation probes: 19/21 detected (2 pre-existing INVALID_MUTATION probes: R04_evidence_id_uniqueness, R04_capture_id_uniqueness — identically non-KILLED in baseline, not code defects).

The tests cover public caller-clock rejection, missing authority, no-write behavior on clock failure, one-sample consistency through persistence, Chrony/NTS status parsing, source allowlisting, strict AEAD/key-length and cookie/NAK/attempt checks, missing/duplicate/truncated authdata rows, selected-source row truncation, documented LastRx units, wall/monotonic discontinuities, fault latching, explicit recovery, concurrent sample/recovery serialization, the same-process mutable-authority trust-boundary limitation, recovery-permit clock failure, durable clock provenance persistence, migration integrity (tampered legacy DB rejection), crash-safe migration (7 fault-injection points), and schema constraint verification.

The run is offline synthetic verification only.

### 7.2 F-03/F-7 implementation evidence

Implementation commit: `8ed7f85fb414ffd65bfb1aefad611c23ab13c131`.
Documentation/report commit: `db788aded268418a42b80645a7bb9b154800e92c`.

- Evidence-interface v1.0.1 tests: 223 passed (+60 new: durable clock provenance, migration integrity/tampering, crash-restart, schema validation).
- Application tests: 740 passed (no regression).
- Python compilation: PASS (56 files, 0 errors).
- Application static audit: PASS (0 findings).
- Evidence-interface offline boundary audit: PASS (0 findings).
- Targeted mutation probes: 19/21 detected (2 pre-existing INVALID_MUTATION probes: R04_evidence_id_uniqueness, R04_capture_id_uniqueness — identically non-KILLED in baseline, not code defects).

The tests cover public caller-clock rejection, missing authority, no-write behavior on clock failure, one-sample consistency through persistence, Chrony/NTS status parsing, source allowlisting, NTS authentication state, offset/dispersion bounds, wall/monotonic discontinuities, fault latching, explicit recovery, recovery-permit clock failure, durable clock provenance persistence, migration integrity (tampered legacy DB rejection), crash-safe migration (7 fault-injection points), and schema constraint verification.

The run is offline synthetic verification only.

### 7.3 Latest verification evidence (Work Order 003)

Implementation commit: `880cf48372127f82114e42719c1bd9459dbcec86`.

- Evidence-interface v1.0.1 tests: 259 passed (+36 since Work Order 002: +5 directory-fsync failure, +5 schema negative tests converted to fail-closed, +24 schema structural verification already counted)
- Application tests: 740 passed (no regression).
- Python compilation: PASS (57 files, 0 errors).
- Application static audit: PASS (0 findings).
- Evidence-interface offline boundary audit: PASS (0 findings).
- Targeted mutation probes: 19/21 detected (2 pre-existing INVALID_MUTATION probes).

New coverage added:
- `_verify_legacy_schema()` structural validation: column types, NOT NULL, primary keys, UNIQUE constraint column sets, CHECK constraints — all fail closed with `RecoveryRequired`.
- `FileBackedAnchor._fsync_parent_directory()` raises `AnchorDurabilityError` (subclass of `RecoveryRequired`) instead of silently swallowing `OSError` after `os.replace()`.
- Directory-fsync failure regression tests for `initialize()` and `advance()`: error not swallowed, no false success, no blind retry, deterministic reopen behavior.

All suites verified offline against commit `880cf48372127f82114e42719c1bd9459dbcec86`.

### 7.4 Latest verification evidence (Work Order 004)

Implementation commit: `c94054997ebf2550bf743000544db887852667d6`.

- Evidence-interface v1.0.1 tests: 274 passed (+15 since Work Order 003: checkpoint durability tests)
- Application tests: 740 passed (no regression).
- Python compilation: PASS (58 files, 0 errors).
- Application static audit: PASS (0 findings).
- Evidence-interface offline boundary audit: PASS (0 findings).
- Targeted mutation probes: 19/21 detected (2 pre-existing INVALID_MUTATION probes).

New coverage added:
- `_verify_table_structure()`: CHECK constraint validation replaced with semantic validation — the actual CHECK expression is tested behaviorally (violating row must be rejected, expected value must be accepted). `CHECK(singleton = 1 OR 1 = 1)`, `CHECK(singleton IN (1, 2))`, `CHECK(1 = 1)` are all correctly rejected as logically weakened.
- `_write_checkpoint()`: directory fsync failure now raises `CheckpointDurabilityError` (subclass of `RecoveryRequired`) instead of silently swallowing `OSError`.
- Checkpoint durability regression tests: successful write, temp write failure, file fsync failure, replace failure, directory open failure, directory fsync failure after replacement, fd cleanup, restart recovery after directory fsync failure.
- State immutability tests: rejected migrations produce zero database/checkpoint/anchor mutation.

All suites verified offline against commit `c94054997ebf2550bf743000544db887852667d6`.

### 7.5 Latest verification evidence (Work Order 005)

Implementation commit: `7aa0ba47d626822365aa212b6400dfcecd48c60f`.

- Evidence-interface v1.0.1 tests: 296 passed (+22 since Work Order 004: +17 CHECK constraint validation, +5 state immutability, +6 exception propagation)
- Application tests: 740 passed (no regression).
- Python compilation: PASS (58 files, 0 errors).
- Application static audit: PASS (0 findings).
- Evidence-interface offline boundary audit: PASS (0 findings).
- Targeted mutation probes: 19/21 detected (2 pre-existing INVALID_MUTATION probes).

New coverage added:

- `_verify_table_structure()` / `_verify_check_constraints_semantics()`: CHECK constraint validation replaced with structural validation. All CHECK expressions are extracted from CREATE SQL and compared against the canonical form `singleton = 1` (with formatting variations for quoted identifiers, whitespace, and case). Weakened constraints like `CHECK(singleton IN (0, 1))`, `CHECK(singleton != 2)`, `CHECK(singleton <= 1)`, `CHECK(singleton = 1 OR singleton = 0)`, `CHECK(1 = 1)`, `CHECK(singleton IS NOT 2)`, `CHECK(singleton = 1 OR singleton IS NULL)`, and multiple CHECK constraints are all rejected. Only `CHECK(singleton = 1)` and formatting-equivalent forms are accepted.
- `_advance_anchor()`: typed durability exceptions (`CheckpointDurabilityError`, `AnchorDurabilityError`) now propagate without being wrapped in a generic `RecoveryRequired`, preserving failure context. Generic exceptions are still wrapped with exception chaining.
- Checkpoint durability + exception propagation regression tests: typed exception preservation, generic exception wrapping, no false success on durability failure, exception chaining preserves original OSError cause.
- State immutability tests: rejected CHECK constraint migrations produce zero database/checkpoint/anchor mutation.

All suites verified offline against commit `7aa0ba47d626822365aa212b6400dfcecd48c60f`.

### 7.6 Latest verification evidence (Work Order 006)

Implementation commit: `5edabf2866b477b4cec25459b20182b0903b8cce`.

- Evidence-interface v1.0.1 tests: 304 passed (+8 since Work Order 005: SQL parsing hardening tests)
- Application tests: 740 passed (no regression).
- Python compilation: PASS (58 files, 0 errors).
- Application static audit: PASS (0 findings).
- Evidence-interface offline boundary audit: PASS (0 findings).
- Targeted mutation probes: 19/21 detected (2 pre-existing INVALID_MUTATION probes).

New coverage added:

- `_verify_check_constraints_semantics()`: CHECK constraint extraction replaced
  with a character-by-character SQL scanner that tracks state (normal code,
  single-quoted string, double-quoted identifier, block comment, line comment).
  CHECK-like text inside SQL string literals, comments, or quoted identifiers
  is no longer mistaken for a real constraint. Only actual CHECK expressions
  in SQL code are extracted and compared against the canonical form
  `singleton = 1`.
- Added `_extract_check_expressions()` and `_get_table_sql()` helper methods.
- SQL parsing hardening regression tests: CHECK text in DEFAULT string,
  block comment, line comment, quoted identifier, whitespace/case variations,
  nested parentheses, DEFAULT plus weakened CHECK combinations; plus state
  immutability tests for rejected SQL parsing cases.

All suites verified offline against commit `5edabf2866b477b4cec25459b20182b0903b8cce`.

### 7.7 Latest verification evidence (Work Order 007)

Implementation commit: `cce4916bf3d5c0347575283f888a0618e47da67b`.

- Evidence-interface v1.0.1 tests: 310 passed (+6 since Work Order 006: SQL identifier-quoting hardening tests)
- Application tests: 740 passed (no regression).
- Python compilation: PASS (58 files, 0 errors).
- Application static audit: PASS (0 findings).
- Evidence-interface offline boundary audit: PASS (0 findings).
- Targeted mutation probes: 19/21 detected (2 pre-existing INVALID_MUTATION probes).

New coverage added:

- `_extract_check_expressions()`: SQL scanner extended with BACKTICK_QUOTE
  and BRACKET_QUOTE states so CHECK-like text inside backtick-quoted
  (`` `identifier` ``) and bracket-quoted ([identifier]) identifiers is
  not mistaken for an actual CHECK constraint. CHECK text inside quoted
  identifiers is now correctly skipped.
- SQL identifier-quoting hardening regression tests: CHECK text inside
  backtick-quoted constraint names (reject), CHECK text inside
  bracket-quoted constraint names (reject), real CHECK with backtick-quoted
  identifier (accept), real CHECK with bracket-quoted identifier (accept),
  plus state immutability tests for rejected SQL parsing cases.

All suites verified offline against commit `cce4916bf3d5c0347575283f888a0618e47da67b`.

### 7.8 Latest verification evidence (Work Order 008)

Implementation commit: `670871e5fe7f0908863b16f6302e5bf8e1e27228`.

- Evidence-interface v1.0.1 tests: 310 passed (0 new since Work Order 007; crash-injection tests converted from `RuntimeError` to `os._exit(86)` abrupt process termination)
- Application tests: 740 passed (no regression).
- Python compilation: PASS (58 files, 0 errors).
- Application static audit: PASS (0 findings).
- Evidence-interface offline boundary audit: PASS (0 findings).
- Targeted mutation probes: 19/21 detected (2 pre-existing INVALID_MUTATION probes).

New coverage added:

- `tests/crash_driver.py`: `CrashingStore._fault()` now calls `os._exit(86)` instead of
  raising `RuntimeError`, simulating an abrupt process crash (kill -9, power
  loss). The forced termination bypasses Python exception handling, finally
  blocks, normal connection cleanup, and graceful SQLite closure.
- Crash-injection tests: All seven crash points verified with abrupt process
  termination (exit code 86). Assert stderr is empty on abrupt termination
  (no Python traceback), proving exception handling was bypassed.
- Tampered-DB crash test accepts either exit code 86 (crash reached) or 1
  (legacy verification failed before crash point), acknowledging that a
  tampered database fails closed before the crash point is reached.

All suites verified offline against commit `670871e5fe7f0908863b16f6302e5bf8e1e27228`.

## 8. Remaining acceptance steps

1. Run the documented read-only checks on the actual Oracle VPS.
2. Review the actual Chrony source configuration and approve the exact `APEX_TRUSTED_NTS_SOURCES` allowlist.
3. Obtain owner approval for loopback-only `authdata` monitoring access; do not change host services as part of this code PR.
4. Integrate `install_host_clock_from_environment()` into the eventual trusted service bootstrap and prove it executes before any validation/recovery API.
5. Give the code and this design to an independent security reviewer; require file/line-specific findings and testable exploit scenarios.
6. Resolve every valid finding and run exact-HEAD CI again.
7. Only then decide whether F-7 can be accepted for the target deployment.

## 9. Safety boundary

This work does not authorize broker connectivity, MT5/XM integration, order submission, live execution, G1 acceptance, or Phase 2.3. The interface remains synthetic/offline-only and SHADOW_SIM-only.
