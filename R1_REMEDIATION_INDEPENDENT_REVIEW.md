# R-1 Remediation — Independent Security Review (second pass)

**Reviewer role:** independent adversarial reviewer, read-only.
**Scope:** synthetic/offline evidence interface only. SHADOW_SIM. No broker, MT5, XM, VPS or live execution touched.

**Verdict: PASS WITH CONDITIONS**

R-1, as declared (untrusted evidence reaching replay persistence without provenance/signature
verification through a *public* API), is resolved in `design/evidence-interface-v1.0.1`. The public
`ReplayStore.consume()` no longer persists, every external-evidence path in the package goes through
`validate_and_consume_evidence()`, and persistence is now a private, explicitly non-authoritative
step. The documented threat model (all in-process code trusted) is consistent with the architecture
as it exists today, and the document states the correct architectural remedy for a stronger model
instead of pretending an underscore provides privilege separation.

It is not an unconditional PASS because the guarantee is an API convention rather than an enforced
boundary, the trust-model restriction is only prose, and there is a shipped sibling package that
still contains the vulnerable public method. Those are conditions C1–C5 in §10, not new R-1 defects.

This report is deliberately **not** written over the first-pass review of `374ef72` at
`APEX-1M-Foundation-Remediated-v0.3.0/R1_REMEDIATION_INDEPENDENT_REVIEW.md` (added in `a5be645`,
verdict FAIL); that document is corroborated and superseded by this one and is retained unchanged as
evidence.

---

## 1. Facts verified in this review

| # | Fact | Method |
|---|------|--------|
| F1 | Baseline `59dbc9a` persists a forged-signature envelope through the public `consume()` | independent probe, §3 |
| F2 | Baseline pipeline rejects the same bytes with `SIGNATURE_INVALID` and persists nothing | independent probe, §3 |
| F3 | At `7c5d639`, public `consume()` returns `INVALID_CONFIGURATION`, 0 rows, watermark 0 | probe + source, §3, §4 |
| F4 | At `7c5d639`, `_persist_validated()` **does** persist forged, stale, D_CALLER and untrusted-collector evidence | probe, §5 |
| F5 | `_persist_validated()` independently enforces schema and content hash (re-parse), and rejects tampered payload with `CONTENT_HASH_MISMATCH` | probe, §5 |
| F6 | All six R-1 matrix classes are rejected end-to-end with the expected code and **0 rows** written | independent re-implementation, §6 |
| F7 | Valid signed control still persists exactly one row | probe, §6 |
| F8 | Duplicate replay is rejected with no additional row | probe, §6 |
| F9 | Evidence-interface suite: **119 passed**, exit 0, at exact commit `7c5d639` | `git archive` export + pytest, §6 |
| F10 | Application suite: **740 passed**, exit 0, at exact commit `7c5d639` | `git archive` export + pytest, §6 |
| F11 | Mutation suite reports 13/13 targeted mutations detected | `tools/mutation_checks.py` on a `/tmp` export, §6 |
| F12 | GitHub Actions run `46208802806` has `head_sha = 7c5d639…`, job `offline-tests` **success** on all steps, run-level conclusion **cancelled** | GitHub REST API (public repo), §7 |
| F13 | Only one `INSERT INTO records` exists in the package (`replay.py:212`); its only caller is `validation.py:111` | grep + source, §4 |
| F14 | No package code outside `design/` imports `evidence_interface`; `app/` contains no `importlib`/`eval`/`exec`/`pickle`/`yaml.load` | grep, §8 |

## 2. Assumptions (not verified, stated as such)

- **A1.** The eventual host application will feed broker bytes only to `validate_and_consume_evidence()`.
  The package contains no production ingestion integration, so this cannot be verified from source;
  the docs say so explicitly (`SECURITY_LIMITATIONS.md:11`).
- **A2.** No untrusted third-party code will be imported into the same interpreter as the replay
  store. This is the declared assumption; it is not enforced by code (condition C2).
- **A3.** The recorded CI step conclusions reflect the same source that `7c5d639` contains. I verified
  `head_sha` and independently reproduced identical pass counts, but I did not download the job logs
  (log download requires authentication and `gh` is not installed here).
- **A4.** The Ed25519/HMAC keys and anchor in tests are synthetic fixtures, not production key
  custody. Nothing in this review speaks to production key management.

---

## 3. Original vulnerability reproduction (baseline `59dbc9a`)

Tree exported read-only so no branch or worktree was created:

```
git archive 59dbc9a0727a5549ac6d3e207b997a60e06c30df \
  APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1 | tar -x -C /tmp/r1base2
cd /tmp/r1base2/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD python3 /tmp/r1p.py BASELINE-59dbc9a baseline
```

Output (verbatim):

```
[BASELINE-59dbc9a] mode=baseline stream=BrokerSynthetic|server-1|account-1|-|-|account_snapshot
  forged direct consume before wm = 0
  forged direct consume result     = ReplayResult(accepted=True, failure=None, stream_id='BrokerSynthetic|server-1|account-1|-|-|account_snapshot', high_watermark=1)
  forged direct consume after  wm = 1
  forged pipeline accepted        = False (<FailureCode.SIGNATURE_INVALID: 'SIGNATURE_INVALID'>,)
  forged pipeline after       wm  = 0
  valid direct consume result     = ReplayResult(accepted=True, failure=None, stream_id='BrokerSynthetic|server-1|account-1|-|-|account_snapshot', high_watermark=1)
  valid direct consume after  wm  = 1
```

**Exact permitting code path at baseline:** `evidence_interface/replay.py:154` `consume()` performs
`parse_timestamp(validated_at)` and then the full persistence sequence (`BEGIN IMMEDIATE` →
checkpoint/anchor digest comparison → recovery-state check → duplicate/sequence checks →
`INSERT INTO records` → checkpoint → anchor advance). It never consults the envelope's signature,
HMAC, evidence class, collector identity, freshness or completeness. Any caller holding a parsed
envelope could therefore persist evidence that the validated pipeline rejects.

**State before/after:** watermark 0 → 1 and one durable row for the forged envelope; the same bytes
through `validate_and_consume_evidence()` produce `SIGNATURE_INVALID` with watermark 0.
**Malformed vs. untrusted are distinct:** the forged envelope is structurally valid and
content-hash-consistent — only its signature is wrong. It is *persisted*, not merely rejected.

---

## 4. Remediation source analysis (`7c5d639`, docs `961a08e`)

### 4.1 Public surface fails closed — `replay.py:154-156`

```python
def consume(self, envelope, *, validated_at):
    """Reject direct persistence; use validate_and_consume_evidence() instead."""
    return ReplayResult(False, FailureCode.INVALID_CONFIGURATION, "")
```

The stub holds no connection and touches no file, so a rejected call cannot mutate replay state
(F3). Note it returns an empty `stream_id`, so callers cannot even learn the stream from a rejected call.

### 4.2 Single persistence implementation — `replay.py:158-238`

`_persist_validated()` is the only code writing `records` (F13). Enforcement actually performed inside it:

| Line | Check |
|---|---|
| 175-176 | input must be an `EvidenceEnvelope` (`INVALID_SCHEMA` otherwise) |
| 177-181 | re-serialise via `envelope_to_mapping` + `parse_envelope(..., reference_policy())` → strict schema and **content hash** are re-verified on the persistence side |
| 183 | `validated_at` must parse |
| 185-190 | `BEGIN IMMEDIATE`, checkpoint **and** anchor digest agreement, else `RECOVERY_REQUIRED` |
| 191-193 | recovery state must be `READY` |
| 196-201 | duplicate `evidence_id` / `capture_id` → `DUPLICATE_*` |
| 203-210 | sequence rollback/gap and capture/validation timestamp monotonicity |
| 212-224 | insert, checkpoint, anchor advance; only then `accepted=True` |
| 225-238 | `ValueError/TypeError` → `INVALID_TIMESTAMP`, `RecoveryRequired` → `RECOVERY_REQUIRED`, `IntegrityError` → `REPLAY_DETECTED`, other DB/OS/runtime → `PERSISTENCE_FAILURE`, always with rollback |

**What it does not check:** signature/HMAC/trusted key, evidence class policy, expected identity,
collector binding, freshness/broker-date, completeness, volume semantics. Those live only in
`validate_evidence()`. This is the deliberate division of labour, and it is exactly why §5 works.

### 4.3 The pipeline — `validation.py:90-122`

`recovery_state` gate (97-98) → `parse_envelope` (99-103) → `prior_state_for` (104) →
`validate_evidence` with identity, completeness, freshness, sequence and provenance
(105-108) → **early return on any failure, before persistence** (109-110) → `_persist_validated`
(111-113) → persistence failure folded into the validation result (114-118). Both `recovery_state()`
raising and any unexpected exception are converted to fail-closed results (119-122).

This ordering makes "validation failures never persist" a structural property, not a test convention:
there is no branch from a failed check to the insert.

### 4.4 Concurrency and TOCTOU

`prior_state_for()` is read outside the write transaction, so validation sees a snapshot. Persistence
re-reads `MAX(sequence)` and both uniqueness keys inside `BEGIN IMMEDIATE` (194-201), so a stale
validation snapshot cannot produce a double commit; the suite's 8-thread test still proves at most one
commit. Sequence/timestamp monotonicity is likewise re-checked at write time.

### 4.5 Workflow — `.github/workflows/apex-offline-quality.yml`

`offline-tests` runs the application suite (line 38), the v1.0.1 suite (42-44), `compileall` (45) and
the offline runtime-boundary audit (47). `concurrency.cancel-in-progress` (20) means a later push to the
branch cancels an in-flight run — which is what happened to run `46208802806` (§7).

---

## 5. Direct persistence bypass attempts (`7c5d639`)

Same probe, current tree:

```
[CURRENT-7c5d639] mode=current stream=BrokerSynthetic|server-1|account-1|-|-|account_snapshot
  forged public consume result    = ReplayResult(accepted=False, failure=<FailureCode.INVALID_CONFIGURATION: 'INVALID_CONFIGURATION'>, stream_id='', high_watermark=0)
  forged public consume after wm  = 0
  forged _persist_validated       = ReplayResult(accepted=True, failure=None, stream_id='BrokerSynthetic|server-1|account-1|-|-|account_snapshot', high_watermark=1)
  forged _persist_validated wm    = 1
  stale+forged _persist_validated = ReplayResult(accepted=True, failure=None, stream_id='BrokerSynthetic|server-1|account-1|-|-|account_snapshot', high_watermark=1)
  stale+forged _persist_validated wm = 1
  forged pipeline accepted        = False (<FailureCode.SIGNATURE_INVALID: 'SIGNATURE_INVALID'>,)
  forged pipeline after       wm  = 0
  monkeypatched consume result    = ReplayResult(accepted=True, failure=None, stream_id='BrokerSynthetic|server-1|account-1|-|-|account_snapshot', high_watermark=1)
  monkeypatched consume wm        = 1
```

Enforcement surface of the private path, measured (probe 2):

```
  d-caller                     accepted=True  failure=None wm=1
  b-untrusted-collector        accepted=True  failure=None wm=1
  non-envelope dict            accepted=False failure=INVALID_SCHEMA
  tamper(payload only, stale content_hash) -> False FailureCode.CONTENT_HASH_MISMATCH wm= 0
  rows in db: 0
```

Read together with §4.2:

| Attempt | Result | Persisted? |
|---|---|---|
| public `consume()` with forged signature | `INVALID_CONFIGURATION` | no (0 rows, wm 0) |
| public `consume()` with valid envelope | `INVALID_CONFIGURATION` | no |
| `_persist_validated()` forged Ed25519 signature | **accepted** | **yes** |
| `_persist_validated()` stale + forged | **accepted** | **yes** |
| `_persist_validated()` evidence class `D_CALLER` | **accepted** | **yes** |
| `_persist_validated()` untrusted collector | **accepted** | **yes** |
| `_persist_validated()` non-envelope object | `INVALID_SCHEMA` | no |
| `_persist_validated()` payload altered, stale content hash | `CONTENT_HASH_MISMATCH` | no |
| monkey-patch `ReplayStore.consume = ReplayStore._persist_validated` | **accepted** | **yes** |
| `importlib`/`__import__`/`eval`/`exec`/`pickle`/`yaml.load` in `app/` | none found | n/a |

So: the *public* bypass is closed; the *private* bypass is trivially available to any code in the
process, and persists forged and stale evidence. That is the documented position (`replay.py:161-165`,
`SECURITY_LIMITATIONS.md:7-9`), not a hidden flaw — but it means the property "untrusted evidence
cannot be persisted" holds only because the process is trusted, not because the code checks.

I also re-checked the earlier sentinel variant: it no longer exists in this tree, so the
"importable authorization token" objection from the first review no longer applies. What replaced it
is honest prose rather than a token that looked like a boundary.

---

## 6. Regression matrix — independent execution

### 6.1 Tests shipped in `tests/recovery/test_replay_store.py`

- `test_public_consume_fails_closed_without_persisting` (63-69): asserts `INVALID_CONFIGURATION` **and**
  `high_watermark == 0`.
- `test_r1_provenance_regression_matrix_rejects_without_persisting` (72-111): six cases — forged
  signature, unknown key id, bad HMAC, `D_CALLER`, untrusted collector — each in its **own store**
  (97-101), each asserting the specific failure code (108), each asserting the wire re-parses (109-110,
  so rejection is semantic, not schema-level), each asserting watermark 0 on the computed stream (111).
- `test_r1_valid_signed_control_persists` (113-126): `accepted` and watermark 1.
- The `submit()` helper (37-45) now passes `expected(kind=..., capture=item.capture_id)` and returns
  the full result, fixing both defects from the first review.

The per-case isolation is the important improvement: with a shared store, an earlier rejection could
mask a later persistence.

### 6.2 Independent re-implementation (not the shipped test)

To avoid accepting the suite's own story, I rebuilt the matrix from the public pipeline and counted
raw rows in SQLite:

```
  forged-signature     accepted=False want=SIGNATURE_INVALID          got=['SIGNATURE_INVALID'] rows 0->0 wm=0
  unknown-key          accepted=False want=TRUSTED_KEY_MISSING        got=['TRUSTED_KEY_MISSING'] rows 0->0 wm=0
  bad-hmac             accepted=False want=HMAC_INVALID               got=['HMAC_INVALID'] rows 0->0 wm=0
  d-caller             accepted=False want=UNTRUSTED_EVIDENCE_CLASS   got=['UNTRUSTED_EVIDENCE_CLASS'] rows 0->0 wm=0
  untrusted-collector  accepted=False want=COLLECTOR_MISMATCH         got=['COLLECTOR_MISMATCH', 'UNSUPPORTED_EVIDENCE_CLASS'] rows 0->0 wm=0
  valid-control        accepted=True  rows 0->1 wm=1
  duplicate-replay     accepted=False got=['SEQUENCE_ROLLBACK', 'DUPLICATE_EVIDENCE_ID', 'DUPLICATE_CAPTURE_ID'] rows=1
```

Requirement D is satisfied: rejection was verified at the storage layer, not only by failure code.

### 6.3 Suites, at the exact commit

```
git archive 7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7 APEX-1M-Foundation-Remediated-v0.3.0 | tar -x -C /tmp/r1c
cd /tmp/r1c/APEX-1M-Foundation-Remediated-v0.3.0            && python3 -m pytest -q tests   →  740 passed in 3.47s (exit 0)
cd design/evidence-interface-v1.0.1                          && python3 -m pytest -q tests   →  119 passed in 1.73s (exit 0)
```

This reproduces the claimed 740/119 on the exact source commit, independently of the Actions logs.
The first-review failures (`CAPTURE_MISMATCH` masking, `SEQUENCE_ROLLBACK` mismatches, the un-migrated
volume test) are all gone.

### 6.4 Mutation coverage

`tools/mutation_checks.py` on a `/tmp` export: **13/13 targeted mutations detected**, including
`R02_positive_volume_check` and the three `R04_*` uniqueness/sequence mutants, so the migrated tests
still have teeth against the checks they claim to protect.

Gap: none of the 13 mutants restores the vulnerable `consume()` body. The probe named
`R06_historical_direct_write` (mutation_checks.py:85-104) actually mutates the historical-isolation
tooling (removes the sandbox extraction), not the R-1 stub. `test_public_consume_fails_closed…` is a
direct assertion that would kill such a mutant, but it has no mutation evidence. Minor, listed as C4.

### 6.5 Test-quality observations (none blocking)

- `tests/volume/test_volume_validation.py:83` asserts the watermark on a **hardcoded** stream string.
  I confirmed it currently matches the computed identity, so the assertion is valid — but if stream
  identity ever changes, `high_watermark` returns 0 for an unknown stream and the test would pass
  vacuously. Compute the identity instead.
- `tools/baseline_probes.py` is a script, not a test module: it calls `sys.exit()` at import (line 105)
  and its `test_R04_*` bodies still assert `store.consume(...).accepted`, i.e. the vulnerable
  expectation. Collecting it under pytest aborts the session (`INTERNALERROR … SystemExit: 0`, exit 3).
  CI only runs `tests/`, so this is inert today; it is a trap for the next maintainer.
- Running the suites **rewrites a tracked file**: `design/evidence-interface-v1.0.1/reports/HISTORICAL_V012_ISOLATION.json`
  is regenerated with machine-specific temp paths and a `copied_report_sha256_after` that differs from
  the committed value. Disclosed in §11.

---

## 7. CI evidence for `7c5d639`

Queried the public GitHub API (read-only):

| Field | Value |
|---|---|
| run id | `46208802806` |
| workflow | APEX-1M offline verification and release candidate |
| event / branch | `push` / `feature/market-data-engine-v1.0.0` |
| `head_sha` | `7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7` ✅ exact commit |
| run conclusion | **`cancelled`** |
| job `offline-tests` | `success` — all 9 steps `success` (app suite, v1.0.1 suite, compileall, static audit) |
| job `release-candidate` | `cancelled` after its build/verify and upload steps reported `success` |

Interpretation: the **verification job** genuinely passed on the exact commit; the **run as a whole is
cancelled**, because `concurrency.cancel-in-progress` (workflow line 20) cancelled it when the
documentation commits were pushed. The project states this correctly and claims no release:
`CHANGELOG.md` ("The later release-candidate job was interrupted by a documentation push; no release or
G1 approval is claimed") and `SECURITY_SCAN_REPORT.md`. Treating this as a successful *release* would
be wrong; treating it as successful *verification* is supported, and my local 740/119 reproduction
corroborates it. No step-log download was performed (A3).

---

## 8. Trust-boundary assessment

**The claim under test:** "Accepted evidence is persisted by the validated ingestion pipeline only."
That claim is **true as an API-design statement and false as an enforcement statement**. Stated exactly:

1. **Is `_persist_validated()` callable from another module?** Yes. Demonstrated with a forged envelope:
   accepted, one row. No token, no import restriction, no capability object.
2. **Can an imported module persist forged evidence?** Yes — that is the same call. It is not even
   necessary to monkey-patch; the method is a normal attribute.
3. **Can module state/imports/object references bypass validation?** Yes: attribute reassignment
   (`ReplayStore.consume = ReplayStore._persist_validated`) also works, and `prior_state_for()`/
   `recovery_state()` are public read paths. Subclassing `ReplayStore` and overriding `consume()` is
   another route.
4. **Are any current callers untrusted?** No. The package has no plugin system, no dynamic import, and
   `app/` contains no `importlib`/`eval`/`exec`/`pickle`/`yaml.load` (F14). No production ingestion
   integration exists yet (`SECURITY_LIMITATIONS.md:11`). Today's callers are first-party code and tests.
5. **Is the documented assumption consistent with the architecture?** Yes, *for the code that exists
   now*. `SECURITY_LIMITATIONS.md:9` says the private method is not a boundary, that all in-process
   code and dependencies are trusted, that the store must not be exposed to untrusted plugins/extensions/
   dynamically loaded code, and that the correct stronger design is a separate OS process or service
   with a narrow authenticated IPC interface. That is the right remedy; importantly, the document does
   **not** present the underscore as privilege separation.

**Verdict on the boundary:** acceptable **for the declared threat model only**. `_persist_validated`
is a misuse guard, not a security control, and the codebase now says so. Anyone who later loads
third-party code into this process, or exposes `ReplayStore` across a plugin boundary, gets a real R-1
regression with no code change on their side — hence condition C2. If hostile same-process code ever
enters scope, the minimum architectural change is the one already documented: move
`validate_evidence` + persistence behind a separate process, with a narrow authenticated IPC surface
(peer credentials or a key held only by the trusted process), so the untrusted side can submit wire
bytes but cannot reach the SQLite writer at all. No amount of Python-level guarding substitutes for that.

---

## 9. Remaining attack paths and residual risks

| ID | Risk | Severity | Status |
|---|---|---|---|
| R1-a | Any in-process module can call `_persist_validated()` and persist forged/stale/untrusted-class evidence (demonstrated) | High **if** hostile same-process code is in scope; None under declared model | Documented; condition C2 |
| R1-b | Monkey-patching / subclassing `consume()` restores persistence (demonstrated) | same as R1-a | Documented |
| R1-c | `design/evidence-interface-v1.0.0/evidence_interface/replay.py` still contains the vulnerable public `consume()` (line 191 insert) and **ships in the release archive** | Medium (dormant duplicate) | condition C1 |
| R1-d | "All external evidence goes through the pipeline" is unenforced prose until a real ingestion integration exists | Medium (integration-time) | condition C3 |
| R1-e | Volume-boundary test asserts a hardcoded stream id; could pass vacuously if identity changes | Low | condition C4 |
| R1-f | Running the suite rewrites tracked `reports/HISTORICAL_V012_ISOLATION.json`, so that artifact is not reproducible | Low (hygiene) | condition C5 |
| R1-g | `tools/baseline_probes.py` still encodes the vulnerable expectation and aborts pytest collection if imported | Low | condition C5 |
| R1-h | No mutation kills a restored direct-write `consume()` | Low | condition C4 |
| R1-i | Recovery-permit path (`transition_recovery`, replay.py:283-340) is likewise gated by in-process trust, not by a boundary | Informational | same model as R1-a |
| R1-j | Release-candidate job cancelled; no verified release artifact for this commit | Informational | no release claimed; not a security defect |

Nothing in this list is a *bypass of a boundary that the design claims to have*. R1-a/R1-b are the
boundary being absent, which the documentation now states plainly.

---

## 10. Recommendation

**Accept R-1 as resolved for `design/evidence-interface-v1.0.1` under the declared in-process-trust
model, subject to the following conditions.** Do not describe R-1 as "untrusted evidence can never be
persisted" without the qualifier; the accurate statement is "no untrusted evidence can be persisted
without in-process code deliberately bypassing the ingestion API."

- **C1 (before any packaging/release).** Ensure the vulnerable `evidence-interface-v1.0.0` copy cannot
  be imported or deployed as a live component: exclude it from runtime packaging, or mark it
  non-executable historical evidence. Do **not** edit it — it is a frozen baseline.
- **C2 (before any integration that loads third-party code).** Encode the trust restriction somewhere
  enforceable: package/import guard, a single documented entry-point module, and a test asserting no
  module outside the trusted set imports the writer. If untrusted same-process code becomes a
  requirement, implement the documented process/authenticated-IPC split first.
- **C3 (at ingestion integration).** Add an integration test proving broker bytes reach only
  `validate_and_consume_evidence()`, and that no adapter calls `_persist_validated` directly.
- **C4 (cheap, do soon).** Compute the stream identity in the volume test instead of hardcoding it; add
  one mutation that restores a direct write into `consume()` and expects a test failure.
- **C5 (hygiene).** Stop rewriting tracked reports from the test suite (write to a temp path, or mark
  the report generated); retire or clearly label `tools/baseline_probes.py` so its `test_R04_*`
  vulnerable expectations cannot be mistaken for current behaviour.

G1 remains BLOCKED and Phase 2.3 remains NOT AUTHORIZED; nothing here changes that, and this review
does not authorize broker/MT5/XM/VPS access or live execution.

---

## 11. Review process, restrictions and disclosure

- Read-only: no source or test edits, no commits, no branches, no push, `main` untouched. Baseline and
  exact-commit trees were exported with `git archive` into `/tmp` (`/tmp/r1base2`, `/tmp/r1c`); probes
  live in `/tmp/r1p.py`, `/tmp/r1p2.py`, `/tmp/r1p3.py`. Mutation checks and both suites were run
  against the `/tmp` export wherever they could write.
- **Disclosure:** running the application suite in the working tree regenerated the tracked
  `design/evidence-interface-v1.0.1/reports/HISTORICAL_V012_ISOLATION.json` (temp-path and digest
  churn only). I captured the diff for this record and restored the file with `git checkout --`;
  `git status --porcelain` was empty afterwards. This report is the only new file.
- Not run: GitHub Actions step logs (needs auth; `head_sha` and job conclusions were verified via API),
  and live broker/MT5/XM/VPS paths (out of scope by instruction).
- Separate from verified fact: §9 severities and §10 conditions are my judgement, not measurements.

## Appendix A — commands used

```bash
# baseline reproduction
git archive 59dbc9a0727a5549ac6d3e207b997a60e06c30df \
  APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1 | tar -x -C /tmp/r1base2
cd /tmp/r1base2/APEX-1M-Foundation-Remediated-v0.3.0/design/evidence-interface-v1.0.1
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD python3 /tmp/r1p.py BASELINE-59dbc9a baseline

# remediation probes
PYTHONPATH=$PWD python3 /tmp/r1p.py CURRENT-7c5d639 current
PYTHONPATH=$PWD python3 /tmp/r1p2.py
PYTHONPATH=$PWD python3 /tmp/r1p3.py

# exact-commit suites
git archive 7c5d639d6e4c3b87d17ccb2bc901a66b71f8a1b7 APEX-1M-Foundation-Remediated-v0.3.0 | tar -x -C /tmp/r1c
cd /tmp/r1c/APEX-1M-Foundation-Remediated-v0.3.0 && python3 -m pytest -p no:cacheprovider -q tests
cd design/evidence-interface-v1.0.1 && python3 -m pytest -p no:cacheprovider -q tests
python3 tools/mutation_checks.py

# CI evidence
curl -s https://api.github.com/repos/AkshayBorale/Apex_1_trading_bot/actions/runs/46208802806
curl -s "https://api.github.com/repos/AkshayBorale/Apex_1_trading_bot/actions/runs/46208802806/jobs?per_page=20"
```
