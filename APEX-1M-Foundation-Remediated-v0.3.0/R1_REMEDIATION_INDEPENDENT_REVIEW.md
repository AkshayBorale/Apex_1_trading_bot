# R-1 Remediation — Independent Security Review

**Verdict: FAIL**

The public bypass is closed and the original vulnerability is no longer reproducible through
`ReplayStore.consume()`. However, the remediation does not pass the project's own test suite
(5 failures, 3 of 6 runner groups exit non-zero), the migrated replay tests no longer test the
replay layer they claim to test, and the "capability" introduced as the new boundary is trivially
obtainable by any module in the process (demonstrated, not theorised). The change is a correct
first step that was not verified before hand-off.

---

## 1. Exact commits reviewed

| Field | Value |
|---|---|
| Repository | `AkshayBorale/Apex_1_trading_bot` |
| Branch | `feature/market-data-engine-v1.0.0` |
| Vulnerable baseline | `59dbc9a0727a5549ac6d3e207b997a60e06c30df` |
| Remediation commit reviewed | `374ef72e7a0f8994c70dc02e72a2130302bb4f43` (`Correct validated replay call formatting`) |
| Working tree at review time | clean, `HEAD = 374ef72`, no local modifications |
| Environment | Python 3.9.6, pytest 8.4.2, macOS (darwin), `cryptography` 50.0.2 |
| Package under review | `APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1` |

Remediation series (this is a three-commit change, not one):

```
374ef72 Correct validated replay call formatting
572337a Harden direct replay API rejection and test result adapter
1f819d3 Exercise replay persistence only through validated ingestion
```

Baseline comparison commit used for reproduction: `59dbc9a` (the R-1 vulnerable baseline).

---

## 2. Diff reviewed

`git diff 59dbc9a..374ef72 --stat`:

```
 .../evidence-interface/replay.py             | 13 +++++++++
 .../evidence-interface/validation.py         |  8 +++++-
 .../tests/recovery/test_replay_store.py      | 31 ++++++++++++++++++----
 3 files changed, 46 insertions(+), 6 deletions(-)
```

### `evidence_interface/replay.py`

| Lines | Change |
|---|---|
| 154–156 | `consume()` replaced by an unconditional stub returning `ReplayResult(False, FailureCode.INVALID_CONFIGURATION, "")`. No database access, no persistence. |
| 158–239 | New `_consume_after_validation(envelope, *, validated_at, authorization)`. Line 164 imports the sentinel from `validation`; line 165 rejects unless `authorization is _REPLAY_PERSISTENCE_AUTHORIZATION`. Lines 168–239 are the pre-existing persistence body, moved verbatim (schema re-parse, `BEGIN IMMEDIATE`, digest/checkpoint/anchor compare, recovery-state check, duplicate/sequence checks, `INSERT INTO records` at line 213, commit, checkpoint, anchor advance). |

The method docstring is explicit about its own scope:

> "This is an in-process API guard against accidental bypass, not a sandbox against hostile code
> already executing inside this Python process."

### `evidence_interface/validation.py`

| Lines | Change |
|---|---|
| 15 | `_REPLAY_PERSISTENCE_AUTHORIZATION = object()` — module-level sentinel, exported by name (leading underscore only). |
| 111–112 | `if not result.accepted: return result` — unchanged early return before persistence. |
| 113–116 | `validate_and_consume_evidence()` now calls `replay_store._consume_after_validation(..., authorization=_REPLAY_PERSISTENCE_AUTHORIZATION)`. |

### `tests/recovery/test_replay_store.py`

| Lines | Change |
|---|---|
| 6–16 | Imports extended (`ReplayResult`, `Surface`, `validate_and_consume_evidence`, `create_test_keys`, `registry`, `expected`, `stream_identity`, `envelope_to_mapping`, `canonical_json`, `timedelta`). |
| 36–49 | `submit()` rewritten: builds wire bytes from the parsed envelope and calls `validate_and_consume_evidence()`, then collapses the `ValidationResult` into a `ReplayResult` via `ReplayResult(result.accepted, next(iter(result.failed_checks), None), stream_identity(item), store.high_watermark(...) or 0)`. |
| 62–69 | New test `test_public_consume_fails_closed_without_persisting`. |
| 99 | One remaining direct `store.consume(...)` call replaced with `submit(...)`. |

No test files were deleted, and no assertions were removed or relaxed. There is no evidence of
tests being edited to hide a failure; the failures are visible.

---

## 3. Reproduction of the original R-1 vulnerability (baseline)

Performed on a read-only export of the baseline commit, so the working tree was never touched:

```bash
git archive 59dbc9a0727a5549ac6d3e207b997a60e06c30df \
  APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1 | tar -x -C /tmp/r1base
cd /tmp/r1base/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1
PYTHONPATH=$PWD python3 /tmp/r1_probe.py BASELINE-59dbc9a
```

Attack used: a **schema-valid, content-hash-correct `A_BROKER_CRYPTOGRAPHIC` envelope whose Ed25519
signature is a single flipped byte**, produced by signing correctly and then corrupting
`signature_metadata.signature_b64` (content hash is computed with `signature_metadata = None`, so it
remains valid). `parse_envelope()` accepts it, as `validation.py` did before the fix.

Actual baseline output:

```
== A. forged Ed25519 signature: parse_envelope() then DIRECT ReplayStore.consume() ==
parse_envelope parsed=True failures=[]
consume accepted=True failure=None watermark=1

== B. forged Ed25519 signature: validated pipeline ==
validated accepted=False outcome=Outcome.REJECTED failed=['SIGNATURE_INVALID'] watermark=0

== E. other provenance classes: direct consume (parsed first) vs validated pipeline ==
D_CALLER                     direct: accepted=True failure=None   wm=1 | validated: accepted=False failed=['UNTRUSTED_EVIDENCE_CLASS'] wm=0
C_LOCAL_HMAC bad MAC         direct: accepted=True failure=None   wm=1 | validated: accepted=False failed=['HMAC_INVALID'] wm=0
A_BROKER unknown key_id      direct: accepted=True failure=None   wm=1 | validated: accepted=False failed=['TRUSTED_KEY_MISSING'] wm=0
B_TRUSTED_LOCAL attacker     direct: accepted=True failure=None   wm=1 | validated: accepted=False failed=['COLLECTOR_MISMATCH', 'UNSUPPORTED_EVIDENCE_CLASS'] wm=0
B_TRUSTED_LOCAL bad version  direct: accepted=True failure=None   wm=1 | validated: accepted=False failed=['UNSUPPORTED_EVIDENCE_CLASS'] wm=0
```

**R-1 is CONFIRMED and reproducible at baseline.** A forged signature, a bad HMAC, an unknown key id,
a caller-supplied class-D envelope, and an untrusted collector all persist through direct
`consume()` (`watermark = 1`), each rejected by the validated pipeline.

---

## 4. Remediation behaviour — direct `consume()`

Same probe against `374ef72`:

```
== A. forged Ed25519 signature: parse_envelope() then DIRECT ReplayStore.consume() ==
parse_envelope parsed=True failures=[]
consume accepted=False failure=FailureCode.INVALID_CONFIGURATION watermark=0

== E. other provenance classes: direct consume (parsed first) vs validated pipeline ==
D_CALLER                     direct: accepted=False failure=INVALID_CONFIGURATION wm=0 | validated: REJECTED ['UNTRUSTED_EVIDENCE_CLASS'] wm=0
C_LOCAL_HMAC bad MAC         direct: accepted=False failure=INVALID_CONFIGURATION wm=0 | validated: REJECTED ['HMAC_INVALID'] wm=0
A_BROKER unknown key_id      direct: accepted=False failure=INVALID_CONFIGURATION wm=0 | validated: REJECTED ['TRUSTED_KEY_MISSING'] wm=0
B_TRUSTED_LOCAL attacker     direct: accepted=False failure=INVALID_CONFIGURATION wm=0 | validated: REJECTED ['COLLECTOR_MISMATCH','UNSUPPORTED_EVIDENCE_CLASS'] wm=0
B_TRUSTED_LOCAL bad version  direct: accepted=False failure=INVALID_CONFIGURATION wm=0 | validated: REJECTED ['UNSUPPORTED_EVIDENCE_CLASS'] wm=0
```

Additionally, a **fully valid** signed envelope submitted through `consume()` also returns
`INVALID_CONFIGURATION` (the stub is unconditional, so it does not even leak acceptance for good
evidence). `consume()` performs no I/O and cannot persist: it constructs its `ReplayResult`
literally and returns.

**Conclusion: direct public persistence is closed for every evidence class tested (A, B, C, D and
valid input), and no record is written.**

---

## 5. The new "capability" — challenged and broken

Any module in the process can obtain the sentinel, because it is a plain module-level attribute:

```python
from evidence_interface.validation import _REPLAY_PERSISTENCE_AUTHORIZATION as SENTINEL
```

Executed against `374ef72` with the **same forged-signature envelope**:

```
== C. forged signature via internal _consume_after_validation; sentinel imported by another module ==
internal accepted=True failure=None watermark=1
```

That is a complete bypass of the intended boundary: forged provenance persisted, high-watermark
advanced, while the validated pipeline rejects the same bytes with `SIGNATURE_INVALID`.

A wrong object is refused, so the check itself works:

```
== I. wrong authorization object: internal method must reject and not persist ==
internal(bogus auth): accepted=False failure=FailureCode.INVALID_CONFIGURATION wm=0
```

### Is the authorization object a meaningful security boundary?

**No.** It is an accidental-misuse guard, and the implementation says so itself. Concretely:

1. **No caller authentication.** The check is object identity against a module attribute. Nothing
   verifies *which* code is calling, and nothing prevents a caller from importing the attribute.
2. **No privilege separation.** Python has no in-process capability enforcement. Any code that can
   import `evidence_interface.validation` can read the sentinel; any code that can import
   `evidence_interface.replay` can call `_consume_after_validation`.
3. **Not resistant to the threat R-1 described.** R-1 was "a caller persists evidence without
   provenance verification". A buggy or unaware caller that reaches for `_consume_after_validation`
   must write one extra import; a hostile caller has no obstacle at all.
4. **The underlying method still has no provenance check.** `_consume_after_validation` (replay.py
   158–239) validates schema, content hash, recovery state, sequence, duplicates — but never calls
   `provenance_failures()`. All provenance enforcement lives in the caller (`validation.py`). The
   persistence primitive therefore remains unsafe by construction; only its name and a one-line
   guard stand between it and forged evidence.
5. **Same precedent as recovery permits.** `recovery.py` already ships `_PERMIT_TOKEN` with the same
   pattern, and `tests/support.py` demonstrates forging/using it. So this is an accepted house
   style for "keep honest callers honest", not a cryptographic control. It is defensible *only* if
   the threat model excludes malicious in-process code, and that exclusion must be stated where
   integrators will read it.

What would be a real boundary: (a) keep the only persistence path inside the validated function and
never expose a persistence method at all (private, underscore-name not enough — make it a closure
or module-private helper that is not a method on the store), or (b) accept that in-process code is
trusted and drop the pretence, documenting the trust boundary as "process integrity".

---

## 6. Validation failures never reach persistence

| Case | Result |
|---|---|
| Forged Ed25519 signature | `REJECTED ['SIGNATURE_INVALID']`, watermark 0 |
| Unknown key id | `REJECTED ['TRUSTED_KEY_MISSING']`, watermark 0 |
| Invalid HMAC | `REJECTED ['HMAC_INVALID']`, watermark 0 |
| `D_CALLER` | `REJECTED ['UNTRUSTED_EVIDENCE_CLASS']`, watermark 0 |
| Untrusted collector / wrong collector version | `REJECTED ['UNSUPPORTED_EVIDENCE_CLASS']`, watermark 0 |
| Valid provenance, stale timestamp | `REJECTED ['STALE_EVIDENCE']`, watermark 0 |
| Valid provenance, `volume = "0"` re-signed payload | `REJECTED ['INVALID_POSITION_VOLUME']`, watermark 0 |

Source confirms ordering: `validation.py:111-112` returns the failed `ValidationResult` before line
113 can reach persistence, and the persistence call is the last action in the `try`.

Relevant output (probe 2):

```
== G. volume=0 forged but correctly re-signed ==
public consume(parsed): accepted=False failure=INVALID_CONFIGURATION wm=0
validated pipeline:     accepted=False failed=['INVALID_POSITION_VOLUME'] wm=0

== H. valid provenance but stale timestamp ==
accepted=False failed=['STALE_EVIDENCE'] wm=0
```

**The volume storage-boundary control still exists** (inside the schema parse used by the internal
method) even though the public API no longer exposes it.

---

## 7. Valid evidence still persists; duplicate, sequence, recovery, concurrency, crash

| Property | Evidence | Result |
|---|---|---|
| Valid signed evidence persists | probe D: `accepted=True failed=[] watermark=1` | PASS |
| Duplicate `evidence_id` rejected, no persist | probe F: `['DUPLICATE_EVIDENCE_ID','SEQUENCE_ROLLBACK']` | PASS (rejected, watermark unchanged) |
| Sequence gap rejected | probe F: `['SEQUENCE_GAP','SEQUENCE_ROLLBACK']` | PASS |
| Concurrency: at most one commit of 8 | `test_concurrent_duplicate_submissions_have_at_most_one_commit` | PASS |
| Crash before write / before commit | `test_crash_before_write_and_before_commit_leave_old_state_consistent` | PASS |
| Crash after commit / after checkpoint | `test_crash_after_commit_locks_state_on_restart`, `test_crash_after_checkpoint_without_anchor_update_fails_closed` | PASS |
| Crash after external anchor advance | `test_crash_after_external_anchor_update_is_durable_but_acknowledgement_ambiguous` | **FAIL** (assertion only; behaviour correct — see §8) |
| Recovery transition crash boundaries | `test_recovery_transition_crash_boundaries_never_restore_ready_silently` | PASS |
| Missing/corrupt checkpoint, tampered rows | `test_missing_database_or_checkpoint_is_recovery_required`, `test_corrupt_checkpoint_database_and_rollback_fail_closed` | PASS |

Crash integrity was independently verified (probe 2, case J). After a synthetic crash at
`after_anchor`, the record is durable and an ambiguous retry does **not** double-write:

```
crashed submit: accepted=False failed=['PERSISTENCE_FAILURE']
watermark after crash: 1
resubmit: accepted=False failed=['SEQUENCE_ROLLBACK', 'DUPLICATE_EVIDENCE_ID', 'DUPLICATE_CAPTURE_ID']
watermark after resubmit: 1
```

---

## 8. Test suite results — the remediation fails its own gate

Run exactly as the project's README prescribes, but with pytest output redirected outside the repo
(so tracked reports were not rewritten):

```bash
cd APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q tests
```

| Tree | tests | failures | errors | skipped | pytest exit |
|---|---:|---:|---:|---:|---:|
| Baseline `59dbc9a` (isolated export) | 116 | 0 | 0 | 1 | 0 |
| Remediation `374ef72` | 117 | **5** | 0 | 0 | **1** |

(The baseline's single skip is a historical-harness isolation test that only runs when the
repository-level v0.1.2 zip is present; it runs and passes in the real tree. Comparable count is
116 → 117, i.e. exactly the one new regression test.)

Per-group, matching `tools/run_tests.py` groups (its own exit code would be non-zero):

| Group | pytest exit | Result |
|---|---:|---|
| `tests` (all) | 1 | 5 failed, 112 passed |
| `tests/recovery` | 1 | 4 failed, 22 passed |
| `tests/volume` | 1 | 1 failed, 3 passed |
| `tests/broker_date` | 0 | 8 passed |
| `tests/replay_v101` | 0 | 7 passed |
| `tests/test_isolation` | 0 | 1 passed |

### Failures, with causes

| # | Test | Asserted | Got | Cause |
|---|---|---|---|---|
| 1 | `test_first_submit_restart_and_replay_rejection` | `DUPLICATE_EVIDENCE_ID` | `SEQUENCE_ROLLBACK` | Migrated `submit()` returns the *first* failed check from the whole validator; validation rejects the replay earlier with a sequence code, so the replay-layer code never surfaces. |
| 2 | `test_duplicate_id_capture_and_content_rejected` | `DUPLICATE_EVIDENCE_ID` | `CAPTURE_MISMATCH` | Same, plus the adapter calls `expected(kind=...)` with the **default capture `capture-1`** instead of `capture=item.capture_id`, so identity fails before replay logic runs. |
| 3 | `test_sequence_gap_and_timestamp_rollback_rejected` | `SEQUENCE_GAP` | `CAPTURE_MISMATCH` | Same adapter defect (capture not propagated). |
| 4 | `test_crash_after_external_anchor_update_is_durable_but_acknowledgement_ambiguous` | `DUPLICATE_EVIDENCE_ID` | `SEQUENCE_ROLLBACK` | Same as #1. Durability itself is correct (§7). |
| 5 | `tests/volume/...test_manual_envelope_construction_cannot_bypass_volume_check_at_storage_boundary` | `INVALID_POSITION_VOLUME` | `INVALID_CONFIGURATION` | Test was **not migrated**; it still calls the now-dead public `store.consume()`. The control still works through the validated pipeline (probe G). |

None of these are "the security fix exposes a bug in production code"; all five are test-harness
defects introduced by an incomplete migration. They are still failures: the project's declared
verification procedure (`tools/run_tests.py ...`) exits non-zero.

### Tracked report now contradicts reality

`reports/TEST_RESULTS.md` is tracked in git and still states:

```
| all | 0 | 116 | 0 | 0 |
| recovery | 0 | 25 | 0 | 0 |
| volume | 0 | 4 | 0 | 0 |
```

That is the pre-remediation snapshot (116 tests). The remediation commits did not update it, which
is direct evidence that the suite was not run before hand-off.

---

## 9. Call-site inventory (every `.consume(` / internal persistence call in the repository)

| Location | Kind | Effect |
|---|---|---|
| `evidence_interface/validation.py:113-116` | The only persistence caller | Uses the sentinel; reached only after validation succeeds. |
| `tests/recovery/test_replay_store.py:66` | Test | New fail-closed regression test; passes. |
| `tests/recovery/test_replay_store.py:36-49` (`submit`) | Test helper | Migrated to the validated pipeline, but defective (§8). |
| `tests/volume/test_volume_validation.py:76` | Test | Not migrated; now fails. |
| `tools/baseline_probes.py:58-59` | Tool | Calls `consume()` inside a probe string executed against a **v1.0.0 sandbox copy**, so it is unaffected by this change. |
| `design/evidence-interface-v1.0.0/evidence_interface/validation.py:109` | Prior-version package | Still the vulnerable call pattern. Historical baseline, retained for reproduction. |
| `trust-validation-harness-*/harness/state_store.py:56` | Unrelated component | Reservation `consume()`, different API. |

No package outside `design/evidence-interface-v1.0.x` imports `evidence_interface`
(`grep -rln evidence_interface --include=*.py`, excluding those trees: no hits). **There is no
production-facing ingestion path in this repository**; the package is a synthetic-only design
artifact. The replay store itself is documented as `"Synthetic/offline persistence primitive; no
production storage claim is made."`

### Alternate write paths

`grep -n "INSERT INTO records" evidence_interface/replay.py` returns exactly one site, line 213,
inside `_consume_after_validation`. `transition_recovery()` writes recovery state only. There is no
second record-writing API.

---

## 10. Tests weakened, removed or altered

- **Nothing deleted, nothing relaxed.** No assertion was removed or loosened; the five failures are
  loud.
- **But the migrated replay tests no longer test the replay layer.** Before, `submit()` invoked the
  replay store directly, so `DUPLICATE_EVIDENCE_ID`, `DUPLICATE_CAPTURE_ID`, `SEQUENCE_GAP`,
  `SEQUENCE_ROLLBACK` were produced by the replay store. Now `submit()` runs the full validator and
  maps only the first failure, so those assertions are satisfied — when they are satisfied at all —
  by validator-layer checks. The replay store's own duplicate/sequence guards are effectively
  untested through the public path.
- **The volume storage-boundary test lost its subject.** It now exercises the stub, which rejects
  everything for one uninformative reason, so it can no longer distinguish "volume check enforced"
  from "everything rejected".
- **The R-1 regression matrix from the prior review (R-1a…R-1h) was not implemented.** Only one
  generic test was added (`test_public_consume_fails_closed_without_persisting`). There is no test
  asserting that forged signatures / bad HMAC / unknown keys / untrusted collectors / `D_CALLER`
  are rejected *and not persisted* — the cases this review had to verify by hand.

---

## 11. Residual risks

1. **In-process code remains fully trusted.** `_consume_after_validation` + imported sentinel writes
   forged evidence (demonstrated). Anything that can execute Python in the host process — a plugin,
   a compromised dependency, a future ingestion adapter, a careless test helper — bypasses the
   boundary. This is acknowledged in the docstring but is not stated in
   `SECURITY_LIMITATIONS.md`, `README.md` or `CHANGELOG.md` (none mention this change at all).
2. **The persistence primitive itself still lacks provenance verification.** If a future refactor
   calls `_consume_after_validation` from a second place, or renames the guard, the vulnerability
   returns intact.
3. **`design/evidence-interface-v1.0.0` remains vulnerable in-tree** (`validation.py:109` →
   `replay.py:152`). It is the historical baseline and is used by `tools/baseline_probes.py`, but it
   is importable by anyone who puts that directory on `sys.path`.
4. **A subclass can reintroduce persistence.** `consume()` is a normal method; any subclass may
   override it. `CrashStore` already subclasses `ReplayStore` (for `_fault` only today).
5. **Stale verification artifacts.** `reports/TEST_RESULTS.md` claims 0 failures; the suite has 5.
   Any auditor trusting the report would be misled.
6. **Protected-file hash inventory** (`reports/PREIMPLEMENTATION_INVENTORY.json`, 497 entries) shows 3
   mismatches: `app/config.py`, `tools/documentation_audit.py`, `tools/static_audit.py`. None are in
   this diff, so they are pre-existing branch state, not caused by this remediation — but a green
   `tools/verify_v101_protected.py` is therefore not currently achievable.
7. **No provenance re-check at persistence.** Even on the validated path, the envelope is re-parsed
   (schema/content hash) but not re-verified; the persistence layer trusts the caller's earlier
   provenance decision. TOCTOU is not exploitable here (the envelope is an immutable parsed value),
   but it is a design coupling worth documenting.

---

## 12. Conditions to change this verdict to PASS WITH CONDITIONS

1. `python3 -m pytest -q tests` exits 0 with 0 failures (fix the 5 tests, do not delete them).
2. `submit()` propagates `capture=item.capture_id` and asserts against the *full* failed-check set
   (e.g. `assertIn`) rather than `next(iter(...))`, so replay-layer codes are asserted wherever they
   are produced.
3. `tests/volume/test_volume_validation.py` is migrated to the validated pipeline and again proves
   `INVALID_POSITION_VOLUME`, including that nothing is persisted.
4. The R-1a…R-1h regression matrix is implemented: forged signature, unknown key id, bad HMAC,
   `D_CALLER`, untrusted collector, and valid control, each asserting rejection **and**
   `high_watermark == 0`, driven through the validated pipeline; plus one explicit test documenting
   that direct `consume()` cannot persist.
5. `reports/TEST_RESULTS.md` / `TEST_RESULTS.json` are regenerated from a real run.
6. `SECURITY_LIMITATIONS.md` states the trust boundary plainly: persistence is protected against
   accidental misuse only; any code executing in-process can bypass it; the store must not be
   exposed to untrusted plugins.
7. (Recommended) Move the persistence body out of a store *method* into a module-private function
   used only by `validation.py`, or require a value that a caller cannot simply import. If the team
   accepts the in-process trust model instead, say so explicitly and remove the implication that the
   sentinel is a security control.

---

## 13. Assessment summary

| Question | Answer |
|---|---|
| Is the original R-1 vulnerability reproducible at baseline? | **Yes** — forged signature persisted, watermark 1. |
| Does direct `consume()` reject all evidence classes now? | **Yes** — A/B/C/D and valid input all return `INVALID_CONFIGURATION`, nothing persisted. |
| Can `_consume_after_validation` + sentinel be reached by another module? | **Yes** — one import; forged evidence persisted (`accepted=True`, watermark 1). |
| Is the authorization object a meaningful security boundary? | **No** — accidental-misuse guard only, as its own docstring concedes. |
| Do validation failures ever reach persistence? | **No** — verified across 7 failure classes. |
| Does valid evidence still persist? | **Yes**. |
| Are duplicate/sequence/recovery/concurrency/crash behaviours intact? | **Yes** behaviourally; one crash test fails on the expected failure code only. |
| Any production-facing bypass left in this repository? | **No** — no package outside the design trees imports the interface; no second record writer. |
| Were tests weakened or hidden? | Not deleted or relaxed, but the migrated tests no longer test the replay layer, one test was left un-migrated, and the required regression matrix was never added. |
| Does the suite pass? | **No** — 5 failed / 112 passed vs baseline 0 failed / 115 passed. |

---

## 14. Limitations

- `tools/run_tests.py`, `tools/verify_v101_protected.py` and `tools/baseline_probes.py` were **not
  executed**, because each rewrites tracked files under `reports/` and `PROTECTED_FILE_HASH_REPORT.md`.
  Their logic was replicated read-only instead (per-group pytest, in-memory hash comparison).
- `tools/mutation_checks.py` was not run (mutates sources; out of scope for a read-only review).
- No broker, MT5, XM, VPS or network access was used. SHADOW_SIM / synthetic-only throughout.
- Two tracked report files were inadvertently regenerated when a probe module's top-level code was
  executed under pytest; both were restored with `git checkout --` and the tree was verified clean
  (`git status --porcelain` empty) at `374ef72` before this report was written.
- The adversarial probes live at `/tmp/r1_probe.py` and `/tmp/r1_probe2.py` (ephemeral). Appendix A
  reproduces the critical bypass in self-contained form.

---

## Appendix A — minimal reproduction of the capability bypass (remediation tree)

```python
import base64, json, tempfile
from pathlib import Path
from evidence_interface.enums import EvidenceClass
from evidence_interface.hashing import content_digest
from evidence_interface.policy import reference_policy
from evidence_interface.replay import ReplayStore
from evidence_interface.schema import parse_envelope
from evidence_interface.canonicalization import canonical_json
from evidence_interface.sequence import stream_identity
from evidence_interface.validation import _REPLAY_PERSISTENCE_AUTHORIZATION as SENTINEL
from tests.support import MemoryAnchor, create_test_keys, make_mapping, seal, synthetic_ready

private, _, trust = create_test_keys()
raw = seal(make_mapping(evidence_class=EvidenceClass.A_BROKER_CRYPTOGRAPHIC), signing_private=private)
obj = json.loads(raw)
sig = bytearray(base64.b64decode(obj["signature_metadata"]["signature_b64"]))
sig[0] ^= 0xFF                                     # forge the signature
obj["signature_metadata"]["signature_b64"] = base64.b64encode(bytes(sig)).decode()
forged = canonical_json(obj)

env, failures = parse_envelope(forged, reference_policy())   # schema + content hash only
assert env is not None, failures

td = tempfile.mkdtemp(dir="/tmp")
store = synthetic_ready(ReplayStore.initialize_synthetic_test_store(
    str(Path(td) / "l.sqlite"), str(Path(td) / "l.json"), anchor=MemoryAnchor()))

print(store.consume(env, validated_at="2026-01-05T12:00:00.000000Z"))       # rejected
print(store._consume_after_validation(env, validated_at="2026-01-05T12:00:00.000000Z",
                                      authorization=SENTINEL))              # accepted, persisted
print(store.high_watermark(stream_identity(env)))                            # 1
```

Observed on `374ef72`:

```
ReplayResult(accepted=False, failure=<FailureCode.INVALID_CONFIGURATION: 'INVALID_CONFIGURATION'>, stream_id='', high_watermark=0)
ReplayResult(accepted=True, failure=None, stream_id='BrokerSynthetic|server-1|account-1|-|-|account_snapshot', high_watermark=1)
1
```
