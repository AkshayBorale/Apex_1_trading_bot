# APEX-1M — F3-R1 External Independent Security Audit

**Mission ID:** F3-R1-EXT-AUDIT-001
**Target:** APEX-1M SHADOW_SIM engine — `HistoricalReplay` replay-horizon enforcement
**Repository:** `AkshayBorale/Apex_1_trading_bot`
**Branch:** `remediation/f3-historical-replay-horizon`
**Commit audited:** `c4751951a281fdadb5e0d67850fabb2a3984c310`
**Parent (F2):** `bad1195993b7577fa16ae9503c77782efe1e1218`
**Audit date:** 1 December 2026
**Mode:** strict read-only
**Verdict:** **PASS WITH CONDITIONS** (no CRITICAL, no HIGH findings)

---

## 1. Executive summary

F3-R1 does what it claims at the level that matters: `HistoricalReplay` can no longer be
constructed without an explicit, UTC-aware, ordered `[start, end]` horizon, and no tick
outside that horizon can reach the engine through any public API path. The previously
unbounded replay path that F2 left open is closed.

Independently reproduced results: full suite **863 passed, 1 skipped**; static audit
**PASS (86 modules)**; `compileall` **PASS**; F3-R1 adversarial file **22 passed**;
evidence-interface suite **134 passed**. The claimed protected-file hash
`e98d6093…d408` is the real SHA-256 of the reviewed `app/market_data/engine.py`.

The remediation is not unconditional. Three substantive weaknesses remain, none of which
open a practical unbounded-replay path on its own:

1. **`app/strategy/replay.py` is not protected by the hash baseline.** F3-R1 added its
   enforcement gate in `replay.py`; that file has no integrity coverage in either
   protected-file test, while `engine.py` does. The most security-relevant change of this
   remediation is the one file the drift detector does not watch. **(MEDIUM)**
2. **Horizon immutability is nominal.** `start_time`/`end_time` are read-only properties,
   but they delegate to plain attributes `_start_time`/`_end_time`. Assigning those
   directly defeats the "immutable after construction" claim and lets the replay clock
   advance past the authorized end (demonstrated, A13b). Ticks remain filtered, so this
   does not by itself admit an out-of-horizon tick. **(LOW)**
3. **The driver's `isinstance` gate is a weak boundary.** A subclass overriding `advance`,
   or a forged instance built with `object.__new__`, passes the gate and can ingest an
   out-of-horizon tick (demonstrated, A18/A23-strong). This requires attacker-controlled
   code inside the running process — a Python language limitation, not a reachable remote
   path — but it does falsify the code comment claiming an alternate invocation path
   "cannot bypass the constructor contract". **(LOW)**

The protected-file hash control is **weakened** (Section 8): correct and byte-exact for
`engine.py`, structurally self-referential, and incomplete in coverage.

Conditions for acceptance are listed in Section 15.

---

## 2. Reviewer identity and independence statement

I performed this review as an external auditor against the source tree itself, not against
any prior report. No material from the F3-R1 implementation reports, the static audit
report, the caller-migration report, the security verification report, or Hermes's earlier
security review was used to establish any conclusion. Those documents described
expectations; every result below was obtained by reading source and running code.

Reproduced independently by me: commit identity, tree hash, full diff, constructor and
execution source review, hash recomputation, full test suite, static audit, compileall,
evidence-interface suite, and 26 auditor-authored adversarial probes plus a 500-run
randomised fuzz.

Inherited and **not** independently verified: the contents of the prior reports listed in
Section 4, and the claim of "112 subtests passed" (the `pytest-subtests` plugin is not
installed in this environment, so that number could not be reproduced).

Limitation on independence: this review ran on the same workstation and the same clone that
produced the change. My analysis is independent; the infrastructure is not. See Section 15,
condition C3.

---

## 3. Exact repository and commit verification

| Item | Requested | Observed | Match |
|---|---|---|---|
| Repository | `AkshayBorale/Apex_1_trading_bot` | `https://github.com/AkshayBorale/Apex_1_trading_bot.git` (public per API) | ✅ |
| Commit | `c4751951a281fdadb5e0d67850fabb2a3984c310` | `c4751951a281fdadb5e0d67850fabb2a3984c310` | ✅ |
| Parent | `bad1195993b7577fa16ae9503c77782efe1e1218` | `bad1195993b7577fa16ae9503c77782efe1e1218` | ✅ |
| Tree | — | `74a2256a91b4e8a7f4d93329737ec6ad38c8501f` | recorded |
| Branch | `remediation/f3-historical-replay-horizon` | local branch resolves to the target commit | ✅ |
| Author/committer | — | `AkshayBorale <aborale90@gmail.com>`, 2026-12-01T19:26:14+05:30 | recorded |
| Subject | — | `fix(f3-r1): make HistoricalReplay replay horizon mandatory` | ✅ |
| Unchanged from reported version | — | local object matches the reported hash exactly | ✅ |

**Evidence-access finding.** `git ls-remote origin 'refs/heads/remediation/f3-historical-replay-horizon'`
returns nothing: the target branch has **never been pushed to GitHub**, and the target commit
is not an ancestor of any published branch (F4 and F7 remediation branches exist on origin; F3
does not). Verification therefore rests on local Git objects, which are internally consistent
and hash-verified but not retrievable by a third party from GitHub. The commit hash itself is
self-authenticating, so this is an availability issue rather than an integrity one.

The audited content was extracted read-only with `git archive <commit> | tar -x -C /tmp/f3audit/f3`
and the F2 baseline to `/tmp/f3audit/f2`. No checkout, branch, worktree, or index operation was
performed against the repository.

---

## 4. Scope and methodology

**In scope:** `app/market_data/engine.py` (`HistoricalReplay`), `app/market_data/clock.py`
(`require_utc`, `ReplayClock`), `app/strategy/replay.py` (`replay_market_data`), the
protected-file hash baselines in `tests/simulation/test_simulation_offline.py` and
`tests/strategy/test_safety_boundaries.py`, `tests/test_f3_r1_replay_horizon.py`, and
regression surface for `build_market_data_engine()` in `app/pipeline/orchestrator.py`.

**Out of scope:** Phase 2.3, G1 authorization, live execution, MT5/broker connectivity, the
Magic 1001 EA, VPS services, and any full-project audit. No such system was contacted.

**Method:** (a) commit/tree/parent/diff verification; (b) line-level source review of every
enforcement point; (c) hash recomputation from bytes; (d) re-execution of the project's own
suites; (e) 26 auditor-authored adversarial probes (A01–A24 plus A12b/A13b/A25/A26) written
against the public API, independent of the project's tests; (f) a 500-replay randomised fuzz
asserting clock monotonicity, clock cap, and tick containment.

**Diff F2 → F3-R1 (complete):** 10 files, +316/−29 — `engine.py` (+34), `replay.py` (+10), new
`tests/test_f3_r1_replay_horizon.py` (+267), and 6 test files adjusted for mandatory boundaries
(including exactly two hash-baseline lines). `app/pipeline/orchestrator.py` is **not** in the
diff and is byte-identical between F2 and F3-R1
(`5c9782b5183701f199d1b40c06d222f326b30b13776aaf8e4710f8ebfd7a2d1d`).

Background material read but not treated as authoritative: F3-R1 implementation report,
implementation test report, static audit report, caller migration report, security
verification report, previous F3-R1 security review, Hermes F2 review, Hermes independence
limitation report.

---

## 5. Source-level findings

Verified facts, with line references to the audited commit.

| # | Fact | Location |
|---|---|---|
| F-01 | `start` and `end` are required positional parameters — no defaults, so omission is a `TypeError` at the call site | `app/market_data/engine.py:616` |
| F-02 | `require_utc(start)` / `require_utc(end)` run **before** any tick is inspected | `engine.py:623-624` |
| F-03 | Reversed horizon rejected before tick processing | `engine.py:625-626` |
| F-04 | Tick filtering is inclusive `[start, end]`, out-of-horizon ticks are dropped from `records`/`ticks` | `engine.py:648-651` |
| F-05 | Horizon stored as `_start_time`/`_end_time`; exposed via setter-less properties | `engine.py:675-676, 683-691` |
| F-06 | `ReplayClock(start_time)` is unconditional — the clock can no longer be `None` | `engine.py:677-678` |
| F-07 | All silent derivation of missing boundaries from tick timestamps is removed | diff at `engine.py:670-678` (F2 → F3-R1) |
| F-08 | `advance()` caps virtual time at `end_time` with `min(...)` | `engine.py:740` |
| F-09 | Clock advancement is monotonic (`max(current, target)`) and `ReplayClock.set` rejects regression | `engine.py:747`, `clock.py:38-42` |
| F-10 | `advance()` stops before a tick whose timestamp exceeds the capped target | `engine.py:744` |
| F-11 | `replay_market_data()` validates the replay object **before** the first `advance()` | `app/strategy/replay.py:90-95` vs loop at `101-105` |
| F-12 | The driver requires `HistoricalReplay`, non-`None` boundaries, and a live clock | `replay.py:90-95` |
| F-13 | A step guard bounds driver iterations | `replay.py:99-104` |
| F-14 | `require_utc` rejects non-`datetime`, naive, and offset-less values | `clock.py:15-18` |
| F-15 | `records`/`ticks` are tuples — not re-assignable in place | `engine.py:669-671` |

---

## 6. Constructor enforcement review (Area A)

Every mandatory-boundary property was probed directly (Section 10 matrix).

- **Missing `start` / missing `end`:** `TypeError` (Python arity). Fails closed. `A01`, `A02`.
- **Explicit `None`:** `ValueError: timezone-aware timestamp required`. No silent derivation
  path remains — this was the core F2 bypass and it is gone. `A03`, `A04`.
- **Empty string / non-datetime:** `str`, `int`, `float`, `bytes`, `list`, `dict` all rejected. `A06`.
- **Naive timestamps:** rejected by `require_utc`. `A05`.
- **UTC-aware values:** accepted and normalised via `astimezone(timezone.utc)`; non-UTC offsets
  are converted, not trusted. `engine.py:623-624`, `clock.py:18`.
- **Reversed boundaries:** `ValueError: replay start must not exceed end`. `A07`.
- **Validation ordering:** boundaries are validated at `engine.py:623-625`, before the tick loop
  at `644`. No tick, symbol, or record state is written before validation succeeds.
  Constructor attribute writes begin at `engine.py:640`, after both boundary checks.
- **Partial initialisation on invalid boundaries:** none. Re-calling `__init__` with `None`
  boundaries raises and leaves the previously constructed instance fully intact
  (`start`, `end`, tick count unchanged). `A14`.
- **Empty tick collection:** cannot bypass boundaries — construction still requires both
  timestamps, and an empty replay is immediately `complete` with the clock pinned at `end`. `A08`.
- **Boundary integrity:** assigning `replay.start_time` / `replay.end_time` raises
  `AttributeError: can't set attribute`. `A12`, `A13`.
- **Boundary integrity (private path):** `replay._start_time = …` and `replay._end_time = …`
  succeed. The properties are read-only *facades*, not storage. `A12b`, `A13b`. Finding MEDIUM→LOW
  (Section 12, M-2).
- **Timestamp trust:** the constructor performs no derivation from tick timestamps; ticks can
  only narrow what is retained, never widen the horizon. Confirmed by reading the F2→F3-R1 diff
  (both derivation lines removed) and by `A09`.

**Assessment:** the constructor contract is correctly and completely closed for all normal
Python call paths.

---

## 7. Replay execution review (Area B)

- **Entry points.** The only public ways to drive a replay are `step()`, `advance()`, the
  `start()/pause()/resume()/stop()` lifecycle, and `replay_market_data()`. All operate on
  `self.records`, which is filtered once, at construction. There is **no** post-construction
  path that can add a tick.
- **Horizon containment.** No tick outside `[start, end]` was ever accepted: `A09` (filtering),
  `A11` (tick at `end` accepted), `A16` (huge elapsed step, out-of-horizon tick excluded),
  and 500/500 fuzz replays with zero containment violations (`A26`).
- **Inclusivity.** Exactly-at-`start` and exactly-at-`end` ticks are retained and processed;
  strictly outside is dropped. `A10`, `A11`.
- **Clock cap.** `advance()` computes `target = min(self.end_time, now + elapsed)`
  (`engine.py:740`); `A20` and `A16` confirm the clock lands exactly on `end` and never past it,
  including a 10⁹-second step.
- **Clock monotonicity.** `ReplayClock.set` rejects regression (`clock.py:38-42`); `advance`
  uses `max(current, target)` (`engine.py:747`); per-tick clock updates use
  `max(clock.now(), tick.source_timestamp)` (`engine.py:707`). `A21` and the fuzz confirm
  0 backwards movements.
- **Fail-closed on invalid objects.** `object()`, `None`, `42`, `"x"`, `{}` are all rejected by
  the driver with `ValueError` before any advancement. `A17`.
- **Missing clock.** Setting `replay.replay_clock = None` is caught explicitly by
  `replay.py:94-95` (`A15`).
- **Validation before advancement.** `replay.py:85-95` executes before the `while` loop at
  `101`; `A24` shows normal operation and `A17` shows rejection with zero side effects.
- **Alternate entry points.** `step()` and `advance()` cannot reach an out-of-horizon record
  because none is retained (`engine.py:669`). `A16`, `A24`.

**Language-level bypasses (documented, not practical vulnerabilities):**

- **Subclass override (`A18`).** A subclass of `HistoricalReplay` overriding `advance()` passes
  the driver's `isinstance` check and injected a `T+1h` tick into the engine. `isinstance`
  cannot constrain method dispatch.
- **Forged instance (`A23`).** `object.__new__(HistoricalReplay)` with hand-set attributes
  passes the driver's three checks. With a credible `_end_time` that covers the record, the
  out-of-horizon tick is accepted (`A23-strong`).
- **Monkey-patching (`A19`).** Replacing `replay.advance` at instance level is honoured by the
  driver; the injected `T+1h` tick was accepted.

All three require the attacker to already execute arbitrary Python inside the process — at
which point `MarketDataEngine.ingest_replay_tick()` is directly callable and no replay object is
needed. They are therefore **not** a practical weakening of the horizon guarantee; they are
noted because `replay.py:87-89`'s comment overstates what the gate can promise. Classified LOW
and INFORMATIONAL, not HIGH.

**Exception safety.** `_process_one` increments `self.index` at `engine.py:702` before touching
the engine. An exception raised by the engine therefore leaves the replay partially advanced
with one record consumed and no result recorded (`A22`: `index=1 of 2`, `results=0`). This is a
silent-loss risk for callers that swallow exceptions, not a horizon bypass. LOW (Section 12).

---

## 8. Protected-file hash integrity assessment (Area C)

**Why the baseline changed.** The original expected digest
`42434123c16a01a2bcfa77f8e6b72ef517ea7517a3dae7a93ec1ce51c55bc261` is the real SHA-256 of
`engine.py` at the F2 commit (recomputed). F3-R1 edited `HistoricalReplay` inside that file, so
the byte-level digest necessarily changed. Exactly two lines changed, one per protected-file
test:

- `tests/simulation/test_simulation_offline.py:32`
- `tests/strategy/test_safety_boundaries.py:40`

**Does the new digest correspond exactly to the reviewed source?** Yes. Recomputed from the
extracted target tree:

```
e98d6093ea140440f112c743e62862c2942099120419d614b75a75be6b10d408  app/market_data/engine.py
```

This matches the new baseline byte-for-byte, and the hash is over `target.read_bytes()`
(`test_safety_boundaries.py:110-113`; the equivalent loop at
`test_simulation_offline.py:64-68`). The baseline is therefore anchored to the exact bytes I
reviewed — not to a claim about them.

**Are the tests still effective?** Yes for drift within a commit chain: any future edit to
`engine.py` that does not also edit the baseline fails these tests. Both pass at the target
commit (reproduced: 20 passed for the hash/boundary group).

**Coverage gap.** `PROTECTED_HASHES` covers 13 modules, including
`app/market_data/clock.py` and `app/market_data/engine.py`, but **not**
`app/strategy/replay.py`. The F3-R1 change to `replay.py` (the `replay_market_data` gate) is
therefore outside the integrity control. Recomputed actual digest of that file at target:
`9227e3282bd84e93f00f2c7879caaf9c19a2c3e21824657629666ed3882af864` — recorded here for
future baselining, not added to any test.

**Can change and baseline move together undetected?** Yes, structurally. The baseline lives in
the same repository, and F3-R1 itself updated it in the same commit as the code change. There
is no external trust anchor (no signed manifest, no out-of-band record; the only `.sha256`
files in the tree belong to the unrelated trust-validation harness). Someone who can edit
`engine.py` can edit the constant in the same commit, and the suite will pass.

**Can the integrity test be bypassed by editing the test?** Yes — `PROTECTED_HASHES` is defined
inside the test file it protects, and the protected test files are not themselves hashed.
Deleting the additions, or `pytest.mark.skip`, defeats the control.

**Does the new baseline weaken a previous guarantee?** No. It is a correct recomputation for an
authorised change; no module was dropped from the protected set and no assertion was weakened.

**Verdict: hash control is weakened.** Precisely: it remains *correct and byte-exact* for
`engine.py` and is a useful drift alarm, but it is (a) self-referential, hence not
tamper-evident against a writer with commit access, and (b) incomplete, because the file that
F3-R1 changed to add the enforcement gate is outside the protected set. It is not "ineffective",
but it is not a security control capable of establishing that F3-R1 was not tampered with.

---

## 9. F2 guarantee preservation (Area D)

`build_market_data_engine()` lives in `app/pipeline/orchestrator.py:84`. That file is **not in
the F2→F3-R1 diff** and is byte-identical between the two commits
(`5c9782b5183701f199d1b40c06d222f326b30b13776aaf8e4710f8ebfd7a2d1d`). F2's protections are
preserved by construction, not by inspection alone.

The F3-R1 source diff is confined to the `HistoricalReplay` body (`engine.py:613-691`) plus the
10-line gate insert in `replay.py:87-95`. No portfolio, equity, risk, sizing, or orchestration
logic is touched by this change.

Related tests at the target commit: `pytest tests -k "mandatory or horizon or build_market_data_engine"`
→ **84 passed, 780 deselected**, and the full suite is green (Section 11).

---

## 10. Adversarial test matrix

Auditor-authored probes (script kept outside the repository at
`/tmp/f3audit/auditor_probes.py` and `auditor_probes2.py`), distinct from the project's own
`tests/test_f3_r1_replay_horizon.py`.

| ID | Attack | Expected | Observed | Result |
|---|---|---|---|---|
| A01 | Missing `start` | reject | `TypeError: missing 2 required positional arguments` | PASS |
| A02 | Missing `end` | reject | `TypeError: missing 1 required positional argument` | PASS |
| A03 | Explicit `None` start | reject | `ValueError: timezone-aware timestamp required` | PASS |
| A04 | Explicit `None` end | reject | same | PASS |
| A05 | Naive timestamp | reject | same | PASS |
| A06 | Invalid types (`str/int/float/bytes/list/dict`) | reject | all rejected | PASS |
| A07 | Reversed boundaries | reject | `ValueError: replay start must not exceed end` | PASS |
| A08 | Empty tick collection | mandatory bounds still enforced | constructed; `complete=True`; clock pinned at end | PASS |
| A09 | Out-of-horizon ticks | excluded | kept `[start, start+1s]` only, total 2 of 4 | PASS |
| A10 | Tick exactly at start | included | kept=1 | PASS |
| A11 | Tick exactly at end | included | kept=1, accepted=1 | PASS |
| A12 | Mutate `start_time` | reject | `AttributeError: can't set attribute` | PASS |
| A13 | Mutate `end_time` | reject | `AttributeError: can't set attribute` | PASS |
| A12b | Mutate `_start_time` (private) | reject | **mutated successfully** | FAIL (LOW) |
| A13b | Mutate `_end_time` (private) | reject | **clock advanced to forged end** (1h past authorised end) | FAIL (LOW) |
| A14 | Reinitialise with `None` | reject, no partial state | rejected; prior state intact | PASS |
| A15 | Missing replay clock | reject | `ValueError: replay clock is not initialized` | PASS |
| A16 | Direct `advance` with 10⁷ s elapsed | clock ≤ end, no foreign tick | clock == end, only in-horizon tick accepted | PASS |
| A17 | Malformed replay objects | reject | all 5 rejected before advancement | PASS |
| A18 | Subclass overriding `advance` | reject or contain | **out-of-horizon tick accepted** (`T+1h`) | INFO (language) |
| A19 | Monkey-patched `advance` | contain | **out-of-horizon tick accepted** | INFO (language) |
| A20 | Clock beyond end | never | `exceeded=False` | PASS |
| A21 | Clock backwards | reject | `ValueError: replay clock cannot move backwards` | PASS |
| A22 | Failure mid-advancement | no partial state | `index=1 of 2`, `results=0`, tick lost | FAIL (LOW) |
| A23 | `__new__` forged object | reject | gate passes the 3 checks; `A23-strong` accepted an out-of-horizon tick | INFO (language) |
| A24 | Direct `replay_market_data` | enforced | `tuple` returned, clock at end | PASS |
| A25 | In-place mutation of `records`/`ticks` | immutable | `TypeError` on item assignment | PASS |
| A26 | Randomised fuzz, 500 replays | 0 violations | **0 violations** (no clock regression, no clock past end, no foreign tick) | PASS |

Project's own adversarial file `tests/test_f3_r1_replay_horizon.py` (22 tests) — all pass, and I
independently re-derived its key claims rather than accepting them.

---

## 11. Test execution evidence

All executed against the extracted target tree for `c4751951a281fdadb5e0d67850fabb2a3984c310`
under Python 3.9.6 / pytest 8.4.2, with the repository untouched. Working directory:
`/tmp/f3audit/f3/APEX-1M-Foundation-Remediated-v0.3.0`.

| Check | Command | Exit | Result |
|---|---|---|---|
| Full suite | `python3 -m pytest tests -q` | 0 | **863 passed, 1 skipped** (104.96 s) |
| F3-R1 adversarial | `python3 -m pytest tests/test_f3_r1_replay_horizon.py -q` | 0 | **22 passed** |
| Protected hashes + safety boundaries | `python3 -m pytest tests/simulation/test_simulation_offline.py::test_protected_files_are_byte_identical tests/strategy/test_safety_boundaries.py -q` | 0 | **20 passed** |
| F2/mandatory-horizon subset | `python3 -m pytest tests -k "mandatory or horizon or build_market_data_engine" -q` | 0 | **84 passed, 780 deselected** |
| Static audit | `python3 tools/static_audit.py` | 0 | `STATIC AUDIT: PASS (86 app modules parsed; offline boundary and migration call graph clean)` |
| Compile | `python3 -m compileall -q app tools tests` | 0 | PASS |
| Evidence-interface | `cd design/evidence-interface-v1.0.1 && python3 -m pytest tests -q` | 0 | **134 passed** |
| Auditor probes | `python3 /tmp/f3audit/auditor_probes.py` / `probes2.py` | 0 | 26 probes + 500-replay fuzz, results in Section 10 |

**Deviation from the reported results:** the reported "863 passed, 1 skipped" is reproducible
only as `pytest tests`. A bare `python -m pytest` at the package root — which is what
`.github/workflows/offline-quality.yml:14` runs — fails collection with **57 errors**, because
the snapshot contains nested copies of the project (`trust-validation-harness-v1.0.{0,1,2}`,
`trust-validation-harness-v1.0.2.zip-smoke`, `baseline_v101`) whose test modules cannot import.
This is a packaging/reproducibility defect, not a security regression, and the CI command as
written would fail on this tree.

**Not reproducible:** "112 subtests passed" for the evidence-interface suite — the
`pytest-subtests` plugin is not installed here. The 134 passing tests were reproduced.

---

## 12. Findings by severity

**CRITICAL:** none.

**HIGH:** none.

**MED-1 — `app/strategy/replay.py` has no protected-file hash coverage.**
The F3-R1 gate lives in `replay.py:87-95`. `PROTECTED_HASHES` in both
`tests/simulation/test_simulation_offline.py:23-37` and
`tests/strategy/test_safety_boundaries.py:31-45` omits it, so the security-relevant half of this
remediation can be modified with no test failure. Impact: silent removal of the driver gate
would be undetected by the project's own controls. Recommended: add
`app/strategy/replay.py` (and consider `app/strategy/models.py`, `app/market_data/clock.py`
neighbours) to both baselines in a dedicated integrity-only commit.

**LOW-2 — Horizon immutability is a facade.**
`start_time`/`end_time` properties (`engine.py:683-691`) delegate to mutable plain attributes
`_start_time`/`_end_time` (`engine.py:675-676`). Direct assignment succeeds (`A12b`, `A13b`) and
lets the replay clock advance past the authorised end. Ticks remain filtered at construction, so
no unauthorised tick enters through this path. Impact is limited to defeating the
"immutable after construction" claim and to clock-horizon assurance. Recommended: store the
horizon in the frozen `ReplayClock`/a small immutable value object, or use `__slots__` plus
name-mangled storage, and assert `replay_time <= end_time` in `advance()`.

**LOW-3 — Partial-state loss when the engine raises mid-advance.**
`_process_one` increments `self.index` (`engine.py:702`) before calling the engine; an exception
leaves the record consumed and unreported (`A22`). A caller that catches and continues silently
drops a tick. Recommended: increment `index` only after the result is recorded, or roll back on
exception.

**LOW-4 — `replay_market_data()`'s `isinstance` gate can be passed by subclass or forged
instance (`A18`, `A19`, `A23-strong`).** Requires in-process code execution, where
`ingest_replay_tick` is directly reachable anyway. Documented as overstated comment
(`replay.py:87-89`) rather than a practical boundary. Recommended: reword the comment to state
that it is a misuse guard, not a security boundary; optionally reject subclasses with
`type(replay) is HistoricalReplay` if strictness is wanted.

**INFO-5 — Hash baseline is self-referential.** No external/signed anchor exists; the baseline
can be updated in the same commit as the code it guards (as F3-R1 did, legitimately). The
protected test files are themselves unprotected. Any integrity claim requiring tamper-evidence
needs an out-of-repo anchor (signed manifest, CI-side expected hash, or commit-signed tag).

**INFO-6 — Target branch is unpublished.** `refs/heads/remediation/f3-historical-replay-horizon`
does not exist on origin and the target commit is an ancestor of no published branch. External
re-verification of this exact revision from GitHub is impossible today.

**INFO-7 — CI test command does not work on this tree** (57 collection errors at package root);
`pytest tests` is required. Reproducibility defect.

---

## 13. Residual risks

1. Anyone holding commit access can edit `engine.py`/`replay.py` and the matching hash constant
   in one commit without any test failing (INFO-5, MED-1).
2. An in-process attacker can bypass any horizon control by calling
   `MarketDataEngine.ingest_replay_tick()` directly, or by forging/monkey-patching a replay
   object (LOW-4). This is a Python reality, not an APEX-1M defect, but it bounds what the
   replay contract can ever guarantee.
3. Post-construction widening of `_end_time` extends the *clock* horizon (LOW-2); tick
   containment is unaffected.
4. Silent tick loss on engine exceptions (LOW-3) can produce an incomplete replay that looks
   successful to a naive caller.
5. F3-R1 exists only locally (INFO-6), so its provenance chain rests on the maintainer's
   workstation, not on GitHub's audit trail.

---

## 14. Limitations

- The audit covers only the F2→F3-R1 delta and its interaction with `HistoricalReplay`. Nothing
  about portfolio, risk, equity, or execution correctness beyond "unchanged" was assessed.
- "112 subtests passed" could not be reproduced (`pytest-subtests` absent).
- Independence is analytical, not infrastructural: same workstation, same clone, same
  environment as the implementation (Section 15, C3).
- No broker, MT5, VPS, EA, or network-facing component was contacted, per the read-only mandate.
- The prior F3-R1/F2 reports were not treated as evidence; where their claims are cited, they
  are labelled as inherited.
- Runtime behaviour was observed on Python 3.9.6 only.

---

## 15. Final verdict

**PASS WITH CONDITIONS.**

All mandatory acceptance conditions are met except the integrity condition, which is met only
in part:

| # | Condition | Status |
|---|---|---|
| 1 | Exact target commit verified | ✅ (local objects; branch unpublished — INFO-6) |
| 2 | Mandatory boundaries at every relevant entry point | ✅ (`engine.py:616-626`, `replay.py:90-95`) |
| 3 | No practical unbounded-replay bypass | ✅ (A01–A26; fuzz 0 violations) |
| 4 | Replay clock and tick boundaries enforced | ✅ (cap at `end`, monotonic; A11/A16/A20/A21) |
| 5 | F2 protections preserved | ✅ (`orchestrator.py` byte-identical; 84 tests pass) |
| 6 | Protected-file hash controls remain meaningful | ⚠️ **partial** — correct for `engine.py`, self-referential, `replay.py` uncovered (Section 8) |
| 7 | No unresolved CRITICAL/HIGH findings | ✅ |
| 8 | Sufficient reproducible test evidence | ✅ (863/1 skipped, 22, 134, static audit, compile, fuzz) |
| 9 | Genuine independence | ⚠️ analytical independence yes; shared infrastructure |

**Conditions for unconditional acceptance:**

- **C1 (required, from MED-1):** add `app/strategy/replay.py` to `PROTECTED_HASHES` in both
  protected-file tests, in a separate integrity-only commit.
- **C2 (required, from LOW-2):** make the replay horizon genuinely immutable, or explicitly
  document that `_start_time`/`_end_time` are mutable and that the guarantee covers tick
  containment only, and add `assert replay_time <= end_time` to `advance()`.
- **C3 (required for external re-verification):** push
  `remediation/f3-historical-replay-horizon` (or a tag) to origin so this exact commit can be
  retrieved and re-hashed by a third party.
- **C4 (recommended, from INFO-7):** fix the CI invocation or the snapshot layout so
  `python -m pytest` matches the reported 863/1 result.
- **C5 (recommended, from LOW-3):** make `_process_one` exception-safe.

No remediation was implemented. No push, merge, deployment, G1 authorisation, or Phase 2.3
authorisation is granted or implied by this report.

---

## 16. Explicit confirmation of no modifications

I made no modification to the repository, its history, or its configuration.

- No source, test, documentation, or configuration file was edited, created, or deleted.
- No branch, tag, worktree, or commit was created, moved, rebased, reset, reverted,
  cherry-picked, merged, or pushed. `git branch`, `git worktree`, and the index are untouched.
- No pull request, deployment, service, VPS file, EA, or broker connection was touched.
- All inspection used read-only commands (`ls-remote`, `cat-file`, `rev-parse`, `diff`,
  `shasum`, `archive`). The audited trees were extracted with `git archive | tar -x` into
  `/tmp/f3audit/{f2,f3}`, which writes nothing inside the repository.
- Auditor probe scripts live in `/tmp/f3audit/` and were never placed in the project.
- Pre-existing working-tree change preserved verbatim: the single modified file
  `APEX-1M-Foundation-Remediated-v0.3.0/tests/pipeline/test_pipeline_portfolio.py` on branch
  `fix/int001-r8-rejection-provenance` (HEAD `7dfc777`) is still the only entry in
  `git status`, exactly as found before the audit.
- Untracked artefacts created by test execution: none inside the repository. Python caches
  (`__pycache__`) and pytest caches were produced only under `/tmp/f3audit/`.
- This report is the only file created on the workstation outside `/tmp`, and it is an
  untracked file that was not committed.
