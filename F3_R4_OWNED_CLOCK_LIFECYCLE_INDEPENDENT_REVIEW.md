# APEX-1M — F3-R4 Owned Clock Lifecycle Remediation: Independent Review

**Verdict: PASS WITH CONDITIONS** — HIGH-1 is genuinely closed; MEDIUM-1 is **not** closed (the
new controller accounting silently consumes the wrong replay records and can overrun
`len(records)`), and the LOW-2 mutation gate result is **not reproducible as 28/29** (independent
classification: **27 valid KILLED, 1 INVALID mutation, 1 SURVIVED**). No execution bypass was
found; the impact is replay/evidence-state integrity inside SHADOW_SIM. G1 remains unaccepted and
Phase 2.3 remains unauthorized.

Review date: 2026-12-02. Reviewer: independent re-review (Buffy). Hermes's PASS was not relied on.

---

## 1. Provenance (verified from Git, not from the report)

| Field | Value |
|---|---|
| Repository | `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot` |
| Project root | `APEX-1M-Foundation-Remediated-v0.3.0` |
| Branch | `remediation/f3-r4-owned-clock-lifecycle` |
| Branch tip (reviewed) | `42fdb35b8d4854434f9754113a5eef8162025734` — `evidence(f3-r4): remediation report and mutation gate results` |
| Implementation commit | `0bbe598b242d73ec73e54b14f7a57a8b90271bde2` — `fix(f3-r4): owned replay-clock lifecycle guards and mandatory replay horizon` |
| Base commit | `f20339b4ff6ac05db7ce4281c0f8b42ceddd53ea` — `fix: advance owned ReplayClock through sanctioned owner path in build_market_data_engine` |
| Ancestry | `f20339b → 0bbe598 → 42fdb35` (`git merge-base --is-ancestor` true for both links) |
| Parent of implementation | exactly `f20339b` (single-commit delta, no merge commits) |
| Working tree at review start | root branch `fix/int001-r8-rejection-provenance` with pre-existing unstaged/untracked files; **the F3-R4 branch was not checked out there** |
| Review method | detached worktrees `git worktree add --detach` at `42fdb35` and `f20339b`, under `/tmp` |
| Files changed `f20339b..42fdb35` | 10 (2 app, 5 tests, 1 tool, 1 report, 1 mutation JSON) |
| Mode | SHADOW_SIM only. Nothing pushed, merged, deployed or committed by this review. |

Environment: macOS (darwin), system `python3` = **Python 3.9.6**, **pytest 8.4.2**. Python 3.14.9
was **not** re-run in this review (no 3.14 interpreter was verified present in this session); all
figures below are single-interpreter (3.9.6). This is a limitation, see §11.

---

## 2. Findings summary

| # | Original finding | Independent result | Severity now |
|---|---|---|---|
| 1 | **HIGH-1** lifecycle bypass (`_set_clock_time` unguarded) | **RESOLVED** — guards at the advancement primitive; verified for failed/paused/stopped via build API, direct call, and all alternate paths | none |
| 2 | **MEDIUM-1** controller-state divergence | **NOT RESOLVED** — replaced one divergence with another: positional index accounting consumes the wrong records, silently skips unconsumed events, and can overrun `len(records)`; `results` still not synchronized | **MEDIUM (new regression)** |
| 3 | **MEDIUM-2** replay-window integrity | **RESOLVED for validation/reconciliation** (fail-closed before mutation, verified before engine construction). Residual: a mid-stream engine exception still leaves partial controller mutation; mandatory args are a breaking public-API change | LOW residual |
| 4 | **LOW-1** owner type validation | **RESOLVED** — clear `ValueError`; standalone and legitimate-owner paths unchanged. Residual: still private-attribute coupling, no public capability on `ReplayClock` | LOW residual |
| 5 | **LOW-2** mutation coverage | **PARTIALLY RESOLVED** — all 8 new probes are behaviourally meaningful except one that kills by `SyntaxError` (INVALID, not KILLED); the reported 28/29 is not reproducible; the committed evidence JSON is corrupt | **MEDIUM (evidence integrity)** |
| 6 | Report accuracy (new) | Per-suite test counts in §5 of the remediation report are wrong for 3 of 6 rows | LOW |

---

## 3. HIGH-1 — lifecycle protection: **RESOLVED**

### 3.1 Code under review

`app/market_data/engine.py:789-827` — `HistoricalReplay._set_clock_time()` now begins with
(`:806-819`):

```python
if getattr(self, "_failed", False):
    raise RuntimeError("replay is in terminal failed state; no clock advancement permitted")
if self.paused:
    raise RuntimeError("replay is paused; no clock advancement permitted")
if self.stopped:
    raise RuntimeError("replay is stopped; no clock advancement permitted")
```

before `require_utc`, monotonicity, horizon-end check, `object.__setattr__(clock, "_now", value)`
and `self.replay_time = ...`. All three call sites (`_process_one` `:901`, `advance` `:1002`,
`orchestrator.py:200`) reach the guard.

### 3.2 Reproduced behaviour (independent probe, `42fdb35`)

| Scenario | Observed |
|---|---|
| Terminally failed (`_process_one` engine fault) + `build_market_data_engine()` | `RuntimeError: replay is in terminal failed state; no clock advancement permitted`; clock `T`, `replay_time` `T`, `index 0`, `processed 0` — before **and** after |
| Paused + build | `RuntimeError: replay is paused; no clock advancement permitted`; state byte-identical before/after |
| Stopped + build | `RuntimeError: replay is stopped; no clock advancement permitted`; state byte-identical before/after |
| Direct `replay._set_clock_time(T+1s)` on failed / paused / stopped | `RuntimeError` in all three; `clock.now()` and `replay_time` unchanged |
| Failure produced at `advance()`'s end-of-step candle completion, then build | `RuntimeError`; clock/`replay_time`/`index` unchanged |
| Normal sanctioned advancement (owned clock, 2 accepted ticks) | `accepted=2`, `clock == replay_time == T+1s`, `index 2`, `complete True` — **unchanged, still works** |
| Alternate paths on a paused replay | `clock.set()` → `AttributeError` (owned); `advance()` → `()`; `step()` → `None`; clock unchanged in every case |

No alternative clock-advancement path was found that bypasses the guard: `ReplayClock.set()`
rejects every owned clock (`clock.py:82-90`), `_now`/`_owner`/`_end_time` are slots with
unconditional `__setattr__`/`__delattr__` rejection, and `HistoricalReplay.__setattr__` blocks
`replay_clock`, `_failed`, horizon and freeze attributes.

Regression evidence: the 6 new HIGH-1 tests **all fail on the base commit** (`f20339b`) with the
new test file copied over — confirming they are genuine detectors, not tautologies.

**Conclusion: HIGH-1 is genuinely resolved at the primitive, not merely at the caller.**

---

## 4. MEDIUM-1 — controller-state consistency: **NOT RESOLVED (new state-integrity regression)**

### 4.1 What was implemented

`app/pipeline/orchestrator.py:200-208`:

```python
owner._set_clock_time(target)
stream = (tick.source, tick.symbol)
fingerprint = engine._fingerprint(tick)
owner._seen_full[stream].add(fingerprint)
owner.index += 1
```

`index` is advanced by **one per accepted provider tick**, and the tick is marked seen, without
any check that the ingested tick corresponds to `owner.records[owner.index]`. But
`HistoricalReplay.records` is an independent, constructor-frozen list (filtered by the owner's
horizon/symbols), while `provider.ticks()` is arbitrary. The two streams are never compared.

### 4.2 Rejected-operation bookkeeping is correct

* rejected ticks (before-start / after-end / symbol not enabled): `index 0`, clock `T`,
  `replay_time T`, engine accepted `0` — **no advance, no marking**. ✅
* provider duplicate tick: `accepted 1`, `index 1` — the duplicate short-circuits as `ok=False`
  and does not advance the index. ✅ (with the matched-stream caveat in 4.3)
* matched happy path: `index == len(records)`, `advance()` returns `()`, `complete True`, no
  `DUPLICATE_TICK` — reproduces the report's claim exactly. ✅

### 4.3 Reproduced defects (independent probe)

All four are reachable through the public API on `42fdb35`.

**(a) Silent skip of replay records — "falsely marking unprocessed events as consumed".**

Replay records `[T, T+1s, T+2s]`; provider supplies only the `T+2s` tick:

```
provider supplied record #3 only -> index=1, total=3, clock=12:00:02, processed=1
replay.advance() -> outcomes = ((False,'OUT_OF_ORDER_SEQUENCE'), (False,'DUPLICATE_TICK'))
index -> 3
record 0 (t=T) was never ingested by any engine and is never processed by the controller
```

`records[0]` is skipped permanently: the `+1` was spent on a *different* record. A
matched-stream variant is even cleaner — provider supplying only `records[1]` yields
`index=1`, then `advance()` emits `DUPLICATE_TICK` for `records[1]` (already ingested) and
`records[0]` is never seen at all. This is precisely the "silently skip events / falsely mark
unprocessed events as consumed" failure mode, inverted from the original complaint.

**(b) Index overrun past `len(records)`.**

Replay with 1 record, provider with 3 in-window ticks:

```
accepted=3 | index=3 | total=1 | processed=3 | complete=False
```

`progress["processed"] > progress["total"]` and `complete` can never become true again.

**(c) Repeated builder invocation compounds the overrun.**

```
build #1: index=2, total=2, complete=True
build #2: index=4, total=2, processed=4, complete=False; 2nd engine re-ingested both ticks
```

The replay is left permanently "incomplete" while `advance()` can never run again
(`while self.index < len(self.records)` is false). Nothing rejects reuse.

**(d) Index/`results` divergence persists.**

```
after build (2 accepted ticks): index=2, results=0, rejections=0
```

`progress["processed"] == 2` with an empty `results` list, so the replay's per-tick outcome
evidence is missing — the previous review's M-1 required **index, results, rejections and
progress** to agree; only `index` (and `_seen_full`) were addressed.

**(e) Partial ingestion failure mutates the controller (also MEDIUM-2 residual).**

A real `MarketDataEngine` subclass raising on the 2nd ingest makes `build_market_data_engine`
propagate the exception after `index=1`, clock advanced, and without entering the terminal failed
state; the half-populated engine is discarded and the replay is left desynchronized but reusable.

### 4.4 Why the tests miss it

The three MEDIUM-1 tests construct the replay from **the same tick list** the provider returns, so
`index += 1` happens to be positionally correct. There is no test for: provider ≠ records,
provider longer than records, repeated builder calls, or mid-stream engine failure. All three
MEDIUM-1 tests do fail on the base commit (genuine detectors for the *original* divergence), but
they do not constrain the *new* accounting.

**Conclusion: MEDIUM-1 is not genuinely resolved.** Correct approaches: advance the index only
after matching the tick to its record position (fingerprint/ordinal lookup), or advance all
records through `_process_one`-equivalent accounting (append `results`), or reject a clock whose
owner has already been fed (`index != 0` or `len(results) != 0`). Any fix must come with tests for
the four divergent cases above.

---

## 5. MEDIUM-2 — replay-window integrity: **RESOLVED (with residuals)**

### 5.1 Implemented

`orchestrator.py:93-94` — `start: datetime`, `end: datetime` (no defaults, no `Optional`).
`:135-138` — `require_utc` both, reject `start > end`. `:143-158` — owner resolution,
non-`HistoricalReplay` owner rejection, and reconciliation
`start < owner.start_time or end > owner.end_time → ValueError`. All of this runs **before**
`MarketDataEngine(...)` is constructed (`:160`) and before any tick is read.

### 5.2 Reproduced

| Case | Observed | Mutation |
|---|---|---|
| missing `start` (keyword omitted) | `TypeError` from the signature | none (clock `T`) |
| `start=None` / `end=None` / both | `ValueError: timezone-aware timestamp required` | none |
| naive `start` | `ValueError: timezone-aware timestamp required` | none |
| `start > end` | `ValueError: replay start must not exceed end` | none |
| wider window (`T-1h … END+1h`) | `ValueError: caller replay window is not compatible with the owner's authorized horizon` | clock `T`, `index 0`, nothing ingested |
| start before owner / end after owner | same `ValueError` | clock `T`, `index 0` |
| subset window | accepted, 1 tick, clock unchanged | — |
| before-start / after-end ticks | rejected, `accepted 0`, clock/`replay_time`/`index` unchanged | none |

The previous review's MEDIUM-2 reproduction (2 ticks ingested + 1 candle completed *before* the
horizon error, and out-of-horizon ticks silently ingested for an earlier `start`) no longer
occurs: both now fail closed before any mutation.

### 5.3 Residuals

* **Partial mutation on mid-stream engine exception** (§4.3e) is not fail-closed. The remediation
  report's "Rejected operations do not partially mutate candles, ticks, clock, index or controller
  state" is true for window/boundary rejections, not for engine exceptions.
* **Production callers: there are none.** Repository-wide, `build_market_data_engine` is called
  only from `tests/` (plus its own export in `app/pipeline/__init__.py`). The new mandatory
  `start`/`end` is therefore an untested-in-production **breaking change** to an exported public
  function; the report should say so explicitly rather than implying production call sites were
  migrated.

---

## 6. LOW-1 — owner validation: **RESOLVED**

| Probe | Observed |
|---|---|
| `ReplayClock(T, end_time=END)` with `object.__setattr__(clock, "_owner", object())` | `ValueError: replay clock owner is not a HistoricalReplay object; owned-clock advancement requires the clock to be owned by a HistoricalReplay` (was: opaque `AttributeError: 'object' object has no attribute '_set_clock_time'`) |
| `_owner = "not-a-replay"` | same clear `ValueError` |
| standalone `ReplayClock` | unchanged: 1 accepted tick, clock advanced via public `set()` |
| legitimate `HistoricalReplay` owner | unchanged: sanctioned path, `clock.now() == replay_time` |

Boundary assessment: the check is a real `isinstance` gate at the orchestrator boundary and it
rejects every non-`HistoricalReplay` owner before any mutation. It remains **private coupling**
(`clock._owner` + `owner._set_clock_time`), so a future refactor of either name breaks the
integration at runtime; a public `ReplayClock.advance_owned()` capability would be the durable
form. The `_set_clock_time` docstring was updated and no longer claims owner-only use. Not
blocking; documented as residual, as the previous review classified it.

---

## 7. LOW-2 — mutation gate: 27/29 KILLED, 1 INVALID, 1 SURVIVED

### 7.1 Reproduction

```
cd <worktree at 42fdb35>/APEX-1M-Foundation-Remediated-v0.3.0
APEX_MUTATION_REPORT_PATH=/tmp/f3r4_mut_independent.json python3 tools/f3_r4_mutation_gate.py
→ "R4_MUT_FAILED_GUARD: SURVIVED (exit 0)" ... "Detected 28/29 targeted mutations"
→ exit code 1
```

The gate reproduces **28/29 detected**. I do not accept that as 28/29 **killed**: one of the 28 is
not a behavioural kill.

### 7.2 INVALID kill — `R4_MUT_MANDATORY_START`

* Mutation target: `app/pipeline/orchestrator.py:93-94`, replacing
  `start: datetime, end: datetime` with `start: Optional[datetime] = None, end: datetime`.
* Result: Python rejects the file — `SyntaxError: non-default argument follows default argument`
  (non-default `end` follows defaulted `start`; also `metadata_by_symbol` follows it).
* Reproduced independently: `python3 -m py_compile app/pipeline/orchestrator.py` → exit **1**;
  the mapped test fails at **import** (`app/pipeline/__init__.py:28`), not at its assertion.
* Classification: this is an **INVALID mutation** by the gate's own definition ("the mutation
  target/mutant is not usable"), not a KILLED one. The gate has no compile check for mutants, so
  it silently upgrades a broken mutant to a kill. It proves nothing about test sensitivity.
* Correct mutant if the probe is kept: also default `end` (`end: datetime = None`) or reorder
  (`end` before `start` is not possible for kwargs semantics — defaulting both is the usable form),
  then re-run. As constructed, the probe is **incorrectly constructed**.

Effective gate result: **27 KILLED / 1 INVALID / 1 SURVIVED of 29.** The other 7 new probes are
valid and killed by real assertions:
`SET_CLOCK_TIME_FAILED/PAUSED/STOPPED` (`DID NOT RAISE RuntimeError`),
`WINDOW_RECONCILIATION` (`DID NOT RAISE ValueError`),
`OWNER_VALIDATION` (mutant reverts to `AttributeError`),
`CONTROLLER_INDEX` (`assert 0 == 2`),
`CONTROLLER_SEEN_FULL` (`assert fingerprint ... not in {...}`).
Note that `CONTROLLER_INDEX`/`CONTROLLER_SEEN_FULL` are killed — but, per §4, they encode the
narrow, matched-stream semantics only.

### 7.3 SURVIVED — `R4_MUT_FAILED_GUARD`: redundant guard confirmed, but not "defense-in-depth via `_set_clock_time`" for all paths

* Mutated code: `engine.py:858-862`, `_process_one`'s `if getattr(self, "_failed", False): raise ...`
  → `if False and getattr(...)`.
* Test: `test_high1_no_resume_after_terminal_failure` (`tests/test_f3_r4_replay_integrity.py:124`),
  which calls `_process_one`, `step`, and `advance` on a failed replay whose `index == 0`.
* I applied the mutation to a disposable copy and reproduced **SURVIVED** (test passes).
* Execution path, verified under mutation:
  * `_process_one` on a failed replay with `index == 0` → guard removed, code proceeds to
    `_set_clock_time(...)`, which raises `RuntimeError: replay is in terminal failed state; no
    clock advancement permitted` and leaves `clock` at `T`. This is why the test still passes:
    the report's defense-in-depth explanation is **correct for this path**. No engine call occurs
    before `_set_clock_time` (it is at `:901`, ingest at `:916`), so there is no ingestion either.
  * `step()`/`advance()` have their own `_failed` guards (`:973`, `:983`), so those paths never
    enter `_process_one` at all.
  * **Not equivalent on one sub-path:** if the replay failed at `advance()`'s final
    `complete_replay_candles` (index already `== len(records)`), then under the mutation
    `_process_one` returns **`None`** silently instead of raising. Verified: with the guard
    removed the call returns `None`; with the guard present it raises. No clock/index advancement
    occurs in either case, so the *security* invariant holds, but the terminal-failure error
    contract differs on an untested path.
* Assessment: the mutation is a **genuinely redundant guard** for the mapped test (not an
  incorrectly constructed mutant, and not a security coverage gap for "cannot advance"), but the
  probe can never be killed as written and the report should not present it as evidence of
  coverage. If the gate is to be green, either (a) re-target the probe at a test that calls
  `_process_one` directly with `index == len(records)` and asserts `RuntimeError`, or (b) drop the
  probe and record the guard as intentional redundancy. Until then the honest figure is **27/29**.

### 7.4 Evidence artefact is corrupt (new, LOW→MEDIUM evidence defect)

The implementation commit changed the report writer from `+ "\n"` to `+ "\\n"`
(`tools/f3_r4_mutation_gate.py:241`, the only textual change in that hunk). As a result every
regenerated `reports/f3_r4_mutation_report.json` ends with the two characters `\` `n` instead of a
newline:

```
$ tail -c 40 reports/f3_r4_mutation_report.json | od -c
... }  \n           ]  \n   }   \   n
$ python3 -c "import json;json.load(open('reports/f3_r4_mutation_report.json'))"
json.decoder.JSONDecodeError: Extra data: line 297 column 2 (char 60048)
```

The same file at `f20339b` parses cleanly. The committed evidence artefact at `42fdb35`
**is not valid JSON**, so no automated consumer can read the 29 probe results. This is a
regression introduced by this commit and must be fixed before the evidence package is cited.

---

## 8. Additional regression review

| Check | Result |
|---|---|
| `app/market_data/engine.py` protected hash | **Correct.** Actual `sha256 = c8f60a33fb1d62eb9e7783275bc5d4381e4436cc18ad8a105d3573f8b4f1fd4b`; updated identically in `tests/strategy/test_safety_boundaries.py:41` and `tests/simulation/test_simulation_offline.py:33`. Both fixtures agree with the file. |
| Other protected hashes | Unchanged and still matching: `clock.py 1714e76…`, `replay.py 9d053b8…`, plus `protected_files_are_byte_identical` suites → **25 passed**. |
| Stale duplicate fixture key (pre-existing) | Still present: `clock.py` appears twice with two different digests in both hash fixtures (`:38`/`:40` and `:30`/`:32`); Python keeps the last, silently discarding `f81ea613…`. Not introduced here, not fixed here. |
| `app/pipeline/orchestrator.py` | Not in any protected-hash fixture, so its +95/−33 change is unguarded by the hash gate (unchanged status). |
| SHADOW_SIM restrictions | **Not weakened.** Diff touches no `ExecutionMode`, approval, config or simulation module; `ExecutionMode` import is untouched; `python3 tools/static_audit.py` → `PASS (86 app modules parsed; offline boundary and migration call graph clean)`, exit 0. |
| Broker / MT5 / XM / VPS / Magic 1001 | **No changes.** Only `app/market_data/engine.py` and `app/pipeline/orchestrator.py` changed in `app/`; no broker, MT5, network, order-send, VPS or magic-number code in the diff (matches are doc strings/test output only). |
| Test fixtures weakened? | No. `tests/pipeline/conftest.py` and `test_pipeline_portfolio.py` only add explicit `start`/`end` to satisfy the new mandatory signature (`end = BASE_TIME + count` seconds, covering the 1200-tick fixtures). No assertion was relaxed or removed. |

---

## 9. Independent validation — commands, exit codes, counts

All run in `/tmp/apex_f3r4_wt/APEX-1M-Foundation-Remediated-v0.3.0` (detached at `42fdb35`),
Python 3.9.6 / pytest 8.4.2.

| Gate | Command | Observed | Exit |
|---|---|---|---|
| Full suite | `python3 -m pytest -q tests` | **941 passed, 1 skipped** in 104.84s | 0 |
| F3-R4 | `python3 -m pytest -q tests/test_f3_r4_replay_integrity.py` | **62 passed** | 0 |
| F3-R1 | `python3 -m pytest -q tests/test_f3_r1_replay_horizon.py` | **22 passed** (report says 23) | 0 |
| F3-R2 | `python3 -m pytest -q tests/test_f3_r2_replay_integrity.py` | **20 passed** (report says 27) | 0 |
| F3-R3 | `python3 -m pytest -q tests/test_f3_r3_replay_security.py` | **33 passed** (report says 25) | 0 |
| Pipeline | `python3 -m pytest -q tests/pipeline` | **63 passed, 1 skipped** | 0 |
| Mutation gate | `APEX_MUTATION_REPORT_PATH=/tmp/… python3 tools/f3_r4_mutation_gate.py` | 28/29 detected; **27 valid KILLED, 1 INVALID, 1 SURVIVED** | **1** |
| Static audit | `python3 tools/static_audit.py` | `PASS (86 app modules)` | 0 |
| Compilation | `python3 -m compileall -q app tests tools` | no output | 0 |
| Protected hashes | `python3 -m pytest -q tests/strategy/test_safety_boundaries.py tests/simulation/test_simulation_offline.py` | **25 passed** | 0 |
| Evidence interface | `cd design/evidence-interface-v1.0.1 && python3 -m pytest -q tests` | **134 passed** | 0 |
| New tests on base | base worktree at `f20339b` + new test file copied in, `pytest -q tests/test_f3_r4_replay_integrity.py` | **14 failed, 48 passed** (4 new tests are compatibility guards and pass on both) | 1 |

Report-accuracy deltas (§5 of the remediation report): F3-R1 22≠23, F3-R2 20≠27, F3-R3 33≠25;
F3-R4 62, pipeline 63/1, full suite 941/1, static audit 86, compilation, protected hash value and
the 29-probe mutation run all reproduce. The three wrong rows must be corrected.

---

## 10. Remaining risks

1. **MEDIUM-1 (open)** — `build_market_data_engine` mutates `HistoricalReplay.index` by accepted-tick
   count instead of record identity. Divergent provider/replay streams silently skip unprocessed
   records, consume the wrong ones, overrun `len(records)` on repeated builds, and leave
   `results` empty against a non-zero `processed`. Impact is state/evidence integrity (progress,
   complete flag, duplicate accounting), not execution or order flow; SHADOW_SIM only.
2. **Partial mutation on mid-stream engine failure** (`build_market_data_engine`) — controller is
   left advanced and non-terminal; a retry re-ingests. Pre-existing shape, not closed by this work.
3. **Mutation evidence invalid** — one probe kills by `SyntaxError`; the regenerated report JSON is
   unparsable; the gate has no compile check and no `INVALID` path for non-compiling mutants.
4. **Private API coupling** — `clock._owner` / `owner._set_clock_time` remain the contract; no
   public capability exists, so refactors break at runtime.
5. **Breaking public signature** — mandatory `start`/`end` on an exported function with, at this
   commit, no production callers and no deprecation note.
6. Single-interpreter verification (3.9.6); the earlier 3.14.9 parity was not re-established here.

---

## 11. Limitations of this review

* Python 3.14.9 was not re-run (interpreter not verified in this session); no CI execution.
* Arbitrary in-process code execution (`object.__setattr__`, `ctypes`, monkey-patching) is outside
  the documented threat model and was not treated as a finding — every bypass reported here is
  reachable from the public API alone.
* All probing was from a detached worktree under `/tmp`; the repository's working tree, the F3-R4
  branch, and all implementation files were left untouched. No commit, push, merge or deployment.

---

## 12. Conditions and verdict

**Verdict: PASS WITH CONDITIONS**

Conditions (in priority order):

1. **Blocking — MEDIUM-1 is not closed.** Stop advancing `HistoricalReplay.index` by accepted-tick
   count. Either match each ingested tick to its record position (and append the corresponding
   `results` entry), or refuse to feed a clock whose owner has been fed (`index != 0` /
   `results` non-empty), or route the whole build through controller accounting. Add tests for:
   provider ≠ records (partial/offset stream), provider longer than records, repeated builder
   invocation, and mid-stream engine exception — asserting no skipped record, no
   `processed > total`, and results/index agreement.
2. **Required — mutation gate is not 28/29.** Correct `R4_MUT_MANDATORY_START` to a mutant that
   compiles (default both `start` and `end`), add a compile/`INVALID` classification for
   non-compiling mutants, fix the `"\\n"` regression at `tools/f3_r4_mutation_gate.py:241` so the
   report is valid JSON, and re-run. Until then report **27/29 KILLED, 1 INVALID, 1 SURVIVED**;
   never present the survivor as killed or the syntax-error mutant as a kill.
3. **Required — correct the report.** Fix the F3-R1/R2/R3 counts, state that
   `build_market_data_engine` currently has no production callers, note the breaking mandatory
   signature, and record the partial-mutation-on-engine-exception residual.
4. **Non-blocking hardening** — replace `clock._owner` + `owner._set_clock_time` coupling with a
   public owned-advance capability; clean the duplicated `clock.py` key in both protected-hash
   fixtures; add the `index == len(records)` terminal-error test for `_process_one`.

What is genuinely fixed: HIGH-1 (fail-stop at the advancement primitive, no bypass path),
MEDIUM-2 window reconciliation (fail-closed before mutation), LOW-1 owner validation, and the
original owned-clock crash. What is not: MEDIUM-1's controller accounting and LOW-2's evidence
integrity.

No G1 acceptance, no Phase 2.3 authorization, no push/merge/deploy is granted by this review.
SHADOW_SIM only.
