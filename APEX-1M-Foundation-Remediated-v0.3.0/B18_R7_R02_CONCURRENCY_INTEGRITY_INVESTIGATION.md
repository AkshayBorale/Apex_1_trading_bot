# APEX-1M — B-18 R7-02 and Trust-State Concurrency Investigation

**Independent security investigation (read-only). No remediation implemented.**

| Field | Value |
|---|---|
| Audited commit | `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` (`remediation/b18-r7-authenticated-content-integrity`) |
| Baseline for comparison | `434ac232988a14631f24dcee6deb11747e242262` (B-18 R6) |
| Isolated audit worktree | `/Users/akshayborale/.hermes/cache/scratch/apex-r7-02-investigation` (detached at `d4a40d7`) |
| Baseline worktree | `/Users/akshayborale/.hermes/cache/scratch/apex-r6-investigation` (detached at `434ac23`) |
| Environment | macOS 27.0.1, CPython 3.9.6, pytest (default env; CI pin `pytest==8.4.2` not installed — see §7.4) |
| Scope | SHADOW_SIM only. No broker/MT5/XM connection, no live execution, no VPS change. No R8. |
| Repo state | Main worktree untouched (branch `remediation/b5-s5-reservation-release`); only pre-existing untracked files present. No commit/push/branch switch. Freebuff's worktree (`Apex_1_trading_bot_r7_01`) read only. |

---

## 0. Final verdict

# CONFIRMED DEFECTS — REMEDIATION REQUIRED

Ten confirmed defects, two of them severity **High**, were reproduced against the exact reviewed commit. R7 is **not** accepted by this investigation.

R7 does deliver two of its headline properties: direct-SQL tampering of protected state is detected and fails closed, and the authenticated content-integrity baseline genuinely moved outside the SQLite file (R6 kept it in an in-DB `state_integrity` table, which an attacker with write access to the DB could rewrite). But the R7 claim that the external trust state is *authenticated* is not supported by the implementation: the HMAC over the high-water state file signs a constant payload, the per-database high-water values sit outside the signature, and malformed values are silently accepted as "no constraint". The R7 report's own anti-rollback and crash-recovery guarantees therefore do not hold.

Separately, the R7 remediation report (`B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md:76-77`) states that the two historical concurrency failures are "pre-existing… unrelated to these changes (enrollment/concurrency logic was not modified)". Matched, order-controlled baseline evidence (§5.4, 80 iterations per test per arm) partially contradicts this: the two **content-integrity** concurrency failures are R7-introduced (16/80 on R7, 0/80 on R6), while the R4 role-initialisation test is genuinely flaky on both baselines (R6 1/100) and `test_concurrent_enrollment_fails_safely` did not fail in 80 R7 iterations. The report's blanket "pre-existing" label is wrong for two of the four observed failures; R7's diff also *does* modify the enrollment and publication logic.

### Defect index

| # | Title | Sev | Classification | R7-introduced? |
|---|---|---|---|---|
| F-01 | Signed high-water state authenticates a constant payload; per-DB values unsigned | **High** | Confirmed defect | Inherited from R6 |
| F-02 | Malformed/non-numeric high-water silently accepted (no rollback constraint) | **High** | Confirmed defect | Inherited from R6 |
| F-03 | Legacy `recovery_references` remain usable by ordinary callers; enable tampered-state blessing + rollback | **High** | Confirmed defect | R7 partial fix, gap remains |
| F-04 | No cross-process serialization of trust state (lost updates, lost manifest entries, duplicated sequences) | **High** | Confirmed defect | Inherited from R6 |
| F-05 | Crash between DB commit and external publication is an unrecoverable wedge | **High** | Confirmed defect | R7 (design) |
| F-06 | Enrollment is not atomic; partial enrollment is accepted on retry | Medium | Confirmed defect | R7 (design) |
| F-07 | Concurrent authorized mutation loses a legitimate trade (R7-only) | Medium | Confirmed defect | **R7-introduced** (16/80 vs 0/80 in matched baseline runs) |
| F-08 | `database is locked` escapes the intended exception boundary; no busy timeout | Medium | Confirmed defect | Inherited (manifests as an R7-only intermittent failure, 1/80 vs 0/80) |
| F-09 | Identity manifest per-entry `sequence` is degenerate (always 1); rollback check inert | Medium | Confirmed defect | Inherited from R6 |
| F-10 | Manifest top-level `sequence` counter unsigned and unread | Low | Confirmed defect (documented limitation upstream) | Inherited |

---

## 1. Legacy recovery-reference analysis (Investigation A)

### 1.1 How recovery references are created

Three commits in the R7 chain introduced and then removed the capability:

| Commit | Change |
|---|---|
| `9ac8d57` "B-18 R7 remediation: fix critical integrity baseline issues" | Added `enroll_database(..., recovery_references: Optional[List[str]] = None)`; added `authorize_recovery_reference(conn, db_path, recovery_reference)`; extended `_manifest_payload()` to include `recovery_references` when present. |
| `2c9dfb2` "B-18 R7: make recovery and first-enrollment boundaries fail closed" | Removed `authorize_recovery_reference` and its `__all__` export. Kept `recovery_references` inside the signed manifest payload. |
| `82c916d` "B-18 R7 remediation: authenticated publication continuity and fail-closed recovery" | Removed the `recovery_references` parameter from `enroll_database` and the provisioning block. Docstring now states provisioning is intentionally unsupported. |

`git log -S 'recovery_references' --all -- app/database_identity.py` returns exactly `{82c916d, 2c9dfb2, 9ac8d57}`. `git log -S 'def authorize_recovery_reference'` returns `{2c9dfb2, 9ac8d57}` — it no longer exists at `d4a40d7` (`grep -rn 'def authorize_recovery_reference' app/` → no match).

**The capability existed in the R7 branch history.** Any database enrolled while `9ac8d57` or `2c9dfb2` was checked out carries a signed `recovery_references` list that survives to `d4a40d7`.

### 1.2 Can old identity entries retain recovery references? — Yes

`app/database_identity.py:485-486` (R7, `d4a40d7`):

```python
        # Idempotent re-enrollment: keep the existing entry (including any recovery_references).
        return canonical_path
```

The re-enrollment path returns before any manifest mutation, so an existing entry — including its `recovery_references` — is preserved verbatim.

### 1.3 Are the references discoverable by an ordinary caller? — Yes

`recovery_references` is stored inside the signed identity-manifest entry and is readable by any process that can read `~/.config/apex-1m/database_identity_manifest.json` (mode 0600, same uid). Reproduced:

```
legacy reference now stored in signed identity entry; ordinary caller can read it:
    ['LEGACY-OPS-REF']
```

### 1.4 Is the reference bound to the exact database identity and role? — Partially

`app/content_integrity.py:571` calls `validate_database_identity(conn, db_path, expected_role=role)` before consulting `authorized_refs` at `:588`. The reference is therefore bound to *the identity manifest entry* (which is signed and bound to path/role/fingerprint/dev/ino) — a reference from database A cannot be used for database B. However the reference is **not** bound to a role transition, a specific integrity sequence, a specific `expected_hash`, or a one-time use. It is a bearer string checked only for membership in a list.

### 1.5 Can recovery proceed without valid integrity high-water state? — Yes, and it moves the sequence backward

`app/content_integrity.py:612-618`:

```python
    state = _read_state()
    key = _integrity_state_key(canonical_path, identity)
    try:
        high_water = int(state.get(key, 0) or 0)
    except (TypeError, ValueError):
        high_water = 0
    new_sequence = high_water + 1
```

Missing or malformed high-water is coerced to `0`, so `new_sequence` becomes `1`. Reproduced at `d4a40d7`:

```
state after trade: {'16777234:15017826': 1, 'integrity:16777234:15017826': 2}
CI integrity_sequence before recovery: 2
CASE 1 missing integrity high-water -> recovery SUCCEEDED, new integrity_sequence = 1 (was 2) => SEQUENCE WENT BACKWARD
CASE 2 malformed integrity high-water ('abc') -> recovery SUCCEEDED, integrity_sequence 1 -> 1
```

This contradicts the function's own docstring (`app/content_integrity.py:605-609`): *"Controlled recovery is an authenticated reset: it must not resurrect a stale/rolled-back sequence."* A recovery that restores the integrity sequence from 2 to 1 is precisely a rollback.

### 1.6 Malformed / missing / stale / inconsistent state rejection

| Condition | Behaviour at `d4a40d7` | Classification |
|---|---|---|
| Missing `recovery_reference` | Rejected — `"recovery_reference is required for controlled integrity recovery"` (`:562-564`) | Safe |
| Empty / whitespace reference | Rejected (same guard) | Safe |
| Unauthorised reference | Rejected — `"recovery_reference 'X' is not authorized for this database…"` (`:588-593`) | Safe |
| Missing `expected_hash` | Rejected (`:566-568`) | Safe |
| `expected_hash` mismatch | Rejected (`:599-602`) | Safe *only* against a caller who does not control the DB |
| Missing integrity high-water | **Accepted**; sequence reset to 1 | **Defect (F-03 / F-02)** |
| Malformed integrity high-water | **Accepted**; sequence reset to 1 | **Defect (F-03 / F-02)** |

### 1.7 The exploitable chain (legacy reference + unsigned high-water)

Reproduced end-to-end against `d4a40d7`:

1. Database enrolled with `recovery_references: ['LEGACY-OPS-REF']` under `9ac8d57`/`2c9dfb2`.
2. A legitimate trade advances the integrity high-water to 2.
3. Attacker removes the `integrity:<dev>:<ino>` key from `state.json`. **The state signature still verifies** (F-01: the signed payload is constant), so the removal is invisible.
4. `reestablish_integrity_baseline(..., 'LEGACY-OPS-REF', expected_hash=<hash of tampered DB>)` succeeds — the caller supplies the hash of the *tampered* state, so the `expected_hash` check is self-referential and provides no independent protection.
5. Tampered `trades_today=99` is blessed; the CI sequence is reset 2 → 1.
6. Restoring the old DB **and** the old signed CI manifest is **ACCEPTED** — `trades_today` 0, `executed_trades` 0.

`expected_hash` is therefore a consistency check, not an authorization check. It only helps if the correct hash is known independently of the tampered database — which the module docstring claims as the operator's job, but the recovery path cannot enforce.

### 1.8 Investigation A conclusion

R7 correctly closed *new* provisioning and correctly rejects arbitrary/empty references. It did not invalidate references already embedded in signed entries, did not bind them to a sequence or a role transition, did not make them single-use, and its own recovery path resets the integrity sequence backward when the high-water is missing or malformed. **Legacy references are not automatically safe.** → **F-03 (High).**

---

## 2. High-water validation analysis (Investigation B)

### 2.1 The signing gap (F-01, High)

`app/database_identity.py:281-287`:

```python
def _state_payload(state: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical rollback-state payload signed for authentication (excludes sig)."""
    return {
        "version": 1,
        "entries": state.get("entries", {}),
    }
```

The state file on disk is **flat**, e.g. `{"16777234:15013409":1,"integrity:16777234:15013409":1,"sig":"…"}`. The `"entries"` key is never written, so `state.get("entries", {})` is always `{}` and the signed payload is the constant `{"version": 1, "entries": {}}`.

`_write_state` (`:298-302`) signs that constant; `_verify_state_signature` (`:289-295`) verifies it. **The per-database high-water values are outside the signature.** Verified on both baselines: after lowering every high-water value the signature still verified, and a byte-for-byte restore of the complete trust state plus the DB was accepted:

```
T0 state.json: {"16777234:15013409":1,"integrity:16777234:15013409":1,"sig":"84dca…"}
after trade state.json: {"16777234:15013409":1,"integrity:16777234:15013409":2,"sig":"84dca…"}   <-- same sig
restored state.json: {"16777234:15013409":1,"integrity:16777234:15013409":1,"sig":"84dca…"}
_read_state() accepted restored file: {...}
RESULT: ROLLBACK ACCEPTED — whole trust state + DB restored to T0 verifies
  executed_trades rows now: 0
  trades_today now: 0
```

Note the identical `sig` before and after the legitimate sequence advance — the signature never changes because the payload never changes.

**Impact.** The signed high-water state is the component that is supposed to make rollback of the *external* baseline detectable. Because the values are unsigned, an attacker with write access to `~/.config/apex-1m/` (but *not* the HMAC key) can lower or delete the high-water and roll the whole trust state back to an earlier consistent snapshot. This is inside the module's claimed boundary: `app/content_integrity.py:14-18` explicitly excludes only "a privileged OS administrator or a compromised application process that controls both the database file and the manifest signing key". An attacker who edits `state.json` alone does not control the signing key.

Introduced by R6 (`434ac23`, "HMAC high-water state"); unchanged by R7.

### 2.2 Malformed values are silently permissive (F-02, High)

`app/database_identity.py:405-418` and `app/content_integrity.py:183-192` use the same shape:

```python
    try:
        last = int(last)
    except (TypeError, ValueError):
        last = None
    if last is not None and int(sequence) < last:
        raise DatabaseIdentityError(...)
```

A non-numeric value becomes `None`, and `None` disables the comparison entirely. The required security property — *"Missing or malformed authenticated high-water state must not silently become a valid initial state"* — is violated for every malformed type except `None` itself (which is treated as missing and correctly fails closed).

Full matrix, executed on both baselines (R7 shown; R6 identical apart from the absent `integrity:` key):

| Mutation | `sig` valid | `_read_state()` | identity validate | content verify |
|---|---|---|---|---|
| baseline (untouched) | True | OK | ACCEPTED | ACCEPTED |
| missing identity key | True | OK | REJECTED (missing) | REJECTED (missing) |
| missing integrity key | True | OK | ACCEPTED | REJECTED (missing) |
| empty state `{}` | True | OK | REJECTED (missing) | REJECTED (missing) |
| `''` | True | OK | **ACCEPTED** | **ACCEPTED** |
| `'abc'` | True | OK | **ACCEPTED** | **ACCEPTED** |
| `-5` | True | OK | **ACCEPTED** | **ACCEPTED** |
| `None` | True | OK | REJECTED (missing) | REJECTED (missing) |
| `[]` | True | OK | **ACCEPTED** | **ACCEPTED** |
| `{}` | True | OK | **ACCEPTED** | **ACCEPTED** |
| `True` | True | OK | **ACCEPTED** | **ACCEPTED** |
| `1.5` | True | OK | **ACCEPTED** | **ACCEPTED** |
| `'1'` | True | OK | ACCEPTED | ACCEPTED |
| integrity `= 0` | True | OK | ACCEPTED | **ACCEPTED** |
| integrity `= 999` (ahead) | True | OK | ACCEPTED | REJECTED (rolled back) |
| both keys removed | True | OK | REJECTED (missing) | REJECTED (missing) |
| `sig` removed | False | REJECTED | REJECTED | REJECTED |
| `sig` garbage | False | REJECTED | REJECTED | REJECTED |

Additional observations:
- `bool` is accepted because `int(True) == 1`; `1.5` is accepted because `int(1.5) == 1` — truncation, not rejection.
- The identity and content high-water are independent keys (`dev:ino` vs `integrity:dev:ino`) in one file, so **identity/content high-water disagreement is not detected** — there is no cross-check between them.
- **Stale high-water** (state ahead of manifest) is correctly rejected: identity `999` vs entry sequence `1` → `"identity manifest rolled back for …"`; integrity `999` → `"content-integrity baseline rolled back for …"`.
- **Concurrent high-water updates** are not serialized — see F-04.

### 2.3 Identity sequence degeneracy (F-09, Medium)

`app/database_identity.py:489-494` computes the per-entry sequence from `state.get(canonical_path, 0)` — the **path** key — while `_record_sequence` writes to `_state_key(canonical_path, identity)` — the **dev:ino** key (`:386-396`). The path key is never written, so every first-time enrollment gets `sequence = 1`:

```
identity manifest top-level sequence: 3
   entry a.db -> per-entry sequence: 1
   entry b.db -> per-entry sequence: 1
   entry c.db -> per-entry sequence: 1
state (high-water) keys/values: {'16777234:15017482': 1, …, 'integrity:16777234:15017482': 1, …}
```

The identity high-water therefore never advances past 1, and `_check_rollback` compares `1 < 1` — permanently false. Identity-manifest rollback of an entry is not detectable. Restoring the whole identity manifest file is accepted:

Causal proof that enrolment reads the **path** key while `_record_sequence` writes the **dev:ino** key — pre-seeding the path key for the database being enrolled makes the resulting entry sequence jump:

```
pre-seeded path key = 41 -> entry sequence: 42 (expected 42 if enroll reads the path key)
state keys after enrollment: ['/Users/…/c.db', '16777234:15042351', 'integrity:16777234:15042351']
```

The path key is present only because the probe injected it; no production code path ever writes one, so in normal operation every entry is created with `sequence = 1`.

```
D) whole-file identity manifest restore (unsigned top-level counter) -> ACCEPTED (entry sequence never exceeds 1)
```

The same path/ino key mismatch exists in R6 (`git show 434ac23:…/database_identity.py` shows the identical `state.get(canonical_path, 0)` at R6 line 482), so this is inherited, not introduced.

### 2.4 Unsigned top-level counters (F-10, Low)

Both manifests carry a top-level `sequence` counter that is incremented on every write but is neither signed nor read during verification — only the per-entry signed `integrity_sequence`/`sequence` are enforced. Tampering the CI counter to 99999 is accepted:

```
E) CI manifest top-level counter tampered to 99999 -> ACCEPTED (counter unsigned and unread)
```

The R7 crash-consistency suite documents this explicitly in `test_stale_manifest_publication_counter_is_not_verified_documented_limitation` — so it is a known, documented limitation rather than a hidden defect, but it remains a gap in rollback detection and interacts with F-04 (lost updates).

### 2.5 Investigation B conclusion

Missing high-water fails closed. **Malformed high-water does not.** The authentication that is supposed to make the high-water trustworthy signs an empty constant. → **F-01, F-02 (High), F-09 (Medium), F-10 (Low).**

---

## 3. Cross-process serialization analysis (Investigation C)

### 3.1 There is no cross-process lock

`grep -n 'flock\|fcntl\|LOCK_EX' app/database_identity.py app/content_integrity.py` → no matches. The only concurrency control in the R7 tree is a `threading.Lock` in Freebuff's in-progress R7-01 `content_integrity.py` (in-process only). All trust-state writes use `_atomic_write_json` (`app/database_identity.py:149-193`): temp file → `fsync` → `os.replace` → directory `fsync`. That makes each *individual* file write atomic — it does **not** make the read-modify-write *sequence* atomic.

The affected resources are all single shared files under `~/.config/apex-1m/`:
- `database_identity_manifest.json` — all enrolled databases
- `content_integrity_manifest.json` — all baselines
- `database_identity_state.json` — all high-water values, identity + integrity
- recovery metadata is inside the identity manifest (same file, same race)

### 3.2 F-04 — lost updates (High)

Every writer performs `_read_*` → mutate in memory → `_write_*`. With no lock, the second writer's write is computed from a stale snapshot and clobbers the first.

**(a) Lost state entry — two processes, different databases.** Reproduced with `spawn`:

```
C2 two-process different-DB enrollment -> [('A', 'ok'), ('B', 'ok')]
   manifest entries: 1 ['b.db']
   state keys: ['16777234:15014839', 'integrity:16777234:15014839']
   validate a.db: REJECTED -> database is unclassified; initialize it with an explicit role via init_db(…)
   validate b.db: ACCEPTED
```

Both callers were told "ok", but `a.db` has **no** manifest entry, no CI baseline, and no high-water state. `a.db` is now permanently un-enrollable by ordinary means (re-enrollment finds no entry and re-creates one, but the identity/CI pair must be re-established, and the CI baseline creation refuses to overwrite an existing entry). A byte-level repeat produced a final `manifest.json` containing **only** `b.db` (`sha256 56773bfa…`, len 383).

**(b) Lost high-water key.** Removing the identity key from `state.json` produced `validate: REJECTED -> rollback high-water state missing for …/a.db; refusing to trust…`, and re-enrollment did not restore it. The identity and integrity keys for the same database can also be lost independently.

**(c) Duplicated sequence advancement.** Two processes each performing one authorized mutation on the same database advanced the CI `integrity_sequence` from 2 to **4** — the sequence counter is incremented per publication, not per state transition, so it no longer corresponds to a number of state changes. Two publications for one logical pair of writes.

**(d) Two processes enrolling the *same* database.** Both returned "ok", manifest has exactly one entry, state has both keys, `validate: ACCEPTED`. This case is benign by luck of ordering, not by design.

**(e) Lost update isolated.** A minimal two-writer probe on the state file produced `LOST UPDATE: True` with the final file containing only one writer's key.

### 3.3 F-07 — concurrent authorized mutation loses a legitimate trade (R7-introduced, Medium)

Two processes, same database, each performing one authorized `record_executed_trade`:

```
C3 two-process concurrent authorized mutations -> [('W2', 'DatabaseIdentityError: content-integrity check failed; protected state has been modified, deleted, reordered, or restored outside the', None), ('W1', 'ok', 1)]
   DB rows: [('exec-1',)]
   published seq: 2 published hash: befc7edc0043cfcc actual: befc7edc0043cfcc MATCH? True
   verify: ACCEPTED
```

The second writer was rejected with the *tamper* message even though it was an authorized mutation, and its trade was never recorded. The identical probe on the R6 baseline:

```
R6 two-process concurrent authorized mutations -> [('W1', 'ok', 1), ('W2', 'ok', 2)]
   DB rows: [('exec-1',), ('exec-2',)]
   trades_today: 2
```

**R6 completes both writers; R7 drops one.** Root cause: in R6 the integrity baseline lived in the same SQLite file and was updated inside the same transaction, so a second writer's transaction saw a consistent baseline. In R7 the baseline is external and published *after* the commit (`app/db.py:529, 556, 675, 878, 1112, 1173, 1290, 1328, 1350, 1368, 1412`), so a concurrent writer that begins while writer A has committed but not yet published sees a database ahead of its published baseline and fails closed.

The same window is visible in a pure read:

```
  verify during publication window: REJECTED -> content-integrity check failed; protected state has been modified, deleted, reordered, or restored outside the application APIs
  concurrent authorized mutation during window: REJECTED -> DatabaseIdentityError content-integrity check failed; …
```

A false-positive tamper error on a legitimate, authorized, correctly-sequenced operation is a safety-relevant failure: the trade is silently not booked.

### 3.4 F-05 — crash between DB commit and external publication (High)

R7's publication order is: DB `COMMIT` → `_advance_integrity_baseline(...)` (external file write). The two are separate resources and cannot be atomic. A crash in that window leaves the DB ahead of the published baseline and, by design, everything then fails closed:

```
crash injected: SIMULATED PROCESS CRASH after DB commit, before external publication
CI manifest unchanged after crash: True
state unchanged after crash: True
DB trades_today now: 1
verify: REJECTED
subsequent authorized mutation: REJECTED
re-enrollment: OK
verify after re-enroll: REJECTED
```

and the wedge persists across repeated writers:

```
writers after crash: ['DatabaseIdentityError', 'DatabaseIdentityError', 'DatabaseIdentityError']
verify: REJECTED
```

The R7 crash-consistency suite asserts this fail-closed behaviour as intended (`test_committed_database_without_publication_is_not_repaired_by_init`). The defect is not the fail-closed decision — it is that **R7 provides no in-product recovery path for it**: `reestablish_integrity_baseline` requires a pre-authorized recovery reference, `enroll_database` no longer provisions one, and `authorize_recovery_reference` was deleted at `2c9dfb2`. A new R7 enrollment that crashes in this window is wedged with no operator-recoverable path inside the product.

### 3.5 TOCTOU / stale-cache / partial-write assessment

| Concern | Finding |
|---|---|
| Non-atomic read-modify-write | **Present** on all three shared files (F-04). |
| Missing file locks | **Confirmed** — no `flock`/`fcntl`/lockfile anywhere in the trust-state path. |
| Lock scope not covering the whole operation | N/A (no locks at all). |
| Stale cached state | **Present** — each writer re-reads at write time, but with no lock the re-read is already stale relative to a concurrent writer. |
| Lost updates | **Confirmed** (F-04 a/b/e). |
| Partial writes | **Not observed.** `_atomic_write_json` is correct: `O_EXCL|O_NOFOLLOW` temp file, `fsync`, `os.replace`, directory `fsync`. A crash leaves either the old or the new file, never a torn one. |
| Incorrect assumptions about atomic replacement | **Confirmed** — the code and the R7 report treat atomic *file* replacement as if it covered the read-modify-write *operation*. |
| TOCTOU on identity | `_find_entry` (`app/database_identity.py:351-370`) falls back to matching `(dev, ino)` across entries; a file replaced between `_file_identity()` and the fingerprint check is caught by the fingerprint/dev-ino checks, so identity TOCTOU is well covered. |
| TOCTOU on the HMAC key | `app/config.py:239-297` uses `O_EXCL|O_NOFOLLOW`, `fstat` owner/mode checks, `os.link` for atomic publication. Sound. |

---

## 4. Enrollment atomicity analysis (Investigation D)

`app/database_identity.py:434-522` performs, in order:

1. `conn.execute(DATABASE_IDENTITY_SQL)` — create the cross-check table (in the DB transaction).
2. `PRAGMA application_id` — write the fingerprint (in the DB transaction).
3. `_write_manifest(manifest)` — publish the signed identity entry (external file).
4. `_record_sequence(...)` — write the identity high-water (external file).
5. `_create_initial_baseline(...)` — publish the signed CI baseline (external file) and the integrity high-water (external file).
6. `_classify_internal(conn, role)` — insert the internal role row (in the DB transaction).

Steps 1–2 and 6 are in the SQLite transaction; steps 3–5 are external file writes that are **not** rolled back with it. SQLite transaction success does not make the external updates atomic, and no journal/intent record links the two.

### 4.1 Interruption at every transition (F-06)

Executed by injecting a simulated crash at each point:

| Crash point | Persisted | Retry | Resulting state |
|---|---|---|---|
| after DB role row, before manifest | internal role: `None`, application_id set; all three external files absent | raises again | DB has a fingerprint but no enrollment |
| after manifest, before CI baseline | manifest entry present; `state.json` has identity key only; `ci_manifest.json` absent | **`init_db` returns "OK"** | identity `ACCEPTED`, content `REJECTED (content-integrity baseline missing)` |
| after CI baseline, before integrity high-water | manifest + CI entry present; state has identity key only | **`init_db` returns "OK"** | identity `ACCEPTED`, content `REJECTED (baseline missing)` |
| after identity high-water, before CI manifest | manifest + state present; CI manifest absent | **`init_db` returns "OK"** | identity `ACCEPTED`, content `REJECTED (baseline missing)` |

In every case the retry **reported success** while the database remained unusable for content-integrity-protected operations. `establish_integrity_baseline` refuses to create a missing baseline for an already-enrolled database, and `_create_initial_baseline` is reached only on the first-time enrollment path — so the retry's early return at `:485-486` permanently skips baseline creation.

### 4.2 Can a partially enrolled database be accepted?

Yes, in the sense that the *identity* half is accepted and the *content-integrity* half is not, and the retry path reports success. The system does not corrupt itself and does not accept an unverified baseline — it fails closed on the content side. The defect is the **false-success signal** and the absence of a repair path.

### 4.3 Can an attacker exploit an incomplete state?

An attacker who can crash the process between steps 3 and 5 leaves the DB enrolled in the identity manifest with no CI baseline. They cannot make the system accept tampered content (the content side fails closed), but they can deny service permanently — and if the attacker also holds a legacy `recovery_references` entry, F-03's chain applies.

### 4.4 Does recovery fail closed?

Yes for content integrity. `establish_integrity_baseline` raises `"content-integrity baseline missing … refusing to silently create one"`. But recovery requires a reference that R7 no longer provisions.

### 4.5 Investigation D conclusion

→ **F-06 (Medium).** Enrollment needs a two-phase intent/journal design, not a sequence of independent writes.

---

## 5. SQLite concurrency analysis (Investigation E)

### 5.1 Busy timeout

`app/db.py:144` (`ApexDB.__enter__`) and `app/db.py:810` (`get_connection`) both call `sqlite3.connect(path)` with **no `timeout=` argument and no `PRAGMA busy_timeout`**. The Python default is 5.0 s. Reproduced with a competing process holding `BEGIN IMMEDIATE`:

```
holder: lock-held
init_db raised after 5.0 s -> OperationalError : database is locked
  is sqlite3.OperationalError: True
```

`get_connection` sets `journal_mode=WAL`, `synchronous=FULL`, `foreign_keys=ON`, `cache_size=-4096` — durability and correctness pragmas are set, but no contention policy.

### 5.2 Do raw SQLite errors escape the exception boundaries?

**Yes.** `sqlite3.OperationalError` is not a `DatabaseIdentityError` (which subclasses `ValueError`, `app/database_identity.py:57`). The concurrency tests that assert a safe outcome catch only `DatabaseIdentityError`:

- `tests/test_b18_r4_database_identity.py:495-520` catches `ValueError` and classifies anything else as "escaped".
- `tests/test_b18_r5_trusted_database_identity.py:482-517` catches `DatabaseIdentityError` only.

So a `database is locked` error escapes as an unexpected exception type. This is the mechanism behind the `sqlite3.OperationalError: database is locked` failures recorded in the R7 report.

### 5.3 The 984-vs-982 discrepancy

The previous reviewer's run at the exact HEAD reported **984 passed, 1 skipped**. The R7 report records **982 passed, 1 skipped, 2 failed** and attributes both failures to pre-existing flakiness unrelated to the change. Fresh full-suite runs on the exact HEAD (`d4a40d7`) reproduce **three** failing tests, and the failing set is not stable across runs:

| Failing test | Failure mode observed |
|---|---|
| `tests/test_b18_r5_trusted_database_identity.py` `test_concurrent_validation_and_writes_hold_identity` | `DatabaseIdentityError: content-integrity check failed` at `app/content_integrity.py:366` |
| `tests/test_b18_r6_complete_identity_enforcement.py` `test_wal_concurrent_reads_writes_hold_identity` | `DatabaseIdentityError: content-integrity check failed` at `app/content_integrity.py:366` |
| `tests/test_apex_remediation_regressions.py:354` `test_concurrent_duplicate_execution_is_counted_once` | `sqlite3.OperationalError: database is locked` raised at `app/db.py:1149` (also seen as the content-integrity error) |
| `tests/test_b18_r4_database_identity.py:520` `test_r4_concurrent_role_initialization_fails_safely` | `AssertionError: assert False` — i.e. **both** roles were accepted concurrently, so `accepted_roles.isdisjoint(rejected_roles)` was false |

Full-suite run at `d4a40d7` (fresh, quiet machine): **3 failed, 981 passed, 1 skipped in 108.80 s** — failing `test_concurrent_duplicate_execution_is_counted_once`, `test_concurrent_validation_and_writes_hold_identity`, `test_wal_concurrent_reads_writes_hold_identity`.

The suite is therefore **nondeterministic**, and 984/1 is one sample of a distribution whose failure count varies between runs. The discrepancy is explained by scheduling, not by a different commit.

**Correction to an earlier draft of this report.** An initial differential run in this investigation reported R7 failing `test_r4_concurrent_role_initialization_fails_safely` 2/12 while R6 failed 0/12. That comparison was **invalid**: the R7 arm executed while the full-suite background process was running, and the R6 arm executed later on a quieter machine. The per-test failure rate is load-sensitive. The matched, order-controlled data in §5.4 supersedes it.

### 5.4 Baseline evidence (matched, order-controlled)

Method: identical machine, identical command line, one test per pytest invocation, `-x -q`, `-p no:cacheprovider`, no other test process running. Each arm was run **twice in opposite order** (R7→R6 and R6→R7) to control for ordering and thermal effects. 40 iterations per test per arm, 80 iterations per test overall.

| Test | R7 (`d4a40d7`) | R6 (`434ac23`) |
|---|---|---|
| `test_concurrent_validation_and_writes_hold_identity` | **6/40 + 4/40 = 10/80 failed** — all `content-integrity check failed` (`content_integrity.py:366`) | **0/80 failed** |
| `test_wal_concurrent_reads_writes_hold_identity` | **2/40 + 4/40 = 6/80 failed** — all `content-integrity check failed` (`content_integrity.py:366`) | **0/80 failed** |
| `test_concurrent_duplicate_execution_is_counted_once` | **1/40 + 0/40 = 1/80 failed** — `content-integrity check failed` | **0/80 failed** |
| `test_r4_concurrent_role_initialization_fails_safely` | **1/40 + 1/40 = 2/80 failed** — accepted/rejected overlap (`isdisjoint`) | **0/80 failed** in the matched run; **1/100 failed** in an independent 100-iteration run |
| `test_concurrent_enrollment_fails_safely` | **0/80 failed** | **0/80 failed** |

Independent 100-iteration runs of the R4 named test (separate OS processes, sequential, quiet machine):

```
R4 named test: …/apex-r6-investigation/…  -> failures 1 / 100
R4 named test: …/apex-r7-02-investigation/… -> failures 0 / 100
```

and an independent 25-iteration combined run of the two enrollment/role tests on R7: **0/25 failures**.

**Full-suite baseline, same machine, quiet, sequential:**

| Suite | Result |
|---|---|
| R6 `434ac23` — `python3 -m pytest -q tests` | **909 passed, 1 skipped, 0 failed** in 106.41 s |
| R7 `d4a40d7` — `python3 -m pytest -q tests` | **3 failed, 981 passed, 1 skipped** in 108.80 s |

(The totals differ because R7 adds ~2,173 lines of new tests — `test_b18_r7_authenticated_content_integrity.py` and `test_b18_r7_crash_consistency_adversarial.py` — and R7's suite contains the two content-integrity concurrency tests that fail. R6's suite has **zero** failures across 909 tests; R7's has three, and the failing three are the concurrency tests analysed below.)

**Findings.**

1. **The two content-integrity concurrency failures are R7-introduced.** `test_concurrent_validation_and_writes_hold_identity` and `test_wal_concurrent_reads_writes_hold_identity` fail **16/80 on R7 and 0/80 on R6**, with the failure mode being R7's own tamper message. Every observed failure was `content-integrity check failed` — the R6 baseline never produced it, because in R6 the integrity baseline lives inside the same SQLite file and is updated within the same transaction, so a concurrent writer always sees a consistent baseline. This is the R7 publication window (F-07) manifesting as a real, reproducible test failure. The full-suite run confirms it: the same two tests fail there.

2. **The R4 role-initialisation test is flaky on *both* baselines, at a comparable rate.** R6: 1/100. R7: 2/80 in the matched run, 0/100 in the independent run, 0/25 in the combined run. The R7 report's attribution of this specific test to "pre-existing flakiness" is **supported by baseline evidence** — this is a genuine pre-existing race, not an R7 regression. My earlier draft incorrectly called it R7-introduced; that claim is withdrawn.

3. **`test_concurrent_enrollment_fails_safely` does not fail on either baseline** (0/80 on R7, 0/80 on R6). The R7 report lists it as failing; it did not fail in 80 R7 iterations here. It is therefore not a reproducible defect at `d4a40d7` under quiet conditions — though §3.2 shows the underlying cross-process enrollment race is real (F-04), which this thread-based test cannot detect.

4. **`test_concurrent_duplicate_execution_is_counted_once` fails intermittently on R7 only** (1/80, content-integrity mode) and never on R6. Its occasional `sqlite3.OperationalError: database is locked` mode is F-08.

**Net effect on the R7 report's claim.** The parenthetical *"enrollment/concurrency logic was not modified"* is factually wrong: `git diff 434ac23 d4a40d7 -- app/database_identity.py` shows `enroll_database` gained the `_create_initial_baseline` call (`:516-519`) and the `recovery_references` payload branch (`:237-249`); `app/db.py` changed by 378 lines; `app/content_integrity.py` is entirely new (649 lines). The enrollment path now touches **three** shared external files instead of two, widening the race window. But the correct, evidence-backed statement is narrower than "all failures are R7-introduced":

- **R7-introduced (confirmed):** the two content-integrity concurrency failures — 16/80 on R7, 0/80 on R6 — plus the intermittent duplicate-execution failure (1/80 vs 0/80). Root cause: the external publication window and the absence of cross-process serialization (F-04, F-07).
- **Pre-existing (baseline-confirmed):** the R4 role-initialisation race — 1/100 on R6, comparable rate on R7. The R7 report's "pre-existing" label is correct *for this test*.
- **Not reproducible:** `test_concurrent_enrollment_fails_safely` — 0/80 on both baselines under quiet conditions, notwithstanding the real cross-process race demonstrated in §3.2.

---

## 6. Adversarial reproductions

All probes are self-contained, monkeypatch `_get_manifest_path` / `_get_state_path` / `_get_integrity_manifest_path` / `_get_hmac_key_path` into disposable directories, and never touch the repository or the user's real `~/.config/apex-1m/`. Probe directory: `/Users/akshayborale/.hermes/cache/scratch/r7-02-self/`.

| Probe | Demonstrates | Result |
|---|---|---|
| `probe_hwmatrix.py` | §2.2 high-water validation matrix | 13 malformed mutations accepted on both baselines |
| `probe_full_restore.py` | §2.1 unsigned high-water → whole-state rollback accepted | `ROLLBACK ACCEPTED`, 1 trade → 0 |
| `probe_idseq.py` | §2.3/§2.4 degenerate sequence + unsigned counters | entry sequence always 1; counters tamper-accepted |
| `probe_recovery_hw.py` | §1.5 recovery resets integrity sequence backward | 2 → 1 on missing *and* malformed high-water |
| `probe_seq.py` | §2.3 per-entry sequence degeneracy | all entries sequence 1 |
| `probe_crossproc.py` | §3.2 lost manifest entry; §3.3 lost trade | `manifest entries: 1 ['b.db']`; R7 drops one writer, R6 keeps both |
| `probe_crossproc_r6.py` | §3.3 R6 control | both writers ok, `trades_today: 2` |
| `probe_window.py` | §3.3 publication-window false positive | legitimate mutation rejected with tamper error |
| `probe_enroll_atomic.py` | §4.1 crash at each enrollment transition | retry reports OK; content side still broken |
| `probe_lock_escape.py` | §5.1/§5.2 lock error escape | raw `OperationalError` after 5.0 s |
| `probe_r4iso.py` | §5.4 role-initialisation characterisation | R7 vs R6 outcome asymmetry |
| `probe_recovery_chain.py` (earlier) | §1.7 legacy-reference exploit chain | tampered state blessed, rollback accepted |
| `run_conc_tests.py` | §5.4 first differential | superseded by `run_conc_matched.py` (was load-confounded) |
| `run_conc_matched.py` | §5.4 matched, order-controlled baseline comparison (40 iterations per test per arm, both orders) | R7 17/400 vs R6 0/400 across the five concurrency tests; R6 full suite 909 passed / 0 failed |
| `probe_seq_check2.py` / `probe_seq_check3.py` | §2.3 causal proof of the path-vs-inode key mismatch | pre-seeding the path key makes the entry sequence jump to 42 |

---

## 7. Missing test coverage

### 7.1 No test asserts the high-water state signature covers the values
`tests/test_b18_r6_complete_identity_enforcement.py:595` (`test_tampered_high_water_state_rejected`) removes the `sig` key; it never lowers a value. A test that lowers `integrity:<dev>:<ino>` and asserts rejection would have caught F-01.

### 7.2 No test asserts malformed high-water values are rejected
Only missing/empty are covered (`:584`, `:608`). No test for non-numeric, negative, boolean, float, list, or dict values. F-02 is untested.

### 7.3 No test covers a whole-trust-state restore
Nothing asserts that restoring an older `state.json` + manifests + DB is rejected. F-01's practical impact is untested.

### 7.4 No cross-process test anywhere
Every concurrency test uses `ThreadPoolExecutor` (threads in one process). Thread-level tests cannot exercise file-level read-modify-write races across processes — the entire F-04 class is invisible to the suite. A `multiprocessing`/`spawn` test with two independent processes is required.

### 7.5 No test asserts the identity manifest per-entry sequence advances
Nothing checks that `entry["sequence"]` > 1 after a re-enrollment cycle, so F-09 is untested.

### 7.6 No test asserts `reestablish_integrity_baseline` never lowers the sequence
The R7 crash-consistency suite covers "high-water ahead of manifest fails closed", but not "recovery with missing/malformed high-water must not reduce `integrity_sequence`". F-03's backward-reset behaviour is untested.

### 7.7 No test asserts a partial enrollment is detected
Nothing asserts that `init_db` must fail when the CI baseline is missing after a successful-looking retry. F-06 is untested.

### 7.8 No test asserts `database is locked` is wrapped
The suite treats the raw `OperationalError` as an acceptable failure mode in two places, which is why the historical failures were dismissed as flaky rather than diagnosed.

### 7.9 No order-controlled, load-controlled baseline comparison exists in the repo
The repo's concurrency tests are single-invocation and thread-based. This investigation's own first differential (§5.3 correction note) was invalidated by background load; the §5.4 numbers use opposite-order repeated arms. Any future comparison must do the same, otherwise arm ordering alone produces a false regression signal.

### 7.10 Environment caveat
The 12-iteration comparisons were run with the environment's default pytest, not the CI pin `pytest==8.4.2` from `requirements-ci.txt`. The R7-vs-R6 differential is valid (identical environment for both arms), but absolute failure counts would need re-confirmation under the pinned version.

---

## 8. Recommended remediation architecture

No code is implemented here. Recommendations only.

### 8.1 Authenticated trust state (fixes F-01, F-02, F-09, F-10)
- **Sign the actual payload.** Replace `_state_payload`'s constant `{"version":1,"entries":{}}` with the real high-water map: `{"version": 2, "entries": {…actual per-database values…}}`, and write the file in exactly the shape that is signed. The signed bytes and the stored bytes must be the same bytes.
- **Version the format.** Bump to `version: 2` and **refuse to load a v1 file** rather than accepting it with a vacuous signature. Migrate existing v1 files by re-signing the real values once, under operator control, before the change ships.
- **Fail closed on any malformed value.** Replace `except (TypeError, ValueError): last = None` with an explicit reject: a non-`int`, negative, boolean, or float high-water is a hard `DatabaseIdentityError`. `None`/missing already fails closed and must stay that way.
- **Use one key namespace.** Enrolment sequence computation must read the same `dev:ino` key that `_record_sequence` writes, so per-entry sequences actually advance.
- **Sign the top-level counters,** or delete them and derive them from the entries.

### 8.2 A real authorization model for recovery (fixes F-03)
- **Invalidate legacy references.** On load, treat any `recovery_references` list as unauthorized unless it was issued by the *new* mechanism. Give the new mechanism a distinct, versioned, signed artifact (e.g. `recovery_authorization` with its own signature, an expiry, a bound identity fingerprint, a bound predecessor sequence, and a single-use nonce) stored in a separate file that R7 never wrote.
- **Bind and consume.** A recovery authorization must be bound to the exact database identity, role, predecessor sequence, and expected successor hash, and must be consumed (marked used) on use. A bearer string in a list is not an authorization.
- **Never lower a sequence.** `new_sequence` must be `max(published_sequence, high_water) + 1`, and the function must refuse to run when the high-water is missing or malformed — fail closed instead of resetting to 1.
- **Make `expected_hash` independent.** The operator must supply the hash of the state they believe is correct, from a source the tampered DB cannot influence. Document that supplying the hash of the current (possibly tampered) DB provides no protection — which is exactly the step in the §1.7 chain.

### 8.3 Cross-process serialization of the trust state (fixes F-04)
- **Single writer.** The strongest and simplest fix: designate one process as the sole writer of `~/.config/apex-1m/`. All other processes request trust-state changes through it (unix socket / lock file / helper daemon). This removes the read-modify-write class entirely rather than narrowing its window.
- **If multi-writer must be supported**, use `fcntl.flock(LOCK_EX)` on a dedicated lock file in the config directory, held across the *entire* read → mutate → write → fsync sequence for all three files, and re-read under the lock before comparing. Every `_write_manifest` / `_write_state` / `_write_integrity_manifest` call must be preceded by a lock acquisition in the same function, so no caller can bypass it. `flock` is advisory but all writers are in-process-controlled code.
- **Make the state file per-database.** A single global `state.json` for all databases is the root of the blast radius. Per-database state files under `~/.config/apex-1m/<fingerprint>/state.json` make concurrent writers of *different* databases independent and keep a lost update from affecting unrelated databases.
- **Write intent records.** Publish an intent (old hash, new hash, sequence) before mutating, so a crash between steps leaves a recoverable record rather than an unexplained wedge.

### 8.4 Atomic enrollment (fixes F-06)
- Use a two-phase enrollment: write an *intent* record (identity + baseline to be created) → commit the DB transaction → create the external baseline → mark the intent complete. On startup, any incomplete intent is detected and either completed or rolled back — and `init_db` must **not** report success when an intent is unresolved.
- Alternatively: make `init_db` idempotent-and-complete rather than idempotent-and-silent — on retry, detect a manifest entry with no CI baseline and finish the job.

### 8.5 Closing the publication window (fixes F-05, F-07)
- **Hold the publication under the same lock** that guards the trust state, and **re-verify the predecessor under the lock** before publishing, so a concurrent writer cannot publish a stale successor over a newer one.
- **Publish before the DB commit where possible**, or use a prepare/commit protocol: publish a "pending successor" (with the new hash and sequence) *before* the DB commit, then finalize after. A crash leaves a pending record that recovery can complete, rather than an unexplained ahead-of-baseline database.
- **Serialize mutations per database.** A per-database lock around "verify → mutate → commit → publish" makes the pair effectively atomic from the application's point of view and eliminates the false-positive tamper error on legitimate concurrent writes.

### 8.6 SQLite contention handling (fixes F-08)
- Set an explicit `timeout=` and/or `PRAGMA busy_timeout` on every connection (both `ApexDB.__enter__` and `get_connection`).
- Wrap the contention surface so `sqlite3.OperationalError` with "database is locked"/"busy" is translated into a domain exception (`DatabaseIdentityError` or a dedicated `DatabaseBusyError`), never leaked raw.
- Keep `BEGIN IMMEDIATE` as the single writer entry point (already the case in the mutation APIs).

---

## 9. Dependencies on Freebuff's R7-01 remediation

Freebuff's worktree (`Apex_1_trading_bot_r7_01`, branch `remediation/b18-r7-01-mutation-authorization`, based on `d4a40d7`) is modified in `app/content_integrity.py` (+418/-…) and `app/db.py` (+176/-…). It introduces `MutationAuthorization`, `begin_authorized_mutation`, `commit_authorized_mutation`, `abandon_authorized_mutation`, and a module-private capability registry guarded by `threading.Lock`.

**What R7-01 does fix:** it closes the "caller-supplied hash advances the baseline" path. Advancement now requires a single-use capability minted only after a full baseline verification, bound to the database identity, role, predecessor hash+sequence, operation, and connection. It also adds the "first-enrollment only" guard to `_create_initial_baseline` and a role-binding check to `publish_integrity_baseline`.

**What R7-01 does not fix (still required from R7-02):**

| Defect | Still open under R7-01? | Reason |
|---|---|---|
| F-01 unsigned high-water | **Yes** | `_state_payload` in `app/database_identity.py` is untouched by R7-01; the signed payload remains the constant `{"version":1,"entries":{}}`. |
| F-02 malformed high-water accepted | **Yes** | Same file, same coercion. |
| F-03 legacy recovery references | **Yes** | `reestablish_integrity_baseline` still reads `id_entry.get("recovery_references", [])` and still computes `new_sequence = high_water + 1` from a coerced `high_water`. R7-01 does not add a recovery-authorization artifact or legacy invalidation. |
| F-04 cross-process serialization | **Yes** | R7-01 adds `threading.Lock` — **in-process only**. No `flock`/`fcntl`. Two processes still race on the same files. |
| F-05 crash wedge / no recovery path | **Yes** | R7-01 consumes the capability on crash so a committed-but-unpublished mutation is never silently blessed; that is the intended fail-closed behaviour, but the wedge still has no in-product recovery path for new enrollments. |
| F-06 enrollment atomicity | Partially | R7-01's "first-enrollment only" guard makes a *second* baseline creation impossible, but it does not add an enrollment intent/journal, so an interrupted enrollment still leaves a manifest entry with no baseline. |
| F-07 lost trade under concurrency | **Yes** | R7-01 still commits the DB before publishing the successor; the publication window is unchanged. |
| F-08 lock-error escape | **Yes** | `app/db.py` connection setup unchanged in this respect. |
| F-09/F-10 sequence degeneracy & unsigned counters | **Yes** | `app/database_identity.py` untouched. |

**Coupling risk.** R7-01's capability model binds advancement to an in-process registry. If R7-02's remediation introduces a *cross-process* lock around the trust state, the lock must be acquired in the same critical section that mints and consumes the capability, or a second process can publish a successor between the capability mint and the publish. The two remediations must therefore be designed together at the lock boundary, even though their file sets barely overlap.

**Sequencing consequence.** F-01/F-02 are in `app/database_identity.py`, which R7-01 does not touch — they can be fixed in parallel with R7-01 without conflict. F-04/F-07 are cross-cutting and need R7-01's capability boundary as the anchor for the lock scope.

---

## 10. Recommended implementation order

Ordered by dependency and blast radius. Each step should land with its own regression test and be independently reviewable.

1. **F-01 + F-02 — authenticated, strictly-validated high-water state.** Highest severity, self-contained in `app/database_identity.py`, zero overlap with R7-01. Add a v2 state format, sign the real values, reject malformed values, refuse v1 files, and add the missing regression tests (§7.1–7.3). *Must not be bundled with the concurrency work — it changes the on-disk format.*
2. **F-03 — recovery authorization model.** Introduce a versioned, single-use, identity-bound recovery authorization; invalidate legacy `recovery_references`; make recovery refuse to lower the sequence. Coordinate the new artifact's storage with the F-04 directory layout so it is not created outside the lock-protected area.
3. **F-04 — cross-process serialization.** Introduce the trust-state lock (single-writer preferred) and per-database state files. Apply the lock to *all* read-modify-write paths in both modules. Add the `multiprocessing`-based regression tests (§7.4).
4. **F-06 — atomic enrollment.** Introduce the enrollment intent record; make `init_db` fail loudly on an unresolved intent.
5. **F-05 + F-07 — close the publication window.** Per-database mutation lock ("verify → mutate → commit → publish" as one critical section), publish-under-lock with predecessor re-verification, and a prepare/commit publication protocol so a crash leaves a recoverable record. **Sequence this after step 3** so the lock already exists, and **after Freebuff's R7-01 capability model** so the capability mint/commit sits inside the same critical section.
6. **F-08 — SQLite contention policy.** Explicit busy timeout plus domain-exception wrapping. Low risk, independently shippable, can proceed in parallel with 1–3.
7. **F-09 + F-10 — sequence correctness.** Fix the path-vs-inode key mismatch so per-entry sequences advance; sign or remove the top-level counters. Depends on the v2 state format from step 1.
8. **F-10 documentation** — update `B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md` §7 to correct the "pre-existing and unrelated" characterization of the concurrency failures, per §5.4 of this report.
9. **Re-run the full suite under the CI pin** (`pytest==8.4.2`) repeatedly — at least 20 consecutive clean runs of the four concurrency tests — to demonstrate the nondeterminism is gone rather than merely unobserved.

---

## 11. Authorization and scope statement

- This investigation was **read-only**. The main worktree was not modified, no branch was switched in it, no commit/push/merge occurred, and no tracked file in the repository was changed.
- All experiments ran in disposable directories under `/Users/akshayborale/.hermes/cache/scratch/` with monkeypatched config paths. The user's real `~/.config/apex-1m/` was never written.
- Freebuff's worktree and branch were inspected read-only and not modified.
- No broker, MT5, XM, credential, VPS, or live-trading access occurred. SHADOW_SIM scope only.
- R8 was not started. No remediation was implemented.
- HMAC key material and manifest signatures are redacted throughout; values quoted in this report are truncated digests or structural fields only.

## 12. Appendix — exact locations

| Item | Location |
|---|---|
| Vacuous state signature | `app/database_identity.py:281-287` (`_state_payload`), `:289-295` (`_verify_state_signature`), `:298-302` (`_write_state`) |
| Permissive high-water parsing (identity) | `app/database_identity.py:398-419` |
| Permissive high-water parsing (integrity) | `app/content_integrity.py:173-196` |
| High-water key namespaces | `app/database_identity.py:386-396` (`_state_key`), `app/content_integrity.py:166-170` (`_integrity_state_key`) |
| Degenerate enrollment sequence | `app/database_identity.py:489-494` vs `:421-432` |
| Legacy reference retention | `app/database_identity.py:485-486`, `:237-249` |
| Recovery authorization check | `app/content_integrity.py:571-593` |
| Recovery sequence reset | `app/content_integrity.py:612-618` |
| Recovery `expected_hash` check | `app/content_integrity.py:599-602` |
| Identity validation entry point | `app/database_identity.py:551-640` |
| Content-integrity verification | `app/content_integrity.py:308-372` (raise at `:366-368`) |
| Post-commit external publication | `app/db.py:529, 556, 675, 878, 1112, 1173, 1290, 1328, 1350, 1368, 1412` |
| Enrollment sequence | `app/database_identity.py:434-522` |
| Connection setup / no busy timeout | `app/db.py:144`, `app/db.py:810` |
| HMAC key custody | `app/config.py:239-297` |
| Atomic file write | `app/database_identity.py:149-193` |
| R7 report concurrency claim | `B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md:76-77` |
