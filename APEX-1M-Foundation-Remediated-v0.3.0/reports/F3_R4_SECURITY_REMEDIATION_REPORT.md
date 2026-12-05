# F3-R4 SECURITY REMEDIATION REPORT

**Mission ID:** APEX-F3-R4-SECURITY-REMEDIATION  
**Branch:** `remediation/f3-r4-replay-integrity`  
**Implementation commit:** `3a685523b423f6fb3cb51ef9c885015c8bd0a181` (parent == F3-R3 commit `a42eff06...`)  
**Worktree:** `/Users/akshayborale/.hermes/cache/scratch/apex-f3-r4-replay-integrity`

## 1. Findings disposition

| Finding | Severity | Status | How closed |
|---|---|---|---|
| HIGH-1 Terminal failure state is mutable | HIGH | CLOSED | `_failed` may only be bound once (to `True`) by `_terminal()` via `object.__setattr__`; ordinary assignment and deletion are rejected on fresh and failed replays. Failed ticks are never relabelled `DUPLICATE_TICK` (fingerprint marked seen only after full success). Index never advances past a failing tick. No resume after terminal failure. Original exception preserved. |
| HIGH-2 `__dict__` bypass replaces the horizon | HIGH | CLOSED | `HistoricalReplay` and `_ReplayHorizon` are slotted (no `__dict__`); `replay.__dict__[...]` raises `AttributeError`. `_horizon` (and `_start_time`/`_end_time`/`start_time`/`end_time`/`_frozen`/`_initialized`) cannot be reassigned or deleted after construction. Horizon identity and boundaries authoritative. |
| MEDIUM-1 Replay clock can be replaced | MEDIUM | CLOSED | `replay_clock` added to `_HORIZON_ATTRS`; assignment and deletion rejected. `ReplayClock.set()` enforces monotonicity. Clock/horizon consistency validated before state-changing ops; advance capped at `end_time`. |
| MEDIUM-2 Mutation gate 19/21 | MEDIUM | CLOSED | 21-probe gate (`tools/f3_r4_mutation_gate.py`) reports 21/21 killed, exit 0. Detecting tests added for each previously surviving vector (`_failed`, `__dict__`, `replay_clock`). Denominator not manipulated. |

## 2. Design decisions

- One authoritative immutable horizon (`_ReplayHorizon`, slotted, bound at construction).
- Terminal failure is irreversible through ordinary operations; `_terminal()` is the single transition into the failed state (`object.__setattr__` for `_failed` because ordinary assignment is rejected).
- Replay clock reference immutable after construction; monotonicity enforced by `ReplayClock`.
- Exception safety: every fault path enters terminal state with the original exception preserved; index not advanced; no duplicate result; no silent index advancement.
- Smallest robust architectural correction: only `app/market_data/engine.py` changed among source modules (plus test/tooling/packaging/CI files). `app/strategy/replay.py` reviewed, no change needed.

## 3. Threat model and residual limitations (documented, not concealed)

Protection boundary: ordinary supported Python operations
(attribute assignment/deletion, `__dict__` access on slotted instances, constructor
reinitialization).

Outside the boundary (explicitly NOT claimed as protected):
- `object.__setattr__` / `object.__delattr__` bypass.
- Monkey-patching of class or instance methods.
- `ctypes` or low-level memory manipulation.
- A `HistoricalReplay` subclass that does NOT declare `__slots__ = ()`, which
  regains an instance `__dict__`.

These are arbitrary in-process code execution and are outside the documented trust
boundary, as also noted in `engine.py` and `replay.py`. No bypass is silently
classified as impossible; each is documented here.

## 4. Operational restrictions honored

- Isolated git worktree; main working tree untouched; existing uncommitted changes
  preserved; no reset/clean/stash/overwrite.
- No push, no merge/pull request, no deployment.
- No XM/MT5/broker/external trading account connection; no `OrderSend`, broker
  `WebRequest`, or live execution; SHADOW_SIM preserved.
- No VPS services, Magic 1001, or EA modifications.
- Phase 2.3 not started; G1 not claimed; F3-R4 not self-declared accepted.

## 5. Acceptance

F3-R4 is NOT self-declared accepted. Acceptance belongs to a separate independent
reviewer. Completion criteria (see `F3_R4_IMPLEMENTATION_REPORT.md`) are met:
both HIGH and both MEDIUM findings demonstrably closed, all regression tests pass,
mutation gate 21/21 exit 0, full suite passes, static audit and compilation pass,
protected hashes verify, CI-equivalent command passes, no operational restrictions
violated.


## 6. Follow-up: owned replay-clock authority (2026-12-05)

A separate follow-up hardens the clock writer boundary without changing the existing horizon or terminal-failure contract:

- A `HistoricalReplay` now constructs its `ReplayClock` with an immutable owner reference.
- Public `ReplayClock.set()`, direct `_now` assignment, and deletion are rejected for an owned clock.
- `HistoricalReplay._set_clock_time()` is the single supported writer and checks owner identity, terminal/paused/stopped state, UTC validity, clock-to-`replay_time` consistency, monotonicity, and the immutable end horizon before updating both values together. `replay_time` is read-only after construction.
- Standalone `ReplayClock` instances retain their public monotonic `set()` behavior for non-owned uses such as the pipeline builder.
- Regression coverage verifies direct-write rejection, owner-mediated advancement, terminal-state refusal, read-only `replay_time`, and standalone compatibility.

Exact-head GitHub Actions run #226 succeeded on code head `bba6b423defed323cd4bd90b537e520206454adb`: 944 application tests passed, 1 skipped; 134 evidence-interface tests passed; compile, static/offline-boundary audits passed; mutation checks detected 21/21 targeted mutations. Independent review remains pending, so this follow-up is not yet accepted. It does not change host time, Chrony/NTS configuration, broker connectivity, MT5/XM, VPS services, or live execution.
