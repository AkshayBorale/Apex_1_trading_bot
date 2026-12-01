# F3-R4 IMPLEMENTATION REPORT

**Mission ID:** APEX-F3-R4-IMPLEMENTATION  
**Branch:** `remediation/f3-r4-replay-integrity`  
**Implementation commit:** `3a685523b423f6fb3cb51ef9c885015c8bd0a181`  
**Parent commit:** `a42eff06b6342acb9a6cccf5e2b3a76374b8e98a` (exact F3-R3 commit)  
**Status:** Implementation complete, locally committed, not pushed.  
**Mode:** SHADOW_SIM only; no broker/MT5/XM connection; no live execution; no VPS or EA changes; G1 blocked; Phase 2.3 unauthorized.

## 1. Changed files

| File | Change |
|---|---|
| `app/market_data/engine.py` | F3-R4 core: slotted immutable `_ReplayHorizon`; `HistoricalReplay.__slots__` (no `__dict__`); `__setattr__`/`__delattr__` now protect `_failed` and `replay_clock` in addition to `_HORIZON_ATTRS`; `_terminal()` binds `_failed` via `object.__setattr__`; `_seen_full` marked only after full tick success; clock/horizon consistency validated before state-changing ops. |
| `app/strategy/replay.py` | Reviewed; no code change required (already guards terminal-failed replays and replay-time boundary). |
| `tests/test_f3_r4_replay_integrity.py` | NEW: 23 adversarial regression tests (assert state invariants, not just exceptions). |
| `tests/f3_r4...` hash fixtures | `tests/strategy/test_safety_boundaries.py` and `tests/simulation/test_simulation_offline.py`: `app/market_data/engine.py` digest updated to the remediated value (`4af537c6...`); authorized remediation scope (same precedent as F3-R3). |
| `tests/__init__.py`, `tests/strategy/__init__.py`, `tests/simulation/__init__.py`, `tools/__init__.py` | NEW: test/tooling packaging so the project's `app`/`tools`/`tests` packages are not shadowed by installed `hermes-agent` packages (enables full-suite collection). |
| `tools/f3_r4_mutation_gate.py` | NEW: 21-probe replay-integrity mutation gate (21/21 killed, exit 0). |
| `.github/workflows/offline-quality.yml` | CI run steps now use `working-directory: APEX-1M-Foundation-Remediated-v0.3.0` (confirmed/corrected project working directory). |
| `reports/*.md` | NEW: 7 F3-R4 evidence reports (this package). |

## 2. Before/after behavior

**HIGH-1 — Terminal failure state immutable**
- Before: `replay._failed = False` and `del replay._failed` succeeded; a cleared failure let a partially mutated engine resume and relabel the failed tick `DUPLICATE_TICK` while advancing the index.
- After: `_failed` may only be bound once (to `True`) by `_terminal()` via `object.__setattr__`. Ordinary assignment and deletion are rejected on fresh and failed replays. `_process_one`/`step`/`advance` raise `RuntimeError` ("terminal failed state") after failure. The failed tick's fingerprint is marked seen only after full success, so it can never be silently relabelled `DUPLICATE_TICK`. The index is never advanced past a failing tick. Original exception is preserved in `rejections`/`results`.

**HIGH-2 — No `__dict__` replacement of protected state**
- Before: `replay.__dict__["_horizon"] = _ReplayHorizon(T, T+2h)` replaced the horizon (no `__slots__`).
- After: `HistoricalReplay` and `_ReplayHorizon` are slotted; instances expose no `__dict__`, so `replay.__dict__[...]` and `horizon.__dict__[...]` raise `AttributeError`. `_horizon` (and `_start_time`/`_end_time`/`start_time`/`end_time`/`_frozen`/`_initialized`) cannot be reassigned or deleted after construction. Horizon identity and boundaries are authoritative.

**MEDIUM-1 — Replay clock integrity**
- Before: `replay.replay_clock = other_clock` and `del replay.replay_clock` succeeded; rewind possible.
- After: `replay_clock` is in `_HORIZON_ATTRS`; assignment and deletion are rejected. `ReplayClock.set()` still enforces monotonicity. Clock/horizon consistency is validated before state-changing operations (`_process_one`, advance capped at `end_time`).

**MEDIUM-2 — Mutation gate 21/21**
- Before: independent verification produced 19/21, exit code 1; `_failed`, `__dict__`, and `replay_clock` vectors undetected.
- After: `tools/f3_r4_mutation_gate.py` runs 21 isolated source mutations; all 21 KILLED, exit code 0. Evidence preserved in `reports/f3_r4_mutation_report.json`.

## 3. Exception safety

Engine, candle-completion, result-recording, rejection-recording, snapshot, and clock faults each enter the terminal failed state via `_terminal()` with the original exception preserved (`error` field in `rejections`), the index not advanced, no duplicate result, and all subsequent `step`/`advance`/`_process_one` calls raising `RuntimeError`.

## 4. Threat model and residual limitations (documented, not concealed)

Protection covers ordinary supported Python operations (attribute assignment/deletion, `__dict__` on a slotted instance, constructor reinitialization). Arbitrary in-process code execution — `object.__setattr__`/`object.__delattr__`, monkey-patching, `ctypes`, or a subclass that does not declare `__slots__ = ()` (regaining `__dict__`) — remains outside the documented trust boundary. This is explicitly stated in code and in `F3_R4_SECURITY_REMEDIATION_REPORT.md`; no bypass is silently classified as impossible.

## 5. Verification executed

- Full suite: `python -m pytest -q tests` -> 940 passed, 1 skipped, exit 0.
- F3-R4 targeted: 23 passed, exit 0.
- F3-R3 regression: 33 passed, exit 0.
- F3-R2 regression: 20 passed, exit 0.
- F3-R1 regression: 22 passed, exit 0.
- Market-data engine: 14 passed, exit 0.
- Static audit: `python tools/static_audit.py` -> PASS (86 app modules), exit 0.
- Compileall: `python -m compileall -q app tests tools` -> exit 0.
- Mutation gate: `python tools/f3_r4_mutation_gate.py` -> 21/21 killed, exit 0.
- Protected-hash verification: passes within the suite (hash tests included above).
- CI-equivalent command from project working directory: passes (see F3_R4_CI_VERIFICATION_REPORT.md).
