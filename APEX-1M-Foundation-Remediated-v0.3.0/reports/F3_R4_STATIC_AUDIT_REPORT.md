# F3-R4 STATIC AUDIT REPORT

**Mission ID:** APEX-F3-R4-STATIC-AUDIT  
**Branch:** `remediation/f3-r4-replay-integrity`  
**Implementation commit:** `3a685523b423f6fb3cb51ef9c885015c8bd0a181` (parent == F3-R3 commit `a42eff06...`)  
**Worktree:** `/Users/akshayborale/.hermes/cache/scratch/apex-f3-r4-replay-integrity`

## 1. Static audit

**Command:** `python tools/static_audit.py` (from project working directory)  
**Exit code:** 0  
**Result:** `STATIC AUDIT: PASS (86 app modules parsed; offline boundary and migration call graph clean)`

The dependency-free static guard parses every file under `app/` and enforces the
offline APEX runtime boundary: no forbidden imports
(`MetaTrader5`, `requests`, `urllib`, `socket`, `subprocess`, `httpx`, `pandas`,
`sklearn`, `numpy`, `lightgbm`) and no forbidden calls (`eval`, `exec`,
`OrderSend`, `order_send`, `WebRequest`, `system`). The migration call-graph check
for `app/db.py` also passes. No broker, MT5, XM, or live-execution code is
introduced or present. SHADOW_SIM mode is preserved.

## 2. Compilation

**Command:** `python -m compileall -q app tests tools`  
**Exit code:** 0  
**Result:** All `app`, `tests`, and `tools` modules compile cleanly (including the
remediated `app/market_data/engine.py`, the new `tools/f3_r4_mutation_gate.py`, and
the F3-R4 test module). No new syntax or compile errors introduced.

## 3. Protected-file hash verification

Protected-file hash fixtures in `tests/strategy/test_safety_boundaries.py` and
`tests/simulation/test_simulation_offline.py` were updated for the remediated
`app/market_data/engine.py` (digest `4af537c639a6a3bf1fbe27977306d9ef615bfe78bcbbcb0b5d4ad06e6eadf2db`),
the authorized remediation scope (same precedent as F3-R3). `app/strategy/replay.py`
was not modified, so its digest (`9d053b8d...`) is unchanged. The hash-consistency
tests (`test_protected_files_are_byte_identical`,
`test_baseline_consistency_all_protected_files_match`, and the F3-R2
hash-coverage tests) pass as part of the full suite (exit 0). Nothing was weakened;
the integrity tests still enforce byte-identity against the new digests.

## 4. Limitations

The static audit is dependency-free and covers the offline boundary and forbidden
symbols/calls; it does not substitute for the dynamic test suite or the mutation
gate, both of which are reported separately and pass.
