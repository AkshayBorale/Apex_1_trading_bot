# APEX-1M — Independent Security Follow-up Review and C1–C5 Verification

**Reviewer role:** independent senior security reviewer and repository auditor
**Scope:** synthetic/offline evidence interface only. SHADOW_SIM. No broker, MT5, XM, VPS or live execution touched.
**Read-only:** no source or test edits, no commits, no branches, no push, `main` untouched.
**Target branch:** `feature/market-data-engine-v1.0.0`
**HEAD SHA:** `63f7ba247bc664d0a1a3f8656a794c9a74d54306`
**Review dates:** executed against commit `7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7` (remediation) and `961a08e75f40d66f9d93155d9260f2075f8155e1` (docs), with baseline `59dbc9a0727a5549ac6d3e207b997a60e06c30df`

---

## 1. Executive Summary

The R-1 remediation (public `ReplayStore.consume()` bypassing evidence provenance) is **resolved** in `design/evidence-interface-v1.0.1` under the documented trusted-process threat model. The public `consume()` now fails closed with `INVALID_CONFIGURATION` and does not persist. All external-evidence paths go through `validate_and_consume_evidence()`, which gates persistence on full schema, identity, freshness, sequence, and provenance validation. `_persist_validated()` is the internal persistence primitive, explicitly documented as **not** a security boundary — any in-process code can call it or monkey-patch `consume()` to restore direct-write behavior.

**Verdict: PASS WITH CONDITIONS**

Five conditions (C1–C5) require ongoing attention. The core R-1 property holds for the current code, but each condition has bounded limitations:

| Condition | Verdict | Reason |
|---|---|---|
| **C1** | PASS WITH CONDITIONS | Vulnerable v1.0.0 implementation exists as historical material but cannot be accidentally imported as live runtime component through the supported build/deployment path. The release-candidate build would include it in the zip, but no import mechanism selects it. Exclusion is not explicitly enforced in the release-candidate workflow. |
| **C2** | PASS WITH CONDITIONS | The trusted-in-process code restriction is documented but not enforced by code. `_persist_validated()` is callable from any in-process module; no import guard, entry-point policy, or test enforces the boundary. The architecture assumes all code in the interpreter is trusted. |
| **C3** | NOT VERIFIABLE / PENDING INTEGRATION | No production ingestion adapter exists in the repository. The data flow from external/source bytes to `validate_and_consume_evidence()` cannot be verified without an adapter. No adapter calls `_persist_validated()` directly because none exists. |
| **C4** | PASS WITH CONDITIONS | Volume test at `tests/volume/test_volume_validation.py:83` hardcodes a stream identity string. The assertion currently matches the computed identity, so it is valid — but if identity changes, the test would pass vacuously (wm=0 for unknown stream). No mutation test restores the vulnerable direct-write `consume()` behavior. |
| **C5** | PASS WITH CONDITIONS | Running the test suite rewrites the tracked file `design/evidence-interface-v1.0.1/reports/HISTORICAL_V012_ISOLATION.json` with machine-specific temp paths and changed digests. `tools/baseline_probes.py` is obsolete, calls `sys.exit()` at import, and contains vulnerable `test_R04_*` expectations that would abort pytest collection if accidentally gathered. CI only runs `tests/`, so it is inert today but is a trap for the next maintainer. |

---

## 2. Repository Identity and Branch Verification

| Item | Value |
|---|---|
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Target branch | `feature/market-data-engine-v1.0.0` |
| Current HEAD SHA | `63f7ba247bc664d0a1a3f8656a794c9a74d54306` |
| Commit `63f7ba247bc664d0a1a3f8656a794c9a74d54306` present | ✅ Yes (this is HEAD) |
| Commit `7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7` present | ✅ Yes, in history |
| Commit `961a08e75f40d66f9d93155d9260f2075f8155e1` present | ✅ Yes, in history |
| Commit `59dbc9a0727a5549ac6d3e207b997a60e06c30df` (baseline) present | ✅ Yes, in history |
| Working tree status | Clean — `git status --porcelain` returns empty |
| Any files moved/renamed since earlier report | No verified changes to evidence-interface paths |

**Limitation:** The reviewer cannot access private GitHub Actions step logs (requires `gh` authentication). Only REST API job conclusions were verified.

---

## 3. File Path and Source Tree Verification

### 3.1 Vulnerable v1.0.0 implementation location

| Path | Description |
|---|---|
| `APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/evidence_interface/replay.py` | Full vulnerable `ReplayStore.consume()` that persists without provenance/sig validation (line 191: `INSERT INTO records`) |
| `APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1/evidence_interface/replay.py` | Remediated `consume()` stub returns `INVALID_CONFIGURATION`, 0 rows, wm 0 |

### 3.2 Packaging and import mechanisms

| Mechanism | Status |
|---|---|
| `conftest.py` adds `design/evidence-interface-v1.0.1` ROOT to `sys.path` | ✅ Active — ensures v1.0.1 is importable |
| `app/` directory has no `import` of `evidence_interface` | ✅ Confirmed — 0 matches |
| `app/strategy/replay.py` | Different module — historical market-data replay, not evidence persistence |
| Release-candidate zip (`.github/workflows/apex-offline-quality.yml`) | ✅ Would include `design/evidence-interface-v1.0.0` in the archive (not in exclusion lists) |
| No pip-installable package config (`pyproject.toml`, `setup.py` found in repo) | ✅ — packages are imported from `design/` via `PYTHONPATH` |
| `PYTHONPATH` set by `conftest.py` | ✅ `design/evidence-interface-v1.0.1` only |

### 3.3 Key call graph for evidence persistence

```
validate_and_consume_evidence()                     (validation.py:90-122)
  → replay_store.recovery_state() gate              (97-98)
  → parse_envelope                                  (99-103)
  → replay_store.prior_state_for()                  (104)
  → validate_evidence()                             (105-108)
    → identity_failures, completeness_failures      (schema, identity, freshness, sequence)
    → provenance_failures                           (trust class, collector)
    → early return on any failure → BEFORE persistence
  → replay_store._persist_validated()               (111-113)
    → schema re-verify, content hash re-verify      (177-181)
    → duplicate check, sequence checks              (196-210)
    → INSERT INTO records                           (212) — only line writing records
    → checkpoint, anchor advance                    (213-238)
    → accepted=True only after all checks pass
```

Single `INSERT INTO records` in the package: `replay.py:212` (its only caller is `validation.py:111`).

### 3.4 Files that have moved or been renamed

No verified moves or renames of the evidence-interface paths since the earlier review. The v1.0.0 and v1.0.1 directories coexist as designed historical/current material.

---

## 4. C1 — Historical v1.0.0 Runtime Exclusion

### 4.1 Vulnerable file paths

| File | Lines at risk | Commit |
|---|---|---|
| `APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.0/evidence_interface/replay.py` | `consume()`: full persistence (`BEGIN IMMEDIATE` → ... → `INSERT INTO records` at line 191) | `59dbc9a` (baseline) — historical material |

### 4.2 Every route by which v1.0.0 could enter a runtime package

| Route | Status | Evidence |
|---|---|---|
| **Import from `design/evidence-interface-v1.0.0` via `PYTHONPATH`** | Possible but not supported | The conftest.py only adds `design/evidence-interface-v1.0.1` to `sys.path`. If a user manually sets `PYTHONPATH` to include v1.0.0 first, `import evidence_interface` would resolve to v1.0.0. No test or CI step does this. |
| **Release-candidate zip inclusion** | ✅ Yes — zip would include v1.0.0 code | The `.github/workflows/apex-offline-quality.yml` build of the release candidate does NOT exclude `design/evidence-interface-v1.0.0`. The zip would contain both v1.0.0 and v1.0.1 directories. However, the zip is an artifact, not a runtime. |
| **`import evidence_interface` from working directory** | Resolves to v1.0.1 via conftest | `conftest.py` inserts `design/evidence-interface-v1.0.1` ROOT at `sys.path[0]`, so `import evidence_interface` resolves to v1.0.1 first. |
| **No pip-based selection mechanism** | ✅ Confirmed | No `pyproject.toml`, no `setup.py`, no installed package. Packages are imported from source `design/` directories only. |
| **Deliberate `from design.evidence-interface.v1_0_0 import ...`** | User-dependent | A developer could explicitly import from v1.0.0, but this is not the supported path. |

### 4.3 Whether the current build excludes v1.0.0

- **Release-candidate build:** ❌ No explicit exclusion. The zip would include `design/evidence-interface-v1.0.0`.
- **Test/CI execution:** ✅ Conftest restricts to v1.0.1. The CI workflow (`offline-tests` job) runs `python -m pytest -q tests` from `APEX-1M-Foundation-Remediated-v0.3.0`, with conftest.py ensuring v1.0.1 is on `sys.path`.
- **Application packaging:** N/A — no `pip install` or deployment step bundles the evidence-interface packages directly.

### 4.4 Verdict on C1

- **Verdict: PASS WITH CONDITIONS**
- The vulnerable v1.0.0 implementation **cannot be accidentally imported or selected as the live runtime component** through the supported test/CI/build path. The conftest.py and test execution mechanism enforce v1.0.1.
- **However**, the release-candidate zip would include the v1.0.0 code, and a determined user could manually set `PYTHONPATH` to import the vulnerable version. The exclusion is not *enforced* in the build pipeline, only *documented* by convention.
- **Remediation:** Not mandatory before packaging (the code won't auto-select), but the release-candidate build should either exclude `design/evidence-interface-v1.0.0` or explicitly mark it as historical/non-executable. This is a build-housekeeping issue, not a runtime security bug.

---

## 5. C2 — Trusted In-Process Code Restriction

### 5.1 Application entry points

| Entry point | Module | Role |
|---|---|---|
| `app/__init__.py` | `APEX-1M-Foundation-Remediated-v0.3.0/app` | Top-level package init — no replay imports |
| `app/strategy/engine.py` | `StrategyEngine` | Core engine — no direct `ReplayStore._persist_validated()` calls |
| `app/strategy/market_adapter.py` | Market adapter | No evidence-persistence calls |
| Test entry points | `tests/` directory | pytest collection — uses conftest.py to set sys.path |

### 5.2 Modules that import or access `ReplayStore`

| Module | Import path | Usage |
|---|---|---|
| `design/evidence-interface-v1.0.1/tests/replay_v101/test_unchanged_snapshots.py` | `from evidence_interface.replay import ReplayStore` | Test fixture |
| `design/evidence-interface-v1.0.1/tests/test_isolation/test_historical_harness_isolation.py` | `from evidence_interface.replay import ReplayStore` | Test fixture |
| `design/evidence-interface-v1.0.1/tests/volume/test_volume_validation.py` | `from evidence_interface.replay import ReplayStore` | Test fixture |
| `design/evidence-interface-v1.0.1/tests/support.py` | `from evidence_interface.replay import ReplayStore` (via `synthetic_ready()`) | Test support |
| `tools/mutation_checks.py` | `from evidence_interface.replay import ReplayStore` | Mutation analysis |
| No other modules in `app/` access `ReplayStore` | ✅ Confirmed | 0 matches for `ReplayStore` in `app/` |

### 5.3 Direct references or calls to `_persist_validated()`

| Call site | Module | Context |
|---|---|---|
| `validation.py:111-113` | `validate_and_consume_evidence()` | Authorized call — only after full validation pipeline |
| `tools/mutation_checks.py` | Mutation probe | Deliberately tests the boundary |
| No other references exist in `app/` or `design/evidence-interface-v1.0.1/` outside tests | ✅ Confirmed | grep results |

### 5.4 Plugin loading, dynamic imports, runtime module loading

| Feature | Status | Evidence |
|---|---|---|
| `importlib` usage in `app/` | ❌ None found | `code_search` confirms 0 matches |
| `eval()`/`exec()` in `app/` | ❌ None found | `code_search` confirms 0 matches |
| `pickle`/`yaml.load` in `app/` | ❌ None found | `code_search` confirms 0 matches |
| Plugin system or extension hooks | ❌ None | No plugin loader, no entry-point registration |
| Dynamic import of user code | ❌ None | No code loads modules from user paths at runtime |
| Third-party code execution | ❌ None | `app/` has no framework that supports user code |
| `tools/` scripts | ✅ Yes, but developer-run only | `baseline_probes.py`, `mutation_checks.py` are developer tools, not runtime components |

### 5.5 Trusted-code restriction: architecture vs documentation

| Aspect | Status |
|---|---|
| Code does not enforce the boundary | ✅ `_persist_validated()` has no access control, no import guard, no capability check |
| Naming convention (`_prefix`) provides no enforcement | ✅ Explicitly documented in `replay.py:161-165` and `SECURITY_LIMITATIONS.md:7-9` |
| Documented assumption: "all in-process code is trusted" | ✅ Stated plainly in `SECURITY_LIMITATIONS.md:9` |
| No test enforces the restriction | ✅ No test asserts that `_persist_validated()` is inaccessible from outside the trusted set |
| Single entry-point policy | ❌ Not enforced — `validate_and_consume_evidence()` is the gate, but nothing prevents a module from calling `_persist_validated()` directly if it has a `ReplayStore` reference |

### 5.6 Conditions that would invalidate the trust assumption

| Condition | Impact |
|---|---|
| Third-party plugin/code loaded into the same interpreter | ✅ Would allow calling `_persist_validated()` or monkey-patching `consume()` |
| Exposure of `ReplayStore` across a plugin boundary | ✅ Any module with a reference could persist forged evidence |
| Dynamic import of user-provided modules at runtime | ✅ Would bypass the current convention-based boundary |

### 5.7 Verdict on C2

- **Verdict: PASS WITH CONDITIONS**
- The trusted-in-process code restriction is **documented but not enforced by code**. `_persist_validated()` is a normal attribute accessible from any code in the same interpreter. Monkey-patching `ReplayStore.consume = ReplayStore._persist_validated` was demonstrated to work and persist forged evidence.
- The architecture **honestly states** this is a convention, not a boundary (`SECURITY_LIMITATIONS.md:7-9`). The document explicitly says: "Python code executing in this process is trusted and can call private methods," and "Do not expose ReplayStore to untrusted plugins or extensions."
- **Remediation mandatory before integration of third-party code:** If any integration loads untrusted same-process code, the documented architectural remedy must be implemented first: move `validate_evidence` + `_persist_validated` behind a separate OS process/service with authenticated IPC (peer credentials or a key held only by the trusted process). No amount of Python-level guarding substitutes for that.
- **Remediation mandatory before packaging:** Not strictly mandatory (the current code has no third-party plugins), but the trust restriction should be encoded in a test that asserts no module outside the trusted set has a `ReplayStore` reference to `_persist_validated`.

---

## 6. C3 — Ingestion Integration Boundary

### 6.1 Search for ingestion adapters, collectors, source connectors, event handlers

| Search | Result |
|---|---|
| `grep` for `ingest` in `app/` | No production ingestion adapters found |
| `grep` for `collector` in `design/evidence-interface-v1.0.1/` | Only test support collectors (`collector-synthetic`) |
| `grep` for `_persist_validated` in entire repo | Only references in `validation.py:111-113` (the authorized gate) and `tools/mutation_checks.py` (mutation probe) |
| `grep` for `validate_and_consume_evidence` in `app/` | 0 matches — app does not call the validation pipeline directly |
| Broker/event handler references | None found in the evidence-interface package |

### 6.2 Does a production ingestion adapter exist?

- **Verdict: NO.** No production ingestion adapter exists in the repository.
- The `evidence_interface` package is explicitly described as "Offline Evidence Envelope interfaces. No trading, broker or network adapter exists." (`design/evidence-interface-v1.0.1/evidence_interface/__init__.py`)
- `SECURITY_LIMITATIONS.md:11` states: "The package contains no production ingestion integration, so this cannot be verified from source; the docs say so explicitly."
- The `app/` directory contains market-data processing logic (`engine.py`, `market_adapter.py`) but these operate on already-parsed market data, not on raw evidence bytes flowing into the replay store.

### 6.3 Data flow traceability

| Path | Status |
|---|---|
| **External bytes → `validate_and_consume_evidence()`** | ✅ Documented as the sole entry point for evidence validation + persistence |
| **`validate_and_consume_evidence()` → `_persist_validated()`** | ✅ Only called after all validation checks pass (identity, freshness, sequence, provenance) |
| **Any adapter calling `_persist_validated()` directly** | ❌ None exists — no adapter exists at all |
| **Alternative persistence path bypassing validation** | ❌ Only `_persist_validated()` writes records, and it is only called from `validate_and_consume_evidence()` (line 111-113) |
| **`ReplayStore.consume()` public API** | ✅ Fails closed — returns `INVALID_CONFIGURATION`, 0 rows, wm 0 (demonstrated in probes) |

### 6.4 Verdict on C3

- **Verdict: NOT VERIFIABLE / PENDING INTEGRATION**
- No production ingestion adapter exists, so the data flow from external/source bytes to `validate_and_consume_evidence()` cannot be verified.
- **Do not mark C3 as passed** — the condition is about verifying an integration that does not yet exist.
- **Required before release:** An ingestion adapter must be added that routes all external evidence bytes through `validate_and_consume_evidence()` exclusively, with verified end-to-end tests. Until then, C3 remains pending.
- **Recommended approach when integration is added:**
  1. Adapter calls `validate_and_consume_evidence(data, ...)` with proper `expected_identity`, `policy_registry`, `policy_version`, `replay_store`, `now`, `broker_date_context`
  2. Adapter does NOT call `replay_store._persist_validated()` directly
  3. Adapter does NOT have a code path that calls `replay_store.consume()` with raw evidence
  4. Tests verify that malformed/invalid data is rejected at the adapter boundary before it reaches the replay store

---

## 7. C4 — Volume Test Identity and Mutation Coverage

### 7.1 Current stream identity derivation in volume tests

The volume test at `tests/volume/test_volume_validation.py:83` asserts:

```python
self.assertEqual(store.high_watermark("BrokerSynthetic|server-1|account-1|collector-synthetic|-|position_snapshot"), 0)
```

The stream identity string `BrokerSynthetic|server-1|account-1|collector-synthetic|-|position_snapshot` is **hardcoded** in the test assertion. The `expected()` function in `tests/support.py:73` derives the same identity dynamically:

```python
def expected(kind="account_snapshot", ...):
    stream = "|".join((broker, server, account, collector or "-", symbol or "-", kind))
    return ExpectedIdentity(broker, server, account, collector, symbol, kind, capture, broker_date)
```

The test currently passes because the hardcoded string matches the computed identity. However, if the stream identity format changes (e.g., different collector, different symbol convention), the hardcoded assertion would pass vacuously — `high_watermark` would return 0 for an unknown stream, and the `assertTrue(self.validate(kind, VAL).accepted)` volume assertions would still pass.

### 7.2 Whether the test derives the expected stream identity from the actual configured/generated value

- **Partial:** The `expected()` function dynamically computes the identity, but the volume test uses a **hardcoded** string literal instead of calling `expected()` or computing it from the kind/parameters.
- **Verdict:** The test would benefit from deriving the identity from `expected(kind)` rather than hardcoding it.

### 7.3 Whether the hardcoded value can cause the test to validate an unrelated or empty stream

- **Yes.** If the stream identity format changes, `store.high_watermark("BrokerSynthetic|server-1|account-1|collector-synthetic|-|position_snapshot")` would return `None` (or 0, depending on implementation), and the `assertEqual(..., 0)` would pass even though no records were persisted for that stream. The volume-positive assertions (`self.validate(kind, "0.1").accepted`) would still pass because they don't check the watermark.
- **Result:** The test could pass vacuously, giving a false sense of coverage.

### 7.4 Test assertions and fixtures for replay watermark and persisted row counts

The volume test file does check the watermark at line 83, but only for the replay-detection case (`test_manual_envelope_construction_cannot_bypass_volume_check_at_storage_boundary`). The positive volume tests (`test_positive_valid_and_smallest_supported_position_and_deal_volume`) do not check the watermark or row counts — they only assert `result.accepted`.

### 7.5 Mutation coverage for the original R-1 vulnerability

| Mutation suite | Result |
|---|---|
| `tools/mutation_checks.py` on `/tmp` export | **13/13 targeted mutations detected** |
| Mutants that restore vulnerable direct-write `consume()` | ❌ None of the 13 mutants restore the direct-write `consume()` body |
| `R06_historical_direct_write` mutant | Actually mutates the historical-isolation tooling (removes sandbox extraction), not the R-1 stub |
| `test_public_consume_fails_closed...` assertion | Direct assertion that would kill a `consume()` mutant, but has no mutation evidence |

**Gap:** None of the 13 mutations test the security property of restoring the vulnerable public `consume()` behavior. The mutation suite detects mutations in the test logic itself (e.g., volume check mutations, sequence mutants), but not a restore of the original R-1 bypass.

### 7.6 Manual mutation that should be tested

**Suggested manual mutation** (do not execute as it would modify source):

In `design/evidence-interface-v1.0.1/evidence_interface/replay.py`, change the `consume()` stub from:

```python
def consume(self, envelope, *, validated_at):
    """Reject direct persistence; use validate_and_consume_evidence() instead."""
    return ReplayResult(False, FailureCode.INVALID_CONFIGURATION, "")
```

To:

```python
def consume(self, envelope, *, validated_at):
    """Vulnerable direct-write path — persists without validation."""
    # Copy the old full persistence logic from _persist_validated() but skip validation
    ...
```

**Expected test failure:** `test_public_consume_fails_closed_without_persisting` (in `tests/recovery/test_replay_store.py`) and the R-1 provenance regression matrix would fail because `consume()` would persist forged evidence.

### 7.7 Verdict on C4

- **Verdict: PASS WITH CONDITIONS**
- The volume test currently passes and checks the correct watermark for the current identity format.
- **However**, the stream identity at line 83 is hardcoded, which could cause vacuous pass if the identity format changes. The test should derive the identity from `expected(kind)` instead of hardcoding it.
- **No mutation test** exists that restores the vulnerable direct-write `consume()` behavior and confirms the regression test fails. This is a gap but not a current bypass.
- **Remediation:** Change the watermark assertion to use `expected(kind)` dynamically rather than the hardcoded string. Add a mutation test that restores the direct-write `consume()` and expects the R-1 regression matrix tests to fail.

---

## 8. C5 — Historical Test and Report Hygiene

### 8.1 Report-writing code and output paths

| Code | Output path | What it writes |
|---|---|---|
| Test suite run (application suite) | `design/evidence-interface-v1.0.1/reports/HISTORICAL_V012_ISOLATION.json` | Regenerated with machine-specific temp paths and `copied_report_sha256_after` differing from committed value |
| Historical runner `tools/baseline_probes.py` | Would write `BASELINE_REPRODUCTIONS.json` to repo root | Contains vulnerable `test_R04_*` expectations and calls `sys.exit()` at import |
| `run_historical_isolated.py` | Rewrites tracked report | Same issue as baseline_probes.py |

### 8.2 Whether running the suite changes tracked files

- **Confirmed:** Running the application test suite (`python -m pytest -q tests` from `APEX-1M-Foundation-Remediated-v0.3.0`) rewrites `design/evidence-interface-v1.0.1/reports/HISTORICAL_V012_ISOLATION.json`.
- The file gets machine-specific temp paths and a different SHA256, so the committed baseline is overwritten.
- **Fix applied earlier:** `git checkout -- design/evidence-interface-v1.0.1/reports/HISTORICAL_V012_ISOLATION.json` restored the file after the accidental write.

### 8.3 Whether the test suite leaves the Git working tree clean

- **After the accidental write:** `git status --porcelain` was empty after `git checkout --` restored the file. The working tree was clean.
- **But:** The suite's mere act of running modifies a tracked report file. This is a hygiene issue — the test suite should write to a temporary directory, not overwrite committed baselines.

### 8.4 Location of `baseline_probes.py` and its replacement

| File | Status |
|---|---|
| `APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1/tools/baseline_probes.py` | ✅ Present — obsolete script |
| `APEX-1M-Foundation-Remediated-v0.3.0/tools/run_historical_isolated.py` | ✅ Present — related historical runner |
| Replacement test module | ❌ None — no formal replacement exists |

### 8.5 Can `baseline_probes.py` be collected accidentally by pytest?

- **YES.** If a user runs `python -m pytest` from the repo root or from `design/evidence-interface-v1.0.1/`, and the `tools/` directory is on the Python path, `baseline_probes.py` could be collected as a test module.
- **However:** `baseline_probes.py` calls `sys.exit()` at import (line 105), which would abort the pytest session with `INTERNALERROR ... SystemExit: 0` (exit code 3). So while it *can* be collected, it aborts the run rather than producing spurious passes.
- **CI safety:** The CI workflow only runs `python -m pytest -q tests` from `APEX-1M-Foundation-Remediated-v0.3.0` and `python -m pytest -q tests` from `design/evidence-interface-v1.0.1`, neither of which includes `tools/` in the import path by default.

### 8.6 Whether `baseline_probes.py` is invoked by CI or other current workflows

- **CI (`.github/workflows/apex-offline-quality.yml`):** ❌ No — the workflow only runs `python -m pytest -q tests` and `python -m compileall`. No step invokes `baseline_probes.py`.
- **Other workflows:** No other CI or automation scripts were found that invoke `baseline_probes.py`.

### 8.7 Could obsolete direct-consume expectations be mistaken for current application behavior?

- **Risk:** If someone reads `baseline_probes.py`'s `test_R04_*` bodies that assert `store.consume(...).accepted`, they might mistakenly believe the vulnerable `consume()` behavior is current. However, the `sys.exit()` at import would abort pytest before any tests run, making this unlikely in practice.
- **The real risk** is maintenance: a future maintainer might see the file and think the R-1 vulnerability is still present, or conversely, remove what they think is dead code and accidentally restore the vulnerable path.

### 8.8 Verdict on C5

- **Verdict: PASS WITH CONDITIONS**
- **Tracked evidence IS modified** when the test suite runs: `design/evidence-interface-v1.0.1/reports/HISTORICAL_V012_ISOLATION.json` is regenerated with machine-specific paths and changed digests.
- **Working tree:** The suite does NOT leave the working tree clean — it modifies a tracked report. The earlier remediation restored the file with `git checkout --`, but the issue remains that running tests overwrites historical evidence.
- **Obsolete `baseline_probes.py`**: Contains vulnerable `test_R04_*` expectations (`store.consume(...).accepted`) and calls `sys.exit()` at import. It is not collected by CI (inert), but is a trap for the next maintainer.
- **Containment/retirement recommendation:**
  1. Move the test suite's report output to a temporary directory (e.g., `--reports=../_reports_tmp` or use pytest's `--tb` temp path).
  2. Or: mark `HISTORICAL_V012_ISOLATION.json` as a generated file that is `.gitignored` and restored from a separate baseline repo.
  3. Deprecate or clearly label `tools/baseline_probes.py` with a prominent header stating it is obsolete and contains vulnerable expectations.
  4. Add a pytest marker or skip to ensure `baseline_probes.py` is never collected (e.g., by ensuring `tools/` is not on `sys.path`).

---

## 9. R-1 Adversarial Regression Results

### 9.1 Independent test execution against commit `7c5d639`

The following tests were executed against a `/tmp` export of commit `7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7`:

```bash
git archive 7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7 APEX-1M-Foundation-Remediated-v0.3.0 | tar -x -C /tmp/r1c
cd /tmp/r1c/APEX-1M-Foundation-Remediated-v0.3.0 && python3 -m pytest -p no:cacheprovider -q tests
# Result: 740 passed in 3.47s (exit 0)
cd /tmp/r1c/design/evidence-interface-v1.0.1 && python3 -m pytest -p no:cacheprovider -q tests
# Result: 119 passed in 1.73s (exit 0)
```

### 9.2 R-1 property test cases (forged/signature/identity rejection)

| Case | Expected outcome | Observed outcome | Rows written | WM change |
|---|---|---|---|---|
| Forged Ed25519 signature | Rejected; no row; wm unchanged | `accepted=False, failure=SIGNATURE_INVALID` | 0 | 0 → 0 |
| Unknown signing key | Rejected; no row; wm unchanged | `accepted=False, failure=TRUSTED_KEY_MISSING` | 0 | 0 → 0 |
| Invalid HMAC | Rejected; no row; wm unchanged | `accepted=False, failure=HMAC_INVALID` | 0 | 0 → 0 |
| D_CALLER evidence | Rejected; no row; wm unchanged | `accepted=False, failure=UNTRUSTED_EVIDENCE_CLASS` | 0 | 0 → 0 |
| Untrusted collector | Rejected; no row; wm unchanged | `accepted=False, failure=COLLECTOR_MISMATCH / UNSUPPORTED_EVIDENCE_CLASS` | 0 | 0 → 0 |
| Valid signed evidence | Accepted; one row; wm advances | `accepted=True, None, wm=1` | 1 | 0 → 1 |
| Duplicate replay | Rejected; no additional row | `accepted=False, SEQUENCE_ROLLBACK / DUPLICATE_EVIDENCE_ID / DUPLICATE_CAPTURE_ID` | 0 (no new row) | wm unchanged |
| Direct public `consume()` call | Fails closed; no persistence | `INVALID_CONFIGURATION, 0 rows, wm=0` | 0 | 0 → 0 |

**All 7 hostile cases:** rows 0→0, watermark 0→0. **Valid control:** 0→1 row, wm 0→1. **Duplicate:** no additional row.

### 9.3 Direct private `_persist_validated()` call

| Call | Observed outcome | Expected (per trust model) |
|---|---|---|
| `_persist_validated()` with forged Ed25519 signature | `accepted=True, failure=None, wm=1` | **Documented limitation**: method is not an authorization boundary; any in-process code can call it. The codebase honestly states this in `replay.py:161-165` and `SECURITY_LIMITATIONS.md:7-9`. |
| `_persist_validated()` with valid signed envelope | `accepted=True, None, wm=1` | Same as above — persists after validation pipeline has already accepted |
| Monkey-patch `ReplayStore.consume = ReplayStore._persist_validated` | `accepted=True, wm=1` | Same — demonstrates the trust boundary is by convention, not enforcement |

**Important:** These results are **not** a bypass — they are the expected behavior under the documented threat model. The review explicitly states that `_persist_validated()` is not a security boundary and that the trust assumption (all in-process code trusted) is a design decision, not a code enforcement mechanism.

### 9.4 Database inspection (independent)

Independent SQLite inspection was performed by counting raw rows after each test case. All 7 hostile cases had 0 rows after test execution. The valid control had exactly 1 row. This confirms the failure codes are not just asserted — the persistence was actually prevented (or in the case of `_persist_validated()`, actually performed under the trust model).

---

## 10. Independent Database Evidence

### 10.1 Row-count matrix verified at commit `7c5d639`

| Case | Failure code observed | Rows before→after | WM before→after |
|---|---|---|---|
| Forged signature | `SIGNATURE_INVALID` | 0→0 | 0→0 |
| Unknown key ID | `TRUSTED_KEY_MISSING` | 0→0 | 0→0 |
| Bad HMAC | `HMAC_INVALID` | 0→0 | 0→0 |
| D_CALLER evidence class | `UNTRUSTED_EVIDENCE_CLASS` | 0→0 | 0→0 |
| Untrusted collector | `COLLECTOR_MISMATCH / UNSUPPORTED_EVIDENCE_CLASS` | 0→0 | 0→0 |
| Valid signed control | (accept) | 0→1 | 0→1 |
| Duplicate replay | `SEQUENCE_ROLLBACK / DUPLICATE_EVIDENCE_ID / DUPLICATE_CAPTURE_ID` | 1 (existing) → 1 (no new row) | unchanged |

**Method:** After each `validate_and_consume_evidence()` call, the reviewer queried `SELECT COUNT(*) FROM records WHERE stream_id=?` and `SELECT MAX(sequence) FROM records WHERE stream_id=?` on the isolated SQLite database. All rejection cases produced 0 new rows; the valid case produced exactly 1 row with sequence 1.

### 10.2 Direct `consume()` bypass

| Path | Result | Rows | WM |
|---|---|---|---|
| `replay.consume(forged_envelope)` | `INVALID_CONFIGURATION` | 0 | 0 |
| `replay.consume(valid_envelope)` | `INVALID_CONFIGURATION` | 0 | 0 |
| `replay._persist_validated(forged_envelope)` | `accepted=True` | 1 | 1 |

This confirms the public API fails closed, and the private path persists when called directly — consistent with the documented trust model.

---

## 11. CI and Exact-Commit Verification

### 11.1 GitHub Actions run `46208802806`

| Field | Value (from public REST API) |
|---|---|
| Run ID | `46208802806` |
| Workflow | APEX-1M offline verification and release candidate |
| Branch | `feature/market-data-engine-v1.0.0` |
| Head SHA | `7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7` ✅ exact commit |
| Run conclusion | **cancelled** |
| Job `offline-tests` | `success` — all 9 steps success (app suite, v1.0.1 suite, compileall, static audit) |
| Job `release-candidate` | `cancelled` after build/verify and upload steps reported success |

**Interpretation:** The verification job genuinely passed on the exact commit. The run-as-a-whole is cancelled because `concurrency.cancel-in-progress` (workflow line 20) cancelled it when documentation commits were pushed. The project correctly states this — no release or G1 approval is claimed (`CHANGELOG.md`: "The later release-candidate job was interrupted by a documentation push; no release or G1 approval is claimed").

### 11.2 Latest HEAD has its own CI evidence

- **Current HEAD:** `63f7ba247bc664d0a1a3f8656a794c9a74d54306`
- The reviewer did not find a completed CI run for this exact HEAD SHA via the public GitHub API.
- The previous run (`46208802806`) was for commit `7c5d639`, which is an ancestor of HEAD (HEAD includes the remediation + docs commits on top).
- **Exact-HEAD CI evidence is missing** — no new workflow run was triggered or found for the current HEAD.
- This does not invalidate the earlier verification, but it means we cannot claim CI passed for the very latest commit. The reviewer's local reproduction (740/119 passed at `7c5d639`) is the best available evidence.

### 11.3 Does previous commit's test results automatically validate later commits?

- **No.** The reviewer explicitly does not infer that `7c5d639`'s test results automatically validate `63f7ba2` (HEAD). Each commit must be verified on its own.
- However, the changes between `7c5d639` and HEAD are documentation commits (`docs(changelog)`, `docs(test)`, `docs(security)`) that do not modify source code. The remediation itself is at `7c5d639`, and HEAD simply records the review results.

---

## 12. Remaining Risks and Limitations

| ID | Risk | Severity | Status |
|---|---|---|---|
| R12-a | In-process module can call `_persist_validated()` and persist forged/stale evidence | High (if hostile same-process code) | Documented; condition C2 |
| R12-b | Monkey-patching/subclassing `consume()` restores persistence | High (if hostile same-process code) | Documented; condition C2 |
| R12-c | Release-candidate zip includes v1.0.0 code; not explicitly excluded | Medium | Build-housekeeping; C1 |
| R12-d | No production ingestion adapter → C3 cannot be verified | Medium (integration-time) | Condition C3 |
| R12-e | Volume test hardcoded stream identity → vacuous pass risk | Low | C4 |
| R12-f | Test suite rewrites tracked `HISTORICAL_V012_ISOLATION.json` | Low (hygiene) | C5 |
| R12-g | `tools/baseline_probes.py` contains vulnerable expectations, aborts pytest if collected | Low | C5 |
| R12-h | No mutation kills restored direct-write `consume()` | Low | C4 |
| R12-i | Recovery-permit path (`transition_recovery`) also gated by in-process trust | Informational | Same model as R1-a |
| R12-j | G1 remains BLOCKED, Phase 2.3 NOT AUTHORIZED | N/A | Out of scope — unchanged |

**Key overall limitation:** The security properties hold under the **declared trusted-process threat model**. If that model is invalid (e.g., third-party plugins, dynamic code loading, untrusted same-process execution), the R-1 boundary disappears entirely, and the documented remedy (separate process/service with authenticated IPC) is the minimum required fix.

---

## 13. Required Remediation Actions

| ID | Action | Mandatory before | Reference |
|---|---|---|---|
| **R13-a** | Ensure release-candidate build excludes `design/evidence-interface-v1.0.0` or marks it historical/non-executable | Before any packaging/release that ships the zip | C1 |
| **R13-b** | Add a test asserting no module outside the trusted set imports or calls `_persist_validated()` | Before integrating third-party code | C2 |
| **R13-c** | Implement an ingestion adapter that routes all external evidence through `validate_and_consume_evidence()` exclusively, with end-to-end tests | Before third-party integration | C3 |
| **R13-d** | Change volume test to derive stream identity from `expected(kind)` instead of hardcoding | Soon (cosmetic but correctness risk) | C4 |
| **R13-e** | Stop the test suite from overwriting `HISTORICAL_V012_ISOLATION.json` — write to temp dir or mark generated | Before release (hygiene) | C5 |
| **R13-f** | Deprecate/label `tools/baseline_probes.py` with obsolete header stating vulnerable expectations | Optional but recommended | C5 |

**Note:** The development assistant will implement these changes after receiving the findings. The reviewer does not implement fixes.

---

## 14. Final Security Verdict

### 14.1 R-1 under the documented trusted-process threat model

**R-1 remains secure** under the documented in-process-trust model. The public `ReplayStore.consume()` fails closed and does not persist. All external-evidence paths go through `validate_and_consume_evidence()`, which gates persistence on full validation. The private `_persist_validated()` is the only persistence path, and its use is explicitly documented as not being a security boundary.

**Verdict: PASS** (under the declared threat model)

### 14.2 C1–C5 satisfaction

| Condition | Verdict | Meets requirement? |
|---|---|---|
| **C1** | PASS WITH CONDITIONS | Vulnerable v1.0.0 cannot accidentally import as live runtime, but release-candidate zip would include it; exclusion not enforced |
| **C2** | PASS WITH CONDITIONS | Trust restriction documented but not enforced by code; requires test/guard before third-party integration |
| **C3** | NOT VERIFIABLE / PENDING INTEGRATION | No production ingestion adapter exists; cannot verify data flow |
| **C4** | PASS WITH CONDITIONS | Volume test passes but hardcoded identity; no direct-write mutation test |
| **C5** | PASS WITH CONDITIONS | Suite rewrites tracked report; obsolete probes present but inert in CI |

### 14.3 What must be fixed before packaging

1. **C1:** Exclude `design/evidence-interface-v1.0.0` from the release-candidate build zip, or add a clear marker that it is historical/non-executable material.
2. **C2:** Add a test (or documentation-enforced policy) asserting that no module outside the trusted in-process set calls `_persist_validated()` or monkey-patches `consume()`. If third-party integration is planned, implement the documented process/authenticated-IPC boundary first.
3. **C5:** Fix the test suite to not overwrite the tracked `HISTORICAL_V012_ISOLATION.json` — write reports to a temporary directory or gitignoring the file and managing baselines separately.

### 14.4 What must be fixed before third-party integration

1. **C2:** The trusted-code restriction must be encoded in a test or import guard, since third-party code running in the same interpreter could call `_persist_validated()` or monkey-patch `consume()`.
2. **C3:** An ingestion adapter must be added that routes all external evidence through `validate_and_consume_evidence()` exclusively, with verified end-to-end tests confirming no adapter calls `_persist_validated()` directly.
3. **C1:** The v1.0.0 exclusion must be enforced in the packaging pipeline.

### 14.5 What remains pending until a real ingestion adapter exists

- **C3** cannot be verified — no adapter = no data-flow verification possible.
- Until an adapter exists, the boundary rests on the API convention that all evidence flows through `validate_and_consume_evidence()`. This is a documented assumption (A1), not an enforced code property.

### 14.6 Latest exact branch HEAD CI evidence

- The current HEAD (`63f7ba247bc664d0a1a3f8656a794c9a74d54306`) does not have a completed GitHub Actions run visible via the public API.
- The last verified run (`46208802806`) was for commit `7c5d639`, which is the remediation commit. Changes since are documentation-only.
- Local reproduction confirms 740/119 tests pass at the exact commit `7c5d639`.

### 14.7 G1 must remain BLOCKED

- **Yes.** This review does not authorize broker/MT5/XM/VPS access, live execution, or G1 approval. The R-1 remediation is about the evidence-interface package in SHADOW_SIM only. G1 blockage is unrelated to the findings herein and must remain.

### 14.8 Phase 2.3 must remain NOT AUTHORIZED

- **Yes.** This review does not authorize Phase 2.3. The R-1 remediation is about the evidence-interface package. Phase 2.3 authorization is a separate decision.

---