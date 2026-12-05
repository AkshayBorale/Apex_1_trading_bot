# F3-R4 INVESTIGATION REPORT

**Mission ID:** APEX-F3-R4-INVESTIGATION  
**Branch:** `remediation/f3-r4-replay-integrity`  
**Base commit (F3-R3):** `a42eff06b6342acb9a6cccf5e2b3a76374b8e98a`
  `security: close replay horizon and failure-state bypasses (F3-R3)`  
**F3-R3 parent:** `a45bd2ae4ecab5ece5f60c5e73d4cf660ea35867`  
**F3-R4 implementation commit:** `3a685523b423f6fb3cb51ef9c885015c8bd0a181`  
  `security: close replay integrity bypasses (F3-R4)` (parent == F3-R3 commit)  
**Worktree:** `/Users/akshayborale/.hermes/cache/scratch/apex-f3-r4-replay-integrity`  
**Project root:** `.../apex-f3-r4-replay-integrity/APEX-1M-Foundation-Remediated-v0.3.0`  
**Mode:** Isolated git worktree; local implementation and testing only. No push, no
merge, no deployment, no broker/MT5/XM connection, SHADOW_SIM preserved.

## 1. Exact F3-R3 commit and parent identity (verified)

`git rev-parse a42eff06b6342acb9a6cccf5e2b3a76374b8e98a^{commit}` resolved to
`a42eff06b6342acb9a6cccf5e2b3a76374b8e98a`; its first parent resolved to
`a45bd2ae4ecab5ece5f60c5e73d4cf660ea35867`. The branch
`remediation/f3-r3-replay-security` points exactly at `a42eff06...`, matching the
mission's required base. The F3-R4 worktree was created from this exact commit on a
new branch `remediation/f3-r4-replay-integrity`. No other base was considered.

## 2. Replay class hierarchy

The replay integrity surface lives in two modules under
`APEX-1M-Foundation-Remediated-v0.3.0/app/`:

- `app/market_data/engine.py`
  - `MarketDataEngine` — tick/candle ingestion engine (live + replay modes).
  - `_ReplayHorizon` — authorized inclusive [start, end] horizon value object.
  - `HistoricalReplay` — strict source-order replay controller (the audited class).
- `app/market_data/clock.py`
  - `ReplayClock` — explicit mutable virtual clock owned by one replay controller
    (`set()` enforces monotonicity).
- `app/strategy/replay.py`
  - `replay_market_data()` — driver that advances a `HistoricalReplay` and scans on
    completed M1 candles; rejects non-`HistoricalReplay` instances and terminal-failed
    replays.

`HistoricalReplay` holds the authoritative state: `_horizon`, `replay_clock`,
`replay_time`, `index`, `_failed`, `_frozen`, `_initialized`, `records`/`ticks`,
`rejections`, `results`, `_seen_full`.

## 3. Every mutable field involved in horizon, clock, initialization, and failure state

| Field | Role | Protected at F3-R3 base? |
|---|---|---|
| `_horizon` | Authorized [start, end] (_ReplayHorizon reference) | `__setattr__`/`__delattr__` guarded, but `__dict__` bypass possible (no `__slots__`) |
| `_start_time` / `start_time` | Horizon start (reads `_horizon.start_time`) | property (no setter); `__setattr__` guarded via `_HORIZON_ATTRS` |
| `_end_time` / `end_time` | Horizon end | property (no setter); `__setattr__` guarded via `_HORIZON_ATTRS` |
| `replay_clock` | ReplayClock reference | NOT in `_HORIZON_ATTRS` at base -> replaceable/deletable |
| `replay_time` | Current virtual time | mutable by design (clock-driven) |
| `_failed` | Terminal failure flag | NOT protected at base -> `replay._failed = False` / `del replay._failed` worked |
| `_frozen` / `_initialized` | Construction-once flags | `__setattr__`/`__delattr__` guarded |
| `index` | Record cursor | advanced only after full tick processing |
| `_seen_full` | Fingerprint set for duplicate detection | marked seen BEFORE ingestion succeeded at base (enabled duplicate relabeling) |

## 4. All public and private paths that can change replay state

- `HistoricalReplay.__init__` — construction; reinitialization rejected via `_initialized` check.
- `HistoricalReplay.__setattr__` / `__delattr__` — guarded `_HORIZON_ATTRS` only at base (did not cover `_failed`, `replay_clock`).
- Direct attribute assignment: `replay._failed = ...`, `del replay._failed`, `replay.replay_clock = ...`, `replay._horizon = ...`.
- Instance-dictionary mutation: `replay.__dict__["_horizon"] = ...` (possible at base because no `__slots__`).
- `HistoricalReplay._terminal()` — single transition into terminal failure (`_failed = True`).
- `HistoricalReplay._process_one()` — per-tick processing (ingest + candle completion + result record + index advance).
- `HistoricalReplay.step()` / `advance()` — advancement entry points.
- `replay_market_data()` in `app/strategy/replay.py` — driver advance loop.

## 5. Every exception-producing operation in the replay lifecycle

- `HistoricalReplay.__init__`: invalid speed/symbols/boundaries, reversed start>end.
- `ReplayClock.set()`: backwards clock (`ValueError`).
- `HistoricalReplay._process_one()`:
  - engine `ingest_replay_tick` raises -> `_terminal("ENGINE_EXCEPTION")`.
  - rejection recording raises -> `_terminal("REJECTION_RECORDING_EXCEPTION")`.
  - candle completion `complete_replay_candles` raises -> `_terminal("CANDLE_COMPLETION_EXCEPTION")`.
  - result recording raises -> outer `_terminal("RESULT_RECORDING_EXCEPTION")`.
  - horizon/consistency checks (`ValueError`).
- `snapshot_at_replay_time` / `quality_at_replay_time` / `spread_at_replay_time` on
  `MarketDataEngine` — snapshot-generation faults.
- `replay_market_data()` — invalid replay object, missing boundaries, terminal-failed replay,
  replay-time-beyond-end (`ValueError`).

## 6. Both surviving mutation cases and their exact causes (at F3-R3 base)

| Finding | Mutation vector | Exact cause |
|---|---|---|
| HIGH-1 | `replay._failed = False` / `del replay._failed` | `_failed` absent from `_HORIZON_ATTRS`; `__setattr__`/`__delattr__` did not cover it; clearing a terminal-failed replay let a partially mutated engine resume and relabel the failed tick `DUPLICATE_TICK` (fingerprint was marked seen before ingestion succeeded). |
| HIGH-2 | `replay.__dict__["_horizon"] = _ReplayHorizon(T, T+2h)` | `HistoricalReplay` had no `__slots__`, so `__dict__` existed and bypassed `__setattr__`/`__delattr__`; the horizon reference was replaceable. |
| MEDIUM-1 | `replay.replay_clock = other_clock` | `replay_clock` absent from `_HORIZON_ATTRS`; the clock reference could be replaced/deleted, permitting rewind. |
| MEDIUM-2 | 19/21 mutants killed at independent verification | The `_failed`, `__dict__`, and `replay_clock` vectors above were not covered by detecting tests; the mutation gate did not reach 21/21 with exit 0. |

## 7. Existing regression tests and protected-file hash coverage

- `tests/test_f3_r1_replay_horizon.py` (22 tests): mandatory boundary enforcement.
- `tests/test_f3_r2_replay_integrity.py` (20 tests): horizon/failure integrity + protected-file hashes.
- `tests/test_f3_r3_replay_security.py` (33 tests): horizon immutability, fail-stop advancement, exception safety.
- `tests/test_market_data_engine.py` (14 tests).
- Protected-file hash fixtures in `tests/strategy/test_safety_boundaries.py` and
  `tests/simulation/test_simulation_offline.py` cover `app/market_data/engine.py` and
  `app/strategy/replay.py` (F3-R3 digests; updated for F3-R4 remediated `engine.py`).

## Root cause summary

- HIGH-1 root cause: `_failed` was mutable state outside the `__setattr__`/`__delattr__`
  guard, and `_seen_full` was populated before successful ingestion, so a cleared
  failure could be silently relabelled `DUPLICATE_TICK`.
- HIGH-2 root cause: `HistoricalReplay` had no `__slots__`, exposing `__dict__` and
  allowing `_horizon` (and other protected state) to be replaced via ordinary
  dictionary assignment.
- MEDIUM-1 root cause: `replay_clock` was not in `_HORIZON_ATTRS`, so the clock
  reference could be reassigned or deleted.
- MEDIUM-2 root cause: detecting tests for the three vectors above did not exist, so
  the mutation gate could not reach 21/21.

All root causes are addressed in `F3_R4_IMPLEMENTATION_REPORT.md`.
