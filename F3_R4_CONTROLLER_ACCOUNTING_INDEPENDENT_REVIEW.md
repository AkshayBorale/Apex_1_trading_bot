# APEX-1M — Independent Review: F3-R4 Controller Accounting and Mutation Evidence Remediation

**Review type:** Independent verification (no trust in the author's PASS declaration; all claims reproduced from source and executed code)
**Repository:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
**Branch reviewed:** `remediation/f3-r4-controller-accounting`
**Base:** `42fdb35` (tip of `remediation/f3-r4-owned-clock-lifecycle`)
**Implementation commit:** `e940cb0` — `fix(f3-r4): verify controller record consumption before advancing index`
**Evidence commit:** `a235e7a` — `evidence(f3-r4): controller accounting and mutation remediation report`
**Mode:** SHADOW_SIM only. No broker, MT5/XM, VPS, order submission, or Magic 1001 change was reviewed as approved. G1 remains unaccepted; Phase 2.3 remains unauthorized.

---

## 1. Verdict

**PASS WITH CONDITIONS**

The specific MEDIUM-1 defect from the previous review — blind `owner.index` advancement causing silent record skipping, index overrun past `len(records)`, and false completion — is genuinely fixed, verified by direct measurement rather than by reading the author's report. HIGH-1 (lifecycle guards), MEDIUM-2 (window validation before mutation), and LOW-1 (owner validation) remain intact. The mutation gate is now trustworthy in the specific ways the previous review demanded: `R4_MUT_MANDATORY_START` compiles, compile validation runs before behavioral evaluation, invalid mutants are classified `INVALID_MUTATION`, the report JSON parses, and the gate exits non-zero.

The conditions are that the *controller accountability* the commit set out to establish is still incomplete in three measurable ways (empty `results` for builder-consumed records, clock/replay-time divergence on non-matching ticks, and no owner-level terminal state after a mid-build failure that allows a later `complete=True` with records never ingested), and the committed evidence document contains two factual defects (§1 names the wrong implementation commit; §8 retains an unfilled placeholder). These are evidence-integrity and lifecycle-accounting defects inside SHADOW_SIM, not execution bypasses.

---

## 2. Provenance

Verified with Git, not from the report text.

```
$ git rev-list --parents -n 3 remediation/f3-r4-controller-accounting
a235e7afa9645eec61612c9df135a41235502873 e940cb0c1df1033d5377e2826ba28dd6f48c1e6f
e940cb0c1df1033d5377e2826ba28dd6f48c1e6f 42fdb35b8d4854434f9754113a5eef8162025734
42fdb35b8d4854434f9754113a5eef8162025734 0bbe598b242d73ec7e54b14f7a57a8b90271bde2
```

- Branch tip: `a235e7afa9645eec61612c9df135a41235502873`.
- Implementation parent is **exactly** the stated base `42fdb35` (no hidden intermediate commits).
- Ancestry `f20339b → 0bbe598 → 42fdb35 → e940cb0 → a235e7a` confirmed with `git merge-base --is-ancestor` for both boundaries.

Both commits were reviewed from detached worktrees to avoid touching the author's working tree:

```
git worktree add --detach /tmp/apex_ca_wt    a235e7a   # reviewed
git worktree add --detach /tmp/apex_ca_base  42fdb35   # baseline
```

Scope of the change (`git diff --name-status 42fdb35 a235e7a`):

| Status | File |
|---|---|
| A | `F3_R4_CONTROLLER_ACCOUNTING_AND_MUTATION_REMEDIATION_REPORT.md` |
| M | `app/pipeline/orchestrator.py` (+35 / −11) |
| M | `reports/f3_r4_mutation_report.json` |
| M | `tests/test_f3_r4_replay_integrity.py` (+313) |
| M | `tools/f3_r4_mutation_gate.py` (+32 / −8) |

No change to `app/market_data/engine.py`, `app/market_data/clock.py`, risk/portfolio/config modules, or any execution path. `git diff 42fdb35 a235e7a | grep -iE "magic|mt5|broker|vps|xm_|order_send"` returns only report prose and a removed pytest traceback string — no code.

---

## 3. Implementation reviewed

The only behavioral change is in `build_market_data_engine()` (`app/pipeline/orchestrator.py`):

```python
204                owner._set_clock_time(target)
...
218                if owner.index < len(owner.records):
219                    _, next_record = owner.records[owner.index]
220                    if (
221                        isinstance(next_record, MarketTick)
222                        and engine._fingerprint(next_record) == fingerprint
223                    ):
224                        owner._seen_full[stream].add(fingerprint)
225                        owner.index += 1
```

Reading order matters for the rest of this review:

1. `engine.ingest_replay_tick(tick, ts)` runs first; `ok` gates everything after it.
2. `owner._set_clock_time(target)` runs for **every** accepted tick, before any record-correspondence test.
3. `owner.index` / `owner._seen_full` advance only when the accepted tick's fingerprint equals the fingerprint of `owner.records[owner.index]`.

That ordering is the source of both the fix and the residual divergence documented in §5.

---

## 4. MEDIUM-1 controller accounting — RESOLVED for skip/overrun, PARTIAL for results

### 4.1 What was fixed (confirmed by measurement)

Each scenario was reproduced with an independent script (`/tmp/probe_ca.py`, `/tmp/probe_acc.py`) against the reviewed worktree, not with the author's tests.

| Scenario | Observed state | Judgment |
|---|---|---|
| Exact provider prefix (2 of 3 records) | `index=2/3`, `complete=False`, `results=[]`, `clock=12:00:01`, only the two delivered fingerprints in `_seen_full` | Correct: no over-consumption |
| Provider order differs from record order (`records=[t3]`, provider `[t1,t2,t3]`) | `index=1/1`, `complete=True`, `replay_time=12:00:02`, `_seen_full` contains `t3` only | **Accepted-but-diverged**: clock advanced by `t1`,`t2` (see MEDIUM-3) |
| Reversed full set (`records=[t1,t2]`, provider `[t2,t1]`) | `index=0/2`, `complete=False`, `clock=12:00:01` | No false consumption; controller stalls until its own order arrives |
| Missing record (`records=[t1,t2,t3]`, provider `[t1,t3]`) | `index=1/3`, `t2` and `t3` not in `_seen_full`, `complete=False` | No silent skip |
| Extra record (`records=[t1,t2,t3]`, provider `[t1,t2,extra]`) | `index=2/3`, `complete=False`, extra not in `_seen_full` | No overrun |
| Extra records after full sequence | `index=3/3`, `complete=True`, `accepted=5` ticks, `replay_time = T+4s` while last record is `T+2s` | **Divergence**: completion with a foreign tick and replay_time beyond the record sequence (MEDIUM-3) |
| Duplicate provider record | `index=2/2`, `complete=True`, engine recorded `DUPLICATE_TICK`, `results=[]` | Duplicate detection strict; results gap remains (MEDIUM-2) |
| Multiple builder invocations (same owner) | `index` stays at `2` on the second build; never exceeds `len(records)` | Overrun fixed |
| Subsequent `replay.advance()` after exact-match build | `outcomes == ()`, `index=len(records)`, no `DUPLICATE_TICK` | No false reprocessing |
| Empty provider stream | `index=0`, `_seen_full` empty, `clock` unchanged, `complete=False` | Correct |
| Rejected ticks (before start / after end) | Not ingested, not counted, clock unchanged, `index` unchanged | Correct |
| Symbol not enabled (engine rejects) | `accepted=0`, `index=0` | No consumption of a rejected record |
| Index bound under adversarial extras | `index == len(records)` exactly; never `>` | Overrun eliminated |

**Critical question — can a non-matching provider tick advance the clock or mutate engine state while the controller remains unchanged?** **Yes.** Measured directly:

```
# records = [t1@12:00:00, t2@12:00:01]; provider = [t2, t1]
[P5] index=0/2 complete=False clock=12:00:01 replay_time=12:00:01 accepted=1 candles_m1=1

# records = [t3@12:00:02]; provider = [t1@12:00:00, t2@12:00:01, t3]
[P1] index=1/1 complete=True clock=12:00:02 replay_time=12:00:02 accepted=3 candles_m1=1
```

In P5 the controller has consumed nothing (`index=0`) while the clock and `replay_time` sit at `12:00:01`, advanced by a tick the controller never consumed; in P1 the clock was advanced twice by unconsumed ticks before the one matching record was consumed. A non-matching tick is ingested into the engine and moves `clock`/`replay_time`, while `index`, `results` and `_seen_full` do not move. This is deliberate (the code comment and report §2.3 say so), and it is strictly better than blind index advancement — but it *is* temporal divergence and it is unmarked (MEDIUM-3).

**Are records silently skipped or falsely marked consumed?** **No.** `index` advances only on fingerprint equality with `records[index]` and only after `ingest_replay_tick` returned `ok=True`, so every consumed record was ingested, and no record is passed over. `_seen_full` is written at the same instant as `index`, so the two cannot disagree with each other.

### 4.2 What remains — MEDIUM-2: `results` is never populated for builder-consumed records

The builder advances `index` and `_seen_full` but never appends to `owner.results`. After a fully successful build over the complete record sequence:

```
progress = {'processed': 2, 'total': 2, 'complete': True, 'virtual_time': 12:00:01,
            'rejected': 0, 'reordered': 0}
results   = []
_seen_full sizes = {('S','EURUSD'): 2}
```

So the controller reports `processed=2` with zero per-record outcomes. The previous review recorded this exact symptom (`index=2`, `results=[]`) as part of MEDIUM-1; the commit fixed the index half but not the results half, and the new tests assert the gap as expected behavior:

- `tests/test_f3_r4_replay_integrity.py::test_medium1_provider_prefix_of_records` asserts `replay.results == []` after consuming two records.
- `test_medium1_provider_order_diverges_from_records` asserts `replay.results == []` after consuming `t3`.

Consequence: any evidence consumer that reconciles `progress["processed"]` against `len(results)` — or joins a processed record to its ingest outcome — sees a mismatch that is indistinguishable from lost evidence. `index` is now *bound to the record sequence*, but it is not bound to *an outcome record*. Severity MEDIUM (evidence integrity; no execution effect).

A narrower related inconsistency: after a divergent build, `replay.advance()` produces results for records that were already ingested by the builder:

```
advanced outcomes: [(False,'OUT_OF_ORDER_SEQUENCE'), (False,'OUT_OF_ORDER_SEQUENCE'), (False,'DUPLICATE_TICK')]
index=3/3 complete=True accepted=1 tick (of 3 records)
```

`complete=True` here is arithmetically consistent with `index`, but the engine holds only one of the three records, and three rejection results are the artifact of re-presenting ticks the builder already ingested. The controller cannot tell a "clean" completion from this one.

---

## 5. MEDIUM-3: clock and `replay_time` advance without controller consumption

`owner._set_clock_time(target)` is called at line 204, before the correspondence test at lines 218–225. Measured consequences:

1. **Replay time overstates consumed progress.** With `records=[t1@12:00:00, t2@12:00:01]` and provider `[t1, t2, extra@12:00:03]`, the build reports `index=2/2`, `complete=True`, `accepted=3`, and `replay_time=12:00:03` — two seconds beyond the last consumed record, because the foreign `extra` tick advanced the clock. The same divergence appears with reversed order (`index=0` with `replay_time=12:00:01`, P5 above).
2. **The engine holds ticks outside the record sequence.** Same probe: `accepted=3` ticks against `2` records; the extra tick lives in `accepted_ticks`/candles but in no `records` entry and no `results` entry.
3. **No state distinguishes the two advancement reasons.** `progress["virtual_time"]` and `replay_time` look identical whether the clock moved because a record was consumed or because a foreign tick was ingested.

The report documents the design intent ("A tick that does not match is ingested into the engine and advances the clock, but is not counted as consumed") in §2.3 and the tests assert the resulting `replay_time` values, so this is disclosed — but it is disclosed as design, not assessed as an evidence hazard, and no marker or counter (e.g. `unconsumed_ticks`) is exposed to let a consumer detect it. MEDIUM within SHADOW_SIM.

---

## 6. MEDIUM-4: partial build failure is not fail-stop at the owner

Hermes chose fail-stop because engine state cannot be rolled back. I reproduced a failure after the first accepted tick by patching `MarketDataEngine.ingest_replay_tick` to raise on call 2:

```
exception propagated: injected engine failure
after failure: _failed = False | index = 1 | replay_time = 12:00:00
```

Determinations, one by one:

| Question | Answer |
|---|---|
| Does the replay enter a terminal failure state? | **No.** `_failed` stays `False`; `_terminal()` is never called because the builder does not catch the exception. |
| Is subsequent advancement prohibited? | **No.** `replay.advance(fresh_engine, 60)` proceeds normally. |
| Are clock and `replay_time` consistent? | **Yes** with each other, but both retain the partial advancement from the failed build. |
| Does `index` reflect only successfully consumed records? | **Yes.** `index=1` after the first tick. |
| Is partial candle/tick state explicitly identifiable? | **No.** The builder's engine is local and discarded; the owner carries no partial marker (`hasattr` probe finds only `index`; no `_failed`, `partial`, `_built`). |
| Can evidence mistake partial ingestion for a completed replay? | **Yes.** Resuming with a fresh engine yields `index=3/3`, `complete=True`, `accepted=2 of 3` — record 0's ingested state was destroyed with the discarded engine, yet the replay reports complete. |

```
[P3-resume] index=3/3 complete=True clock=12:00:05 accepted=2 candles_m1=1
```

This is the exact failure mode the fail-stop rationale is meant to prevent: `complete=True` on a replay whose engine never saw record 0. It exists in the baseline too (the base commit also leaves `_failed=False`), so it is residual rather than a regression introduced by `e940cb0` — but the task asks explicitly whether the failure state is terminal and auditable, and it is neither. The report's §5.2 delegates the guarantee to callers ("callers must treat failure as leaving partial clock/controller state and discard any references"); because the mutate-in-place object is the *owner* the caller created and reuses, that instruction cannot be honored by discarding the builder's discarded engine. MEDIUM.

---

## 7. Mutation gate — independently reproduced

### 7.1 Classifications

```
$ APEX_MUTATION_REPORT_PATH=/tmp/ca_mut.json python3 tools/f3_r4_mutation_gate.py
...
Detected 28/29 targeted mutations
Report: /tmp/ca_mut.json
MUT_EXIT=1
```

| Classification | Count | Probes |
|---|---|---|
| KILLED | 28 | all except the one below |
| SURVIVED | 1 | `R4_MUT_FAILED_GUARD` |
| INVALID_MUTATION | 0 | — |

`reports/f3_r4_mutation_report.json` at `a235e7a` parses as valid JSON (`all_detected=false`, `detected_count=28`, `mutation_count=29`), and its per-probe classifications are identical to my independent regeneration (`same classifications: True`, empty diff). The prior `"\\n"` newline defect is fixed (gate line 258 writes a real newline) and gate line 261–262 re-parses the report before exit.

The gate's exit code is 1 whenever `all_detected` is false, so the surviving probe correctly produces a failing gate. This is not 29/29 and it is not reported as such.

### 7.2 `R4_MUT_MANDATORY_START` is now syntactically valid

```
old occurs: 1 | new occurs: 0
MANDATORY_START mutated source COMPILES: True
signature line: ['def build_market_data_engine(', '    start: Optional[datetime] = None,',
                 '    end: Optional[datetime] = None,']
```

Both parameters become optional, so the mutant compiles. It is then killed behaviorally for the right reason: omitting `start` reaches `require_utc(None)` → `ValueError`, while the detector expects `TypeError` (report JSON shows `ValueError: timezone-aware timestamp required`). The previous INVALID mutant is now a valid, killed mutant.

### 7.3 Compile validation runs before behavioral evaluation, and INVALID is real

Reviewed `run_probe()` (gate lines 174–233): the mutation is applied, then `compile(target.read_text(...))` at line 212, then `subprocess.run([...pytest...])`. A `SyntaxError` returns `classification="INVALID_MUTATION"` with `exit_code=-1` and never reaches pytest.

I verified classification with two synthetic probes injected through the harness's own `run_probe()` on a throwaway clone (no repository file modified):

```
SYNTH_SYNTAX_ERROR:    classification='INVALID_MUTATION' exit_code=-1 changed_targets=1
   output=mutation causes syntax error: invalid syntax (orchestrator.py, line 85)
SYNTH_MISSING_TARGET:  classification='INVALID_MUTATION' exit_code=-1 changed_targets=0
   output=mutation target not found in source
```

`git status --porcelain` in the reviewed worktree remained empty afterwards. The INVALID bucket is therefore not decorative: a mutant that fails to compile cannot be counted as detected.

### 7.4 `R4_MUT_FAILED_GUARD` is genuinely redundant

I applied the probe's exact mutation (disable `_process_one`'s `_failed` guard) to a clone and exercised every advancement path. All supported paths remain blocked:

| Path | Unmutated | Guard removed |
|---|---|---|
| `step()` | `RuntimeError: terminal failed state` | `RuntimeError: terminal failed state` (step's own guard) |
| `advance()` | `RuntimeError: terminal failed state` | `RuntimeError: terminal failed state` (advance's own guard) |
| `_process_one()` | `RuntimeError: terminal failed state` | `RuntimeError: ... no clock advancement permitted` (from `_set_clock_time`) |
| `_set_clock_time()` | `RuntimeError: no clock advancement permitted` | same |
| `build_market_data_engine()` | `RuntimeError: no clock advancement permitted` | same |
| direct `_process_one()` at end-of-records | `RuntimeError` | returns `None` (only divergence; private path, no state mutation) |
| `step()` at end-of-records | `RuntimeError` | `RuntimeError` |

Clock and `index` stayed at `12:00:00` / `0` in every case, mutated and unmutated. The survivor is true defense-in-depth, not a coverage gap; the author's documentation of it is accurate.

### 7.5 Probe validity

All 29 probes' `old` text occurs exactly once in the reviewed tree, and no probe's replacement text already occurs, so no probe can silently no-op or double-apply.

---

## 8. Reproduced validation (exact commands, exit codes, counts)

Environment: Python **3.9.6** (`python3 -V`), pytest **8.4.2** (`python3 -m pytest --version`), macOS/darwin, worktree `/tmp/apex_ca_wt` at `a235e7a`, `git status --porcelain` empty throughout.

All commands run from `APEX-1M-Foundation-Remediated-v0.3.0/`.

| Gate | Command | Claimed | Reproduced | Exit |
|---|---|---|---|---|
| Full suite | `python3 -m pytest -q tests` | 952 passed, 1 skipped | **952 passed, 1 skipped in 106.31s** | 0 |
| F3-R1 | `python3 -m pytest -q tests/test_f3_r1_replay_horizon.py` | 22 | **22 passed** | 0 |
| F3-R2 | `python3 -m pytest -q tests/test_f3_r2_replay_integrity.py` | 20 | **20 passed** | 0 |
| F3-R3 | `python3 -m pytest -q tests/test_f3_r3_replay_security.py` | 33 | **33 passed** | 0 |
| F3-R4 | `python3 -m pytest -q tests/test_f3_r4_replay_integrity.py` | 73 | **73 passed** | 0 |
| Pipeline | `python3 -m pytest -q tests/pipeline` | 63 passed, 1 skipped | **63 passed, 1 skipped in 100.72s** | 0 |
| Mutation gate | `APEX_MUTATION_REPORT_PATH=/tmp/ca_mut.json python3 tools/f3_r4_mutation_gate.py` | 28/29 killed, exit 1 | **28 KILLED / 1 SURVIVED / 0 INVALID, exit 1** | 1 (expected) |
| Report JSON | `json.load(reports/f3_r4_mutation_report.json)` | valid | **valid; matches regenerated classifications** | 0 |
| Static audit | `python3 tools/static_audit.py` | PASS (86 modules) | **PASS (86 app modules parsed; offline boundary and migration call graph clean)** | 0 |
| Compilation | `python3 -m compileall -q app tests tools` | exit 0 | **exit 0** | 0 |
| Protected hashes | `pytest -q tests/strategy/test_safety_boundaries.py::test_protected_files_are_byte_identical` and `tests/simulation/test_simulation_offline.py::...` | 15 passed | **14 passed + 1 passed = 15** | 0/0 |
| Evidence interface | `cd design/evidence-interface-v1.0.1 && python3 -m pytest -q tests` | 134 passed | **134 passed in 2.76s** | 0 |

Every count in report §8 matches what I measured. The new-test arithmetic also holds: 62 baseline F3-R4 tests + 11 added = 73, and 941 baseline full-suite passes + 11 = 952.

One qualification on the protected-hash row: the "15" is 14 parametrized cases plus 1 simulation case, and both fixtures still contain a **duplicate `app/market_data/clock.py` key** (15 keys, 14 unique paths), so 14 distinct protected files are actually compared, not 15. The count is arithmetically right and unchanged from the previous review, but it overstates distinct coverage by one file (LOW-4). Also note the test count is not a security regression — `engine.py` and `clock.py` hashes are unchanged from the baseline expectations.

---

## 9. API and compatibility

`build_market_data_engine(config, provider, clock, start: datetime, end: datetime, metadata_by_symbol=None)`.

Every in-repository caller was enumerated (`grep -rn "build_market_data_engine" --include="*.py"`):

- `app/pipeline/__init__.py` (export at lines 30 and 54)
- `tests/pipeline/conftest.py:104`
- `tests/pipeline/test_pipeline_execution_mode.py`
- `tests/pipeline/test_pipeline_portfolio.py:243`
- `tests/pipeline/test_pipeline_orchestrator.py`
- `tests/test_f3_r4_replay_integrity.py` (many call sites)

There is **no production caller**. All test callers pass explicit `start`/`end`, the full suite passes, and no caller needed modification — so the mandatory-parameter change is internally compatible. It is a breaking public-API change for any out-of-repository consumer; the report discloses this (§5.4) and the in-repo contract matches behavior.

Documented-contract accuracy: the docstring says the controller "remains the single authority for consuming its own record sequence, so a provider stream that diverges from the replay record sequence never overruns, silently skips, or misreports completion state." Overrun and skip are accurate. "Never misreports completion state" is **not** strictly accurate: §6 shows `complete=True` after a partial-failure resume in which record 0 was never ingested**, and §5 shows `complete=True` with a foreign tick ingested and `replay_time` beyond the last record. Narrow, but the docstring should not claim more than the code enforces.

---

## 10. Security boundaries

| Boundary | Result | Evidence |
|---|---|---|
| Failed replay cannot advance (clock, `replay_time`, index) | **Holds** | `_set_clock_time` guard at `engine.py:808`; builder probe raised `RuntimeError`, `clock=12:00:00`, `index=0` |
| Paused replay cannot advance | **Holds** | Same probe: `replay is paused`, clock and index unchanged |
| Stopped replay cannot advance | **Holds** | Same probe: `replay is stopped`, clock and index unchanged |
| Clock and `replay_time` stay synchronized | **Holds** | Both are written together inside `_set_clock_time`; every probe showed `replay.replay_time == clock.now()` |
| Replay-window validation before mutation | **Holds** | `require_utc`/ordering at `orchestrator.py:139`, owner-horizon reconciliation at 143–158, both before `MarketDataEngine(...)` construction |
| Duplicate detection strict | **Holds** | Engine `DUPLICATE_TICK` for repeated provider tick; `_seen_full` written only on verified match plus successful ingest |
| No bypass via public `clock.set()` | **Holds** | Builder uses `_set_clock_time` for owned clocks and `clock.set` only for standalone |
| SHADOW_SIM / offline boundary | **Holds** | `static_audit.py` PASS (86 modules, offline boundary clean); diff touches no execution module |
| No broker / MT5-XM / VPS / Magic 1001 change | **Holds** | Five-file diff, all pipeline/tests/tools/report; no execution, config, or risk module changed |

---

## 11. Findings

### Resolved (verified, not taken on trust)

- **MEDIUM-1 (skip/overrun/false completion from blind index advancement) — RESOLVED.** `index` bounded by `len(records)`; advanced only on exact next-record fingerprint match after successful ingest; nine adversarial provider shapes reproduced with no skip and no false consumption.
- **`R4_MUT_MANDATORY_START` SyntaxError — RESOLVED.** Mutant compiles; killed behaviorally (`ValueError` vs expected `TypeError`).
- **Missing compile/INVALID classification — RESOLVED.** Compile precedes pytest; synthetic syntax-error mutant classified `INVALID_MUTATION`, exit `-1`, never counted as detected.
- **Corrupt mutation-report JSON — RESOLVED.** Real newline written; committed report parses; classifications reproduce exactly.
- **MEDIUM-2 (window reconciliation before mutation) — RESOLVED** (from prior review, re-verified: validation precedes engine construction).
- **LOW-1 (non-`HistoricalReplay` owner) — RESOLVED** (unchanged; clear `ValueError`).

### Open

**MEDIUM-2 — `results` is never populated for builder-consumed records.**
`index` and `_seen_full` advance while `owner.results` stays `[]`, so `progress["processed"] == total` with zero per-record outcomes (measured: `processed=2`, `results=[]`). Evidence reconciling processed records to results cannot distinguish this from lost evidence. New tests assert `results == []`, encoding the gap. Location: `orchestrator.py:218–225`. Fix direction: append the `(ok, reason)` outcome (and, if applicable, the rejection) to `owner.results` at the same instant `index` advances, or expose an explicit counter for builder-consumed records.

**MEDIUM-3 — temporal divergence on non-matching ticks.**
Clock and `replay_time` advance for every accepted provider tick, including ticks that consume no record (`index=0`, `clock=12:00:01`), and completion can be reported with a foreign tick ingested and `replay_time` beyond the last record. No counter or flag distinguishes "clock advanced by a consumed record" from "clock advanced by a foreign tick". Location: `orchestrator.py:204` vs `218`. Fix direction: advance the clock only for consumed (or explicitly attributable) ticks, or expose the divergence (e.g. count of accepted-but-unconsumed ticks, and forbid `complete` when it is non-zero).

**MEDIUM-4 — no owner-level terminal state on mid-build failure.**
An exception after the first accepted tick leaves `_failed=False`, and a later `replay.advance(fresh_engine, 60)` reports `complete=True` with `accepted=2 of 3` because record 0's engine state died with the discarded engine. Partial ingestion is not identifiable on the owner. Location: `orchestrator.py:178–232` (no `except`/`_terminal` around the ingest loop) plus `engine.py:_terminal`/`_failed`. Fix direction: on any mid-build failure for an owned clock, drive the owner into its terminal failed state (or a distinct `partial_ingestion` state) so resumption and completion are prohibited and auditable. Residual from the baseline, not a regression.

**LOW-1 — evidence document provenance defect.** Report §1 line 8 states "**Implementation commit:** `0bbe598` (parent of baseline…)". `0bbe598` is the *baseline's* parent; the implementation under review is `e940cb0`. This misstates what the evidence describes and would mislead a reader trying to re-run it.

**LOW-2 — unfilled placeholder committed.** Report §8 line 201 still contains `<FULL_SUITE_RESULT> to be filled in upon completion of the background full-suite run.` immediately after a table row asserting `952 passed, 1 skipped`. The measurement is correct; the placeholder is a stale artifact in the committed evidence.

**LOW-3 — docstring overstates completion guarantee.** "never … misreports completion state" is contradicted by the MEDIUM-4 resume path (`complete=True` with record 0 never ingested) and by MEDIUM-3 (`complete=True` with a foreign tick ingested).

**LOW-4 — duplicate protected-hash fixture key (pre-existing, unchanged).** `app/market_data/clock.py` appears twice in each fixture, so 15 keys cover 14 distinct files; the "15 passed" count is 14 parametrized + 1 simulation case.

### Not a finding

- The surviving `R4_MUT_FAILED_GUARD` is correctly characterized as redundant defense-in-depth; verified across `step`, `advance`, `_process_one`, `_set_clock_time`, and the builder. It should continue to be reported as SURVIVED, not converted into a pass.
- `build_market_data_engine` remains a convenience loader with no production callers; the mandatory-parameter change is a documented breaking API change, not an integration break.

---

## 12. Remaining risks

1. A consumer that treats `progress["complete"] == True` as "the record sequence was faithfully ingested" can be wrong in two reachable situations (MEDIUM-3 foreign tick, MEDIUM-4 resume after partial failure). Nothing in `progress` lets the consumer tell.
2. `replay_time` / `virtual_time` is not a faithful index of consumed progress when the provider stream diverges; evidence that labels records by replay time can attribute a record to a time advanced by a different tick.
3. Controller outcomes are absent for build-path consumption, so a downstream audit reconstructing "which records succeeded/failed" cannot be completed from replay state alone.
4. The mutation gate's 28/29 result is correct and honestly reported, but the single survivor means the gate can never go green; a future reader must not "fix" it by deleting the probe or by reclassifying SURVIVED as KILLED.
5. Validation was executed on Python 3.9.6 / pytest 8.4.2 only. The report's Python 3.14.9 claim was not re-run here (that interpreter was not exercised in this review); the commit's behavior did not depend on it.

---

## 13. Conditions

1. **MEDIUM-2:** record a per-record outcome in `owner.results` when the builder consumes a record (or expose an equivalent, documented counter) so `processed` and per-record evidence cannot disagree; then update the tests that currently assert `results == []`.
2. **MEDIUM-3:** either stop advancing the clock for ticks that consume no record, or expose the divergence explicitly and refuse `complete=True` while any accepted tick remains unconsumed. Add a regression test asserting `complete` is not reported for the foreign-tick case.
3. **MEDIUM-4:** on a mid-build failure with an owned clock, drive the owner into terminal/partial state so subsequent `advance()` is prohibited and completion cannot be reported. Add the resume-after-failure regression test (currently absent: `test_medium1_partial_processing_failure_fail_stop` stops at "exception propagated").
4. **LOW-1/LOW-2:** correct §1 to name `e940cb0`, and remove the `<FULL_SUITE_RESULT>` placeholder from the committed report.
5. **LOW-3:** narrow the docstring's completion claim to what the code enforces.
6. **LOW-4:** de-duplicate the protected-hash fixture key so the reported count matches distinct files.

No condition blocks the MEDIUM-1 fix from being accepted as a real improvement; all six are about making the *evidence and lifecycle accounting* match the claim.

---

## 14. Review integrity statement

- No implementation file was modified. The reviewed worktree stayed at `a235e7a` with an empty `git status --porcelain`; every mutation and guard experiment ran in throwaway `/tmp` clones or the gate's own temporary directories.
- No commit, push, merge, or deploy was performed. The root worktree remains on `fix/int001-r8-rejection-provenance` at `7dfc777`, and `remediation/f3-r4-controller-accounting` remains at `a235e7a`.
- The author's PASS claim was not accepted as evidence; every count, classification, and behavioral claim above was reproduced.
- The mutation result is reported as **28 KILLED / 1 SURVIVED / 0 INVALID of 29**, not 29/29.

**Verdict: PASS WITH CONDITIONS.**
