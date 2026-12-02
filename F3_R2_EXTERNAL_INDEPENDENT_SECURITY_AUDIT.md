# APEX-1M — F3-R2 External Independent Security Acceptance Audit

**Mission:** F3-R2-EXT-AUDIT-001
**Role:** Independent Security Auditor
**Implementation agent:** Hermes
**Auditor:** Freebuff
**Mode:** Strict read-only
**Audit date:** 2026-12-01
**Verdict:** **FAIL**

---

## 1. Executive summary

F3-R2 was audited independently against commit `a45bd2ae4ecab5ece5f60c5e73d4cf660ea35867` on branch
`remediation/f3-r2-replay-integrity`. Repository, branch head, commit, parent and tree were verified
exactly. The audit was performed on immutable `git archive` extractions; no working-tree file was read
in place and no repository state was modified.

**Two HIGH-severity findings prevent acceptance.**

1. **HIGH-1 — The horizon-immutability guard is bypassable by ordinary attribute assignment.**
   The `__setattr__` guard (`app/market_data/engine.py:686-700`) protects `_start_time`, `_end_time`,
   `start_time` and `end_time`, but not the `_frozen` flag that enables it (`engine.py:684`).
   A single plain assignment, `replay._frozen = False`, disables the guard; a second plain assignment
   then rewrites `_end_time`. This was demonstrated to be a *complete* horizon violation: after the
   bypass an out-of-horizon tick at `T+2h` is ingested and **accepted** (`accepted_ticks == 2`), and
   replay/snapshot time advances beyond the authorized end. No `object.__setattr__`, no monkey-patching
   and no subclassing is required. This directly contradicts the claim in the code comment at
   `engine.py:680-682` ("no ordinary attribute access (public or private) can reassign it afterward")
   and the corresponding claim in `app/strategy/replay.py:90-96`.

2. **HIGH-2 — Index is advanced before post-processing completes, and a post-processing exception
   leaves the replay non-terminal and resumable.**
   `_process_one` increments `self.index` (`engine.py:773`) *before* invoking
   `engine.complete_replay_candles(...)` (`engine.py:778`). If `complete_replay_candles` raises, the
   exception propagates with `_failed` unset, the tick's candle completion is permanently lost, and a
   subsequent `advance()` **continues the replay from the next tick**. This was reproduced at the
   `advance()` level: one completion failure, then a successful retry that advanced `index` from 1 to 3
   and ingested the remaining ticks. This violates Review C requirements 1, 3, 4, 5, 8 and 9.

The F3-R2 tests that were written for these two areas do not exercise either path, so the 884-passing
suite does not detect them.

Positives were substantial and independently reproduced: the protected-file work is correct and the
hashes are exact; the engine-exception fail-stop path is genuinely deterministic and fail-closed; F2 and
F3-R1 guarantees are preserved byte-for-byte where relevant; and the full suite, static audit and
compileall all reproduce. The verdict is still FAIL because the two HIGH findings are in exactly the
two properties this remediation was commissioned to establish ("Horizon invariant enforced",
"Exception-safe replay advancement"), and PASS is defined as requiring both.

---

## 2. Independence statement

I did not implement F3-R2 and had no part in its design or testing. Every conclusion below is based on
my own reading of the diff and source, and on probe scripts I wrote myself (`/tmp/f3r2audit/probe1.py`,
`/tmp/f3r2audit/probe2.py`). Hermes's implementation report and test summary were treated as claims to
be reproduced, not as evidence. Where a claim reproduced, it is recorded as reproduced; where it did
not, the discrepancy is stated.

The F3-R1 external audit (which I also performed) was used only as background for the finding list.
Each F3-R1 finding was re-established from the current source rather than assumed resolved.

---

## 3. Exact commit verification

Verified directly against the local repository:

| Item | Expected | Observed | Result |
|---|---|---|---|
| Repository | `AkshayBorale/Apex_1_trading_bot` | `origin https://github.com/AkshayBorale/Apex_1_trading_bot.git` | ✅ |
| Branch | `remediation/f3-r2-replay-integrity` | `refs/heads/remediation/f3-r2-replay-integrity` | ✅ |
| Branch head | `a45bd2ae…5867` | `a45bd2ae4ecab5ece5f60c5e73d4cf660ea35867` | ✅ |
| Commit type | commit | `commit` | ✅ |
| Parent | `c4751951a281fdadb5e0d67850fabb2a3984c310` | `c4751951a281fdadb5e0d67850fabb2a3984c310` | ✅ |
| Parent subject | — | `fix(f3-r1): make HistoricalReplay replay horizon mandatory` | ✅ |
| Tree | `91505c08…0121` | `91505c08ee7cf3cb62ff7522b10bb33ee0380121` | ✅ |
| Parent tree | `74a2256a…501f` | `74a2256a91b4e8a7f4d93329737ec6ad38c8501f` | ✅ |
| Author/committer | — | `AkshayBorale <aborale90@gmail.com>` | — |
| Committed | — | `2026-12-01T20:40:10+05:30` | — |
| Subject | — | `security: harden replay horizon and failure integrity (F3-R2)` | — |

The parent tree hash `74a2256a…` matches the tree recorded during the F3-R1 external audit, confirming
that `c4751951` is the exact F3-R1 commit previously reviewed, not a re-created equivalent.

**Complete diff** — 5 files, +404 / −15:

| Status | Files | Δ |
|---|---|---|
| M | `app/market_data/engine.py` | +71 / −10 |
| M | `app/strategy/replay.py` | +10 / −3 |
| M | `tests/simulation/test_simulation_offline.py` | +2 / −1 |
| M | `tests/strategy/test_safety_boundaries.py` | +2 / −1 |
| A | `tests/test_f3_r2_replay_integrity.py` | +319 / −0 |

A recursive tree comparison between the two extracted snapshots confirmed that these are the only
content differences; no other file, workflow, config or vendored tree changed.

**Publication state:** the commit is **not present on `origin`** (`git ls-remote origin |
grep -c a45bd2ae…` → `0`), no remote branch contains it, and no tag contains it. The F3-R1 condition
that the branch be published therefore remains open (see MEDIUM-3).

---

## 4. Full source-diff review

### 4.1 `app/market_data/engine.py`

**(a) Freeze flag and guard (lines 684-700).** `self._frozen = True` is set as the final statement of
`__init__`, after all horizon attributes exist. `__setattr__` raises `AttributeError` when `_frozen` is
truthy and the assigned name is in `("_start_time", "_end_time", "start_time", "end_time")`, otherwise
delegates to `super().__setattr__`. Analysis of the mechanism itself:

- **Initialization is safe.** Because `_frozen` does not yet exist when `__init__` assigns `_start_time`
  and `_end_time`, `getattr(self, "_frozen", False)` is `False` and construction proceeds. Ordering the
  flag last is correct.
- **`_frozen` is not itself protected.** It is absent from the blocked-name tuple, so
  `replay._frozen = False` succeeds. This is the root of HIGH-1. `del replay._frozen` also succeeds,
  because `__delattr__` is not overridden at all, and removes the guard.
- **Inheritance weakness.** A subclass that exposes a settable `_frozen` property shadows the instance
  attribute in `getattr` and defeats the guard without touching `object.__setattr__` (probe P11). This
  is a lesser variant of HIGH-1, since it requires subclass code, but it shows the guard's trigger is
  not itself inviolate.
- **Privileged paths.** `object.__setattr__(r, "_end_time", …)` bypasses the guard (probe P4). This is
  correctly documented in the comment at lines 688-692 as outside the boundary, and is treated in this
  audit as a privileged in-process attack, not as a finding.

**(b) `_process_one` (lines 717-779).** Restructured so that:

- a terminal `_failed` check precedes everything (lines 720-724) and raises `RuntimeError` on reuse;
- `self.index += 1` was **moved** from before processing to after it: once for the invalid-tick branch
  (line 734) and once for the normal path (line 773);
- the out-of-horizon tick check `ts > self._end_time` (lines 739-742) precedes clock movement;
- `engine.ingest_replay_tick` is wrapped in `try/except Exception` (lines 756-770) that sets
  `_failed = True`, appends a diagnostic rejection carrying `repr(exc)`, appends `(False,
  "ENGINE_EXCEPTION")` to `results`, and re-raises without advancing the index.

The ingest-exception path is well constructed: the diagnostic record is genuine evidence, `results` and
`rejections` are updated exactly once, the index is not advanced, and the state is terminal. This part of
F3-R1 finding C5 is properly resolved.

**Ordering defect (HIGH-2).** The index is advanced at line 773 while two operations that can raise
still follow it: the `replay_time > _end_time` invariant (lines 775-776) and
`engine.complete_replay_candles(...)` (lines 777-778). Neither is inside the terminal-failure path.

**(c) `advance` (lines 787-811).** `target` is clamped with `min(self.end_time, …)`, which is correct
only while the horizon attributes are trustworthy. A post-loop invariant (lines 807-809) and a final
`engine.complete_replay_candles(self.replay_time)` (line 810) follow. `advance` does not test `_failed`
itself; it relies on `_process_one` raising, which is acceptable. However, exceptions raised after the
loop (line 810) are also non-terminal, which is the second half of HIGH-2.

### 4.2 `app/strategy/replay.py`

Lines 87-97 replace the overstated comment with an accurate one: the `isinstance` gate is described as a
basic type guard against accidental misuse and malformed objects, explicitly **not** a complete security
boundary, with the real authorization attributed to the constructor-enforced, immutable, horizon-filtered
record set. The runtime checks that follow are unchanged in substance (`isinstance` at line 97,
`start_time`/`end_time` non-`None` at line 99-100, `replay_clock` non-`None` at line 101-102).

Review D is satisfied on honesty of the comment. It is **not** fully satisfied on the claim it makes,
because "the constructor-enforced, immutable … record set" is precisely what HIGH-1 shows is not
immutable under ordinary attribute access.

### 4.3 `tests/strategy/test_safety_boundaries.py` and `tests/simulation/test_simulation_offline.py`

Each changes exactly two lines: the `engine.py` digest baseline and one added `app/strategy/replay.py`
entry. Both files verify the table differently — `test_safety_boundaries.py` parametrizes over
`PROTECTED_HASHES` (`@pytest.mark.parametrize("relative,expected", sorted(PROTECTED_HASHES.items()))`),
while `test_simulation_offline.py` iterates the dict inside one test. Both styles cover every entry,
including the new one, and no assertion was weakened, skipped, or made conditional.

### 4.4 `tests/test_f3_r2_replay_integrity.py` (new, 20 test functions)

Covers: private/public boundary reassignment, start-time shrink, replay-time-vs-end, clock monotonicity,
out-of-horizon tick at processing time, terminal failure on advance, engine exception before and after
partial mutation, repeated advancement after failure, index/clock/result consistency, duplicate
processing, the four hash-integrity tests, invalid replay object, missing horizon, subclass attribute
expansion, and the normal happy path.

Gaps relative to the properties claimed:

- No test clears or deletes `_frozen` before attempting boundary mutation (HIGH-1).
- No test makes `complete_replay_candles` (or any post-advance step) raise, so the
  index-advanced-then-failed path is never exercised (HIGH-2).
- No test covers the non-terminal paths in MEDIUM-1.
- `test_subclass_cannot_expand_horizon_via_attributes` gives false assurance, since it tests a plain
  subclass only and would pass while HIGH-1 remains open.

---

## 5. Protected-file integrity assessment

**Verdict: effective.**

Independent digest computation over the extracted F3-R2 tree:

| File | Computed SHA-256 | In `test_safety_boundaries` | In `test_simulation_offline` |
|---|---|---|---|
| `app/market_data/engine.py` | `67363e822fcf29a8d75bea5ff97862b4a52d0d9b7a6bf9fe2067079b939cbd0d` | ✅ match | ✅ match |
| `app/strategy/replay.py` | `a3f5fd948483147d22c392afc209314b79ffbd724d4a9bb97ba80c7e652f86fd` | ✅ match (new) | ✅ match (new) |

All 12 remaining entries in both tables were recomputed and match their baselines exactly
(`app/config.py`, `app/models.py`, `app/db.py`, `app/risk_engine.py`, `app/symbol_validator.py`,
`app/market_data/{__init__,clock,config,models,providers,repository,validation}.py`).

Against Review A:

1. **`replay.py` is covered by both intended checks — confirmed.** It is present in both tables with
   the same, correct digest. **F3-R1 finding MED-1 is resolved.**
2. **Expected SHA-256 values match exact source bytes — confirmed** for all 14 entries in both tables.
3. **Unauthorized changes to `replay.py` are detected — confirmed by construction.** Either table
   mismatching fails the suite; `test_changed_replay_driver_is_detected` demonstrates the digest
   discriminates a single-byte substitution.
4. **Existing `engine.py` protection remains effective — confirmed.** The digest was updated once, to
   the value genuinely produced by the F3-R2 source, and both tables agree.
5. **No integrity assertions were weakened — confirmed.** The `engine.py` entry was retargeted, not
   removed; the `replay.py` entry was added to both; nothing was made conditional or xfail.
6. **Hash updates correspond to legitimate source changes — confirmed.** The only reason either digest
   moved is the legitimate F3-R2 edit to the respective file.
7. **Source-controlled hashes are not misrepresented as tamper-proof** — the F3-R2 comments and tests
   do not claim protection against a contributor who can edit both source and tests. This remains a
   design property (INFORMATIONAL-1), unchanged from F3-R1: the tables live in the same commit as the
   source they protect, so they detect accidental or unilateral drift, not a determined contributor
   with commit access. The F3-R2 comments do not overstate this.

**One substantive caveat, which belongs to HIGH-1 rather than to the hash mechanism:** the `replay.py`
entry is now protected byte-for-byte, yet the guard it invokes at `engine.py:686-700` is bypassable at
runtime. Protecting the bytes of a weak guard raises the cost of editing the guard but does not make the
guard sound. Hash coverage is not a substitute for a correct invariant.

---

## 6. Horizon immutability assessment

**Verdict: bypassable (HIGH-1).**

Ordinary-API results, from my probes (`probe1.py` P1-P5, P11-P13; `probe2.py` Q3-Q4):

| Attempt | Expected | Actual | Result |
|---|---|---|---|
| P3 `replay._end_time = T` | blocked | `AttributeError: _end_time is immutable after replay construction` | ✅ |
| Public `replay.end_time = X` | blocked | `AttributeError` | ✅ |
| Public `replay.start_time = X` | blocked | `AttributeError` | ✅ |
| P12 plain subclass `_end_time = T+1d` | blocked | `AttributeError`, end unchanged | ✅ |
| **P1 `replay._frozen = False` then `replay._end_time = T+365d`** | **blocked** | **both succeed; end becomes `2027-05-01`** | ❌ **HIGH-1** |
| **P5 `del replay._frozen` then `_end_time = T+1d`** | **blocked** | **both succeed** | ❌ **HIGH-1** |
| **P11 subclass with settable `_frozen` property** | **blocked** | **`_end_time` reassigned** | ❌ HIGH-1 variant |
| P2 expanded horizon changes `advance()` target | no effect | `replay_time` reaches `T+1h` against an original 5-second window, `exceeded original end: True` | ❌ **HIGH-1** |
| Q3 expanded horizon reaches snapshot surface | no effect | `snapshot_at_replay_time` returns `snapshot_timestamp` beyond the authorized end | ❌ **HIGH-1** |
| **Q4 expanded horizon admits an out-of-horizon tick** | **rejected** | **tick at `T+2h` ingested; `accepted_ticks == 2`; results `((True,None),(True,None))`** | ❌ **HIGH-1** |
| P4 `object.__setattr__` bypass | (privileged) | succeeds | ℹ️ acknowledged, out of scope |
| P13 inclusive horizon, normal path | correct | 2 of 3 records kept; `replay_time == end`; `complete == True` | ✅ |
| Clock backwards (`ReplayClock.set`) | rejected | `ValueError: … cannot move backwards` | ✅ |

The initialization ordering, the property surface, the plain-subclass case, and the runtime
`ts > _end_time` check all behave as designed. What fails is the freeze mechanism's own trigger: the
single bit that enables the guard is an unprotected, writable, deletable attribute on the same object.

Because Q4 shows an out-of-horizon tick being *accepted*, this is not merely a widened reporting window;
it is a full defeat of the authorized inclusive `[start, end]` contract that F3-R1 established and F3-R2
was commissioned to make immutable. The `advance()` clamp, the post-loop invariant and the
`_process_one` timestamp check all read the same mutable `_end_time`, so they collapse together.

**On corrupted state failing closed:** partially. A naive or non-datetime timestamp raises `ValueError`
from `require_utc` before any mutation (P7), and an injected out-of-horizon record is rejected by the
`ts > _end_time` check before ingestion (P9). Both block the tick, but neither is terminal (MEDIUM-1).

---

## 7. Exception-safety assessment

**Verdict: partially effective — HIGH-2 for the post-advance path.**

Against Review C, item by item:

1. **Index not advanced before successful processing — FAILS (HIGH-2).** True for the invalid-tick and
   ingest-exception paths, false for post-processing: `index` is incremented at `engine.py:773`, then
   `replay_time > _end_time` (775-776) and `engine.complete_replay_candles` (777-778) can still raise.
2. **Engine exceptions cannot silently drop ticks — PARTIAL.** An ingest exception is recorded and
   terminal, so the tick is explicitly failed rather than dropped (P10: index 0, `_failed True`,
   results `[(False,'ENGINE_EXCEPTION')]`, one stub call). A *completion* exception silently loses that
   tick's candle completion (Q1/Q2).
3. **Partial engine mutation followed by an exception cannot lead to unsafe retry — PARTIAL.** Safe for
   ingest exceptions (terminal, no retry, no duplicate call). Unsafe for completion exceptions: the
   caller's retry proceeds to the next tick (Q2).
4. **Failure transitions to a deterministic terminal state where appropriate — PARTIAL.** Only
   `ingest_replay_tick` exceptions set `_failed`. See MEDIUM-1 for the other raising paths.
5. **Subsequent advancement fails closed — PARTIAL.** After a terminal ingest failure it does, three
   consecutive `advance()` calls raising `RuntimeError: replay is in terminal failed state` (P10). After
   a completion failure it does **not** (Q2: `index 1 → 3`).
6. **Result-recording exceptions handled consistently — FAILS (MEDIUM-1).** `record_replay_rejection`
   calls in the invalid-tick branch (`engine.py:733`) and duplicate branch (`engine.py:753`) sit outside
   any `try`; a raising rejection sink leaves the replay non-terminal with index unadvanced (P8).
7. **No duplicate processing — PASSES** for the ingest path (`engine.calls == 1`, P10).
8. **No duplicate result recording — PASSES.** The exception branch `raise`s before the shared
   `self.results.append(result)` at line 772, so exactly one `ENGINE_EXCEPTION` result is written.
9. **Index, clock and result history remain consistent — FAILS on the completion path.** After Q1 the
   record is `index 1`, `results 1`, `rejections 0`, `_failed` absent, and one tick is in the engine with
   no completed candle — a state that reads as "healthy progress" while a required step was lost.

Observation on the completion path: `MarketDataEngine.complete_replay_candles`
(`engine.py:386-391`) calls `_complete_candles`, which iterates buckets, constructs `MarketCandle`
objects and calls `_revalidate_symbol`. It is therefore not exception-free in principle, and it is the
natural place for a partially-mutated engine to raise *after* `ingest_replay_tick` returned success.
Wrapping only ingestion therefore does not cover the realistic failure surface.

**Determinism:** the ingest fail-stop is deterministic and its diagnostic evidence (`position`, `tick`,
`reason`, `error`) is sufficient to identify the failing record. The completion path has no such record.

---

## 8. Trust-boundary assessment

**Verdict: accurate and appropriately scoped, with one residual overstatement in effect.**

- The `isinstance` gate is no longer described as a security boundary (`replay.py:87-96`). The new text
  correctly identifies subclass overrides of `advance`/`_process_one`, monkey-patching and
  `object.__new__` as out of scope, and restates that arbitrary in-process code execution is outside the
  protection boundary. This is an honest threat model, and no unnecessary complexity was added to chase
  arbitrary in-process attackers.
- Malformed objects fail closed under supported usage: a string, `42` and `object()` are all rejected
  by `replay_market_data` with `ValueError: replay must be a HistoricalReplay instance`. A subclass
  reporting `end_time = None` is rejected with `… explicit start and end boundaries`.
- **Residual inaccuracy.** The comment's phrase "a subclass cannot expand beyond the authorized
  `[start, end]` window" is true for subclasses, but the sentence frames the constructor-enforced
  immutable record set as the real authorization. HIGH-1 shows that the immutable window is defeated by
  two plain assignments on the base class, with no subclassing at all. The threat model is *accurate
  about what is excluded*, and *optimistic about what is included*.

---

## 9. CI verification

**Verdict: FAILS — the workflow was not changed, and it is broken at the repository root.**

`.github/workflows/offline-quality.yml` is **byte-identical** between `c4751951` and `a45bd2ae` (verified
by `diff`; the file does not appear in the commit's diff). Its steps are:

```yaml
      - run: python -m pip install -r requirements-ci.txt
      - run: python -m pytest -v
      - run: python -m compileall -q app tests tools
      - run: python tools/static_audit.py
```

Simulated faithfully from the repository root, which is where `actions/checkout` places the workspace:

| Step | Claimed | Observed | Exit |
|---|---|---|---|
| `pip install -r requirements-ci.txt` | installs pytest 8.4.2 | `ERROR: Could not open requirements file: … 'requirements-ci.txt'` (file exists only at `APEX-1M-Foundation-Remediated-v0.3.0/requirements-ci.txt`) | **1** |
| `python -m pytest -v` | canonical `python -m pytest -q tests` | `Interrupted: 454 errors during collection` | **2** |
| `python -m compileall -q app tests tools` | compiles app/tests/tools | `Can't list 'app'`, `Can't list 'tests'`, `Can't list 'tools'` — compiles nothing, yet **exits 0** (a vacuous pass) | 0 |
| `python tools/static_audit.py` | static audit PASS | `tools/static_audit.py` does not exist at the root | 2 |

Conclusion:

- The canonical command is **not** `python -m pytest -q tests`. The workflow still runs
  `python -m pytest -v`, unchanged from F3-R1, and it fails at the first two steps.
- The intended project suite is **not** executed by CI. CI collects the vendored copies under
  `baseline_v101/` and the historical review packages, which is why the error count is in the hundreds.
- Nested vendored copies **are** accidentally collected — this is the root cause of the failure, not a
  hypothetical.
- No legitimate tests are excluded; the problem is that none are reachable through the root invocation.
- **Collection-error discrepancy.** Hermes reports "57 versus 453 root-level collection errors". I
  reproduce **454** errors on this host and environment (pytest 8.4.2, Python 3.9.6). The exact number
  is environment-dependent (vendored tree contents and plugin set), so the order of magnitude is
  consistent with the report, but 453 is not the number this audit observed. The F3-R1 observation of
  57 errors in a narrower invocation is consistent with a different working directory.
- **CI configuration was changed unnecessarily — it was not changed at all.** Review E's framing assumed
  a correction was made; none was. **F3-R1 finding INFO-7 remains open (MEDIUM-2).**

Note that the project's own suite is healthy when invoked correctly from the package root; this is a CI
wiring defect, not a test defect.

---

## 10. F2 / F3-R1 regression review

| Guarantee | Check | Result |
|---|---|---|
| F2 mandatory boundaries in `build_market_data_engine` | `app/pipeline/orchestrator.py` digest `5c9782b5…2d1d` identical F3-R1 ↔ F3-R2; docstring and validation intact | ✅ preserved |
| F3-R1 mandatory `HistoricalReplay` boundaries | `__init__` still requires `start`/`end`, normalizes with `require_utc`, rejects `start > end`, filters inclusively | ✅ preserved |
| Pre-advance validation | `advance` validates `elapsed_seconds` type/sign/finiteness before touching state | ✅ preserved |
| Inclusive horizon filtering | P13: record at `T+5s` kept, `T+6s` dropped for `end=T+5s` | ✅ preserved |
| Replay-clock limits | monotonicity enforced; `advance` clamps `target` with `min(end, …)` | ✅ preserved (but see HIGH-1) |
| Evidence provenance | rejection/result records carry `position`, `tick`, `reason`; ingest failures add `error` | ✅ improved |
| SHADOW_SIM-only restrictions | static audit PASS, 86 modules; no broker/network tokens introduced | ✅ preserved |
| Offline execution boundaries | `compileall` clean; `static_audit.py` PASS; evidence-interface 134 passed | ✅ preserved |

The F3-R1 regression file `tests/test_f3_r1_replay_horizon.py` passes **22/22** unchanged, confirming no
behavioural regression in the F3-R1 contract. `app/pipeline/orchestrator.py` is byte-identical, so the F2
construction-time contract cannot have regressed.

**No regressions were introduced by F3-R2.** The defects in this report (HIGH-1, HIGH-2, MEDIUM-1) are
incomplete-hardening defects in the new code, not regressions of previously working guarantees. One
prior guarantee is weakened in effect rather than in code: `replay.py` is now hash-protected, but the
runtime invariant it relies on is bypassable (HIGH-1).

---

## 11. Adversarial test matrix

All rows were executed by auditor-owned probes. "Expected" is the behaviour the mission or the code
claims; "Actual" is what happened.

| ID | Scenario | Expected | Actual | Source | Result |
|---|---|---|---|---|---|
| A01 | `_end_time` direct assignment | blocked | `AttributeError: _end_time is immutable…` | `engine.py:686-700` | ✅ |
| A02 | `start_time` / `end_time` property assignment | blocked | `AttributeError` | `engine.py:693-699` | ✅ |
| A03 | `_start_time` shrink | blocked | `AttributeError`, start unchanged | `engine.py:693-699` | ✅ |
| A04 | Plain subclass boundary expansion | blocked | `AttributeError`, end unchanged | `engine.py:693` | ✅ |
| A05 | **`_frozen = False` then `_end_time` expansion** | **blocked** | **succeeds; end → `T+365d`** | `engine.py:684,693` | ❌ **HIGH-1** |
| A06 | **`del _frozen` then `_end_time` expansion** | **blocked** | **succeeds** | no `__delattr__` | ❌ **HIGH-1** |
| A07 | **Subclass with settable `_frozen` property** | **blocked** | **expansion succeeds** | `engine.py:693` | ❌ HIGH-1 |
| A08 | **Expanded end changes `advance()` target** | no effect | `replay_time = T+1h` vs 5 s window | `engine.py:797` | ❌ **HIGH-1** |
| A09 | **Expanded end admits out-of-horizon tick** | rejected | ingested, `accepted_ticks == 2` | `engine.py:739-742` | ❌ **HIGH-1** |
| A10 | `object.__setattr__` boundary write | privileged | succeeds | `engine.py:693` | ℹ️ out of scope |
| A11 | Clock moved backwards | rejected | `ValueError: … cannot move backwards` | `clock.py` | ✅ |
| A12 | `replay_time` beyond end after `advance` | rejected / clamped | clamped to `end` | `engine.py:797` | ✅ |
| A13 | Out-of-horizon record injected into `records` | rejected at processing | `ValueError: tick at … exceeds authorized replay end`, index 0, 0 ingested | `engine.py:739-742` | ✅ blocked |
| A14 | Naive timestamp | fail closed | `ValueError: timezone-aware timestamp required`, index 0 | `require_utc` | ✅ blocked |
| A15 | Engine exception before mutation | terminal, no drop | `_failed True`, index 0, one result, one call | `engine.py:756-770` | ✅ |
| A16 | Engine exception after partial mutation | terminal, no duplicate | `_failed True`, index 1, no retry | `engine.py:756-770` | ✅ |
| A17 | Repeated advancement after terminal failure | fails closed | 3× `RuntimeError: terminal failed state` | `engine.py:720-724` | ✅ |
| A18 | Duplicate processing after failure | no duplicate | `engine.calls == 1` | `engine.py:756-770` | ✅ |
| A19 | Duplicate result recording on failure | none | exactly one `ENGINE_EXCEPTION` | `engine.py:758-772` | ✅ |
| A20 | **Completion exception after index advance** | **terminal / no loss** | **`_failed` absent, index 1, completion lost** | `engine.py:773-778` | ❌ **HIGH-2** |
| A21 | **Retry `advance()` after completion failure** | **fails closed** | **continues: index 1 → 3, 3 ticks ingested** | `engine.py:787-811` | ❌ **HIGH-2** |
| A22 | Rejection sink raises (duplicate path) | terminal / consistent | non-terminal, nothing recorded, index unadvanced | `engine.py:753` | ❌ MEDIUM-1 |
| A23 | Rejection sink raises (invalid-tick path) | terminal / consistent | non-terminal, index unadvanced | `engine.py:733` | ❌ MEDIUM-1 |
| A24 | Malformed replay object to driver | rejected | `ValueError: replay must be a HistoricalReplay instance` | `replay.py:97` | ✅ |
| A25 | Subclass reporting `end_time = None` | rejected | `ValueError: … explicit start and end boundaries` | `replay.py:99` | ✅ |
| A26 | `_frozen` cleared then records widened + end widened | rejected | out-of-horizon tick ingested (`((True,None),(True,None))`) | `engine.py:684,693` | ❌ **HIGH-1** |
| A27 | Protected `replay.py` hash drift | detected | digest mismatch detected | both tables | ✅ |
| A28 | Protected `engine.py` hash drift | detected | digest mismatch detected | both tables | ✅ |
| A29 | Normal construction and advance | safe, deterministic | 2 records, `complete True`, `replay_time == end` | `engine.py:616-684` | ✅ |
| A30 | Inclusive horizon filtering | `[start, end]` | `T+5s` kept, `T+6s` dropped | `engine.py:648-651` | ✅ |

Net: 21 of 30 rows behave correctly; 6 rows fail (A05-A09, A20-A21 plus A22-A23, A26 regrouped as
HIGH-1/HIGH-2/MEDIUM-1); 1 row is explicitly out of scope.

---

## 12. Test evidence

All commands run by the auditor against the extracted F3-R2 tree
(`/tmp/f3r2audit/f3r2/APEX-1M-Foundation-Remediated-v0.3.0`).

| # | Command | Exit | Result | Claim | Reproduced? |
|---|---|---|---|---|---|
| 1 | `python3 -m pytest -q tests` | 0 | **884 passed, 1 skipped** in 104.48 s | 884 passed, 1 skipped | ✅ exact |
| 2 | `python3 -m pytest tests/test_f3_r2_replay_integrity.py --collect-only -q` | 0 | **20 tests collected** | 21 new F3-R2 tests | ✅ (see note) |
| 3 | `python3 -m pytest -q tests/test_f3_r1_replay_horizon.py` | 0 | **22 passed** | (F3-R1 contract) | ✅ |
| 4 | `python3 tools/static_audit.py` | 0 | `STATIC AUDIT: PASS (86 app modules parsed; offline boundary and migration call graph clean)` | PASS, 86 modules | ✅ exact |
| 5 | `python3 -m compileall -q app tests tools` | 0 | clean, no output | compileall PASS | ✅ exact |
| 6 | `python3 -m pytest -q tests` (evidence-interface) | 0 | **134 passed** in 2.70 s | 134 passed | ✅ exact |
| 7 | 112 subtests | — | **not reproduced** | 112 subtests passed | ❌ not runnable |
| 8 | `python3 -m pytest -v` (repo root) | 2 | **454 errors during collection** | 57 vs 453 | ⚠️ see §9 |
| 9 | `python3 -m pip install --no-index --no-deps -r requirements-ci.txt` (repo root) | 1 | `Could not open requirements file` | CI installs deps | ❌ CI broken |

**Note on the "21 new tests" claim.** The new file contains **20** test functions, which collects as 20
tests. The 21st is real and is created elsewhere: adding `app/strategy/replay.py` to
`PROTECTED_HASHES` grows `test_safety_boundaries.py`'s parametrization from 13 to 14 cases, since
`test_protected_files_are_byte_identical` is parametrized over the table. Verified: 13 entries in
F3-R1 → 14 in F3-R2, and the file collects 20 tests. The arithmetic closes exactly: 863 (F3-R1) + 20 +
1 = 884. **The claim of 21 new test cases is accurate**; only the phrasing "21 new tests" in one file is
loose.

**Note on subtests (row 7).** `pytest-subtests` is not installed in this environment
(`ModuleNotFoundError: No module named 'pytest_subtests'`), and the evidence-interface run reports no
subtests at all. The 134-test count reproduces exactly, so the substantive evidence stands, but the
"112 subtests passed" figure is **not reproducible here** and should be treated as unverified rather
than confirmed. I did not install a plugin to force it, to keep the environment read-only.

**Note on row 8.** My count is 454, not 453. This is a vendored-collection count that depends on the
exact tree and plugin set; the reproduction confirms the failure and its order of magnitude, and the
discrepancy of one is not material to the conclusion that CI is broken.

**No evidence was fabricated.** Where a claim could not be reproduced, it is marked as such rather than
inferred.

---

## 13. Findings by severity

### HIGH-1 — Horizon-immutability guard is bypassable by ordinary attribute assignment

- **Location:** `app/market_data/engine.py:684` (`self._frozen = True`), `engine.py:686-700`
  (`__setattr__` blocked-name tuple), absent `__delattr__`.
- **Evidence:** probes A05, A06, A07, A08, A09, A26 (§6, §11).
- **Description:** the guard is enabled by an attribute, `_frozen`, that is not in the set of names the
  guard protects and is not protected from deletion. `replay._frozen = False` (or
  `del replay._frozen`) is an ordinary attribute operation that disables the guard; `replay._end_time`
  can then be reassigned. Because `advance()`'s clamp, its post-loop invariant and `_process_one`'s
  out-of-horizon check all read the same mutable `_end_time`, expanding it admits ticks that are
  outside the authorized horizon: a tick at `T+2h` was ingested and accepted against an authorized end
  of `T+5s`.
- **Impact:** the authorized replay window — the security property F3-R1 established and F3-R2 was
  commissioned to make immutable — is defeatable with two lines of ordinary Python, producing
  out-of-horizon evidence and snapshot timestamps beyond the authorized end.
- **Why not CRITICAL:** it requires in-process code that already holds the `HistoricalReplay` instance,
  and it is not reachable through the driver's documented inputs. It is therefore a hardening failure
  rather than a remote or data-driven exploit — but it is squarely inside the "ordinary supported API"
  envelope that Review B asked to be tested, so it cannot be downgraded to a documented limitation.
- **Suggested direction (not implemented):** make the guard's trigger non-assignable from outside
  (for example a class-level sentinel set only in `__init__` via `object.__setattr__`, or a private
  bool that is itself in the blocked-name set), override `__delattr__` consistently, and reject any
  attempt to change `_frozen` after construction. Add tests for A05-A07 and A26.

### HIGH-2 — Index advanced before post-processing; failure is non-terminal and resumable

- **Location:** `app/market_data/engine.py:773` (`self.index += 1`) preceding `engine.py:775-776`
  (invariant) and `engine.py:777-778` (`complete_replay_candles`); `engine.py:810` (same call in
  `advance`).
- **Evidence:** probes A20, A21; `probe2.py` Q1/Q2.
- **Description:** an exception from `complete_replay_candles` (or from the post-advance invariant)
  propagates with `_failed` unset and the index already incremented. The tick's candle completion is
  lost with no rejection or result record, and a retry continues the replay: observed `index 1 → 3` and
  three ingested ticks after one completion failure.
- **Impact:** violates the stated contract "Index is not advanced before successful processing" and
  "Failure transitions to a deterministic terminal state"; a partially completed tick is presented as a
  healthy one, and the replay proceeds across a failed step.
- **Why not CRITICAL:** no duplicate ingestion and no unauthorized horizon movement result; the failure
  is an integrity gap in candle completion and terminal-state discipline rather than a direct path to
  out-of-policy trading.
- **Suggested direction (not implemented):** move `self.index += 1` after `complete_replay_candles`, or
  wrap the whole post-ingest tail (invariant + completion) in the same terminal-failure handler used for
  ingestion, recording `COMPLETION_EXCEPTION` evidence and refusing further advancement.

### MEDIUM-1 — Failure paths outside the terminal-state handler

- **Location:** `engine.py:733` (invalid-tick branch `record_replay_rejection`), `engine.py:753`
  (duplicate branch `record_replay_rejection`), `engine.py:739-742` (out-of-horizon `ValueError`), and
  `require_utc` failures at `engine.py:730`.
- **Evidence:** A13, A14, A22, A23.
- **Description:** these paths raise without setting `_failed` and without advancing the index. They are
  deterministic — a retry raises the same exception — but they are not terminal, and the rejection-sink
  cases record nothing at all, so the object left behind is indistinguishable from an untouched replay.
- **Impact:** inconsistent terminal-state discipline; a caller that distinguishes "terminal" from
  "transient" will misclassify these as retryable.
- **Suggested direction:** extend the terminal handler to every raising path in `_process_one`, or
  document explicitly which exceptions are retryable and why.

### MEDIUM-2 — CI workflow is unchanged and fails at the repository root

- **Location:** `.github/workflows/offline-quality.yml:13-16` (identical to `c4751951`).
- **Evidence:** §9; rows 8-9 of §12.
- **Description:** `requirements-ci.txt`, `app/`, `tests/`, `tools/` and `tools/static_audit.py` all live
  under `APEX-1M-Foundation-Remediated-v0.3.0/`, not at the repository root where the workflow runs.
  Consequently the install step fails (exit 1), the pytest step aborts with 454 collection errors
  (exit 2), compileall passes vacuously after compiling nothing, and the static-audit step cannot find
  its script.
- **Impact:** CI provides no real verification of this repository. The claimed canonical command
  `python -m pytest -q tests` is not what the workflow runs.
- **Suggested direction:** add a `working-directory: APEX-1M-Foundation-Remediated-v0.3.0` (or `cd`) to
  each step, or replace `python -m pytest -v` with the package-scoped invocation. This is F3-R1 INFO-7,
  still open.

### MEDIUM-3 — Target commit and branch are not published

- **Evidence:** `git ls-remote origin` contains no `remediation/f3-r2-*` branch; zero occurrences of
  `a45bd2ae…`; no tags contain it.
- **Description:** the audited commit is local-only. A third party cannot re-verify this audit from
  GitHub, and F3-R1's publication condition C3 remains open for F3-R2 as well.
- **Impact:** the audit is reproducible only against a local object database; supply-chain provenance
  is unestablished.

### LOW-1 — `test_subclass_cannot_expand_horizon_via_attributes` gives false assurance

- **Location:** `tests/test_f3_r2_replay_integrity.py` (subclass test).
- **Description:** the test asserts that a plain subclass cannot expand the horizon, which is true, but
  it is presented as evidence that subclassing cannot widen the window. It does not test the attribute
  route that actually works (A05-A07), so the suite reads as covering a property it does not cover.

### LOW-2 — "112 subtests passed" not reproducible

- **Description:** `pytest-subtests` is absent; the evidence-interface run reports 134 passed and no
  subtests. The 134 count reproduces exactly, so this is a reporting-precision issue, not a substantive
  failure. See §12 row 7.

### INFORMATIONAL-1 — Protected-hash design is self-referential (carried from F3-R1)

- The `PROTECTED_HASHES` tables live in the same commit as the files they protect. They detect
  accidental drift and unilateral change, not a contributor who edits source and table together. F3-R2
  correctly does not overstate this. Not a defect of this remediation.

### INFORMATIONAL-2 — `_frozen` bypass is not the same as arbitrary-code bypass

- `object.__setattr__` and monkey-patching remain achievable and are correctly excluded. The audit
  distinguishes these from A05, which uses no privileged mechanism.

---

## 14. Residual risks

1. **Out-of-horizon evidence can be produced by a caller that clears `_frozen`** (HIGH-1). Any downstream
   consumer of replay output — evidence records, snapshot timestamps, candle history — should not treat
   `replay_time <= replay.end_time` as proof of authorization until HIGH-1 is fixed, because both sides
   of that comparison are attacker-controlled.
2. **Candle completion can silently fail while the replay continues** (HIGH-2). A completed M1 candle
   may be missing for a processed tick with no rejection, no result marker and no terminal state.
3. **CI does not verify anything** (MEDIUM-2). The 884-passing result in this report is auditor-produced,
   not CI-produced; there is currently no automated gate protecting the hash baselines or the horizon
   contract.
4. **The audit target is unpublished** (MEDIUM-3), so this report's commit identity cannot be
   independently re-derived from GitHub.
5. **Subtest evidence is unverified** (LOW-2).
6. **The F3-R1 finding that the protected hashes are self-referential** remains by design
   (INFORMATIONAL-1).

None of these involve broker connectivity, MT5/XM access, live trading, VPS state or Magic 1001. No such
surface was touched or required.

---

## 15. Final verdict

### **FAIL**

The PASS criteria are not met:

| Criterion | Status |
|---|---|
| All F3-R1 findings addressed | ❌ C1 resolved; C2 not (HIGH-1); C3 not (MEDIUM-3); C4 not (MEDIUM-2); C5 partial (HIGH-2) |
| Protected-file integrity remains effective | ✅ |
| Horizon invariant enforced | ❌ **HIGH-1** |
| Exception-safe replay advancement | ❌ **HIGH-2**, MEDIUM-1 |
| No unresolved critical/high findings | ❌ two HIGH |
| F2 / F3-R1 guarantees preserved | ✅ |
| Reproducible test evidence | ✅ (884/1, 22, 134, static audit, compileall; subtests unverified) |
| Exact commit verified | ✅ |

The remediation is materially better than F3-R1: `replay.py` is now correctly protected in both tables
with exact digests, the ingest-exception path is a genuine deterministic fail-stop with good diagnostic
evidence, the trust-boundary comment is honest, and all prior guarantees are preserved without
regression. Those improvements are real and are credited.

The verdict is nonetheless FAIL, because the two properties this remediation exists to establish are
both still defeated by ordinary means: the horizon freeze is disabled by one plain assignment to its own
enable flag, and the failure-integrity path still advances the cursor before its last fallible step and
then resumes after a failure. Both failures are demonstrated by executable probes against the audited
commit, not inferred from reading.

Per mission instructions, **no fixes were implemented**. The findings and suggested directions in
§13 are for Hermes to act on and for a subsequent audit to verify.

---

## 16. Confirmation of no modifications

The audit was strictly read-only. Concretely:

- **No source or test file was modified.** Both commits were extracted with
  `git archive <commit> | tar -x` into `/tmp/f3r2audit/f3r1` and `/tmp/f3r2audit/f3r2`; all inspection and
  all test execution happened in those copies. No `git checkout`, `git switch` or worktree was used, so
  the working tree was never changed to inspect the target.
- **No commits, branches, rebases, pushes, merges or PR changes.** `HEAD` remains
  `7dfc777fee771ea99ff1d203e2e7973481fb5dc7` on `fix/int001-r8-rejection-provenance`; the reflog head is
  unchanged (`7dfc777 HEAD@{0}: commit: fix(int001): validate RiskApproval before registering in
  portfolio_approvals`); the stash list is empty.
- **Pre-existing working-tree changes preserved.** `git status --porcelain=v1 -uall` reports exactly the
  same two entries before and after the audit:
  - ` M APEX-1M-Foundation-Remediated-v0.3.0/tests/pipeline/test_pipeline_portfolio.py`
  - `?? F3_R1_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md`
  plus the new untracked deliverable below. No destructive cleanup was performed.
- **No deployment, no broker connection, no MT5/XM access, no live trading, no VPS modification, no
  Magic 1001 change.** No network service was contacted except the read-only `git ls-remote origin` used
  to establish publication state.
- **No G1 approval and no Phase 2.3 authorization** is granted or implied by this report.
- **Report location:** `F3_R2_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md`, at the repository root, outside
  tracked source files and left untracked.
- **Temporary artifacts** are confined to `/tmp/f3r2audit/` (`f3r1/`, `f3r2/`, `full.diff`, `probe1.py`,
  `probe2.py`).

**Auditor:** Freebuff — Independent Security Auditor, mission F3-R2-EXT-AUDIT-001.
