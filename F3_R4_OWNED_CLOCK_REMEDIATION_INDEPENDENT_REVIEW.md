# F3-R4 Owned ReplayClock Remediation — Independent Security Re-Review

**Verdict: PASS WITH CONDITIONS**

The original owned-clock crash in `build_market_data_engine` is resolved and every advertised validation gate reproduces exactly. However, the replacement path calls `HistoricalReplay._set_clock_time()` directly, and that method has no terminal-failure, pause, or stop guard. A replay that has already failed terminally can therefore still have its authoritative `replay_time` advanced through the public `build_market_data_engine()` API. That is a bypass of the F3-R4 HIGH-1 fail-stop invariant and must be closed before this branch is accepted. Details in Finding H-1.

---

## 1. Identity and provenance

| Field | Value |
|-------|-------|
| Repository | `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot` |
| Review worktree | `/Users/akshayborale/.hermes/cache/scratch/apex-owned-clock-remediation` |
| Branch | `remediation/f3-r4-owned-clock-integration` |
| Reviewed commit | `f20339b4ff6ac05db7ce4281c0f8b42ceddd53ea` |
| Parent | `497a13430f6d04f5007b60037b8b663bd750c747` |
| Commit subject | `fix: advance owned ReplayClock through sanctioned owner path in build_market_data_engine` |
| Working tree | Clean at review start and after review (`git status --short` empty) |
| Base lineage | `f20339b → 497a134 → ed053c1 → 0624185 → 09485f3 → … → cb4d87e` |
| Mode | SHADOW_SIM only; no push, merge, deploy, G1, or Phase 2.3 authorization |

Files changed by the commit (4 files, +380/−21):

| Status | File |
|--------|------|
| A | `APEX-1M-Foundation-Remediated-v0.3.0/OWNED_REPLAY_CLOCK_INTEGRATION_REMEDIATION_REPORT.md` |
| M | `APEX-1M-Foundation-Remediated-v0.3.0/app/pipeline/orchestrator.py` |
| M | `APEX-1M-Foundation-Remediated-v0.3.0/reports/f3_r4_mutation_report.json` |
| M | `APEX-1M-Foundation-Remediated-v0.3.0/tests/test_f3_r4_replay_integrity.py` |

No protected file (`clock.py`, `engine.py`, risk/config modules) was modified. The mutation-report change is regenerated timing output only (no classification changes).

---

## 2. Method

I did not rely on the implementation report. I:

1. Verified branch, commit, parent and working-tree state from Git.
2. Read the full diff and the surrounding implementation (`orchestrator.py`, `clock.py`, `engine.py`).
3. Reproduced the original defect against the parent commit using an independent probe.
4. Exercised the fixed code directly with owned, standalone, pre-failed, paused, stopped, and mismatched-horizon clocks.
5. Ran every advertised validation gate and recorded exact commands, output and exit codes on Python 3.9.6 and Python 3.14.9.
6. Ran the six new tests against the parent implementation to confirm they are genuine regression detectors.
7. Checked whether the mutation gate covers the changed branch.
8. Reverted the mutation-gate side effect on `reports/f3_r4_mutation_report.json` so the reviewed worktree is byte-clean at `f20339b`.

---

## 3. Original defect — independently reproduced at parent `497a134`

Probe (`/tmp/apex_owned_clock_probe.py`, scenario A) builds a normal replay-owned clock and ingests two accepted ticks.

Parent result:

```
RAISED AttributeError: replay clock is owned by a HistoricalReplay;
advance only through sanctioned replay advancement paths
```

Fixed commit result:

```
clock.now: 2026-03-01 12:00:01+00:00 | replay_time: 2026-03-01 12:00:01+00:00
accepted: 2 | replay.index: 0 | results: []
sync ok: True
```

The regression itself is fixed for the intended path.

I also copied the six new tests onto the parent `app/` tree and ran them:

```
5 failed, 1 passed, 38 deselected
FAILED test_owned_clock_advancement_via_build_market_data_engine
FAILED test_owned_clock_not_advanced_via_public_set
FAILED test_owned_clock_rejected_ticks_do_not_advance
FAILED test_owned_clock_multiple_sequential_accepted_ticks
FAILED test_owned_clock_now_changed_but_replay_time_unchanged_would_fail
PASSED test_standalone_clock_advancement_via_build_market_data_engine
```

The one passing test is the intended standalone-clock compatibility guard, which must pass on both versions. The other five are genuine detectors of the regression.

---

## 4. Implementation inspected

`app/pipeline/orchestrator.py:162-173`:

```python
target = max(clock.now(), ts)
if getattr(clock, "_owner", None) is not None:
    clock._owner._set_clock_time(target)
else:
    clock.set(target)
accepted_tick_timestamps.append(ts)
```

`app/market_data/engine.py:789-807` (`HistoricalReplay._set_clock_time`):

```python
value = require_utc(value)
if value < self.replay_clock.now():
    raise ValueError("replay clock cannot move backwards")
if value > self._horizon.end_time:
    raise ValueError("replay clock cannot advance beyond authorized horizon")
object.__setattr__(self.replay_clock, "_now", value)
self.replay_time = self.replay_clock.now()
```

There is no `_failed`, `paused`, or `stopped` check in `_set_clock_time`. The docstring states it is "used only by HistoricalReplay", which is no longer true after this commit.

`app/market_data/clock.py:82-103`: `set()` rejects owned clocks, monotonicity/end checks intact; `__setattr__`/`__delattr__` still reject all post-construction mutation; `__slots__` intact.

---

## 5. Critical review areas — results

| # | Area | Result |
|---|------|--------|
| 1 | Reproduce original `clock.set()` failure with owned clock | **Reproduced** at `497a134` (`AttributeError`) |
| 2 | Inspect `clock._owner._set_clock_time(target)` | **Inspected**; works, but bypasses replay state guards (H-1) |
| 3 | Private owner-method coupling safe/maintainable? | **No, fragile** — slotted private attribute + private method, no owner type check (L-1) |
| 4 | `clock.now()` ↔ `replay.replay_time` synchronization | **Holds** after every accepted tick and rejected tick |
| 5 | Standalone clock compatibility | **Preserved** — unchanged `clock.set()` path, monotonicity and horizon enforced |
| 6 | Rejected ticks never advance clock | **Confirmed** — before-start/after-end rejected, clock unchanged |
| 7 | Sequential accepted ticks and boundaries | **Pass** — end inclusive; `end + 1µs` rejected; sequential ticks monotonic |
| 8 | Ownership, immutability, fail-stop intact | **Ownership/immutability intact; fail-stop NOT intact** (H-1) |
| 9 | Six new tests meaningful? | **Mostly yes** — five fail on parent; one is redundant (I-3) |

### Behavioral evidence

| Scenario | Observed |
|----------|----------|
| Owned clock, 2 accepted ticks | `clock.now == replay_time == T+1s`, 2 accepted |
| Owned clock, tick at `end` | Accepted, clock `= end` (inclusive window) |
| Owned clock, tick at `end + 1µs` | Rejected, not ingested |
| Owned clock, before-start / after-end ticks | Not accepted, clock unchanged |
| Owned clock, direct `set()` | `AttributeError` (owned) |
| Direct `_now` assign/delete | `AttributeError`; state unchanged |
| Standalone clock, backward / beyond-horizon `set()` | `ValueError`; state unchanged |
| Terminally failed replay, build called | **Clock advanced T → T+3s while `_failed=True`** (H-1) |
| Paused replay, build called | **Clock advanced T → T+2s while `paused=True`** (H-1) |
| Stopped replay, build called | **Clock advanced T → T+2s while `stopped=True`** (H-1) |
| Build then `replay.advance()` | Re-processes all ticks, records `DUPLICATE_TICK`, `index` 0 → 2 (M-1) |
| Caller window wider than owner horizon | `ValueError` after 2 ticks ingested; clock unmoved; 1 candle completed (M-2) |
| Caller start earlier than owner start | Out-of-horizon tick silently ingested; clock unmoved (M-2) |
| `ReplayClock(T, owner=object())` + build | `AttributeError: 'object' object has no attribute '_set_clock_time'` (L-1) |

---

## 6. Independently reproduced validation

All commands run from `APEX-1M-Foundation-Remediated-v0.3.0` at `f20339b`.

| Gate | Exact command | Actual result | Exit |
|------|---------------|---------------|------|
| Full suite (3.9.6) | `python3 -m pytest -q tests` | **923 passed, 1 skipped** in 107.84s | 0 |
| Full suite (3.14.9) | `/tmp/apex314venv/bin/python -m pytest -q tests` | **923 passed, 1 skipped** in 64.89s | 0 |
| F3-R1 | `python3 -m pytest -q tests/test_f3_r1_replay_horizon.py` | **22 passed** | 0 |
| F3-R2 | `python3 -m pytest -q tests/test_f3_r2_replay_integrity.py` | **20 passed** | 0 |
| F3-R3 | `python3 -m pytest -q tests/test_f3_r3_replay_security.py` | **33 passed** | 0 |
| F3-R4 | `python3 -m pytest -q tests/test_f3_r4_replay_integrity.py` | **44 passed** | 0 |
| F3-R1..R4 (3.14.9) | combined `pytest -q` of the four files | **119 passed** | 0 |
| Mutation gate | `python3 tools/f3_r4_mutation_gate.py` | **21/21 KILLED** | 0 |
| Static audit | `python3 tools/static_audit.py` | **PASS (86 modules)** | 0 |
| Compilation | `python3 -m compileall -q app tests tools` | no output (pass) | 0 |
| Protected hashes | `pytest -q tests/...::test_protected_files_are_byte_identical` (both files) | **15 passed** | 0 |
| Evidence interface | `cd design/evidence-interface-v1.0.1 && python3 -m pytest -q tests` | **134 passed** | 0 |

The implementation report's numbers are accurate. Both interpreters produce identical counts. GitHub Actions was not executed; only the CI-equivalent commands were run locally.

---

## 7. Findings

### HIGH-1 — Fail-stop bypass: `build_market_data_engine` advances the clock of a failed, paused, or stopped replay

- **Files/lines:** `app/pipeline/orchestrator.py:163-168`; `app/market_data/engine.py:789-807`.
- **Reproduction:** induce a terminal failure (`replay.step(FailingEngine())`), then call `build_market_data_engine(MarketDataConfig(("EURUSD",)), provider, replay.replay_clock, start=T, end=END)` with a tick at `T+3s`.
- **Observed:**
  ```
  _failed: True | clock: T | replay_time: T | index: 0
  AFTER build -> _failed: True | clock: T+3s | replay_time: T+3s | accepted: 1
  replay.advance() still raises RuntimeError (processing stays blocked)
  progress: {'processed': 0, 'total': 1, 'complete': False, 'virtual_time': T+3s, 'rejected': 1}
  ```
  Paused (`paused=True`) and stopped (`stopped=True`) replays are likewise advanced T → T+2s, while `replay.advance()` correctly refuses to move.
- **Impact:** F3-R4 HIGH-1 required that a terminally failed replay permit **no further advancement**. The existing regression `test_failed_engine_ingestion_terminal_no_advance` (`tests/test_f3_r4_replay_integrity.py:466`) asserts `replay_clock.now() == T` after failure. The new public path violates that invariant and lets audit/progress state (`replay_time`, `progress.virtual_time`) advance after failure, pause, or stop, while `index`/`results` do not. Processing cannot resume, so this is an evidence/state-integrity bypass rather than resumed execution — but it is a bypass of a control the project classified and tested as HIGH.
- **Root cause:** `_set_clock_time()` enforces only monotonicity and the horizon end. Its callers `_process_one`/`advance` perform the failure/pause/stop checks; the new external caller does not.
- **Remediation (blocking):** fail closed. Add `_failed`, `paused`, and `stopped` guards to `_set_clock_time` (consistent with `step`/`advance`), and/or validate the owner's state in `build_market_data_engine` before any tick is ingested. Add regression tests: failed replay + build → `RuntimeError` and `clock.now()` unchanged; paused/stopped replay + build → refused. Update the `_set_clock_time` docstring ("used only by HistoricalReplay" is now false).

### MEDIUM-1 — Replay controller state diverges from the advanced clock; later advancement records false duplicates

- **Files/lines:** `app/pipeline/orchestrator.py:162-173` (advances `replay_time` only); `engine.py:905-918` (index advances only in `_process_one`).
- **Reproduction:** build with ticks at `T` and `T+1s`, then call `replay.advance(engine, 60)`.
- **Observed:**
  ```
  after build: index: 0, clock: T+1s, accepted: 2
  after advance: index: 2, clock: T+5s, outcomes: ((False,'DUPLICATE_TICK'), (False,'DUPLICATE_TICK'))
  ```
  `replay.rejections` gains two false duplicate rejections; `progress` before `advance` reports `processed=0` with `virtual_time=T+1s`.
- **Impact:** `clock.now()` and `replay_time` are synchronized with each other, but not with the replay's record index, results, or rejection evidence. Reusing a replay after `build_market_data_engine` produces misleading audit evidence. Engine accepted data is not double-counted (the engine de-duplicates), so this is not data corruption, but it breaks the "single authoritative replay-time state" claim in the API docs.
- **Remediation:** document and enforce that the replay passed to `build_market_data_engine` must be fresh (`index == 0`, no results/rejections), or route advancement through an API that also accounts for record consumption. Add a regression test for the reuse case.

### MEDIUM-2 — Two independent replay windows; caller window is not reconciled with the owner's immutable horizon

- **Files/lines:** `app/pipeline/orchestrator.py:137-171` (caller `start`/`end` checks) vs. `engine.py:801-804` (owner horizon check).
- **Reproduction A (wider window):** replay horizon `[T, T+2s]`, caller `start=T, end=T+10s`, ticks `T` and `T+5s`.
  ```
  RAISED ValueError: replay clock cannot advance beyond authorized horizon
  engine accepted ticks: 2 | clock.now: T | replay_time: T | completed M1 candles: 1
  ```
  The exception occurs **after** both ticks were ingested and a candle was completed; the engine is left partially mutated and `complete_replay_candles` at the intended completion time never runs.
- **Reproduction B (earlier start):** replay horizon `[T, T+5s]`, caller `start=T-1h`, tick at `T-30m`.
  ```
  engine accepted: 2 | clock: T+1s | replay_time: T+1s | owner start: T
  ```
  A tick before the authorized replay start is silently ingested while the clock stays at `T`.
- **Impact:** the docstring says `start`/`end` define the authorized replay window, but when the clock is owned the owner's horizon is an independent, stronger authority. Mismatches either abort mid-ingestion with a partially mutated engine (fail-stop after mutation) or silently ingest data outside the authorized replay horizon.
- **Remediation:** when the clock is owned, require the supplied window to be a subset of `[owner.start_time, owner.end_time]` (or derive it from the owner) and validate **before** ingesting any tick. Reject out-of-owner-horizon ticks the same way as `BEFORE_REPLAY_START`/`AFTER_REPLAY_END`. Never leave the engine partially mutated on a horizon error.

### LOW-1 — Private API coupling with no owner type validation

- **Files/lines:** `app/pipeline/orchestrator.py:163,168`.
- **Reproduction:** `ReplayClock(T, owner=object())` then build → `AttributeError: 'object' object has no attribute '_set_clock_time'`.
- **Impact:** the public `ReplayClock` constructor accepts any `owner`. The integration reads the private `_owner` slot and calls the private `_set_clock_time` with no `isinstance` check or capability check. A rename/refactor fails at runtime with an obscure error; a non-`HistoricalReplay` owner fails with a misleading `AttributeError`. Maintainability risk, not silent data corruption.
- **Remediation:** add a public capability to `ReplayClock` (e.g. `owner` property plus `advance_owned(value)` delegating to the owner) or check `isinstance(clock._owner, HistoricalReplay)` and raise a clear `ValueError` otherwise. Update the `_set_clock_time` docstring.

### LOW-2 — Mutation gate does not cover the changed branch

- **Files/lines:** `tools/f3_r4_mutation_gate.py` `PROBES` (no `app/pipeline/orchestrator.py` target).
- **Impact:** 21/21 KILLED is accurate but scoped to `engine.py`/`clock.py`; none of the 21 mutants exercises the new `_owner` branch, the `max()` target, or the standalone/owned split. The report's mutation gate therefore provides no regression protection for this fix.
- **Remediation:** add probes that (a) force the owned branch to call public `set()`, (b) remove the `_owner` check, (c) skip `_set_clock_time`, and map them to the owned-clock tests.

### INFORMATIONAL-1 — Protected-hash table contains a duplicate key

- `tests/strategy/test_safety_boundaries.py:38` and `:40` both define `"app/market_data/clock.py"` with different digests. Python keeps the last value, so the first expected hash is silently discarded. The dict has 15 entries but only 14 unique files; the "15 passed" figure comes from a parametrization over the collapsed dict plus the simulation test. Pre-existing at `09485f3` and `497a134`, not introduced by this commit. Remove the stale entry or rename one key.
- All protected files still verify byte-identically; the remediation did not touch them.

### INFORMATIONAL-2 — One new test is redundant and its name overstates coverage

- `test_owned_clock_now_changed_but_replay_time_unchanged_would_fail` (`tests/test_f3_r4_replay_integrity.py:679`) repeats the `replay.replay_time == clock.now()` assertion already made by `test_owned_clock_advancement_via_build_market_data_engine:582`. It does not construct a distinct "clock changed, replay_time unchanged" condition, so it cannot fail independently. Harmless, but it should not be counted as a distinct invariant.

### INFORMATIONAL-3 — Report accuracy

- The implementation report is largely accurate and candid about the private coupling. Two statements now need qualification: "No weakening of ReplayClock immutability or ownership checks" is true for `ReplayClock`, but the fix weakens the `HistoricalReplay` fail-stop invariant (H-1); and "own clock advancement uses the sanctioned HistoricalReplay method" is true only mechanically — the method itself is not guarded for failed/paused/stopped state.

---

## 8. Assessment of the six new regression tests

| Test | Line | Assessment |
|------|------|------------|
| `test_owned_clock_advancement_via_build_market_data_engine` | 582 | Strong: real owned clock, real teardown, sync invariant; fails on parent |
| `test_owned_clock_not_advanced_via_public_set` | 603 | Strong: proves public `set()` is not used (it would raise even for the same instant); state unchanged |
| `test_owned_clock_rejected_ticks_do_not_advance` | 630 | Strong: before-start/after-end rejected; clock and `replay_time` unchanged |
| `test_owned_clock_multiple_sequential_accepted_ticks` | 656 | Adequate: sequential advancement and sync |
| `test_owned_clock_now_changed_but_replay_time_unchanged_would_fail` | 679 | Redundant (INFORMATIONAL-2); same assertion as 582 |
| `test_standalone_clock_advancement_via_build_market_data_engine` | 702 | Strong: standalone compatibility, backwards and beyond-horizon rejection |

Missing coverage: failed/paused/stopped replay + build (H-1); wider/earlier caller window vs owner horizon (M-2); replay reuse after build (M-1); non-`HistoricalReplay` owner (L-1).

---

## 9. Limitations of this review

- GitHub Actions was not executed; CI-equivalent commands were run locally on Python 3.9.6 and 3.14.9.
- The system shell exposes Python 3.9.6; Python 3.14.9 was taken from the existing uv-managed installation and given pytest 8.4.2 in a temporary venv (`/tmp/apex314venv`). Results matched.
- Arbitrary in-process code execution (`object.__setattr__`, `ctypes`, monkey-patching) remains outside the supported threat model, as documented in `clock.py`/`engine.py`. The fail-stop bypass in H-1 does **not** require such techniques; it is reachable through the public API, which is why it is in scope.
- No implementation file, commit, push, merge, or deployment was performed. The only write to the reviewed worktree was the mutation gate's report regeneration, which I reverted; the tree is clean at `f20339b`.

---

## 10. Verdict

**PASS WITH CONDITIONS**

The owned `ReplayClock` crash is correctly fixed for normal operation: the clock advances through the owner, `replay_time` stays synchronized, rejected ticks do not advance it, standalone clocks are unchanged, and all six validation gates (923 tests, 44 F3-R4 tests, 21/21 mutations, 86-module static audit, compilation, 134 evidence-interface tests, 15 protected hashes) reproduce exactly on both Python 3.9.6 and 3.14.9.

Acceptance is withheld pending the following conditions:

1. **Blocking (H-1):** `_set_clock_time` (and/or the orchestrator branch) must fail closed for terminally failed, paused, and stopped replays. Add regression tests that assert the clock does not move and an error is raised.
2. **Required before G1 (M-1, M-2):** reconcile the caller `start`/`end` with the owner's immutable horizon before any ingestion (no partial mutation, no silent out-of-horizon ingestion), and either enforce a fresh replay or synchronize `index`/`results`/`rejections`/`progress` with the advanced clock. Document the contract.
3. **Non-blocking hardening (L-1, L-2):** replace `clock._owner`/`_set_clock_time` coupling with a public capability (or an `isinstance` check with a clear error), update the docstring, and add mutation probes for the new branch.

No G1 acceptance, Phase 2.3 authorization, push, merge, or deployment is granted by this review. SHADOW_SIM only.

---

## 11. Operational restrictions compliance

| Restriction | Status |
|-------------|--------|
| No implementation modification | ✅ None |
| No commit / push / merge | ✅ None |
| No deployment / VPS / broker / live execution | ✅ None |
| No G1 acceptance declaration | ✅ Not declared |
| No Phase 2.3 authorization | ✅ Not authorized |
| Reviewed worktree left clean | ✅ `f20339b`, no changes |
