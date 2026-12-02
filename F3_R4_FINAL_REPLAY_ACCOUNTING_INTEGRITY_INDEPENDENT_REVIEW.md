# APEX-1M — F3-R4 Final Replay Accounting Integrity: Independent Acceptance Review

**Review type:** Independent acceptance review (reproduction-based; implementation report not trusted on its own)
**Target branch:** `remediation/f3-r4-final-replay-accounting` (local only — no remote ref exists)
**Base commit:** `a235e7afa9645eec61612c9df135a41235502873`
**Implementation commit:** `23b06ed834f6618a3228c05e712355b2299b702f`
**Branch tip:** identical to the implementation commit (`git rev-parse remediation/f3-r4-final-replay-accounting` → `23b06ed…`)
**Reports under review:** `APEX-1M-Foundation-Remediated-v0.3.0/F3_R4_FINAL_REPLAY_ACCOUNTING_INTEGRITY_REPORT.md`, `APEX-1M-Foundation-Remediated-v0.3.0/F3_R4_CONTROLLER_ACCOUNTING_AND_MUTATION_REMEDIATION_REPORT.md`
**Mode:** SHADOW_SIM only. No broker/MT5/XM, no VPS, no Magic 1001, no deployment, no push, no merge. G1 remains unaccepted; Phase 2.3 remains unauthorized.
**Review date:** 2026-12-02

---

## 1. Verdict

# **FAIL**

The three targeted defects (MEDIUM-2 results accounting, MEDIUM-3 clock ordering, MEDIUM-4 partial-failure terminality) **are genuinely fixed on their ordinary paths** — I reproduced every claimed behaviour for exact, missing, extra, reordered, duplicate, empty and engine-rejected streams, and the mutation gate, suite counts and protected-hash gate all reproduce exactly.

The FAIL is driven by defects in the **failure-path accounting and the evidence package**, not by the happy path:

1. **A terminally failed build can report a successfully completed replay.** After the whole record sequence is consumed, a failure in the builder's end-of-build candle completion sets `_failed=True` while `progress["complete"]` remains `True` (`processed 3/3`), and `progress` exposes no failure field at all. This directly falsifies the acceptance criteria "completion cannot become true after partial failure" and "no failed operation is represented as a successful completed replay" (reproduced, §3 F-1).
2. **The `results → index` window has no catch-all**, unlike the owner's own `_process_one()`. An exception there leaves `len(results) = index + 1` with **no terminal state**, and a fresh engine resumes the partially-applied replay and reaches `complete=True` (reproduced with fault injection, §3 F-2). This is the exact question the review was asked to resolve.
3. **The evidence package misattributes the implementation commit.** The final report names `e940cb0` as "the correct implementation commit" and attributes `_advance_replay_consumption` to it; that commit contains **zero** occurrences of the function, and `23b06ed` is never named anywhere in the report (§3 F-6). It also leaves a literal `<FULL_SUITE_RESULT>` placeholder in the companion report and contradicts itself on the new-test count (§3 F-7).

Condition list to clear the FAIL is in §12. Nothing in this review was changed in the repository; the only file added is this review.

---

## 2. Method and environment

The review target is **not** checked out in the primary working tree (which is on `fix/int001-r8-rejection-provenance`, with one unrelated modified pipeline test and several untracked review documents). To avoid contaminating either tree, I created my own detached worktree of the exact commit:

```
git worktree add --detach /tmp/apex-acceptance 23b06ed
git -C /tmp/apex-acceptance status --porcelain   # empty (clean)
```

All measurements below were taken from `/tmp/apex-acceptance/APEX-1M-Foundation-Remediated-v0.3.0/`. Independent probes were run as standalone scripts against that tree (kept outside the repository; not committed).

- Python: `Python 3.9.6` (system `/Applications/Xcode.app/Contents/Developer/usr/bin/python3`)
- pytest: `pytest 8.4.2`
- `git version` provenance verified from Git objects, not report text.

Reproduction scripts used for the fault matrix are reproduced inline (§3) so the findings are re-runnable.

---

## 3. Findings

### F-1 (MEDIUM, blocking) — A terminal-failed build reports `complete=True`

**Where:** `app/pipeline/orchestrator.py:327-336` (end-of-build completion, `_terminal` at line 334); `app/market_data/engine.py:950-969` (`_terminal`); `app/market_data/engine.py:1018-1027` (`progress`, `complete = index == len(records)`, no failure field).

**What happens:** the builder's final `engine.complete_replay_candles(completion_time)` is wrapped and promotes failure to the owner's terminal state:

```python
    try:
        engine.complete_replay_candles(completion_time)
    except Exception as exc:
        if owner is not None and not getattr(owner, "_failed", False):
            owner._terminal(owner.index, None, "CANDLE_COMPLETION_EXCEPTION", exc)
        raise
```

By this point every record has been consumed, so `owner.index == len(owner.records)`. `_terminal` sets `_failed = True` and appends `(False, reason)` to `results`, but `progress["complete"]` is computed purely as `index == total`. The result is a replay that is **simultaneously terminally failed and "complete"**.

**Reproduction** (3 records, fail the 4th `complete_replay_candles` call — the end-of-build call):

```python
orig = MarketDataEngine.complete_replay_candles; n = [0]
def fail(self, now):
    n[0] += 1
    if n[0] == 4: raise RuntimeError("final candle boom")
    return orig(self, now)
with mock.patch.object(MarketDataEngine, "complete_replay_candles", fail):
    build_market_data_engine(cfg, provider(ts), clock, start=T, end=END)
```

**Observed:**

```json
{"error": "final candle boom",
 "failed": true,
 "progress": {"processed": 3, "total": 3, "complete": true,
              "virtual_time": "2026-03-01 12:00:02+00:00",
              "rejected": 1, "reordered": 0},
 "results": [[true,null],[true,null],[true,null],[false,"CANDLE_COMPLETION_EXCEPTION"]],
 "index": 3,
 "rejections": [{"position": 3, "tick": null,
                 "reason": "CANDLE_COMPLETION_EXCEPTION",
                 "error": "RuntimeError('final candle boom')"}],
 "progress_has_failed_field": false}
```

**Why it matters:** `progress` is the public completion/lifecycle surface. It carries no `failed` key, so a consumer that reconciles replay outcomes from `progress` (as `tests/test_f3_r4_replay_integrity.py` and the pipeline tests do) cannot distinguish this terminal failure from a clean completed replay except by counting `rejected`, and `_failed` is private state. This is precisely the condition the acceptance criteria forbid ("no failed operation is represented as a successful completed replay").

**Note:** this is a *new* contradiction introduced by the MEDIUM-4 fix. Before `23b06ed` the end-of-build completion failure never set `_failed` (the original bug); the fix added `_terminal` but did not adjust the completion predicate or expose the failure.

**Minimal remediation:** make completion failure-aware, e.g. `"complete": self.index == total and not getattr(self, "_failed", False)`, and/or add `"failed": getattr(self, "_failed", False)` plus `"failure_reason"` to `progress`. Because `engine.py` is hash-protected, the equivalent can be achieved in `orchestrator.py` only by not consuming-to-complete before a fallible final completion, which is not possible without the owner change — so this finding requires either the protected-file review path or an explicit, documented contract that `complete` means "records consumed" and that `_failed` must be checked. Either way the report must not claim the stronger property.

---

### F-2 (MEDIUM, blocking) — No catch-all between `results.append` and `index += 1`: non-terminal, resumable, inconsistent state

**Where:** `app/pipeline/orchestrator.py:179-188`:

```python
180    try:
181        engine.complete_replay_candles(owner.replay_clock.now())
182    except Exception as exc:
183        owner._terminal(ordinal, tick, "CANDLE_COMPLETION_EXCEPTION", exc)
184        raise
185    owner.results.append(result)                                  # 184
186    owner._seen_full[(tick.source, tick.symbol)].add(...)          # 185
187    # Index advancement is the final state mutation
188    owner.index += 1                                              # 188
```

The owner's own transition (`engine.py:937-944`) wraps exactly this window in a catch-all that promotes *any* unexpected fault to `_terminal(..., "RESULT_RECORDING_EXCEPTION", ...)`:

```python
    except Exception as exc:
        if not getattr(self, "_failed", False):
            self._terminal(ordinal, tick, "RESULT_RECORDING_EXCEPTION", exc)
        raise
```

`_advance_replay_consumption` has no equivalent. Any exception after the result is recorded and before the index advances leaves `len(results) = index + 1` with `_failed == False`, so the replay is **not terminal and can be resumed with a fresh engine**.

**Reproduction** (lines 184→188 window; `_seen_full` replaced by an accessor that fails on the second stream lookup — the exact position after `results.append`):

```python
class BoomMap:
    calls = 0
    def __getitem__(self, k):
        BoomMap.calls += 1
        if BoomMap.calls >= 2: raise RuntimeError("seen_full boom")
        return set()
replay._seen_full = BoomMap()
build_market_data_engine(cfg, provider(ts), clock, start=T, end=END)   # raises
```

**Observed:**

```json
{"error": "seen_full boom", "index": 1,
 "results": [[true,null],[true,null]], "len_results": 2, "len_eq_index": false,
 "failed": false, "complete": false,
 "clock": "2026-03-01 12:00:01+00:00",
 "resume": "STEP ALLOWED",
 "after_resume": {"index": 2, "complete": false,
                  "results": [[true,null],[true,null],[true,null]]}}
```

A related, simpler variant — the result list itself failing on `append` — shows the same non-terminal outcome and a fresh engine subsequently driving the replay to `complete=True`:

```json
{"error": "result accounting boom", "index": 1, "results": [[true,null]],
 "failed": false, "complete": false,
 "resume": "STEPS OK",
 "after_resume": {"index": 3, "complete": true,
                  "results": [[true,null],[true,null],[true,null]]}}
```

**Direct answer to the review question:** yes — an exception after result accounting but before index advancement can leave `len(results) != index`, and in this window the replay does **not** become terminally failed, so a fresh engine *can* resume it and manufacture `complete=True`. The trigger requires in-process replacement of owner state (`results`/`_seen_full`), which the codebase documents as outside its trust boundary, so I rate this defense-in-depth rather than an exploitable path — but the asymmetry is real: the older owner path is hardened against it and the newer orchestration path is not.

**Minimal remediation:** wrap lines 184-188 in `try/except` and call `owner._terminal(ordinal, tick, "RESULT_RECORDING_EXCEPTION", exc)` before re-raising, mirroring `engine.py:937-944`.

---

### F-3 (LOW) — Terminal-state result accounting convention is undocumented and contradicts the stated invariant

**Where:** `app/market_data/engine.py:957-969` (`_terminal` appends `(False, reason)` to `results` without advancing `index`); report claim at `F3_R4_FINAL_REPLAY_ACCOUNTING_INTEGRITY_REPORT.md:101`.

Every failure therefore ends with `len(results) == index + 1`, not `== index`:

| Scenario | `index` | `len(results)` | terminal |
|---|---|---|---|
| failure during ingestion (record 2 of 3) | 1 | 2 | yes |
| failure during per-record candle completion | 1 | 2 | yes |
| failure during result accounting | 1 | 1 | **no** |
| end-of-build failure after full consumption | 3 | 4 | yes |
| clean full consumption | 3 | 3 | no |

The report's invariant is scoped "for every non-terminal state", which is literally true, but §5/§8 describe `results` as positionally bound to consumed records, and a consumer asserting `len(results) == index` (the natural reading, and the assertion the report itself highlights) gets a false mismatch after any failure. The one synthetic failure result sits *at* position `index`, i.e. outside the committed prefix, with no marker distinguishing it from a per-record outcome.

**Remediation:** state the convention explicitly ("`len(results) == index` while healthy; `len(results) == index + 1` after terminal failure, where the final entry is the failure outcome"), or record the failure only in `rejections` and keep `results` strictly per-consumed-record.

---

### F-4 (LOW) — A non-`MarketTick` replay record silently and permanently stalls the builder

**Where:** `app/pipeline/orchestrator.py:152-162` (requires `isinstance(next_record, MarketTick)`, otherwise `return None`) vs `app/market_data/engine.py:871-883` (owner path records `(False, "INVALID_TICK")` and advances).

`HistoricalReplay` deliberately accepts non-tick records at construction and its own `step()` accounts them. The builder-path helper instead treats such a record as "not the next record", returns `None`, drops the remaining provider ticks and leaves the replay permanently incomplete with **no rejection, no failure, no diagnostic**.

**Reproduction** — records `(t1, "INVALID_RECORD", t3)`, provider `(t1, t2, t3)`:

```json
{"builder_index": 1, "builder_results": [[true,null]], "builder_complete": false,
 "builder_failed": false, "builder_rejections": 0, "builder_accepted": 1,
 "owner_step2": [false, "INVALID_TICK"], "owner_index_after": 2,
 "owner_results": [[true,null],[false,"INVALID_TICK"]]}
```

The two transitions for the same owner state reach different conclusions. Integrity is not compromised (nothing is falsely reported as successful), but the replay can never complete and there is no evidence explaining why.

**Remediation:** branch on non-tick records the way `_process_one` does (record `INVALID_TICK`, append the result, advance the index) or fail closed.

---

### F-5 (LOW) — Divergent in-window provider ticks are dropped with no provenance

**Where:** `app/pipeline/orchestrator.py:155-162` — a non-matching tick returns `None`; the builder (line 304) neither ingests it nor records a rejection.

This is the intended MEDIUM-3 behaviour (a foreign tick must not advance anything), and I confirmed it does not: clock, `replay_time`, `index`, `results`, `_seen_full` and completion are untouched. But unlike the window-boundary rejects (`BEFORE_REPLAY_START` / `AFTER_REPLAY_END`, which call `engine.record_replay_rejection`), a divergence inside the window leaves **no evidence at all**. Observed in the missing/reordered scenarios: `rejections: 0`, `accepted: 1`, `complete: false`, with nothing distinguishing "provider diverged" from "stream ended early".

**Remediation:** record an `UNMATCHED_PROVIDER_TICK` rejection (or a dedicated counter) so provider divergence is auditable; this also lets `progress["rejected"]` reflect divergence rather than only matched-but-rejected records.

---

### F-6 (MEDIUM, blocking) — The implementation report misattributes its own commit

**Where:** `F3_R4_FINAL_REPLAY_ACCOUNTING_INTEGRITY_REPORT.md:19` and `:113`, `:195`.

The report states:

> **Correct implementation commit:** `e940cb0` …; its parent is exactly the stated base `42fdb35`

and its changed-files table attributes the new `_advance_replay_consumption()` transition to that commit. Measured:

```
$ git show e940cb0:APEX-1M-Foundation-Remediated-v0.3.0/app/pipeline/orchestrator.py | grep -c _advance_replay_consumption
0
$ git rev-list --parents -n1 23b06ed
23b06ed… a235e7a…
```

`e940cb0` contains **no** `_advance_replay_consumption`, no results accounting and no terminal-on-failure logic — none of the work the report describes exists in it. The commit that actually implements the reviewed change (`23b06ed`, parent `a235e7a`) is **never named**. The stated ancestry (`42fdb35 → e940cb0`) also does not match the report's own header (`Base commit: a235e7a`).

The §1 text appears to be a leftover from the previous remediation round's provenance correction, republished as if it described this change. Consequence: the evidence package cannot be traced to the code it validates, which is exactly what §1 of the report claims to fix. This is a direct failure of the acceptance item "no stale placeholders or incorrect commit SHAs".

**Remediation:** name `23b06ed` (base `a235e7a`), with the ancestry line `a235e7a → 23b06ed`, and attribute `_advance_replay_consumption` to it.

---

### F-7 (LOW) — Stale placeholder and an internal count contradiction in the evidence package

1. `F3_R4_CONTROLLER_ACCOUNTING_AND_MUTATION_REMEDIATION_REPORT.md:202` still reads:

   ```
   <FULL_SUITE_RESULT>: `952 passed, 1 skipped, exit 0` (…)
   ```

   The literal token `<FULL_SUITE_RESULT>` is present, even though the final report (`:115`, `:197`) claims the "`<FULL_SUITE_RESULT>` placeholder filled". It was prefixed, not substituted.

2. New-test count contradicts itself: `:145` says "69 pre-existing/updated + **11 new**"; `:113`, `:169`, `:195` say "**7 new**". Measured from the diff: **7** test functions added (`git diff a235e7a 23b06ed -- …/tests/test_f3_r4_replay_integrity.py | grep -c '^+def test_'` → `7`, `-def test_` → `0`), 80 collected. So `:145` is wrong.

**Remediation:** remove the placeholder token and correct `:145` to 7 (73 + 7 = 80).

---

### F-8 (LOW, architectural) — The helper centralizes *external* mutation; it does not make `HistoricalReplay` the accounting authority

**Where:** `app/pipeline/orchestrator.py:175-188`.

The helper mutates owner state from outside the class: `owner.rejections.append(...)`, `owner.results.append(...)`, `owner._seen_full[...]`, `owner.index += 1`, plus `owner._terminal(...)`.

Assessment against the review question:

- **Clock authority: genuinely preserved.** All clock movement goes through `owner._set_clock_time()` (`engine.py:789-827`), which enforces `_failed`/`paused`/`stopped`, monotonicity and the horizon end. `replay_time` is written only there, so `clock.now() == replay_time` holds (confirmed in every scenario).
- **Lifecycle authority: preserved.** `_failed` can only be bound by `_terminal` via `object.__setattr__` after construction, and ordinary assignment/deletion is rejected (`engine.py:760-787`).
- **Accounting authority: not preserved.** `results`, `rejections`, `index` and `_seen_full` are written by the pipeline module. `HistoricalReplay` is a passive data holder for these fields on the builder path.

So the helper **centralizes external mutations**; it does not relocate authority. The cost is already visible: there are now two transition implementations for one owner (`_process_one` and `_advance_replay_consumption`) that have **diverged** in three ways — terminal result accounting (F-2/F-3), `INVALID_TICK` handling (F-4), and the missing catch-all (F-2). Any future hardening must be applied twice, and only one copy is hash-protected.

The decision not to modify hash-protected `engine.py` is understandable and correctly disclosed, and the byte-identity gate does hold (15 passed). But the chosen mitigation buys gate compliance with duplicated semantics; F-1 cannot be fixed at all inside the current constraint, because `complete` is computed in `engine.py`.

**Recommendation for the remediation owner:** either (a) accept a protected-file change to expose `HistoricalReplay.consume_record(engine, tick)` and `progress["failed"]` with a documented hash-bump review, or (b) refactor `_process_one` to call the same primitive so one implementation exists, while keeping the owner as the writer.

---

## 4. Stage-by-stage failure reproduction matrix

Every stage named in the review brief was exercised independently. "Consistent" means `len(results) == index`, `_seen_full` matches the committed prefix, `complete` reflects reality, and the replay is either healthy or terminal (never both).

| # | Failure point | Injected fault | index | len(results) | `_failed` | `complete` | Consistent? |
|---|---|---|---|---|---|---|---|
| E | before ingestion | `_set_clock_time` raises | 0 | 0 | False | False | **yes** (nothing mutated, retryable) |
| B | during ingestion | `ingest_replay_tick` raises on #2 | 1 | 2 | True | False | yes under the terminal convention (F-3) |
| C | after ingestion, during per-record candle completion | `complete_replay_candles` raises on #2 | 1 | 2 | True | False | yes under the terminal convention (F-3) |
| F | during result accounting | `results.append` raises on #2 | 1 | 1 | **False** | False | **no** (F-2) |
| G | before `_seen_full` update / before index advancement | stream lookup raises after `results.append` | 1 | 2 | **False** | False | **no** (F-2) |
| D | end-of-build candle completion after full consumption | 4th completion raises | 3 | 4 | True | **True** | **no** (F-1) |

Evidence of terminality and reason preservation (B):

```json
{"index": 1, "results": [[true,null],[false,"ENGINE_EXCEPTION"]], "failed": true,
 "complete": false, "clock": "2026-03-01 12:00:01+00:00",
 "rejections": 1,
 "step_after": "replay is in terminal failed state; no further advancement permitted",
 "build_after": "replay is in terminal failed state; no record may be consumed"}
```

- **Fail-stop is not rollback** — confirmed, and correctly disclosed by the report: the clock is advanced to the failing record's time, the engine has ingested the failing tick, and partial state survives. The owner's failure record (`rejections[-1]` with `position`, `reason`, `error`) makes the failing record identifiable, and `index` identifies the last committed record.
- **Fresh-engine resumption is blocked** in B/C: `step`, `advance` and `build_market_data_engine` all raise "terminal failed state". Not blocked in F/G/D (F-2, F-1).

---

## 5. Results accounting

| Property | Result | Evidence |
|---|---|---|
| One result per successfully consumed record | **PASS** | 3 records → `[(True,None)]×3`, `index=3` |
| Rejected records accurate | **PASS** | `SYMBOL_NOT_ENABLED` → `[(False,"SYMBOL_NOT_ENABLED")]`, `index=1`, `complete=True`, engine `global_rejections` matches |
| Duplicates honest | **PASS** | duplicate record → `[(True,None),(False,"DUPLICATE_TICK")]`, `index=2`, `rejections=1` |
| Unmatched records create no false results | **PASS** | missing/reordered/all-foreign → `results` unchanged, `index` unchanged, `rejections=0` |
| Failed records not shown as success | **PASS** for B/C/D `results` entries (`(False, reason)`) — but see F-1 for the completion flag |
| `len(results)`/`index`/`_seen_full`/`complete` consistent | **FAIL** | F-1 (`complete=True` with `_failed=True`), F-2 (`len=index+1`, non-terminal), F-3 (terminal convention) |

`_seen_full` matched `index` in every healthy run (3/3, 2/2, 1/1) and correctly excluded the failing record in terminal runs.

---

## 6. Clock and record consistency

Reproduced independently; **PASS** on the targeted property.

| Stream | `clock.now()` | `replay_time` | index | complete |
|---|---|---|---|---|
| exact 3-record stream | last consumed record | equal to clock | 3 | True |
| missing middle record (`t1,t3`) | `t1` | equal | 1 | False |
| extra tick after completion | `t2` (extra at `t3` ignored) | equal | 2 | True |
| reordered (`t2,t1`) | `T` (only `t1` consumed) | equal | 1 | False |
| duplicate record | `T` | equal | 2 | True |
| engine-rejected record | `T` | equal | 1 | True |
| empty stream | unchanged `T` | equal | 0 | False |

Clock and `replay_time` were equal in every observed state, and no unmatched, foreign, reordered, duplicate or rejected provider tick advanced the clock. `index` never exceeded `len(records)`.

---

## 7. Owner authority

See F-8. Summary: clock and lifecycle authority are genuinely held by `HistoricalReplay`; record-accounting authority is not — it is performed externally by `_advance_replay_consumption`. The architecture is *safe enough* for the happy path and fail-stop paths, but not maintainable as-is: the duplicated transition already diverges from `_process_one` in three behaviours, and F-1 is unfixable inside the hash constraint.

The decision not to modify `engine.py` is legitimate (protected byte-identity gate, 15 passed) and honestly disclosed in report §3, but it should be recorded as a **temporary constraint with a follow-up**, not as an architectural endpoint.

---

## 8. Mutation gate

**Command:** `python3 tools/f3_r4_mutation_gate.py`
**Result:** `Detected 31/32 targeted mutations`; **31 KILLED / 1 SURVIVED / 0 INVALID**; **exit code 1** (expected non-zero because a survivor exists). Reproduces the claim exactly.

- **Survivor:** `R4_MUT_FAILED_GUARD` (`exit 0`). The probe disables `_process_one`'s `_failed` guard (`if False and getattr(self,"_failed",False):`, gate line 111-114) and its detector still passes. This is **genuine defense-in-depth**: `_failed` is additionally enforced by `step()` (`engine.py:973-976`), `advance()` (`:983-986`) and `_set_clock_time()` (`:808-811`). Removing one guard leaves every advancement path blocked. Correctly reported as SURVIVED; correctly **not** reclassified as KILLED.
- **New probes:** `R4_MUT_RESULTS_ACCOUNTING`, `R4_MUT_CLOCK_ORDER` and `R4_MUT_TERMINAL_ON_FAILURE` all KILLED, each against a detector that fails for the right reason (mutation output shows the expected assertion).
- **INVALID handling:** the gate validates the mutation target exists and occurs exactly once, runs a baseline detector first, **compiles** the mutated source before behavioural evaluation (`:231`, so a syntax error is INVALID, never KILLED), and classifies `INVALID_MUTATION` in four places.
- **JSON validation:** the report is re-parsed with `json.load` (`:281`) before exit; `sys.exit(0 if output["all_detected"] else 1)` (`:284`). Committed report parses as valid JSON: `mutation_count 32`, `detected_count 31`, `all_detected false`, classifications `{KILLED: 31, SURVIVED: 1}`.
- **Independent regeneration:** I re-ran the gate and compared its output to the committed `reports/f3_r4_mutation_report.json`. Probe names, commands and classifications are **identical** for all 32 probes; the only differences are pytest timings and object memory addresses. The committed artefact is therefore reproducible, not hand-edited.
- The gate mutates a throw-away copy (`clone_tree` → `tempfile.TemporaryDirectory`), not the working tree.

**Coverage observation:** the gate contains no probe for the F-1 (`complete` on a terminal failure) or F-2 (missing catch-all) behaviours. Adding one would have caught F-1: a probe that removes `owner._terminal` from the end-of-build handler currently has no detector asserting `_failed` after a final-completion failure, and no test asserts `progress["complete"] is False` on a failed build.

---

## 9. Validation reproduction

All commands from `/tmp/apex-acceptance/APEX-1M-Foundation-Remediated-v0.3.0/`, Python 3.9.6, pytest 8.4.2.

| Gate | Command | Observed | Exit | Report claim | Match |
|---|---|---|---|---|---|
| Full suite | `python3 -m pytest -q tests` | **959 passed, 1 skipped** (106.31s) | 0 | 959/1 | ✅ |
| F3-R1 | `python3 -m pytest -q tests/test_f3_r1_replay_horizon.py` | 22 passed | 0 | 22 | ✅ |
| F3-R2 | `python3 -m pytest -q tests/test_f3_r2_replay_integrity.py` | 20 passed | 0 | 20 | ✅ |
| F3-R3 | `python3 -m pytest -q tests/test_f3_r3_replay_security.py` | 33 passed | 0 | 33 | ✅ |
| F3-R4 | `python3 -m pytest -q tests/test_f3_r4_replay_integrity.py` | 80 passed (80 collected) | 0 | 80 | ✅ |
| Pipeline | `python3 -m pytest -q tests/pipeline` | 63 passed, 1 skipped (100.95s) | 0 | 63/1 | ✅ |
| Mutation gate | `python3 tools/f3_r4_mutation_gate.py` | 31 KILLED / 1 SURVIVED / 0 INVALID | 1 | 31/1/0, exit 1 | ✅ |
| Mutation JSON | `json.load(reports/f3_r4_mutation_report.json)` | valid; 32 probes | 0 | valid | ✅ |
| Static audit | `python3 tools/static_audit.py` | `PASS (86 app modules parsed; offline boundary and migration call graph clean)` | 0 | 86 modules | ✅ |
| Compilation | `python3 -m compileall -q app tests tools` | no output | 0 | exit 0 | ✅ |
| Protected hashes | `python3 -m pytest -q tests/strategy/test_safety_boundaries.py::test_protected_files_are_byte_identical tests/simulation/test_simulation_offline.py::test_protected_files_are_byte_identical` | 15 passed | 0 | 15 passed (14 unique) | ✅ |
| Evidence interface | `cd design/evidence-interface-v1.0.1 && python3 -m pytest -q tests` | 134 passed | 0 | 134 | ✅ |

The 1 skip is the pre-existing pipeline skip; it is unchanged by this commit.

**Test-count claim:** 7 test functions were added (diff shows `+def test_` = 7, `-def test_` = 0), taking the file from 73 to 80. The report's §6 "11 new" (line 145) is wrong; §5/§8 "7 new" is right (F-7).

---

## 10. Provenance, scope and protected-file compliance

| Check | Result |
|---|---|
| `23b06ed` parent | `a235e7a` (direct) — `git rev-list --parents -n1 23b06ed` |
| `a235e7a` parent | `e940cb0` |
| Branch ref | `remediation/f3-r4-final-replay-accounting` = `23b06ed834f…` |
| Remote ref | **none** (local only, as claimed) |
| Target worktree status | clean — `git -C ~/.hermes/cache/scratch/f3-r4-final/APEX-1M-Foundation-Remediated-v0.3.0 status --porcelain` empty |
| My review worktree | clean before and after (probes kept outside the repo) |
| Files changed vs base | 6: `app/pipeline/orchestrator.py`, `tests/test_f3_r4_replay_integrity.py`, `tools/f3_r4_mutation_gate.py`, `reports/f3_r4_mutation_report.json`, `F3_R4_FINAL_…REPORT.md`, `F3_R4_CONTROLLER_…REPORT.md` (+674 / −116) |
| `app/market_data/engine.py`, `app/market_data/clock.py` | untouched (byte-identity gate 15 passed) |
| Broker / MT5 / XM / VPS / Magic 1001 | no code paths touched; the only matches are SHADOW_SIM disclaimers in the reports |
| SHADOW_SIM restrictions | intact; unchanged by this commit |
| Report content | **two defects** (F-6 commit misattribution, F-7 stale placeholder + count) |

The implementation diff contains no production caller of `build_market_data_engine()` — confirmed: `app/` only re-exports it in `app/pipeline/__init__.py`; all callers are tests.

---

## 11. Limitations of this review

1. **No external execution.** Everything was run in a detached worktree on the local machine; no GitHub Actions, no broker, no VPS. SHADOW_SIM only.
2. **Fault injection is in-process** (`unittest.mock`, owner-state replacement). This is how the implementation's own failure stage is exercised, and `engine.py`/`clock.py` explicitly document in-process tampering as outside the supported threat model. F-2's *trigger* therefore requires state replacement; F-1's trigger does not (it uses ordinary `mock.patch` of a fallible engine call, but that call is itself mocked rather than naturally failing).
3. **F-1 was not reproduced with a naturally failing `complete_replay_candles`.** I produced the failure by patching the engine method (the same technique the implementation's own tests use). I did not construct a real market-data/validation state that makes the final completion raise organically. The code path and the ordering are unambiguous, but the natural trigger was not demonstrated.
4. **No dashboards/consumers exist** to observe the practical impact of F-1; the assessment that `progress["complete"]` is "the public surface" is based on its use in tests and its public `@property` status, not on a production consumer (there are none in-repo).
5. **Mutation-gate survivor** was verified by reasoning about the redundant guards plus the gate's own exit-0 outcome, not by a separate hand-written mutant.
6. Windows/macOS path differences, Python 3.14 parity, and CI environment parity were not re-measured; only the system Python 3.9.6 used by the implementation report.

---

## 12. Conditions to clear the FAIL

1. **F-1:** make `complete` failure-aware (and/or expose `failed`/`failure_reason` in `progress`) so a terminal-failed replay can never report `complete=True`; add a regression test that fails the end-of-build completion after full consumption and asserts `progress["complete"] is False`.
2. **F-2:** add the `RESULT_RECORDING_EXCEPTION` catch-all around `results.append` → `index += 1` in `_advance_replay_consumption`, mirroring `engine.py:937-944`; add a regression test for that window.
3. **F-6:** correct the implementation-commit provenance in the final report to `23b06ed` (base `a235e7a`) and attribute `_advance_replay_consumption` to it.
4. **F-7:** remove the literal `<FULL_SUITE_RESULT>` token and correct the new-test count to 7.
5. **F-3/F-4/F-5** (recommended, not blocking): document the terminal `results` convention; align non-tick record handling with `_process_one`; record unmatched in-window ticks as rejections.
6. **F-8** (recommended): either extend the mutation gate with detectors for F-1/F-2 and record the duplicated-transition risk, or commit to a single owner-side primitive for record consumption in a future protected-file review.

With items 1–4 addressed and independently re-verified, this change would meet its stated acceptance criteria; as committed, it does not.

---

*This review was performed against `23b06ed` only. No implementation file, commit, branch, remote, or deployment was modified. The only repository change is the addition of this document.*
