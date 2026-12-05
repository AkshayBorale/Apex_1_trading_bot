# F3-R4 MUTATION REPORT

**Mission ID:** APEX-F3-R4-MUTATION  
**Branch:** `remediation/f3-r4-replay-integrity`  
**Implementation commit:** `3a685523b423f6fb3cb51ef9c885015c8bd0a181` (parent == F3-R3 commit `a42eff06...`)  
**Worktree:** `/Users/akshayborale/.hermes/cache/scratch/apex-f3-r4-replay-integrity`  
**Mutation gate tool:** `tools/f3_r4_mutation_gate.py`  
**Full evidence:** `reports/f3_r4_mutation_report.json` (command, output, exit status per probe)

## 1. Result

**Mutation gate: 21/21 killed, exit code 0.**

`python tools/f3_r4_mutation_gate.py` -> `Detected 21/21 targeted mutations`, exit 0.
Every probe baseline-passed on unmutated code and failed on mutated code (KILLED).
No SURVIVED and no INVALID_MUTATION results. The mutation denominator was not
manipulated; no surviving mutant was excluded.

## 2. Per-probe results

| # | Mutation ID | Target | Classification | Exit code |
|---|---|---|---|---|
| 1 | R4_MUT_FAILED_ASSIGN | `app/market_data/engine.py` `__setattr__` `_failed` guard | KILLED | 1 |
| 2 | R4_MUT_FAILED_DEL | `app/market_data/engine.py` `__delattr__` `_failed` guard | KILLED | 1 |
| 3 | R4_MUT_HORIZON_REASSIGN | `app/market_data/engine.py` `_HORIZON_ATTRS` (`_horizon`) | KILLED | 1 |
| 4 | R4_MUT_HORIZON_DEL | `app/market_data/engine.py` `_HORIZON_ATTRS` (`_horizon`) | KILLED | 1 |
| 5 | R4_MUT_NO_SLOTS_DICT | `app/market_data/engine.py` `__slots__` removal | KILLED | 1 |
| 6 | R4_MUT_BOUNDARY_REASSIGN | `app/market_data/engine.py` `_HORIZON_ATTRS` (start/end) | KILLED | 1 |
| 7 | R4_MUT_FROZEN_INIT_REASSIGN | `app/market_data/engine.py` `_HORIZON_ATTRS` (`_frozen`/`_initialized`) | KILLED | 1 |
| 8 | R4_MUT_INITIALIZED_REINIT | `app/market_data/engine.py` constructor re-init guard | KILLED | 1 |
| 9 | R4_MUT_CLOCK_REASSIGN | `app/market_data/engine.py` `_HORIZON_ATTRS` (`replay_clock`) | KILLED | 1 |
| 10 | R4_MUT_CLOCK_DEL | `app/market_data/engine.py` `_HORIZON_ATTRS` (`replay_clock`) | KILLED | 1 |
| 11 | R4_MUT_CLOCK_REWIND | `app/market_data/clock.py` `ReplayClock.set()` monotonicity | KILLED | 1 |
| 12 | R4_MUT_HORIZON_EXPANSION | `app/market_data/engine.py` `advance()` end cap | KILLED | 1 |
| 13 | R4_MUT_LATE_TICK | `app/market_data/engine.py` end-boundary check | KILLED | 1 |
| 14 | R4_MUT_TICK_BEFORE_START | `app/market_data/engine.py` start-boundary check | KILLED | 1 |
| 15 | R4_MUT_CANDLE_TERMINAL | `app/market_data/engine.py` candle-completion terminal | KILLED | 1 |
| 16 | R4_MUT_RESULT_TERMINAL | `app/market_data/engine.py` result-recording terminal | KILLED | 1 |
| 17 | R4_MUT_FAILED_GUARD | `app/market_data/engine.py` `_process_one` failed guard | KILLED | 1 |
| 18 | R4_MUT_SEEN_FULL_ORDERING | `app/market_data/engine.py` `_seen_full` placement | KILLED | 1 |
| 19 | R4_MUT_ENGINE_TERMINAL | `app/market_data/engine.py` engine-fault terminal | KILLED | 1 |
| 20 | R4_MUT_SUBCLASS | `app/market_data/engine.py` `_HORIZON_ATTRS` (subclass surface) | KILLED | 1 |
| 21 | R4_MUT_INITIALIZED_REASSIGN | `app/market_data/engine.py` `_HORIZON_ATTRS` (`_initialized`) | KILLED | 1 |

Exit code `1` from the per-probe `pytest` detector run is expected: it means the
detecting test failed against the mutated code, i.e. the mutation was KILLED. The
gate itself exits 0 only when all 21 are KILLED.

## 3. Classification rules

- KILLED: baseline detector test passes; mutated code makes the detector fail.
- SURVIVED: baseline passes; mutated code still passes (none).
- INVALID_MUTATION: baseline fails or the mutation target is not found exactly once
  (none).

Probes run in isolated disposable copies (`tempfile.TemporaryDirectory`); the source
tree is never modified.

## 4. Mapping to findings

The 21 probes cover HIGH-1 (failure immutability), HIGH-2 (`__dict__`/horizon/
boundary immutability), MEDIUM-1 (clock integrity), MEDIUM-2 (exception safety and
horizon enforcement), plus constructor reinitialization, subclass/inheritance, and
ordering (failed tick never relabelled as duplicate). This closes the MEDIUM-2 gap
(19/21 at F3-R3 base -> 21/21 at F3-R4).

## 5. Limitations

Mutation testing here targets source-level weakening of the replay integrity guards
via isolated probes; it does not cover arbitrary in-process code execution
(`object.__setattr__`, monkey-patching, `ctypes`), which is explicitly outside the
documented trust boundary (see F3_R4_SECURITY_REMEDIATION_REPORT.md).
