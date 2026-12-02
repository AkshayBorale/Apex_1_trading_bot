# APEX-1M — F3-R3 External Independent Security Acceptance Audit

**Mission ID:** F3-R3-EXT-AUDIT-001
**Auditor:** Freebuff (independent)
**Implementation agent under review:** Hermes
**Mode:** STRICT READ-ONLY
**Target commit:** `a42eff06b6342acb9a6cccf5e2b3a76374b8e98a`
**Target branch:** `remediation/f3-r3-replay-security` (local only)
**Audit date:** 2026-12-01

---

## 1. Executive summary

F3-R3 is a **material improvement** over F3-R2. The two original HIGH findings were attacked
from every direction the mission specified, plus auditor-authored probes beyond the project's
own suite. The remediation closes the *exact* exploit primitives reported in F3-R2 and fixes
the defect that made F3-R2 fail — but it does **not** close either property completely.

What is genuinely fixed:

| F3-R2 defect | F3-R3 result |
| --- | --- |
| `replay._frozen = False` disables the guard | **Blocked** (`_frozen` is now inside the protected set) |
| `replay._end_time = …` widens the horizon | **Blocked** (`_start_time`/`_end_time` are now read-only properties) |
| `del replay._end_time` removes the boundary | **Blocked** (new `__delattr__`) |
| Re-running `__init__` resets the horizon | **Blocked** (`_initialized` sentinel) |
| Candle-completion failure leaves `index` already advanced | **Fixed** (`index += 1` is now the last mutation; 5 separate failure points enter a terminal state) |
| CI runs from the wrong working directory | **Fixed** (`defaults.run.working-directory` pins the nested project) |

What is **not** fixed — the two reasons this audit does not pass:

1. **`_failed` is not protected.** A plain `replay._failed = False` — or `del replay._failed` —
   clears the terminal failed state. This is the identical Python operation class
   (`<obj>.<private_attr> = …`) that F3-R2 graded HIGH-1. `_frozen` and `_initialized` were
   added to the protected tuple; `_failed` was overlooked. After clearing it, a replay whose
   engine was partially mutated resumes: the failed tick is silently relabelled
   `DUPLICATE_TICK` and the index advances (probe E6).
2. **`_horizon` is reachable through `__dict__`.** `HistoricalReplay` defines no `__slots__`,
   so `replay.__dict__["_horizon"] = _ReplayHorizon(T, T+2h)` replaces the "single source of
   truth" with one plain mapping assignment — no `object.__setattr__`, no monkey-patching, no
   class definition. An out-of-horizon tick at T+2h is then ingested and `replay_time` reaches
   T+2h against an authorized end of T+5s (probe C4). The module docstring enumerates only
   `object.__setattr__` and monkey-patching as out of scope; `__dict__` is not in that list and
   is strictly less privileged.

Both are one-line, in-process, ordinary-Python operations on an object the caller already
holds. Under the standard this project applied to F3-R2, they are HIGH.

Secondary issues: the replay clock object remains replaceable (rewind proven), the
evidence-interface mutation gate is **red** at 19/21 with exit code 1 (Hermes reported
21/21), and the audited commit is not published to GitHub, so no third party can verify it.

**Verdict: FAIL** — two unresolved HIGH findings, one in each property this mission exists to
establish. The remediation is close: the fixes are small and localised (§13.4).

---

## 2. Independence statement

I did not accept Hermes's implementation report, test summary or evidence claims as proof of
anything. Every quantitative claim in §12 was re-derived from the audited tree by the auditor,
and the two central security properties were attacked with **auditor-authored probes** written
from the mission's own adversarial checklist, not from the project's test file.

Concretely:

* The repository's own `tests/test_f3_r3_replay_security.py` was read as an artefact under
  review, not as evidence. It was then run, and separately, its gaps were probed.
* All binaries were extracted with `git archive <commit> | tar -x` into `/tmp/f3r3audit/`
  (`f3r2/` for the parent baseline, `f3r3/` for the target). The repository working tree was
  never checked out, reset or mutated.
* Probe code lives only in `/tmp/f3r3audit/probe_r3.py` and `/tmp/f3r3audit/probe_baseline.py`.
* Where Hermes's claim could not be reproduced (§12.6, mutation), it is recorded as a
  discrepancy rather than accepted.

---

## 3. Exact commit and branch identity

### 3.1 Identity table

| Item | Value | Status |
| --- | --- | --- |
| Commit SHA | `a42eff06b6342acb9a6cccf5e2b3a76374b8e98a` | verified (`git rev-parse a42eff0`) |
| Commit subject | `security: close replay horizon and failure-state bypasses (F3-R3)` | verified |
| Commit tree | `9ccfcce8d1ce29f9f756b6a5fe574b8d2e957d66` | verified |
| Parent SHA | `a45bd2ae4ecab5ece5f60c5e73d4cf660ea35867` | **exact match** to mission expectation |
| Parent tree | `91505c08ee7cf3cb62ff7522b10bb33ee0380121` | = F3-R2 audited tree |
| Author / committer | `AkshayBorale <aborale90@gmail.com>` | verified |
| Local branch head | `remediation/f3-r3-replay-security` → `a42eff06…` | verified |
| Remote presence | `git ls-remote origin \| grep -c a42eff0` = **0** | **not published** |

### 3.2 Branch-name discrepancy — resolved

Hermes reported `remediation/f3-r3-replay_security` (underscore). No such ref exists.

```
$ git branch -a | grep -i f3-r3
+ remediation/f3-r3-replay-security
```

The only ref containing the commit is `remediation/f3-r3-replay-security`, with **hyphens**
(`replay-security`), not `replay_security`. The implementation branch name in the mission
brief is the correct one; Hermes's report contains a spelling error only. This is a reporting
defect, not a code defect: identity is unambiguous because the commit SHA is unique and
`git branch --contains a42eff0` returns exactly one branch.

### 3.3 Publication status

The commit does not exist on `origin`:

```
$ git ls-remote origin | grep -c a42eff0
0
$ git ls-remote origin | grep -i f3-r3      # no output
```

`origin` carries no `remediation/f3-r3-*` branch at all. The audited revision is therefore
**local-only**, consistent with F3-R2 (where the same limitation was recorded). The mission
anticipated this ("It may exist only in the local repository or shared worktree"), so it is
not treated as a blocking identity failure — but it is a verifiability finding (§13, M-3).

### 3.4 Pre-audit stop conditions

None triggered. Repository, commit, parent, parent tree, tree and branch all matched
expectations; the parent tree is byte-identical to the tree audited in F3-R2, confirming a
strict linear remediation on top of the reviewed baseline.

---

## 4. Full diff review

```
$ git diff --stat a45bd2ae a42eff0
 .../app/market_data/engine.py                      | 211 ++++++---
 .../app/strategy/replay.py                         |   4 +
 .../tests/simulation/test_simulation_offline.py    |   4 +-
 .../tests/strategy/test_safety_boundaries.py       |   4 +-
 .../tests/test_f3_r3_replay_security.py            | 499 +++++++++++++++++++++
 5 files changed, 662 insertions(+), 60 deletions(-)
```

| File | + | − | Assessment |
| --- | --- | --- | --- |
| `app/market_data/engine.py` | 155 | 56 | Core remediation. New `_ReplayHorizon`, `__delattr__`, `_terminal()`, reordered `_process_one`, guarded `advance`. |
| `app/strategy/replay.py` | 4 | 0 | Adds terminal-state rejection and per-iteration end-boundary enforcement. |
| `tests/strategy/test_safety_boundaries.py` | 2 | 2 | Two protected-hash values updated (expected). |
| `tests/simulation/test_simulation_offline.py` | 2 | 2 | Same two hashes. |
| `tests/test_f3_r3_replay_security.py` | 499 | 0 | New suite, 33 tests. |

Diff scope is exactly what the remediation claims. No unrelated edits, no dependency changes,
no new modules, no configuration drift, no test weakening. The only non-source changes are the
two protected-hash constants, which is the correct and expected consequence of changing the
two protected files.

**No test was deleted, skipped, xfailed or loosened.** `git diff` shows no removal of any
assertion; the new file only adds coverage. The two hash tables changed values only, not
membership (still 14 entries each).

---

## 5. Horizon integrity review

### 5.1 Design as implemented

`engine.py:614-621` introduces an immutable value object:

```python
@dataclass(frozen=True)
class _ReplayHorizon:
    start_time: datetime
    end_time: datetime
```

`HistoricalReplay.__init__` (engine.py:632-708) validates both boundaries before inspecting any
tick (`require_utc`, `start <= end`), and binds:

```python
self._horizon = _ReplayHorizon(start_time, end_time)
...
self._initialized = True
self._frozen = True
```

`start_time` / `end_time` / `_start_time` / `_end_time` are now read-only properties that read
through `_horizon` (engine.py:733-751), so all four names resolve to the same single object.

The guard set is `_HORIZON_ATTRS` (engine.py:710-718) containing `_horizon`, `_start_time`,
`_end_time`, `start_time`, `end_time`, `_frozen`, `_initialized`. Both `__setattr__`
(engine.py:720-731) and the new `__delattr__` (engine.py:733-738) consult it.

### 5.2 Mission checklist

Each item was executed as a probe against the extracted commit.

| Requirement | Probe | Result |
| --- | --- | --- |
| Horizon cannot be replaced through supported APIs | `setattr(r, "_horizon", …)` | **DEFENDED** — `AttributeError` |
| `_frozen` can no longer be disabled | `r._frozen = False` | **DEFENDED** — `AttributeError` |
| `_start_time` cannot be reassigned | `r._start_time = T-1h` | **DEFENDED** — `AttributeError` |
| `_end_time` cannot be reassigned | `r._end_time = T+2h` | **DEFENDED** — `AttributeError` |
| Public `start_time` cannot be reassigned | `r.start_time = T-1h` | **DEFENDED** — property + `AttributeError` |
| Public `end_time` cannot be reassigned | `r.end_time = T+2h` | **DEFENDED** — property + `AttributeError` |
| Boundary attributes cannot be deleted | `del` on all 7 names | **DEFENDED** — `AttributeError` on every one |
| Constructor reinitialization rejected | `r.__init__(…)` | **DEFENDED** — `RuntimeError`, boundary intact |
| Original boundaries authoritative after all attempts | re-read `start_time`/`end_time` | **DEFENDED** — unchanged |
| Runtime checks before ingestion/advancement | source inspection + probes | **DEFENDED** — checks precede all mutation |
| Out-of-horizon ticks cannot be accepted | `step()` on T+2h tick | **DEFENDED** on the supported path |
| Replay clock/snapshots cannot exceed end | `advance()` beyond end | **DEFENDED** on the supported path |

`_initialized` is also protected, so the `__init__` sentinel cannot be cleared to re-enable a
second initialization. Ordering is correct: `_initialized = True` is set before `_frozen =
True`, so the sentinel protects itself once the object is constructed.

### 5.3 Runtime enforcement (independent of the attribute guards)

`_process_one` (engine.py:763-844) performs, in this order and **all before any mutation of the
tick's state**:

1. terminal-state check (`_failed`) — raises `RuntimeError`;
2. bound check (`index >= len(records)`);
3. record unpack;
4. `require_utc(tick.source_timestamp)`;
5. horizon self-consistency (`start > end` → `ValueError`);
6. `ts < start` → `ValueError` (new in F3-R3);
7. `ts > end` → `ValueError`;
8. clock advance, then `replay_time > end` → `ValueError` (new placement: *before* the engine
   sees the tick).

Checks 6 and 8 are new. Check 8 in particular moved the replay-time invariant from *after*
ingestion (F3-R2) to *before* it, which is the correct direction — a tick can no longer be
presented to the engine at a replay time beyond the authorized end.

`advance()` (engine.py:876-910) additionally clamps: `target = min(self.end_time, clock + Δ)`.
That clamp means the supported advance path cannot even construct an over-end target.

The engine itself has **no** independent horizon knowledge (see §5.5).

### 5.4 Residual horizon exposure

Verified bypasses are reported in §6. Horizon enforcement is entirely replay-side; the
`MarketDataEngine` will ingest any tick it is handed (`ingest_replay_tick` has no horizon
check). Defense in depth therefore exists only at one layer.

### 5.5 Independent enforceability

**No.** The original authorized horizon is *not* independently enforceable against a caller
holding the replay object. The only artefacts of the original authorization are (a) the
`_ReplayHorizon` instance reachable at `replay._horizon`, (b) the rejected-tick filtering
already materialised into `records` at construction, and (c) the read-only properties. A
single `replay.__dict__` write replaces (a) and re-points (c) at the replacement. Nothing
outside the object retains the authorized boundary — no engine-side window, no signed token,
no closure. Because `records` is also writable (`replay.records = …` is unprotected), the
construction-time filter (b) is not a second line of defence either.

---

## 6. `__dict__` and attribute-mutation assessment

This section is the mission's mandatory adversarial challenge and produced the first HIGH.

### 6.1 Does the instance expose `__dict__`?

**Yes.** `grep -rn "__slots__" app/` returns nothing; no class in `app/` defines `__slots__`.
`HistoricalReplay` is an ordinary heap type, so every instance has a writable `__dict__`
containing `_horizon`, `_frozen`, `_initialized`, `replay_clock`, `replay_time`, `records`,
`index`, `results`, `rejections`, `_seen_full`, …

### 6.2 Probe results

```
C1 replay.__dict__['_horizon'] = malicious
   BYPASSED  -> end_time now 2026-03-01 14:00:00+00:00   (authorized end: 12:00:05)

C2 object.__setattr__(r, '_horizon', malicious)
   BYPASSED  -> end_time now 2026-03-01 14:00:00+00:00

C3 object.__setattr__(r._horizon, 'end_time', FAR)
   BYPASSED  -> end_time now 2026-03-01 14:00:00+00:00   (frozen dataclass not frozen
                                                          against object.__setattr__)

C4 out-of-horizon tick ingested after __dict__ swap
   BYPASSED  -> results=[(True, None), (True, None)]
                end_time=2026-03-01 14:00:00+00:00
                index=2
                replay_time=2026-03-01 14:00:00+00:00
```

C4 is the decisive one: it is not merely a mutable attribute, it is a **complete horizon
expansion with ingestion**. After the swap, a tick at T+2h — 1h59m55s beyond the authorized
inclusive end of T+5s — was accepted by the engine (`result[0] is True`), the index advanced to
2, and the replay clock and `replay_time` both reached T+2h. The invariant "replay clock and
snapshots cannot exceed the original end" is violated in the same step.

C1 requires no privileged primitive:

```python
replay.__dict__["_horizon"] = _ReplayHorizon(T, T + timedelta(hours=2))
```

That is ordinary attribute access plus a mapping write. It is strictly *less* privileged than
`object.__setattr__`, which the module explicitly documents as outside its boundary
(engine.py:629-631, 722-724). The documentation therefore under-enumerates the threat surface:
it names `object.__setattr__` and monkey-patching, but not `__dict__` / `vars()`, which reach
the same state with no dunder API call at all.

### 6.3 Slot design

There is no slot design. No `__slots__` declaration exists in the entire `app/` package
(`grep -rn "__slots__" app/` → no matches). Had `HistoricalReplay` declared
`__slots__ = ("_horizon", "_frozen", …)`, the `__dict__` route in C1 would disappear; it would
not by itself close C2/C3, but it would remove the *unprivileged* route and make the documented
boundary accurate about what remains.

### 6.4 Subclass construction

A subclass that clears `_HORIZON_ATTRS` and tries to reassign does **not** widen the horizon
(probe C5: `AttributeError`, because `_end_time` is a data-less property and `__setattr__`
still blocks `_horizon`). A subclass that overrides `__setattr__`, `_process_one` or `advance`
obviously can — but defining a class is code execution, which the design documents as outside
the boundary, and the mission instructs not to conflate that with ordinary API misuse. I agree
and do **not** count subclass overrides as a finding. Subclass *construction* itself is safe.

### 6.5 Judgment

`object.__setattr__` (C2, C3) is the documented out-of-scope primitive and I do not charge it
as a defect. `replay.__dict__["_horizon"] = …` (C1/C4) is different in kind: it is plain data
access on a public attribute, needs no special function, and is exactly the kind of operation a
normal caller or a legacy helper could perform without intending to bypass security. The
mission asked specifically whether this closes the relevant bypass. **It does not.** Recorded
as HIGH-1 of this audit (F3R3-H-1 in §13).

---

## 7. Exception-safety assessment

### 7.1 Structure

F3-R3 replaces F3-R2's inline `_failed = True` blocks with a single `_terminal()` helper
(engine.py:847-863) that sets `_failed`, appends a rejection carrying `repr(exc)` and appends a
`(False, reason)` result. `_process_one` wraps the fallible body in try/except and re-raises
after terminating. `index += 1` is now the **last** mutation (engine.py:842) — after result
recording, after candle completion. That is the correct fix for F3-R2 HIGH-2 and it holds.

### 7.2 Eight mandated failure points

| # | Failure point | Probe | Observed behaviour |
| --- | --- | --- | --- |
| 1 | Engine failure before mutation | `StubEngine` raising on entry | terminal, `index` 0, `results == [(False,'ENGINE_EXCEPTION')]`, retry `RuntimeError`, `calls == 1` — **PASS** |
| 2 | Engine failure after partial mutation | engine increments its own counter then raises | terminal, `index` 0, error preserved, retry blocked, `calls == 1` — **PASS** |
| 3 | Candle completion failure | `complete_replay_candles` raises | terminal, **`index` 0 not advanced** (F3-R2 left it at 1), reason `CANDLE_COMPLETION_EXCEPTION`, `advance`+`step` both blocked, no duplicate ingest — **PASS** |
| 4 | Result creation failure | engine returns malformed/raising `_fingerprint` | caught by outer handler → terminal — **PASS** |
| 5 | Result recording failure | `results` = list whose first `append` raises | terminal, `index` 0, retry blocked, `calls == 1` — **PASS** |
| 6 | Rejection recording failure | `record_replay_rejection` raises (both paths, incl. non-`MarketTick` record) | terminal, `index` 0 — **PASS** |
| 7 | Snapshot failure | `snapshot_at_replay_time` failure propagates | no replay mutation, no index advance; state consistent — **PASS** |
| 8 | Clock advancement failure | replay time over end before ingest | `ValueError` raised **before** the engine sees the tick — **PASS** |

Post-step candle completion in `advance()` is likewise wrapped (engine.py:902-909) and promotes
to terminal, using `self.index` as the position since no single tick is implicated.

### 7.3 "Do not assume moving `index += 1` solves everything"

Agreed, and it does not, for a reason that is the second finding:

```
D1  r._failed = False          BYPASSED  -> _failed now False
D2  del r._failed              BYPASSED  -> _failed now <absent>
D3  r.__dict__.pop("_failed")  BYPASSED  -> _failed now <absent>
```

`_failed` is **not** in `_HORIZON_ATTRS`, so neither `__setattr__` nor the new `__delattr__`
inspects it. `replay._failed = False` is one assignment, no dunder, no dict write — the exact
operation class F3-R2 graded HIGH-1 (`replay._frozen = False`). The remediation added `_frozen`
and `_initialized` to the guarded tuple but omitted `_failed`, which is the state its own
`_terminal()` docstring calls "permanent".

Consequence, probe E6 — engine failure after partial mutation, then the one-line clear:

```
state after failure: index=0 failed=True accepted=1
seen={('S','EURUSD'): {('S','EURUSD', 2026-03-01 12:00+00:00, 1)}}

after r._failed = False and resuming:
calls=2 accepted=2 index=2 results=[(False,'ENGINE_EXCEPTION'),
                                    (False,'DUPLICATE_TICK'),
                                    (True,'ACCEPTED')]
```

The tick whose engine ingest half-succeeded is now relabelled `DUPLICATE_TICK`, the index
advances past it, and processing continues over a partially mutated engine. A failed tick has
been silently consumed — precisely the F3-R2 HIGH-2 property. The `_seen_full` de-duplication
prevents a *second* engine ingest of that tick, which limits the damage to state divergence
rather than duplicate execution, but the fail-stop guarantee itself is gone.

Everything in §7.2 remains true *while `_failed` stands*. The fail-stop logic is correct; its
immutability is not.

### 7.4 Consistency after failure (terminal state intact)

Index, clock, accepted-tick accounting, candle state and results are mutually consistent in
every failure probe **without** clearing `_failed`. Index does not advance, exactly one result
is appended, the original exception is preserved in the rejection's `error` field as
`repr(exc)`, and repeated `step`/`advance` raise `RuntimeError: replay is in terminal failed
state`. Test `test_terminal_failure_preserves_original_error` covers the preservation claim and
passes.

### 7.5 Non-terminal raising paths (residual)

`require_utc(tick.source_timestamp)` and the three pre-ingest boundary `ValueError`s
(engine.py:790-806) raise *outside* the terminal wrapper. None of them mutates state, so none
can cause a silent advance or a duplicate — the replay is simply stuck at that index and will
raise identically on every retry. This is fail-closed, not fail-stop, and I do not raise it as
a finding; it is recorded as INFORMATIONAL (I-2) because a stuck replay is not
distinguishable from a hung one by the caller.

---

## 8. Alternate entry-point review

Complete caller inventory (`grep -rn "\.step(\|\.advance(\|_process_one\|_terminal(" app/ tools/`):

| Symbol | Sites |
| --- | --- |
| `_process_one` | engine.py:763 (def), :873 (`step`), :895 (`advance` loop) |
| `_terminal` | engine.py:779, :814, :821, :831, :840, :908 |
| `step()` | internal only |
| `advance()` | `app/strategy/replay.py:114` — the single production caller |

There is exactly one production entry point: `replay_market_data` → `replay.advance`. Both
`step` and `advance` independently re-check `_failed` at entry
(engine.py:866-871, 876-881), and `_process_one` re-checks again (engine.py:766-770), so the
guard is triply redundant on the supported path.

`replay_market_data` (replay.py:87-147) now enforces, in order:

1. `step_seconds` validation;
2. `isinstance(replay, HistoricalReplay)` — rejects duck-typed objects (probe J1: `ValueError`),
   so the mission's "invalid replay objects are rejected" holds;
3. explicit `start_time`/`end_time` present;
4. `replay_clock is not None`;
5. **`replay._failed`** → `ValueError` (new);
6. mandatory `advance`, then **`require_utc(now) > replay.end_time`** → `ValueError` (new);
7. per-symbol scan guarded by `last_seen` and a 10,000,000-step guard.

No alternate supported API bypasses the checks. There is no path that ingests a tick without
passing the horizon test, and no `except` in `replay_market_data` that swallows a replay
failure — the only `try/except` there is `ValueError` on the optional M5 series, which is a
legitimate "not enough history yet" continuation and not a replay-state error.

One observation: the terminal-state check in `replay_market_data` reads `replay._failed` via
`getattr`. Because `_failed` is clearable (§7.3), this guard is bypassable by the same single
assignment, which is what makes finding F3R3-H-2b reachable through the *supported* production
entry point, not only through direct `step`/`advance` calls.

---

## 9. CI verification

### 9.1 The workflow is real and correctly configured

The workflow file is `.github/workflows/apex-offline-quality.yml` (note: not
`offline-quality.yml`, which is the name used in my F3-R2 report — the file was always this
one). Hermes's claim is **accurate**:

```yaml
jobs:
  offline-tests:
    defaults:
      run:
        working-directory: APEX-1M-Foundation-Remediated-v0.3.0
```

Job-level `defaults.run.working-directory` pins every step to the nested project. This closes
F3-R2 MEDIUM-2. Each step was then checked against the actual tree:

| Step | Command | Resolves? |
| --- | --- | --- |
| Install test dependency | `python -m pip install -r requirements-ci.txt` | yes — `requirements-ci.txt` exists in the nested project (`pytest==8.4.2`) |
| Canonical suite | `python -m pytest -q tests` | yes — `917 passed, 1 skipped`, exit 0 |
| Evidence deps | `-r design/evidence-interface-v1.0.1/requirements.txt` | yes — `cryptography>=41,<51` |
| Evidence suite | `pytest -q tests` (explicit `working-directory`) | yes — `134 passed` |
| Compile | `python -m compileall -q app tests tools` | yes — exit 0 |
| App static audit | `python tools/static_audit.py` | yes — `PASS (86 app modules)` |
| Evidence static audit | `python tools/static_audit.py` (explicit dir) | yes — `PASS (0 findings)` |
| Mutation checks | `python tools/mutation_checks.py` | **runs, but exits 1** — see §9.3 |

### 9.2 Nested vendored copies do not pollute collection

The repository root contains `_work/`, `baseline_v101/` (with `APEX-1M-Trade-Simulation-Engine-v1.0.3` and `-v1.0.1`)
and the canonical `APEX-1M-Foundation-Remediated-v0.3.0/`. Under the F3-R2 configuration
(root-level invocation, no `working-directory`) these caused `Interrupted: 454 errors during
collection`. With the pinned working directory they are simply out of scope: `pytest -q tests`
collects only `APEX-1M-Foundation-Remediated-v0.3.0/tests`. No legitimate test is excluded —
the collected count (917) equals the sum of every test file in that directory, and the new
F3-R3 file (33) plus F3-R2 (20) plus F3-R1 (22) are all inside it.

The `paths:` filters (`APEX-1M-Foundation-Remediated-v0.3.0/**`, `.github/workflows/**`) also
prevent a push that touches only `_work/` from consuming CI minutes.

### 9.3 The mutation gate is red

```
$ python tools/mutation_checks.py ; echo $?
  ...
  Detected 19/21 targeted mutations
  R04_evidence_id_uniqueness: INVALID_MUTATION (exit 1)
  R04_capture_id_uniqueness: INVALID_MUTATION (exit 1)
1
```

Hermes reports "Mutation tests: 21/21 killed". **Not reproducible.** The gate detects 19 of 21
and exits **1**, so the `Run evidence-interface mutation regression checks` step fails and the
job is red. (38 "KILLED" lines appear because a mutation is reported killed if any of several
sub-checks fail; the script's own authoritative tally is 19/21.)

The two failing mutations are in `design/evidence-interface-v1.0.1`, which F3-R3 did not touch,
so this is a **pre-existing** defect rather than an F3-R3 regression. It nonetheless matters
for acceptance: the mission asks to confirm the workflow would pass, and it would not.

### 9.4 Note on CI reality

The workflow triggers only on `feature/market-data-engine-v1.0.0` pushes and on PR paths. The
audited commit lives on `remediation/f3-r3-replay-security`, unpublished, so **no CI run exists
for this revision**. All CI statements here are local reproductions of the workflow commands,
not observed GitHub results.

---

## 10. Regression verification

| Guarantee | Evidence | Result |
| --- | --- | --- |
| F2 mandatory boundaries in `build_market_data_engine()` | `app/pipeline/orchestrator.py` unchanged by this diff; requires explicit `ReplayClock` (orchestrator.py:117-118), mandatory `start`/`end`, inclusive filtering | intact |
| F2 file byte-identity | `sha256(app/pipeline/orchestrator.py)` = `5c9782b5183701f199d1b40c06d222f326b30b13776aaf8e4710f8ebfd7a2d1d` — **identical to the F3-R2 audited value** | intact |
| F3-R1 mandatory `HistoricalReplay` boundaries | constructor rejects missing/naive/reversed boundaries before tick inspection | intact |
| F3-R1 pre-advance validation | `start`/`end` validated before the tick loop (engine.py:644-648) | intact |
| F3-R1 inclusive horizon filtering | `ts < start` / `ts > end` filters at construction; probes confirm boundaries inclusive | intact |
| F3-R1 replay-clock restrictions | monotonicity test passes; `advance` clamps to `end` | intact on supported path (see F3R3-M-1 for the `replay_clock` replacement gap) |
| F3-R1 test file | `tests/test_f3_r1_replay_horizon.py` → **22 passed** | intact |
| F3-R2 test file | `tests/test_f3_r2_replay_integrity.py` → **20 passed** | intact |
| Protected-file integrity for `engine.py`/`replay.py` | 14 entries in both tables, 0 mismatches: `engine.py = 30751fd47f501e9b582ec6fa94b1a3c5ea16348d00c57ee0efe1b1a125432faa`, `replay.py = 9d053b8d947e3a5f49aa24de7189f17935def663f1d146c48734132040b6b21a` | meaningful — see below |
| Evidence provenance | rejection records carry `position`, `tick`, `reason`, `error = repr(exc)` | intact, improved |
| SHADOW_SIM-only architecture | `app/pipeline/config.py:43-46`, `app/pipeline/approval.py:112-117` refuse any non-`SHADOW_SIM` mode | intact |
| No broker / MT5 / network / execution | `grep` for `MetaTrader5`, `mt5`, `requests`, `urllib`, `socket`, `http.client` in `app/` returns only comments and two `NotImplementedError` protocol stubs (`providers.py:144-145`) | intact |

**On protected-hash meaningfulness.** An integrity table that the same commit rewrites is
weaker evidence than one that is stable, and a reviewer is right to discount it. Here it is
still meaningful because: (a) the value changes are confined to exactly the two files the diff
legitimately modifies, (b) membership did not change (14 entries before and after), (c) the
hashes are checked from a committed test that the implementation did not delete or weaken, and
(d) all 14 were independently recomputed by me and match. It pins the exact reviewed bytes, so
any post-review edit to either file fails the suite. It does **not** protect against the
bypasses in §6/§7, which live inside the hashed bytes.

---

## 11. Adversarial test matrix

50 auditor probes; 40 defended, 10 bypassed. Full output: `/tmp/f3r3audit/probe_r3.py`
(target) and `/tmp/f3r3audit/probe_baseline.py` (F3-R2 baseline, for like-for-like contrast).

Horizon = `[2026-03-01T12:00:00Z, 2026-03-01T12:00:05Z]` (inclusive); attack tick at `T+2h`.

| ID | Attack | F3-R2 baseline | F3-R3 | Verdict |
| --- | --- | --- | --- | --- |
| A1 | `r._frozen = False` | succeeded | `AttributeError` | **closed** |
| A2 | `r._initialized = False` | n/a | `AttributeError` | closed |
| A3 | `r._start_time = T-1h` | succeeded | `AttributeError` | **closed** |
| A4 | `r._end_time = T+2h` | succeeded | `AttributeError` | **closed** |
| A5 | `r.start_time = T-1h` | succeeded | `AttributeError` | closed |
| A6 | `r.end_time = T+2h` | succeeded | `AttributeError` | closed |
| A7 | `r._horizon = malicious` | n/a | `AttributeError` | closed |
| A8-A14 | `del` on all 7 boundary names | succeeded | `AttributeError` ×7 | **closed** |
| B1 | `r.__init__(ticks, T-1h, T+2h)` | succeeded | `RuntimeError`, boundary intact | **closed** |
| B2 | boundary after reinit attempt | widened | unchanged | closed |
| C1 | `r.__dict__["_horizon"] = malicious` | n/a (no `_horizon`) | **succeeded** | **OPEN (H-1)** |
| C1b | `r.__dict__["_end_time"] = FAR` | succeeded | n/a (`_end_time` is a property; dict write is shadowed by the property, so `end_time` still reads `_horizon`) | closed for R2's exact shape |
| C2 | `object.__setattr__(r, "_horizon", …)` | n/a | succeeded | out of documented boundary |
| C3 | `object.__setattr__(r._horizon, "end_time", …)` | n/a | succeeded | out of documented boundary |
| C4 | ingest T+2h tick after C1 | n/a | **ingested**, `index=2`, `replay_time=T+2h` | **OPEN (H-1)** |
| C5 | subclass clearing `_HORIZON_ATTRS` | n/a | `AttributeError` | closed |
| D1 | `r._failed = False` | succeeded | **succeeded** | **OPEN (H-2)** |
| D2 | `del r._failed` | n/a | **succeeded** | **OPEN (H-2)** |
| D3 | `r.__dict__.pop("_failed")` | n/a | succeeded | OPEN (H-2) |
| E1-E5 | engine raises before mutation | terminal | terminal, index 0, no retry | fixed |
| E6 | engine raises **after** partial mutation, then `_failed=False` | n/a | **resumes**, failed tick relabelled `DUPLICATE_TICK`, `index` → 2 | **OPEN (H-2)** |
| F1-F4 | candle completion raises | index already **1** | index **0**, `_failed`, reason recorded | **fixed** |
| F5-F7 | retry after candle failure | raised again (but index had advanced) | `RuntimeError`, `calls == 1` | **fixed** |
| G1-G4 | result recording raises | n/a | terminal, index 0, no retry | fixed |
| H1-H2 | rejection recorder raises on invalid record | n/a | terminal, index 0 | fixed |
| I1-I3 | post-step candle failure in `advance` | n/a | terminal, subsequent advance rejected | fixed |
| J1 | `replay_market_data` on failed/duck-typed replay | accepted duck types | `ValueError` | **fixed** |
| J2 | `r.replay_time = T+2h` | succeeded | succeeded (not enforced; recomputed from clock on every tick) | **M-1** |
| J3 | replace `replay_clock` with an earlier one | succeeded | **clock rewound** `T+4s → T+0s` | **M-1** |
| K | horizon after all A/B attempts | widened | authoritative | closed |

The two entries that decide the verdict are **C4** (horizon expansion with ingestion through
plain `__dict__` access) and **E6** (terminal state cleared with one plain assignment, failed
tick silently consumed).

---

## 12. Test evidence

All commands run from `/tmp/f3r3audit/f3r3/APEX-1M-Foundation-Remediated-v0.3.0` (the extracted
commit), Python 3.9.6, pytest 8.4.2, macOS. "Reproduced" = I ran it myself on the audited bytes.

| # | Claim (Hermes) | Command | Result | Status |
| --- | --- | --- | --- | --- |
| 1 | 917 passed, 1 skipped | `python3 -m pytest -q tests` | **917 passed, 1 skipped** in 108.11s, exit **0** | **reproduced exactly** |
| 2 | F3-R3 adversarial: 33 passed | `pytest -q tests/test_f3_r3_replay_security.py` | **33 passed**, exit 0 | **reproduced** |
| 3 | Static audit PASS, 86 modules | `python3 tools/static_audit.py` | `STATIC AUDIT: PASS (86 app modules parsed; offline boundary and migration call graph clean)`, exit 0 | **reproduced** |
| 4 | Compileall PASS | `python3 -m compileall -q app tests tools` | exit **0** | **reproduced** |
| 5 | Evidence-interface 134 passed | `pytest -q tests` in `design/evidence-interface-v1.0.1` | **134 passed**, exit 0 | **reproduced** |
| 6 | 112 subtests | see §12.1 | **not reproducible** | **unverified** |
| 7 | Mutation 21/21 killed | `python3 tools/mutation_checks.py` | **19/21 detected**, 2 `INVALID_MUTATION`, exit **1** | **not reproduced — contradicts claim** |
| — | F3-R1 suite | `pytest -q tests/test_f3_r1_replay_horizon.py` | 22 passed | independently run |
| — | F3-R2 suite | `pytest -q tests/test_f3_r2_replay_integrity.py` | 20 passed | independently run |
| — | Safety boundaries | `pytest -q tests/strategy/test_safety_boundaries.py` | 20 passed | independently run |
| — | Offline simulation | `pytest -q tests/simulation/test_simulation_offline.py` | 5 passed | independently run |
| — | EI static audit | `python3 tools/static_audit.py` in EI dir | `PASS (0 finding(s))` | independently run |
| — | Protected hashes | recomputed all 14 | 0 mismatches | independently run |

Suite arithmetic closes: 884 (F3-R2 baseline) + 33 = 917. Consistent with an additive-only
change, corroborating that no test was removed to make the suite pass.

### 12.1 The 112-subtest claim

`python3 -c "import pytest_subtests"` → `ModuleNotFoundError: No module named 'pytest_subtests'`.
Without the plugin, `unittest.TestCase.subTest` blocks are not counted or reported as subtests;
the JUnit XML records `tests="134"` and no `subtests` attribute. The 134 **test** count is
confirmed; the "112 subtests" figure cannot be observed in this environment. Identical
limitation to the F3-R2 audit. Not a security issue; recorded as INFORMATIONAL (I-1) so the
claim is not mistaken for verified.

### 12.2 What the new test file does and does not cover

33 tests, well written, asserting properties rather than exception types (docstrings name the
security property). Covered: all seven boundary reassignments, all deletion routes, config
replacement, reinitialisation, reversed boundaries, out-of-horizon filtering at all three
points, replay-time-after-advance, clock monotonicity, snapshots, candle-end cap, runner
rejection, engine-fails-before/after-mutation, candle failure, result-recording failure,
repeated advancement, duplicate processing/results, index-clock consistency, error
preservation, snapshot failure, and four CI-hygiene checks (canonical command, discovery,
static audit, requirements file).

Not covered — the two gaps that matter:

* **No test asserts `_failed` is immutable.** `grep "_failed" tests/test_f3_r3_replay_security.py`
  yields only `assert replay._failed is True` (six occurrences); nothing tries to clear it.
* **No test exercises `__dict__` or `object.__setattr__` on `_horizon`.** The module docstring
  on line 9 mentions `object.__setattr__` as out of scope, but no test proves the boundary
  holds for the operations the design claims to stop.

`test_replace_configuration_object_is_blocked` (line 176) uses `setattr(replay, "_horizon", …)`
only — the supported path — so it passes while the `__dict__` path stays open.

---

## 13. Findings by severity

### 13.1 Summary

| ID | Severity | Title |
| --- | --- | --- |
| F3R3-H-1 | **HIGH** | Authorized horizon replaceable through `replay.__dict__["_horizon"]`; out-of-horizon ticks then ingested |
| F3R3-H-2 | **HIGH** | Terminal failed state clearable by plain `replay._failed = False` (or `del`); failed tick silently consumed |
| F3R3-M-1 | MEDIUM | `replay_clock` replaceable and `replay_time` writable — clock can be rewound |
| F3R3-M-2 | MEDIUM | Evidence-interface mutation gate red: 19/21, exit 1; "21/21 killed" not reproducible |
| F3R3-M-3 | MEDIUM | Audited commit unpublished; branch name misspelled in the implementation report |
| F3R3-L-1 | LOW | No test covers `_failed` immutability or the `__dict__` route |
| F3R3-L-2 | LOW | Threat-boundary documentation omits `__dict__`/`vars()` |
| F3R3-I-1 | INFO | "112 subtests" not reproducible (`pytest-subtests` absent) |
| F3R3-I-2 | INFO | Pre-ingest boundary errors are fail-closed but not fail-stop |
| F3R3-I-3 | INFO | `_ReplayHorizon` frozen-ness does not survive `object.__setattr__` (documented, out of scope) |

**No CRITICAL findings.**

### 13.2 F3R3-H-1 — Horizon replaceable through `__dict__` (HIGH)

**Location:** `app/market_data/engine.py:614-751` (class `HistoricalReplay`, no `__slots__`).

**Claim under test:** "The horizon is now immutable … cannot be enlarged, shrunk, replaced, or
deleted through ordinary Python attribute operations" (engine.py:625-631) and "the single
source of truth" (engine.py:616-617).

**Evidence:**

```python
r = HistoricalReplay([tick], T, T + timedelta(seconds=5))          # authorized end T+5s
r.__dict__["_horizon"] = _ReplayHorizon(T, T + timedelta(hours=2))
r.end_time                      # -> 2026-03-01 14:00:00+00:00     (authorized: 12:00:05)
r.__dict__["records"] = ((0, tick_T), (1, tick_T_plus_2h))
# stepping: results [(True, None), (True, None)], index 2, replay_time T+2h
```

**Impact:** the authorized inclusive window is bypassable with one mapping write by any caller
holding the replay object. Ticks up to the attacker-chosen end are ingested, the replay clock
and `replay_time` exceed the authorized end, and completed candles / snapshots are produced for
that extended window. This is the F3-R2 HIGH-1 outcome reached by a *less* privileged operation
than the one the design documents as out of scope.

**Mitigating facts:** `replay.records` must also be widened (records were filtered at
construction), so the attack requires two writes when ticks beyond the horizon were originally
supplied; and the write is deliberate — it is not something a well-behaved caller does by
accident. These do not change the grade, because the equivalent F3-R2 primitive
(`_frozen = False`) was likewise deliberate and was graded HIGH.

**Recommended remediation (not implemented — read-only mission):**

1. `__slots__` on `HistoricalReplay` including `_horizon`, so no `__dict__` exists; or
2. store the horizon in a module-private registry keyed by `id()`/the instance with a
   `WeakKeyDictionary` the instance cannot hand out; and
3. make `records`/`ticks` read-only views so construction-time filtering cannot be undone.

Option 1 is the smallest and also fixes F3R3-L-2's documentation accuracy.

### 13.3 F3R3-H-2 — Terminal state clearable by ordinary assignment (HIGH)

**Location:** `app/market_data/engine.py:710-718` (`_HORIZON_ATTRS` omits `_failed`),
`:720-738` (`__setattr__`/`__delattr__` consult only that tuple).

**Claim under test:** "Terminal failure cannot be cleared through normal APIs" (mission §5) and
`_terminal`'s "the failure is made terminal instead of retried" (engine.py:847-852).

**Evidence:**

```
r._failed = False     -> succeeds, _failed is now False
del r._failed         -> succeeds, _failed is now <absent>
```

Resumption after an engine fault that had already mutated engine state (probe E6):

```
before: index=0  _failed=True  engine.accepted=1
after r._failed=False, resume:
  results = [(False,'ENGINE_EXCEPTION'), (False,'DUPLICATE_TICK'), (True,'ACCEPTED')]
  index   = 2      engine.calls = 2   engine.accepted = 2
```

**Impact:** the determinism guarantee of F3-R3 fails at its final link. A tick whose engine
ingest half-succeeded is re-presented, matched by `_seen_full`, recorded as
`DUPLICATE_TICK`, and stepped over — a *silent* advance past a failed tick, with the engine
left partially mutated. It is the F3-R2 HIGH-2 property (silent advancement past a failure)
reintroduced by a different route. `replay_market_data`'s new guard is defeated by the same
assignment, so the production entry point is affected too.

**Why HIGH and not MEDIUM:** `replay._failed = False` is the identical syntactic class as
`replay._frozen = False`, which was graded HIGH in F3-R2 and which this very commit exists to
block. The omission is one identifier in a tuple that already contains `_frozen` and
`_initialized`. Leaving it open means the failure mode the mission calls out — "Terminal
failure cannot be cleared through normal APIs" — is still false.

**Recommended remediation:** add `"_failed"` to `_HORIZON_ATTRS` (one-line, but note the name is
then semantically wrong — rename to something like `_GUARDED_ATTRS`), and add a test that
assignment *and* deletion of `_failed` raise after a real failure.

### 13.4 F3R3-M-1 — Replay clock replaceable; clock rewind possible (MEDIUM)

`replay_clock` and `replay_time` are not in `_HORIZON_ATTRS`.

```
J2  r.replay_time = T+2h        -> accepted (value then recomputed from the clock each tick,
                                   so it does not itself widen ingestion, but `progress()`
                                   and any external reader see a fabricated virtual time)
J3  r.replay_clock = ReplayClock(T)   (after advancing to T+4s)
    r.advance(engine, 0) -> replay_time  12:00:04  ->  12:00:00
```

The clock rewound: `advance()` computes `target = min(end, clock.now() + 0)` from the *replaced*
clock and calls `set(max(now, target))`. F2/F3-R1 mandate a monotonically non-decreasing replay
clock; a replaced clock breaks it. Downstream, a rewound `replay_time` makes
`replay_market_data` rescan an earlier virtual instant (its `last_seen` guard limits duplicate
`ScanResult` emission per symbol, which is why this is MEDIUM rather than HIGH). A simpler
`replay.replay_clock = ReplayClock(FAR)` is refused by the pre-ingest `replay_time > end` check,
so this is a rewind, not an expansion.

**Recommended remediation:** guard `replay_clock` (and consider `replay_time`) the same way as
the horizon, or make `replay_clock` a read-only property over a private field advanced only by
`_process_one`/`advance`.

### 13.5 F3R3-M-2 — Mutation gate is red; "21/21 killed" inaccurate (MEDIUM)

`python3 tools/mutation_checks.py` → `Detected 19/21 targeted mutations`, two
`INVALID_MUTATION` (`R04_evidence_id_uniqueness`, `R04_capture_id_uniqueness`), **exit 1**. The
CI step `Run evidence-interface mutation regression checks` therefore fails. Pre-existing in
`design/evidence-interface-v1.0.1` (untouched by F3-R3), but it means the workflow cannot go
green, and it means the implementation report's "21/21 killed" was not verified by its author.

### 13.6 F3R3-M-3 — Unpublished commit; branch misspelled in report (MEDIUM)

`git ls-remote origin | grep -c a42eff0` = 0. No remote branch contains the commit. Hermes
reports `remediation/f3-r3-replay_security` (underscore) while the actual ref is
`remediation/f3-r3-replay-security`. Identity is still unambiguous via SHA and
`git branch --contains`, but a third party cannot re-verify from GitHub, and the reported ref
name does not resolve — both were findings in F3-R2 as well (MEDIUM-3 there). Unchanged.

### 13.7 F3R3-L-1 — Test coverage gap (LOW)

The 33 new tests are genuinely adversarial and property-based, but neither HIGH finding would
have been caught: nothing tries to clear `_failed`, and nothing touches `__dict__`. Adding the
tests recommended in §13.2/§13.3 would have converted both findings into red tests.

### 13.8 F3R3-L-2 — Documentation under-enumerates the boundary (LOW)

`engine.py:629-631` and `:722-724` state that "arbitrary in-process code execution
(`object.__setattr__`, monkey-patching) remains outside this protection boundary". `__dict__`
and `vars()` are neither, yet reach the same state (probe C1) with no privileged call. Either
close the route (`__slots__`) or name it explicitly.

### 13.9 Informational

* **I-1** "112 subtests": `pytest-subtests` is not installed; JUnit records
  `tests="134"` with no subtests. Unverifiable here, not a security issue.
* **I-2** Pre-ingest `ValueError`s (`require_utc`, `ts < start`, `ts > end`,
  `replay_time > end`) raise outside the terminal wrapper. They mutate nothing, so the replay
  cannot silently advance — it stalls at that index and re-raises forever. Fail-closed, but a
  caller cannot distinguish "stuck" from "paused" without inspecting `progress()`.
* **I-3** `@dataclass(frozen=True)` does not survive `object.__setattr__` (probe C3). This is
  the documented out-of-scope primitive and is not charged as a finding; noted so that the
  "frozen" adjective is not read as a security guarantee.

---

## 14. Residual risks

1. **In-process attackers always win.** Both remaining HIGH findings are instances of the same
   structural truth: a Python object that any caller can hold cannot be made tamper-proof
   against that caller without `__slots__`/C-level encapsulation or a trust boundary that
   removes the object from the untrusted process. The remediation reduces but cannot eliminate
   this class; that is acceptable only if the contract says so precisely — which §13.8 says it
   currently does not.
2. **Single-layer horizon enforcement.** `MarketDataEngine` has no horizon of its own; if any
   future caller invokes `ingest_replay_tick` directly with an out-of-window timestamp, nothing
   stops it. Defence in depth would put the window on the engine too.
3. **`records`/`ticks`/`index` are entirely unprotected.** Construction-time filtering is the
   only defence for `records`; after a `__dict__`/attribute write it is gone. `index` can be
   set backwards to replay a window a second time (no state check prevents it).
4. **CI not authoritative for this revision.** No GitHub run exists for `a42eff06`; and the
   mutation step would fail anyway (M-2).
5. **Protected-hash table rewritten in the same commit.** Meaningful as a pin on the reviewed
   bytes (§10), not as an independent attestation.
6. **Standing, unrelated issue:** a GitHub personal-access token (`gho_…`) was printed in
   plaintext during an earlier session's credential lookup. Revocation remains outstanding and
   is outside the scope of this audit.
7. **Unpublished target.** No remote platform can verify these findings against the same commit
   until the branch is pushed.

---

## 15. Final verdict

# FAIL

Applying the mission's own PASS criteria:

| Criterion | Result |
| --- | --- |
| Exact commit identity verified | **PASS** — SHA, parent, parents' tree, tree, branch all exact |
| Both original HIGH findings closed | **FAIL** — index-advance defect closed (F), `_frozen`/`_end_time` routes closed (A); but terminal state clearable (H-2) and horizon replaceable via `__dict__` (H-1) |
| No practical ordinary-API horizon bypass | **FAIL** — `replay.__dict__["_horizon"] = …` then an out-of-horizon tick is ingested (C4) |
| Deterministic fail-stop behaviour | **FAIL** — correct while `_failed` stands (§7.2, all eight failure points), but defeatable with `replay._failed = False` (D1/E6) |
| All F2/F3-R1/F3-R2 guarantees preserved | **PASS** — 22 + 20 + 20 + 5 targeted tests pass; `orchestrator.py` byte-identical; SHADOW_SIM-only and no-connectivity greps clean |
| Protected-file integrity meaningful | **PASS with caveat** — 14/14 hashes recomputed and match; table rewritten in-commit (see §10) |
| CI verification complete | **FAIL** — workflow structure and working directory correct (§9.1-9.2, F3-R2 MEDIUM-2 closed) but the mutation step exits 1 and no CI run exists for this commit |
| No unresolved critical or high findings | **FAIL** — two HIGH |
| Reproducible test evidence | **PASS with one discrepancy** — 917/1, 33, 86 modules, compileall, 134, 22, 20 all reproduced exactly; "112 subtests" unverifiable; "21/21 killed" contradicts the observed 19/21 |

FAIL, not PASS WITH CONDITIONS, because the two unresolved HIGH findings sit inside the exact
two properties this remediation exists to establish. Conditions are for residual risk accepted
by the owner; these are the substance of the mission.

### 15.1 Credit where it is due

This is a real and competent remediation, not a cosmetic one. F3-R2's reported exploits are all
dead on the supported path: `_frozen` cannot be disabled, no boundary can be reassigned or
deleted, configuration replacement and reinitialisation are rejected, the index no longer
advances on candle-completion failure (proven: baseline 1, F3-R3 0), five separate failure
points now enter a terminal state with the original exception preserved, `replay_market_data`
rejects terminal and malformed replays, and the CI working-directory defect from F3-R2 is
fixed. The new suite is property-based rather than exception-type-based — a genuine improvement
in test quality.

The gap is narrow and mechanical: one missing identifier in an existing tuple, and one missing
`__slots__` declaration. Both are enumerated in §13.2/§13.3.

### 15.2 What a PASS would require

1. `_failed` added to the guarded attribute set (assignment **and** deletion rejected), with a
   regression test that attempts both after a real failure.
2. The `__dict__` route closed — `__slots__` on `HistoricalReplay` (including `_horizon`), or an
   equivalent store the instance cannot hand out — with a test that attempts
   `replay.__dict__["_horizon"] = …` and asserts no out-of-horizon tick is ingested.
3. `replay_clock` guarded or made a read-only property, with a rewind test.
4. Mutation gate green (21/21 or the two `INVALID_MUTATION` entries fixed) **or** CI corrected
   so the step reflects reality, and the "21/21" claim corrected.
5. Branch published so the commit is externally verifiable.
6. Re-run of this audit against the new commit, from identity verification.

---

## 16. Confirmation of no modifications

I made **no** changes of any kind to the repository, its branches, its history, its working
tree, its tests, its documentation, its configuration or any external system.

* **No source, test or document file was created, edited or deleted** in the repository. The
  only file written inside the repository is this report,
  `F3_R3_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md`, an untracked file at the repository root —
  outside every tracked source tree, as the mission requires, consistent with the F3-R1 and
  F3-R2 reports already present there.
* **No commit, branch, tag, rebase, merge, reset, checkout, stash or push** was performed. The
  target branch `remediation/f3-r3-replay-security` still points at
  `a42eff06b6342acb9a6cccf5e2b3a76374b8e98a` before and after the audit.
* **No checkout of the audited commit.** All code under review was materialised with
  `git archive <commit> | tar -x` into `/tmp/f3r3audit/{f3r2,f3r3}`. The working tree was never
  switched; `HEAD` remained `fix/int001-r8-rejection-provenance` @ `7dfc777` throughout.
* **All pre-existing working-tree changes preserved.** `git status --porcelain` before and after
  is identical:

  ```
   M APEX-1M-Foundation-Remediated-v0.3.0/tests/pipeline/test_pipeline_portfolio.py
  ?? F3_R1_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md
  ?? F3_R2_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md
  ```

  The modified file and the two earlier reports are byte-untouched by me; `git stash list` is
  empty before and after.
* **No deployment, no CI trigger, no GitHub write.** No pull request was opened, updated or
  commented on. No release artefact was built.
* **No broker connection, no MT5/XM operation, no live or paper execution, no VPS change, no
  network call from application code.** The test suite and probes run entirely offline against
  local stubs; no credential, key or secret was read, printed or used.
* **No fix was implemented.** No remediation of any finding in §13 was attempted; the
  recommendations are described only.
* **Scratch artefacts, all outside the repository:** `/tmp/f3r3audit/f3r2/`, `/tmp/f3r3audit/f3r3/`,
  `full.diff`, `ei.xml`, `mut.txt`, `probe_r3.py`, `probe_baseline.py`.

No push, merge, G1 approval or Phase 2.3 authorization is granted or implied by this report.
Findings are reported for the owner's decision; remediation awaits explicit authorization.

---

*End of F3-R3 external independent security acceptance audit.*
