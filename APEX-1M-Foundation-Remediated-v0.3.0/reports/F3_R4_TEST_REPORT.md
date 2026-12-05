# F3-R4 TEST REPORT

**Mission ID:** APEX-F3-R4-TEST  
**Branch:** `remediation/f3-r4-replay-integrity`  
**Implementation commit:** `3a685523b423f6fb3cb51ef9c885015c8bd0a181` (parent == F3-R3 commit `a42eff06...`)  
**Worktree:** `/Users/akshayborale/.hermes/cache/scratch/apex-f3-r4-replay-integrity`  
**Python:** 3.14.9, pytest 9.2.0  
**Command run:** `python -m pytest -q tests` (from project working directory)

## 1. Complete project test suite

`python -m pytest -q tests` -> **940 passed, 1 skipped, exit 0** in ~67s.

The single skipped test is a pre-existing skip unrelated to F3-R4. No failures, no
collection errors. (Note: at the F3-R3 base, 37 strategy/simulation tests failed to
collect because `tests/`/`tools/` lacked `__init__.py` and were shadowed by installed
`hermes-agent` packages; adding `__init__.py` files to `tests/`, `tests/strategy/`,
`tests/simulation/`, and `tools/` made the full suite collectable and pass. This is a
test-packaging enabler, documented in F3_R4_IMPLEMENTATION_REPORT.md.)

## 2. Per-suite results (all exit code 0)

| Suite | File | Passed | Failed | Skipped |
|---|---|---|---|---|
| F3-R4 targeted adversarial | `tests/test_f3_r4_replay_integrity.py` | 23 | 0 | 0 |
| F3-R3 regression | `tests/test_f3_r3_replay_security.py` | 33 | 0 | 0 |
| F3-R2 regression | `tests/test_f3_r2_replay_integrity.py` | 20 | 0 | 0 |
| F3-R1 regression | `tests/test_f3_r1_replay_horizon.py` | 22 | 0 | 0 |
| Market-data engine | `tests/test_market_data_engine.py` | 14 | 0 | 0 |
| Full suite (all above + rest) | `tests/` | 940 | 0 | 1 |

## 3. F3-R4 targeted adversarial tests (23)

Each asserts an actual state invariant, not merely an exception type:

HIGH-1 (failure immutability): `_failed = False` on fresh and failed replay;
`del replay._failed`; no resume after terminal failure (`_process_one`/`step`/
`advance`); no duplicate relabelling after a failed tick (fingerprint not marked
seen); no index advancement after failure; engine exception after partial mutation
(index not advanced, terminal state).

HIGH-2 (no `__dict__`/horizon replacement): `__dict__` mutation rejected (no
`__dict__`); `_horizon` reassignment and deletion rejected; `_start_time`/`_end_time`
(public and private) reassignment and deletion rejected.

MEDIUM-1 (clock integrity): `replay_clock` replacement and deletion rejected; clock
rewind rejected (monotonicity); clock/horizon consistency validated (advance capped
at `end_time`).

MEDIUM-2 / boundary / exception safety: `_frozen`/`_initialized` mutation rejected;
constructor reinitialization rejected; late tick rejected; tick before start
rejected; candle-completion exception terminal; result-recording exception terminal;
subclass cannot widen horizon; horizon expansion blocked (late ingestion never
accepted; advance capped at end).

## 4. Regression suites

F3-R3, F3-R2, F3-R1, F2 replay-clock boundary (covered within the full suite and the
individual F3-R1/F3-R2/F3-R3 files), and market-data engine tests all pass at exit 0.

## 5. Limitations

No test was skipped or deselected to force a passing result. The mutation gate
denominator was not manipulated (21 probes, all killed). All results are actual
`pytest` exit codes and counts from this worktree.
