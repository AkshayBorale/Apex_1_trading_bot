# B-18 R7: Integrated Remediation Architecture — Plan (REV3)

**Repository:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
**Worktree root / CI directory:** `APEX-1M-Foundation-Remediated-v0.3.0/`
**Assignment:** Security architecture finalization (READ-ONLY — no source code, no tests, no commits, no deployment)
**Target branch named in assignment:** `remediation/b18-r7-authenticated-content-integrity`
**Source commit under review:** `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead`
**Existing architecture plan:** `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2.md`
**Independent review:** `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2_REVIEW.md`
**Required output:** `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV3.md`

---

## Revision history

| Rev | Date | Summary |
|---|---|---|
| REV1 | `B18_R7_INTEGRATED_REMEDIATION_PLAN.md` | Original R7-02 integrated remediation plan |
| REV2 | `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2.md` | Re-evaluated after independent review; selected Option C; identified R701-01 bypass |
| REV2 review | `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2_REVIEW.md` | Verdict READY WITH CONDITIONS; 6 specification gaps identified |
| REV3 | this document | Closes all REV2 review conditions; complete authenticated-manifest, locking, mutation-authorization, journal, recovery, identity, error-handling, enrollment, concurrency, test, traceability, and readiness specification |

---

## Table of contents

1. Executive summary
2. Source and commit verification
3. Evidence inventory and missing evidence
4. REV2 independent-review findings
5. Original F-01–F-10 findings (verified against source)
6. Additional R701-01 and R701-02 findings
7. Option A/B/C comparison
8. Selected architecture
9. Manifest format (authenticated manifest specification)
10. Key custody
11. Locking protocol
12. Mutation authorization
13. Predecessor continuity
14. Exact transaction protocol
15. Journal format and state machine
16. Crash-recovery matrix
17. Recovery-reference lifecycle
18. High-water sequence model
19. Enrollment protocol
20. Concurrency model
21. SQLite error-handling model
22. Database identity model
23. Security invariants
24. Finding-to-code-to-test traceability matrix
25. Complete test architecture
26. Mutation testing plan
27. Dependency-aware implementation sequence
28. Explicit design decision register
29. Operational assumptions
30. Implementation acceptance criteria
31. Independent-review requirements
32. Final readiness verdict
33. Restrictions confirmation

---

## 1. Executive summary

REV3 is the read-only architecture-finalization deliverable for the B-18 R7 authenticated content-integrity remediation. It transforms REV2 (which received an independent-review verdict of READY WITH CONDITIONS) into a complete, internally consistent, implementation-ready security specification.

REV3 retains **Option C** as the selected architecture — cross-process `fcntl.flock(LOCK_EX)` critical section around `verify → mutate → commit → publish`, a signed INTENT journal as crash-recovery backstop (not an authorization control), and a **mandatory predecessor-continuity backstop inside every baseline-advancement entry point**. This is the same option REV2 recommended, but REV3 specifies it completely: canonical manifest serialization, HMAC algorithm and authenticated message construction, key custody lifecycle, lock granularity/location/lifecycle/ordering, mutation authorization context, exact numbered transaction protocol, journal state machine, crash-recovery matrix, recovery-reference lifecycle, high-water sequence model, enrollment protocol, concurrency model, SQLite error-handling model, and database identity model.

**All 12 findings (F-01–F-10, R701-01, R701-02) remain OPEN.** REV3 is a design document; no source code, test, or Git state was modified. Implementation is blocked until the readiness-gate conditions in §32 are closed and an independent review independently reproduces every critical attack scenario.

---

## 2. Source and commit verification

Verified against the live repository at `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/`.

| Item | Verified value |
|---|---|
| Current branch | `remediation/b5-s5-reservation-release` |
| Current HEAD SHA | `af46bc9c677e902da2a3ac95e58a089fd6c00647` |
| Branch named in assignment | `remediation/b18-r7-authenticated-content-integrity` |
| Target commit | `d4a40d74c6a5c9c268d41ff15c8dbab5d5d73ead` — object type `commit`, present on target branch |
| Working-tree state | Clean except untracked files (B18_R7 docs, R7 tests, `B5_S5_FINAL_INDEPENDENT_REVIEW.md`, `session/`) |
| Branch mismatch noted | The assignment names `remediation/b18-r7-authenticated-content-integrity` as the current branch; actual HEAD is `remediation/b5-s5-reservation-release`. The target commit `d4a40d7` was verified present on the named branch; all source inspection below was performed against that commit's tree. |
| No local modifications | `git status --porcelain` shows only untracked files; no tracked file modified |
| No Git history changes | No branch switch, reset, rebase, cherry-pick, commit, push, or merge performed |

**SHA-256 of principal architecture documents:**

| Document | Path | SHA-256 |
|---|---|---|
| REV2 plan | `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2.md` | `c44af15eb329fa2c9262d39c9f9bbca4ce989967c905a59aeb3c3a131619847b` |
| REV2 independent review | `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2_REVIEW.md` | `059785d9d20ccdbeecac70ec0ee8c5d07d36d7ffeec4a062213c19b04f825c6d` |
| R7-02 investigation | `B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md` | `0e8003d82e584e84d5dec247a838f28e2b2ab624e0cb2ff4ffeef7f0b8f52ccc` |
| Corrected traceability | `B18_R7_CORRECTED_FINDING_TRACEABILITY.md` | `814364fb1f4028781a250de8cc2191daaad56965006dc6b37931c212b9ba8481` |
| R7-01 remediation report | `B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md` | `efaf13877f16320081e8e2d363deaacc0d2973f12c388def33dad59ef229d50e` |
| Original R7-01 plan | `B18_R7_INTEGRATED_REMEDIATION_PLAN.md` | `f142ceedf5c5a77f4a5d91698f8459ba80dc249433b27c44a6351f1ff6078c6a` |

**SHA-256 of principal source files (at reviewed commit `d4a40d7`):**

| Source file | Path | SHA-256 |
|---|---|---|
| Content integrity | `app/content_integrity.py` | `1a52763500c1ffa74b00fd8919316d0089c8ce8c54d1c28c76ad96ab2ad57e1e` |
| Database identity | `app/database_identity.py` | `312b46a245f6df512697786e4fcbb6032a75d3837af33e2276eb68f24bb59cde` |
| Database layer | `app/db.py` | `7898e8b6b12eefdec6fce2ab832c9b7fa28acd0a7d02e68849bb5868dfc27d4b` |
| Config / key custody | `app/config.py` | `8929545b5a856dac8b3c87e0bb7c4627a9036d6daace75ffc1dbc1f112c944db` |

**Line references verified against the reviewed commit** (all checked against live source on disk):

- `app/database_identity.py:281-287` `_state_payload()` — signs constant `{"version":1,"entries":{}}` (F-01)
- `app/database_identity.py:289-295` `_verify_state_signature()` — verifies against constant payload (F-01)
- `app/database_identity.py:298-302` `_write_state()` — signs the constant (F-01)
- `app/database_identity.py:398-418` `_check_rollback()` — malformed coercion `last = None` (F-02)
- `app/database_identity.py:405-418` `_check_rollback()` inline (F-02)
- `app/database_identity.py:421-432` `_record_sequence()` — writes dev:ino key, defaults missing to 0 (F-09, F-02)
- `app/database_identity.py:489-494` `enroll_database()` — reads `state.get(canonical_path, 0)` path key (F-09)
- `app/database_identity.py:434-522` `enroll_database()` — preserves legacy `recovery_references` at :485-486 (F-03, F-06)
- `app/database_identity.py:149-193` `_atomic_write_json()` — atomic file write, no cross-process lock (F-04)
- `app/database_identity.py:271-301` `_write_state()` — no lock around read-modify-write (F-04)
- `app/database_identity.py:551-640` `validate_database_identity()` (identity model)
- `app/content_integrity.py:166-170` `_integrity_state_key()` (F-09, F-01)
- `app/content_integrity.py:173-196` `_check_integrity_rollback()` — malformed coercion (F-02)
- `app/content_integrity.py:206-214` `_record_integrity_sequence()` — defaults missing to 0 (R701-02, F-02)
- `app/content_integrity.py:227-243` `_record_integrity_sequence()` no lock (F-04)
- `app/content_integrity.py:308-372` `verify_integrity_baseline()` — raises at :366-368
- `app/content_integrity.py:375-459` `publish_integrity_baseline()` — predecessor continuity at line 434 (protected)
- `app/content_integrity.py:461-528` `_advance_integrity_baseline()` — NO predecessor continuity (R701-01)
- `app/content_integrity.py:531-639` `reestablish_integrity_baseline()` — recovery path (F-03, R701-02)
- `app/content_integrity.py:571` `validate_database_identity` call; `:588` reference membership; `:612-618` sequence reset `high_water + 1` (F-03)
- `app/db.py:144` `ApexDB.__enter__` — `sqlite3.connect()` no `timeout=` (F-08)
- `app/db.py:833` `get_connection()` — `sqlite3.connect()` no `timeout=` (F-08)
- `app/db.py:529, 556, 675, 878, 1112, 1173, 1290, 1328, 1350, 1368, 1412` — publication order DB COMMIT → external manifest (F-05/F-07)
- `app/db.py:876-903` `_record_integrity()` — calls `_advance_integrity_baseline` at line 903 (R701-01)
- `app/config.py:239-297` `get_hmac_key()` — key custody (key custody design)

`grep -rn 'flock\|fcntl\|LOCK_EX' app/` returned **0 results** — no cross-process locking exists anywhere in `app/`.

---

## 3. Evidence inventory and missing evidence

### 3.1 Documents reviewed (complete)

| # | Document | Path | Read completely? | SHA-256 | Notes |
|---|---|---|---|---|---|
| 1 | REV2 plan | `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2.md` | Yes | `c44af15e…847b` | 311 lines; inspected lines 1–311 |
| 2 | REV2 independent review | `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2_REVIEW.md` | Yes | `059785d9…825c6d` | 520 lines; inspected lines 1–520 |
| 3 | R7-02 investigation | `B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md` | Yes | `0e8003d8…52ccc` | 670 lines; inspected lines 1–670 |
| 4 | Corrected traceability | `B18_R7_CORRECTED_FINDING_TRACEABILITY.md` | Yes | `814364fb…ba8481` | 486 lines; inspected lines 1–486 |
| 5 | R7-01 remediation report | `B18_R7_AUTHENTICATED_CONTENT_INTEGRITY_REPORT.md` | Yes | `efaf1387…d50e` | R7-01 state baseline |
| 6 | Original R7-01 plan | `B18_R7_INTEGRATED_REMEDIATION_PLAN.md` | Yes | `f142ceed…78c6a` | Original R7-01 plan |
| 7 | Source: content_integrity.py | `app/content_integrity.py` | Yes | `1a527635…7e1e` | 649 lines |
| 8 | Source: database_identity.py | `app/database_identity.py` | Yes | `312b46a2…9cde` | 649 lines |
| 9 | Source: db.py | `app/db.py` | Yes (relevant sections) | `7898e8b6…27d4b` | 1515 lines; sections 134-160, 832-904, 862-904 reviewed |
| 10 | Source: config.py | `app/config.py` | Yes | `8929545b…c944db` | 384 lines; key custody |

### 3.2 Missing evidence documents

| Document | Expected path | Present? | Disposition |
|---|---|---|---|
| Additional Code Path Investigation | `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` | **NO** | Unavailable. Searched entire worktree: zero matches. Claims treated as secondary and unverified per assignment instruction. Not reconstructed from memory. |
| R7-01 Remediation Report | `R7_01_REMEDIATION_REPORT.md` | **NO** | Unavailable. Searched entire worktree: zero matches. Not reconstructed from memory. |

### 3.3 Conclusions dependent on missing documents

None of the 12 findings depend on either missing document. Every finding F-01–F-10, R701-01, R701-02 is verified against live source at commit `d4a40d7` and reproduced in `B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md` and `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`.

### 3.4 Exact evidence required before implementation (recovery requirement)

If either missing document is recovered, it must be verified against the authoritative finding mapping in `B18_R7_CORRECTED_FINDING_TRACEABILITY.md` §3 (the Additional Investigation uses a **different** F-01–F-10 numbering; any reconciliation must map to the authoritative IDs preserved in REV3 §5). No contents may be fabricated. Recovery requirement: reproduce each claimed defect against commit `d4a40d7` before treating it as settled.

---

## 4. REV2 independent-review findings

The independent reviewer (`B18_R7_INTEGRATED_REMEDIATION_PLAN_REV2_REVIEW.md`) classified REV2 section by section and confirmed six specification gaps that prevent READY FOR IMPLEMENTATION:

| # | REV2 gap | Reviewer classification | REV3 resolution |
|---|---|---|---|
| 1 | Manifest format under-specified (§6.1): no canonical serialization, HMAC algorithm, key identity/ownership, role binding, manifest generation, replay protection, durable fsync contract, exhaustive invalid-value validation | Correct but incomplete | §9 (Manifest format), §10 (Key custody) |
| 2 | Cross-process locking under-specified (§6.2): no lock-file location, stable identity, acquisition order, timeout/retry, lock-file replacement, DB rename/replacement while lock held, symlink handling, alternative comparison | Correct but incomplete | §11 (Locking protocol) |
| 3 | Crash-recovery matrix incomplete (§6.5): covers 5 states; omits journal-record-modified/removed, process-terminated-during-recovery, journal-replay-attempted | Correct but incomplete | §15 (Journal state machine), §16 (Crash-recovery matrix) |
| 4 | No exact numbered transaction sequence (§6.4): ordering described narratively, not as exact numbered sequence with in/out-of-transaction boundaries | Correct but incomplete | §14 (Exact transaction protocol) |
| 5 | Mutation authorization context unresolved (§9 q4): whether to add explicit token/context in addition to predecessor-continuity backstop left open | Correct but incomplete | §12 (Mutation authorization) |
| 6 | Missing source document (§9 q1): `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` not on disk; cited claims unverified | Correct and sufficiently specified | §3.2, §3.4 |

None of these make Option C technically incorrect; they make it **insufficiently specified to implement without invention**. REV3 closes every gap.

---

## 5. Original F-01–F-10 findings (verified against source)

Original finding IDs, definitions, and severities preserved exactly per `B18_R7_R02_CONCURRENCY_INTEGRITY_INVESTIGATION.md` lines 29-40 and `B18_R7_CORRECTED_FINDING_TRACEABILITY.md`. None merged, renamed, renumbered, downgraded, or redefined.

| ID | Finding (exact original definition) | Severity | Verified root cause | Affected source (line-ref verified) | Status |
|---|---|---|---|---|---|
| F-01 | Actual high-water values are not authenticated | High | `_state_payload()` returns constant `{"version":1,"entries":{}}`; per-DB high-water values at unsigned top-level keys in state file; signature never changes when values change | `app/database_identity.py:281-295`, `:298-302` | OPEN — DESIGN ADDRESSES |
| F-02 | Malformed high-water values bypass validation | High | `try: last = int(last); except: last = None` disables monotonicity check for `''`, `'abc'`, `-5`, `[]`, `{}`, `True`, `1.5`; only actual `None`/missing fails closed | `app/database_identity.py:405-418`; `app/content_integrity.py:173-196` | OPEN — DESIGN ADDRESSES |
| F-03 | Legacy recovery references survive re-enrollment | High | `enroll_database()` early-return at :485-486 preserves `recovery_references` verbatim; references readable by any process with file access; not bound to sequence/role-transition/single-use; recovery resets sequence backward when high-water missing/malformed | `app/database_identity.py:434-522`, `:485-486`; `app/content_integrity.py:571,588,612-618` | OPEN — DESIGN ADDRESSES |
| F-04 | Missing cross-process synchronization | High | No `fcntl.flock`/`fcntl`/`LOCK_EX` anywhere in `app/`; `_atomic_write_json` atomic per-file but not read-modify-write; lost manifest entries, lost high-water keys, duplicated sequences reproduced cross-process | `app/database_identity.py:149-193,271-301`; `app/content_integrity.py:227-243`; `grep app/ = 0` | OPEN — DESIGN ADDRESSES |
| F-05 | Crash between database commit and integrity publication | High | DB `COMMIT` → separate external publication; crash leaves DB ahead of baseline; no in-product recovery path for new enrollments; `reestablish_integrity_baseline` requires pre-authorized reference R7 no longer provisions | `app/db.py:529,556,675,878,...`; `app/content_integrity.py:432-524` | OPEN — DESIGN ADDRESSES |
| F-06 | Enrollment is not atomic | Medium | Sequential DB txn → manifest → sequence → CI baseline; external writes not rolled back with DB transaction; retry reports OK while CI baseline missing | `app/database_identity.py:434-522` | OPEN — DESIGN ADDRESSES |
| F-07 | Concurrent authorized mutations can be lost | Medium | R7-introduced: publication window lets concurrent writer see DB ahead of published baseline → false-positive tamper → trade not booked; 16/80 on R7 vs 0/80 on R6 | `app/db.py:529+`, `app/content_integrity.py:366` | OPEN — DESIGN ADDRESSES |
| F-08 | SQLite lock errors escape as raw `OperationalError` | Medium | `sqlite3.connect()` with no `timeout=` at :144 and :833; `OperationalError: database is locked` escapes instead of `DatabaseIdentityError` | `app/db.py:144`, `app/db.py:833` | OPEN — DESIGN ADDRESSES |
| F-09 | Identity sequence tracking path-versus-inode key mismatch | Medium | `enroll_database()` reads `state.get(canonical_path, 0)` (path key, never written → always 0 → sequence always 1); `_record_sequence()` writes `_state_key()` dev:ino key; rollback check `1 < 1` never triggers | `app/database_identity.py:489-494` vs `:421-432`, `:386-396` | OPEN — DESIGN ADDRESSES |
| F-10 | Manifest-level sequence counters not authenticated or consumed | Low | Top-level `sequence` counter incremented but not in HMAC, not read during verification; tampering to 99999 accepted | Both manifests; `test_stale_manifest_publication_counter_is_not_verified_documented_limitation` | OPEN — DESIGN ADDRESSES |

**All ten findings remain OPEN.** Status label `DESIGN ADDRESSES — OPEN` (per REV3 convention): the design addresses each finding, but none is implemented or independently verified.

---

## 6. Additional R701-01 and R701-02 findings

Kept separate from F-01–F-10 per assignment §3.3.

### R701-01 — High: Alternate advancement-path integrity bypass

**Exact definition (preserved):** `_advance_integrity_baseline()` and `_record_integrity()` do not enforce predecessor continuity, so SQL tamper followed by a direct call advances the authenticated manifest to the tampered hash. `publish_integrity_baseline()` correctly rejects this.

**Verified root cause:** `app/content_integrity.py:461-528` `_advance_integrity_baseline()`:
- Verifies `new_hash == compute_integrity_hash(conn)` (caller truthfulness only)
- Verifies valid signed predecessor entry, fingerprint, dev:ino
- **Does NOT check** `current_state == predecessor.canonical_hash` before advancing
- Docstring at :474-476 explicitly admits: *"It deliberately does NOT require the current state to equal the predecessor baseline — that is the mutation API's responsibility to establish before mutating."*

`app/db.py:876-903` `_record_integrity()` calls `_advance_integrity_baseline(db_path, role, new_hash)` at line 903, inheriting the bypass. Its docstring describes it as a helper "retained for test seeding paths" where tests write protected state directly via SQL and then re-baseline — a direct tamper → bless entry point.

**Exploit chain (reproduced in R02 investigation §1.7 / §3):**
1. Attacker tampers protected tables via direct SQL.
2. Attacker calls `_advance_integrity_baseline(db_path, role, <tampered hash>)`.
3. `actual_hash == tampered hash` (matches `new_hash`), predecessor signature valid, fingerprint/dev:ino bind → function advances `integrity_sequence` and publishes `canonical_hash = <tampered hash>`.
4. The tampered state is now the authenticated baseline. `publish_integrity_baseline` would have rejected this (line 434), but `_advance_integrity_baseline` blesses it.

**Relationship to F-01/F-02/F-03:** R701-01 is distinct from F-01–F-10; it is an R7-01 implementation defect confirmed at commit `d4a40d7`, separate from the trust-state authentication/concurrency findings. It must be fixed independently.

**Remediation:** Mandatory predecessor-continuity backstop inside `_advance_integrity_baseline` (and therefore inherited by `_record_integrity` and all db.py mutation callers). See §13.

### R701-02 — Medium: Missing high-water defaults to zero during recovery

**Exact definition (preserved, kept separate):** Missing or malformed authenticated high-water state can default to zero during recovery. Determined whether this is an independent finding or overlaps with F-02; kept the separate finding ID regardless.

**Relationship to F-02:** F-02 covers malformed high-water values bypassing validation generally (identity + integrity paths). R701-02 is the specific instance in `_record_integrity_sequence()` (`app/content_integrity.py:206-214`) where `state.get(key, 0) or 0` defaults a **missing** integrity high-water to `0`, while `_check_integrity_rollback()` (`:173-196`) raises when the key is missing. This inconsistency permits sequence rollback to 1 on the advancement path. The two findings overlap in root cause (permissive coercion) but are kept separate per assignment; R701-02 is the recovery/advancement-path instantiation, F-02 is the general validation gap.

**Verified:** `app/content_integrity.py:612-618` `reestablish_integrity_baseline()` computes `high_water = int(state.get(key, 0) or 0)` then `new_sequence = high_water + 1`. Missing or malformed high-water → sequence reset to 1. Reproduced: integrity_sequence 2 → 1 on missing and on malformed (`'abc'`) high-water.

**Remediation:** Fail closed on missing/malformed high-water on the advancement/recovery path; never default to 0. See §9.2 and §18.

---

## 7. Option A/B/C comparison

REV2 selected Option C. REV3 independently re-evaluates all three options; does not accept C merely because REV2 selected it.

### Option A — Authenticated journal/recovery-based design

**Mechanism:** Before any mutation, write a signed write-ahead INTENT record to the external manifest/journal: `{database, predecessor_hash, intended_new_hash, integrity_sequence, nonce, issued_at, status:"pending"}`, HMAC-signed. DB transaction commits, then publication writes successor baseline and marks intent complete. On recovery, pending intent reconciled: if DB hash == intended_new_hash, re-publish (idempotent, predecessor-checked); if differs, discard and fail closed.

| Assessment | Result |
|---|---|
| Authenticity boundary | Preserved (baseline outside DB, HMAC-signed) |
| Resistance to direct SQL tampering | **Not by itself** — a tampered hash written as `intended_new_hash` into a signed intent would still be published unless publication re-checks predecessor continuity |
| Resistance to unauthorized baseline advancement | Not by itself; requires predecessor-continuity backstop at publication |
| Cross-process concurrency | Journal itself needs cross-process locking (F-04 not solved by journal alone) |
| Crash consistency | Good — explicit pending/complete states at each boundary |
| Recovery safety | Good — intent nonce + sequence gives replay prevention |
| Replay protection | Intent nonce + sequence |
| Manifest rollback | Protected via predecessor continuity (must be added) |
| Database replacement | Identity re-validated; fail closed |
| Identity changes | Bound to dev:ino + fingerprint |
| Operational complexity | High — two-phase commit across DB + journal + manifest |
| Testability | High — deterministic intent states |
| Failure behavior | Intent discarded on mismatch; fail closed |
| Portability | POSIX filesystem + HMAC |

**Verdict:** Rejected as the primary architecture because the journal alone does NOT close the tamper→bless bypass (R701-01). The journal is retained strictly as the crash-recovery backstop within Option C.

### Option B — Database-backed transactional staging design

**Mechanism:** Pending successor baseline staged in a dedicated in-DB table inside the same SQLite transaction as the mutation. After `COMMIT`, publication reads the staged row and writes it to the external signed manifest.

| Assessment | Result |
|---|---|
| Authenticity boundary | **Violated** — baseline/stage lives inside the database; attacker who controls the DB file can forge a staged successor |
| Resistance to direct SQL tampering | None — DB-internal state is forgeable |
| Resistance to unauthorized baseline advancement | None — internal staging can be forged |
| Cross-process concurrency | DB locks help intra-transaction but cross-process publication still races |
| Crash consistency | Simple — scan staged rows on startup |
| Recovery safety | Weak — trust boundary inside DB |
| Replay protection | Weak |
| Manifest rollback | Not addressed by staging alone |
| Database replacement | Staged state lost with DB |
| Identity changes | Trust tied to DB file itself |
| Operational complexity | Low |
| Testability | High |
| Failure behavior | Staged rows replayed or discarded |
| Portability | High |

**Verdict:** **Rejected.** R7-01 explicitly moved the baseline OUTSIDE the database (`app/db.py` header note: *"an attacker modifying the database can no longer recompute and store a matching baseline inside the same file"*). Option B reintroduces DB-internal baseline forgery, violating the R7 authenticity boundary.

### Option C (recommended) — Cross-process locking, external authenticated state, journal-assisted recovery

**Mechanism:** A single cross-process `fcntl.flock(LOCK_EX)` lock guards the entire critical section per database: acquire lock → `verify_integrity_baseline` (establish predecessor) → `BEGIN IMMEDIATE` → mutate → `COMMIT` → `_advance_integrity_baseline` (publish successor **with predecessor-continuity backstop**) → release lock. A minimal signed INTENT record written before commit so recovery can detect and reconcile a crash between commit and publication. Reads acquire a shared/short lock so they never observe a mid-publication state.

| Assessment | Result |
|---|---|
| Authenticity boundary | Preserved (baseline outside DB, HMAC-signed via key custody) |
| Resistance to direct SQL tampering | **Yes** — predecessor-continuity backstop inside `_advance_integrity_baseline` detects drift and fails closed |
| Resistance to unauthorized baseline advancement | Yes — every advancement entry point enforces predecessor continuity |
| Cross-process concurrency | Yes — `fcntl.flock(LOCK_EX)` serializes writers per database |
| Crash consistency | Yes — commit→publication window bounded by lock; intent journal is recovery backstop |
| Recovery safety | Yes — recovery proves committed state matches authorized intent (hash match), else fail closed |
| Replay protection | Intent nonce + single-use + monotonic sequence |
| Manifest rollback | Protected via predecessor continuity + signed top-level sequence |
| Database replacement | Identity re-validated (fingerprint + dev:ino) on every entry; fail closed |
| Identity changes | Bound to dev:ino + fingerprint + manifest |
| Operational complexity | Moderate — single lock file per database, bounded retry |
| Testability | High — lock, journal, crash states all deterministic |
| Failure behavior | `flock` auto-releases on fd close / process death; no stale locks |
| Portability | POSIX `fcntl.flock` — macOS/Linux only (project target environment) |

**Why Option C is retained:** Only Option C preserves the baseline-outside-DB authenticity boundary while serializing concurrent writers and bounding the commit→publication crash window. A DB transaction cannot atomically commit an external file (explicitly not assumed). Option B violates the R7 boundary. Option A's journal does not close the bypass without predecessor continuity. Option C + mandatory predecessor-continuity backstop closes R701-01.

**Exact security properties that make Option C acceptable:**
1. The lock serializes all writers per database → no lost updates (F-07), no read/write interleaving (F-04).
2. Publication immediately after commit inside the lock → crash window minimized and bounded (F-05).
3. Predecessor-continuity backstop inside `_advance_integrity_baseline` → tamper→bless bypass closed (R701-01).
4. `fcntl.flock` auto-releases on process death → no stale locks.
5. Baseline remains outside the DB → preserves R7 authenticity boundary.

---

## 8. Selected architecture

**Option C (REV2)** with the mandatory predecessor-continuity backstop on every baseline-advancement entry point, fully specified in REV3:

- Cross-process `fcntl.flock(LOCK_EX)` critical section per database around `verify → mutate → commit → publish`.
- Signed INTENT journal as crash-recovery backstop (not an authorization control).
- Mandatory predecessor-continuity enforcement inside `_advance_integrity_baseline` (and therefore `_record_integrity` and all mutation callers).
- Authenticated manifest with canonical serialization, HMAC-SHA256, strict schema validation, fail-closed on malformed/missing state.
- Stable database identity bound to `(dev, ino)` + fingerprint + canonical path.
- Atomic enrollment with two-phase intent + startup reconciliation.
- SQLite busy timeout + error translation to `DatabaseIdentityError`.

The design is implementation-ready in the sense that every mechanism is precisely defined; implementation remains not started and all findings remain OPEN pending implementation and independent review.

---

## 9. Manifest format (authenticated manifest specification)

### 9.1 Canonical serialization

| Property | Specification |
|---|---|
| Serialization format | JSON (RFC 8259) |
| Character encoding | UTF-8 |
| Canonical key ordering | `sort_keys=True` (recursive, lexicographic by Unicode code point) |
| Numeric representation | Integers as JSON numbers (no leading zeros, no exponent unless required); floats rejected for security fields |
| Boolean representation | JSON `true`/`false`; booleans rejected where integers expected (`isinstance(x, bool)` checked first) |
| Null handling | `null` rejected for all security-relevant fields; missing field ≠ null |
| String normalization | No Unicode normalization applied; strings must be valid UTF-8; no trimming |
| Whitespace treatment | Minimal separators `(",", ":")`; no insignificant whitespace in authenticated bytes |
| Duplicate-key rejection | Parsing must reject duplicate keys (object-pairs-hook raising on duplicate) |
| Unsupported field rejection | Any field not in the exact schema → `DatabaseIdentityError` |
| Unknown version handling | `version != expected` → `DatabaseIdentityError` (fail closed, no silent upgrade) |
| Deterministic serialization | Same logical state → same authenticated byte representation, always |

The same logical state must always produce the same authenticated byte representation. Canonicalization is not left to implementation discretion.

### 9.2 Authentication

| Property | Specification |
|---|---|
| HMAC algorithm | HMAC-SHA256 (via `app.config.sign_payload` / `verify_hmac`, `HMAC_ALGO = "SHA256"`) |
| Key derivation | Existing approved key custody (`app.config.get_hmac_key`); 32-byte key at `~/.config/apex-1m/audit_hmac.key` |
| Authenticated message construction | Canonical JSON bytes of the payload (signature key excluded), `json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")` |
| Domain separation | Payload includes `"version"` and scope-bound fields; manifest and state use distinct version numbers and key prefixes (`integrity:` for integrity high-water) |
| Version binding | `INTEGRITY_MANIFEST_VERSION = 2` for content-integrity manifest; `MANIFEST_VERSION = 2` for identity manifest; v1 refused |
| Database identity binding | Entry bound to `(path, role, fingerprint, dev, ino)`; `_find_entry` primary key canonical real path, fallback `(dev, ino)` |
| Role binding | `role` field in each entry; `validate_database_identity` requires exact `expected_role` match |
| Sequence binding | Per-entry `integrity_sequence` / `sequence` included in signed payload; monotonic enforcement |
| Manifest generation binding | Top-level `sequence` included in HMAC-signed payload; verified on manifest load (F-10) |
| Recovery generation binding | If recovery references are introduced, bound to `(database identity, expected_sequence, expected_hash, issued_at)` and single-use/consumed |

The authentication input covers every security-relevant field. The HMAC does **not** authenticate only a constant or empty structure while leaving the real per-database high-water state outside the authenticated payload (F-01 fix: `_state_payload()` signs the actual high-water map).

### 9.3 Strict schema validation (fail-closed)

Every authenticated field validated exactly. Malformed security state is never equivalent to an absent constraint; the required default is fail-closed (`DatabaseIdentityError`).

| Input | Required behavior |
|---|---|
| Empty string `''` | `DatabaseIdentityError` |
| Non-numeric string `'abc'` | `DatabaseIdentityError` |
| Negative integer `-5` | `DatabaseIdentityError` |
| Floating-point `1.5` | `DatabaseIdentityError` |
| Boolean `True`/`False` where int expected | `DatabaseIdentityError` (bool checked before int) |
| List `[]` | `DatabaseIdentityError` |
| Dictionary `{}` | `DatabaseIdentityError` |
| Null `None` | `DatabaseIdentityError` (for security fields) |
| Missing field | `DatabaseIdentityError` |
| Unexpected field | `DatabaseIdentityError` |
| Extremely large integers | Accepted if within Python int range; sequence monotonicity still enforced |
| Duplicate keys | `DatabaseIdentityError` (reject at parse) |
| Wrong types | `DatabaseIdentityError` |
| Unsupported version | `DatabaseIdentityError` |
| Invalid database identity | `DatabaseIdentityError` |
| Invalid role | `DatabaseIdentityError` |

No coercion to `None`/`0` anywhere in the authentication or validation path.

---

## 10. Key custody

| Property | Specification |
|---|---|
| Key creation | First-time: `os.urandom(32)`, written via temp file + `fsync` + `os.link` atomic publication + directory `fsync` (existing `app/config.py:239-297`) |
| Key storage | `~/.config/apex-1m/audit_hmac.key`, mode `0o600`, owner-verified, regular file, `st_nlink == 1`, size exactly 32 bytes |
| Key file permissions | `0o600` exact; directory `0o700` exact; `.config` not group/world-writable |
| Ownership | `os.getuid()` must match; unexpected owner → fail closed |
| Key loading | `get_hmac_key()` reads via `O_NOFOLLOW|O_NONBLOCK|O_CLOEXED`, rejects symlinks, validates owner/mode/size/nlink |
| Key rotation | Not implemented; if added, must be explicit operator action with dual-write of old+new key during transition window — left as unresolved operational dependency |
| Key loss behavior | Fail closed: missing key → `RuntimeError` from `get_hmac_key()`; signing/refusal, never silent regeneration |
| Key replacement behavior | Not implemented silently; replacement requires explicit operator action |
| Key compromise response | Not implemented; suspected compromise → revocation/rotation procedure left as unresolved operational dependency |
| Multiple-process key access | Key is read-only after creation; all processes read the same file; no write contention after initialization |
| Atomic key initialization | `O_EXCL|O_NOFOLLOW` temp + `os.link` publication; `FileExistsError` means another process published first (safe) |

**Exact behavior per case:**
- First-time initialization: key absent → create via atomic publication; return key.
- Existing valid key: return key (no regeneration).
- Missing key: create (first-time) or fail if creation not permitted.
- Malformed key (wrong size, symlink, bad owner/mode): `RuntimeError`, fail closed, never silently regenerate.
- Permission-denied key: `RuntimeError`, fail closed.
- Replaced key: not auto-detected; explicit replacement procedure required.
- Suspected key compromise: no silent regeneration; manual intervention required.

**No operator-approval mechanism invented.** If a human authorization or external recovery action is required, it is an unresolved operational dependency unless the project has already authorized its implementation (it has not).

---

## 11. Locking protocol

### 11.1 Lock granularity — selected: per-database lock

**Decision:** One `fcntl.flock(LOCK_EX)` lock file per database: `~/.config/apex-1m/<db-stem>.lock`.

**Consequences:** Prevents lost updates across different database roles sharing one authenticated manifest. A per-database lock alone would NOT protect a shared manifest from concurrent updates by different databases if each database used a separate lock — but here all trust-state writes for a database serialize on that database's lock, and the manifest entry for that database is only written within that database's lock. Different databases use different lock files, so writes to different manifest entries are independent (no cross-database serialization needed). The shared manifest file itself is written atomically via `_atomic_write_json` (temp + fsync + replace + dir fsync), so concurrent writes to different entries from different processes are serialized per-database and the file write itself is atomic.

**Risk explicitly evaluated:** Could two databases sharing one manifest corrupt each other via the shared manifest file? No — each database writes only its own entry under its own lock, and `_atomic_write_json` replaces the whole file atomically. The last writer wins for the file, but each writer reads-modifies-writes the full manifest under its own lock, so a lost update between two *different* databases is possible if they interleave read-modify-write on the shared manifest. **Mitigation:** the per-database lock is held across the full read-modify-write of the manifest for that database; however two different databases' locks are different, so two processes writing different entries could still interleave on the shared manifest file. To close this, the lock must be held across the **entire** manifest read-modify-write cycle, and manifest writes must re-read under lock before writing (optimistic concurrency with lock-held re-read). This is specified in §14 step 3 and §11.3.

A global single lock was considered and rejected as unnecessarily broad (larger blast radius, lower concurrency for independent databases). Per-database lock is the correct granularity for single-host SHADOW_SIM.

### 11.2 Lock-file location

| Property | Specification |
|---|---|
| Exact location | `~/.config/apex-1m/<db-stem>.lock` where `<db-stem>` is derived from the canonical database path |
| Relationship to protected database | Same config directory as manifests/state; NOT inside the database directory (database cannot establish or alter its own lock) |
| Directory ownership | `~/.config/apex-1m` owned by `os.getuid()`, mode `0o700` |
| Directory permissions | `0o700` exact |
| Lock-file permissions | `0o600`, regular file |
| Symlink handling | Lock file created with `O_NOFOLLOW`; symlink at lock path rejected |
| Hard-link considerations | Lock file `st_nlink == 1`; unexpected hard link → fail closed |
| Lock-file replacement | Never replaced while held; replacement only at enrollment/recovery under the same lock |
| Atomic creation | `os.open(path, O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC, 0o600)` |

### 11.3 Lock lifecycle

1. **Lock acquisition:** `fcntl.flock(fd, LOCK_EX | LOCK_NB)` with bounded retry loop + exponential backoff; total wait bounded by configured timeout (e.g., 30s, matching SQLite `busy_timeout`); exceeding timeout → `DatabaseIdentityError`.
2. **Lock ownership validation:** The fd that acquired `LOCK_EX` owns the critical section; ownership is the fd itself (kernel-enforced).
3. **Lock timeout:** Bounded total wait; never indefinite blocking.
4. **Retry behavior:** Bounded retry with exponential backoff on `EWOULDBLOCK`/contention; never silently drop an authorized operation.
5. **Interruption handling:** `EINTR` → retry acquisition within the bounded timeout.
6. **Lock release:** `flock(LOCK_UN)` + close fd in `finally`.
7. **Process termination:** `flock` released automatically on fd close or process death → no stale locks after crash.
8. **File-descriptor lifecycle:** Open once, hold for entire critical section, close in `finally`; `O_CLOEXEC` set.

### 11.4 Database identity and replacement

- Database replaced while lock held: `validate_database_identity` checks fingerprint + dev:ino on each validation; replacement detected → fail closed.
- Database renamed: canonical path via `os.path.realpath`; dev:ino unchanged → same identity.
- Symlink to different file: `os.path.realpath` resolves; `_read_json_file` rejects symlinks via `O_NOFOLLOW` for identity files.
- Same database accessed through different paths: canonical path + dev:ino binds identity; hardlink aliases resolve to same entry via dev:ino fallback.
- Database inode changes: dev:ino mismatch → identity mismatch → fail closed.
- Lock file replaced while held: not permitted; lock file never replaced while held.

**How the system proves the locked database is the database being mutated and authenticated:** The connection's backing file is bound via `PRAGMA database_list` (`_bound_file`); `validate_database_identity` requires caller `db_path` == bound file; fingerprint (`PRAGMA application_id`) + dev:ino checked on every entry. The lock file path is derived from the canonical database path, so locking the path locks the identity.

### 11.5 Lock ordering

**Deterministic order:** One lock per database; no nested locks across databases in normal flow. If multiple databases must be touched in one operation, locks acquired in ascending order of canonical path string to prevent deadlock.

**Deadlock prevention:** Single lock per critical section; no lock nesting; bounded timeout; `flock` auto-release on process death.

**Process crash while holding lock:** `flock` released automatically on fd close / process death; recovery runs on next startup and acquires the lock normally (no stale lock).

### 11.6 Platform support

`fcntl.flock` is supported on macOS (APFS/HFS+, local POSIX filesystem) and Linux — the project's actual target environments. `fcntl.flock` is **not** available on non-POSIX platforms. The project is Unix/Linux-only for the trust-state path (`app/config.py:_directory_open_flags` already raises `RuntimeError` on non-POSIX). Cross-platform support is not implied. `multiprocessing.Lock` was considered and rejected — in-process only, no reliable shared lifecycle across independently started processes.

---

## 12. Mutation authorization

**Security invariant:** A baseline must never advance merely because a caller can invoke an internal Python function. Every baseline advancement must be causally connected to an authorized, validated mutation.

**Enforcement strategy selected: Strategy C (combined).**

- **Strategy A (predecessor continuity)** is the primary enforcement: `_advance_integrity_baseline` enforces `current_state == predecessor.canonical_hash` before advancing, identical to `publish_integrity_baseline` line 434. This makes the function safe regardless of who calls it — imported aliases, direct private calls, monkey-patching, forged arguments, test-seeding helpers, and alternate publication APIs all fail the predecessor check if the DB has drifted from the authenticated predecessor.
- **Strategy B (mutation authorization context)** is defense in depth: `verify_integrity_baseline` establishes the predecessor within the lock; the lock itself is the authorization context that gates the verify→mutate→commit→publish critical section. An explicit token/context may be added at implementation (left as an explicit implementation decision per REV2 §9 q4), but is not required for correctness because the predecessor-continuity backstop alone closes the bypass.

**Bypass resistance assessment:**
| Bypass vector | Resistance |
|---|---|
| Imported aliases | Predecessor check inside `_advance_integrity_baseline` catches all callers |
| Direct private-function calls | Same check; `_` prefix is not an authorization boundary |
| Monkey-patching | Check is inside the function body; cannot be bypassed by argument forgery alone |
| Forged arguments | `new_hash` must match `compute_integrity_hash(conn)` AND predecessor continuity |
| Stale capabilities | Predecessor hash checked against current DB state |
| Reused capabilities | Single publication per critical section; predecessor advanced after each |
| Cross-database capabilities | Identity (dev:ino + fingerprint) bound per database |
| Cross-role capabilities | Role binding checked |
| Replayed mutation contexts | Predecessor mismatch → fail closed |
| Direct `_record_integrity()` calls | Inherits `_advance_integrity_baseline` backstop |
| Test-seeding helpers | Same backstop applies |
| Alternate publication APIs | All entry points route through `_advance_integrity_baseline` or `publish_integrity_baseline`, both with predecessor continuity |

---

## 13. Predecessor continuity

**Mandatory enforcement boundary:** Every baseline-advancement entry point must verify `current_state == predecessor.canonical_hash` before advancing. This is the same check already present in `publish_integrity_baseline` (`app/content_integrity.py:434`).

**Entry points and required behavior:**
| Entry point | File:line | Predecessor continuity after fix |
|---|---|---|
| `publish_integrity_baseline` | `app/content_integrity.py:375` | Yes (already, line 434) |
| `_advance_integrity_baseline` | `app/content_integrity.py:461` | **Must be added** (currently absent — R701-01) |
| `_record_integrity` | `app/db.py:876` (calls `_advance_integrity_baseline` at :903) | Inherits backstop |
| All db.py mutation callers | `app/db.py:529,556,675,878,1112,1173,1290,1328,1350,1368,1412` | Inherit backstop via `_advance_integrity_baseline` |

**Exact check to add inside `_advance_integrity_baseline` (before computing `new_sequence`):**
```python
if not hmac.compare_digest(str(actual_hash), str(entry.get("canonical_hash", ""))):
    raise DatabaseIdentityError(
        "content-integrity predecessor continuity failed: current database "
        "state does not match the authenticated predecessor baseline; "
        "refusing to publish unverified successor")
```
where `actual_hash = compute_integrity_hash(conn)` and `entry` is the authenticated predecessor manifest entry.

**Why this closes R701-01:** After out-of-band SQL tampering, `actual_hash` (tampered) ≠ `entry["canonical_hash"]` (authenticated predecessor), so publication fails closed. The tampered state is never blessed.

---

## 14. Exact transaction protocol

Steps 1–7 and 13–16 occur **outside** the SQLite transaction but **inside** the cross-process lock. Steps 8–12 occur **inside** the SQLite transaction (`BEGIN IMMEDIATE` → `COMMIT`). Steps 1–16 all remain under the same cross-process lock.

### 14.1 Normal authorized mutation

1. **Lock acquisition:** Acquire `fcntl.flock(LOCK_EX)` on the per-database lock file (bounded retry + backoff; timeout → `DatabaseIdentityError`). **[Outside SQLite txn, inside lock]**
2. **Database identity verification:** `validate_database_identity(conn, db_path, expected_role=...)` — bound file via `PRAGMA database_list`, manifest signature, fingerprint, dev:ino, anti-rollback, role match. **[Outside txn, inside lock]**
3. **Manifest authentication:** Read and verify the signed content-integrity manifest entry for the database (per-entry HMAC, top-level sequence). Re-read under lock before write (optimistic concurrency on shared manifest). **[Outside txn, inside lock]**
4. **High-water validation:** Read signed state file; validate per-database high-water value (strict non-boolean int >= 0; missing → fail closed). **[Outside txn, inside lock]**
5. **Predecessor verification:** Confirm current database state matches the authenticated predecessor baseline's `canonical_hash` (`compute_integrity_hash(conn)` == entry `canonical_hash`). **[Outside txn, inside lock]**
6. **Mutation authorization:** Confirm the caller holds the lock and the predecessor is established (the critical section itself is the authorization context). **[Outside txn, inside lock]**
7. **Intent creation:** Write signed INTENT record (status=`pending`, operation_id, predecessor hash, intended successor hash, sequence, nonce) to the external journal. **[Outside txn, inside lock, persistent state change]**
8. **Intent durability:** `fsync` journal file + directory fsync. **[Outside txn, inside lock, persistent]**
9. **Database transaction start:** `BEGIN IMMEDIATE`. **[Inside SQLite txn]**
10. **Database mutation:** Execute protected-table mutation. **[Inside SQLite txn]**
11. **Database commit:** `COMMIT`. **[Inside SQLite txn, persistent]**
12. **Successor calculation:** `compute_integrity_hash(conn)` on the committed connection. **[Inside txn, after commit]**
13. **Authenticated publication:** `_advance_integrity_baseline(db_path, role, new_hash)` — re-verifies predecessor continuity (`current == predecessor.canonical_hash`), signature, fingerprint, dev:ino; writes signed successor manifest entry; increments `integrity_sequence` and top-level `sequence`; `fsync` + `os.replace()` + directory fsync. **[Outside SQLite txn, inside lock, persistent]**
14. **Journal completion:** Mark INTENT `complete` (or delete); fsync. **[Outside txn, inside lock, persistent]**
15. **Durable completion:** Directory fsync after journal completion write. **[Outside txn, inside lock, persistent]**
16. **Lock release:** `flock(LOCK_UN)` + close fd in `finally`. **[Outside txn, ends lock]**

**Ordering rule:** Publication always follows commit; the DB transaction and external manifest are separate resources and cannot be committed atomically. The lock makes the ordering safe: no other writer can observe state between commit and publication. A publication failure leaves the DB mutated but the baseline stale → reads fail closed; recovery reconciles via the intent journal.

**Failure handling at each step:** Any validation failure → `DatabaseIdentityError`, baseline and high-water preserved, lock released in `finally`, reads fail closed. Crash at any durable step → handled by §16 crash-recovery matrix.

### 14.2 Enrollment protocol (two-phase under lock)

1. Acquire per-database lock.
2. Check existing enrollment state (DB row + manifest entry).
3. Write signed enrollment INTENT (`pending`, role, fingerprint, dev:ino, sequence) to journal.
4. DB transaction: create `database_identity` table, set `PRAGMA application_id` fingerprint, insert role row → `COMMIT`.
5. `_create_initial_baseline` — write initial signed integrity baseline externally.
6. Write signed manifest entry; mark INTENT `complete`; fsync.
7. Release lock in `finally`.

**Startup reconciliation:** DB row present + manifest absent → complete enrollment (write manifest entry + baseline). Manifest present + DB row absent → roll back (delete manifest entry; fail closed). Neither → clean slate.

**Re-enrollment:** Idempotent; never silently relabels conflicting role/fingerprint; never preserves legacy `recovery_references` (invalidated on load).

### 14.3 Recovery protocol

1. Acquire per-database lock.
2. Read pending INTENT journal records.
3. For each pending intent: compute current DB hash; if == intended_successor_hash → re-publish successor (idempotent, predecessor-checked), mark intent complete; else → discard intent, fail closed, preserve evidence.
4. No intent exists and DB is ahead of baseline (pre-R7-01 wedge) → fail closed; `reestablish_integrity_baseline` requires offline/manual authorization; no automatic blessing.
5. Release lock in `finally`.

---

## 15. Journal format and state machine

### 15.1 Journal format

| Field | Specification | Authenticated? |
|---|---|---|
| `operation_id` | UUID4 | Yes |
| `database_identity` | `dev:ino` + canonical path | Yes |
| `authenticated_predecessor_hash` | Predecessor baseline `canonical_hash` | Yes |
| `intended_mutation_id` | Mutation/operation identifier | Yes |
| `authorized_operation_details` | Operation type, role, expected scope | Yes |
| `expected_successor_hash` | Intended post-mutation `canonical_hash` | Yes |
| `sequence_number` | Intended successor sequence | Yes |
| `journal_generation` | Monotonic journal generation | Yes |
| `mac` | HMAC-SHA256 over all above fields | Yes (authenticates the record) |
| `completion_state` | `"pending" | "complete" | "discarded"` | Yes |
| `issued_at` | Timestamp | Yes |

**Key identity:** Same HMAC key as manifest/state (`app.config.get_hmac_key`). **Journal version:** `JOURNAL_VERSION = 1`; unsupported versions refused. **Replay protection:** `operation_id` nonce + single-use + monotonic `sequence_number`; replayed intent rejected (already complete or stale predecessor).

**The journal does NOT authorize publication:** publication still requires predecessor-continuity check inside `_advance_integrity_baseline`. The journal is strictly a crash-recovery backstop.

### 15.2 Journal state machine

| State | Preconditions | Permitted next | Failure behavior | Auto-recovery? |
|---|---|---|---|---|
| ABSENT | No journal record | INTENT_PREPARED | N/A | N/A |
| INTENT_PREPARED | Signed intent written, fsynced | DATABASE_COMMITTED, DISCARDED | Intent discarded if DB commit not started | No (fail closed, re-authorize) |
| DATABASE_COMMITTED | DB committed, intent pending | MANIFEST_PUBLISHED, DISCARDED | Recovery: if DB hash == intended → re-publish; else fail closed | Yes (hash-proven) |
| MANIFEST_PUBLISHED | Successor published externally | FINALIZED, DISCARDED | Torn manifest → fail closed, restore last valid | No (manual) |
| FINALIZED | Intent marked complete, fsynced | ABSENT (archived) | N/A | N/A |
| INVALID | HMAC invalid, malformed, wrong DB/role | DISCARDED | Fail closed, preserve evidence, manual intervention | No |
| RECOVERY_REQUIRED | Crash detected at boundary | INTENT_PREPARED / DISCARDED / FINALIZED | Per §16 matrix | Conditional |

No ambiguous state transitions. Every transition requires lock held + HMAC verified + predecessor verified.

---

## 16. Crash-recovery matrix

| # | Crash point | DB state | Manifest state | Journal state | Expected detection | Auto-recovery allowed? | Manual intervention? | System locked? | Expected final state |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Before lock acquisition | Unchanged | Unchanged | ABSENT | None | N/A | No | No | Clean slate |
| 2 | During lock acquisition | Unchanged | Unchanged | ABSENT | Lock timeout/error | Yes (retry) | No | No | Lock acquired or error |
| 3 | After lock acquisition | Unchanged | Unchanged | ABSENT | Lock held | Yes | No | Yes | Normal flow |
| 4 | Before predecessor verification | Unchanged | Unchanged | ABSENT | Validation fails | Yes (retry) | No | Yes | Fail closed |
| 5 | During predecessor verification | Unchanged | Unchanged | ABSENT | Validation fails | Yes (retry) | No | Yes | Fail closed |
| 6 | Before journal creation | Unchanged | Unchanged | ABSENT | None | Yes | No | Yes | Retry intent creation |
| 7 | During journal creation | Unchanged | Unchanged | Partial/torn | HMAC invalid / parse error | No | Yes | Yes | Fail closed, preserve evidence |
| 8 | After journal creation | Unchanged | Unchanged | INTENT_PREPARED | Intent present | Yes | No | Yes | Proceed to DB commit |
| 9 | During database transaction | Uncommitted/rolled back | Unchanged | INTENT_PREPARED | Txn incomplete | Yes (rollback) | No | Yes | Discard intent |
| 10 | Before database commit | Unchanged | Unchanged | INTENT_PREPARED | Txn incomplete | Yes | No | Yes | Discard intent |
| 11 | During database commit | Partially committed | Unchanged | INTENT_PREPARED | Txn atomic (SQLite) | Yes | No | Yes | Commit or rollback |
| 12 | After database commit | Committed (new state) | Stale (old baseline) | INTENT_PREPARED | DB ahead of manifest | Yes (hash-proven re-publish) | No | Yes | Re-publish or fail closed |
| 13 | Before manifest publication | Committed | Stale | INTENT_PREPARED | DB ahead of manifest | Yes (re-publish) | No | Yes | Re-publish successor |
| 14 | During manifest publication | Committed | Partial/torn | INTENT_PREPARED | Manifest validation fails | No | Yes | Yes | Fail closed, restore last valid |
| 15 | After manifest publication | Committed | New baseline | INTENT_PREPARED | Consistent | Yes (mark complete) | No | Yes | Mark intent complete |
| 16 | During journal finalization | Committed | New baseline | Partial complete | HMAC/parse check | Yes (idempotent) | No | Yes | Mark complete |
| 17 | After journal finalization | Committed | New baseline | FINALIZED | Consistent | No | No | No | Fully consistent |
| 18 | During recovery | Variable | Variable | Variable | Recovery re-entrant | Yes (idempotent) | No | Yes | Re-run recovery |
| 19 | During recovery journal replay | Variable | Variable | Variable | Intent state checked | Yes | No | Yes | Reconcile per intent |
| 20 | During recovery manifest publication | Variable | Partial/new | Variable | Manifest validation | Conditional | Yes (if torn) | Yes | Fail closed or consistent |

**Journal-specific failure scenarios:**
- Journal removed: ABSENT; fail closed, require re-authorization.
- Journal truncated: parse error → INVALID → fail closed, preserve evidence.
- Journal malformed: HMAC invalid → INVALID → fail closed.
- Journal modified: HMAC invalid → INVALID → fail closed.
- Journal copied from another database: identity binding mismatch → fail closed.
- Journal copied from another role: role binding mismatch → fail closed.
- Old journal replayed: `operation_id` nonce + sequence check → rejected.
- Multiple journals: highest valid generation wins; others discarded/fail closed.
- Journal sequence rollback: monotonic check → fail closed.
- Journal key mismatch: HMAC invalid → fail closed.
- Process terminated repeatedly during recovery: lock auto-releases; recovery idempotent; re-run on next startup.

**Recovery authorization:** Valid HMAC proves journal created by authorized key holder. Recovery additionally proves: predecessor authentic (manifest signature), mutation authorized (lock + verify_integrity_baseline), DB transaction committed (hash match), successor matches committed DB (hash comparison), journal not replayed (operation_id + sequence), journal belongs to current database identity (dev:ino + path), correct role, successor is exactly the authorized successor (predecessor continuity). If safe automatic recovery cannot be proven → fail closed, require explicitly defined recovery procedure.

---

## 17. Recovery-reference lifecycle

| Property | Specification |
|---|---|
| Legacy reference invalidation | Any pre-existing `recovery_references` list treated as unauthorized unless it carries the new-format binding; legacy references issued before R7 are not honored for `reestablish_integrity_baseline` |
| Invalidation authenticated | Manifest signature covers entries; legacy references inside signed entries remain cryptographically valid but are **policy-invalidated** on load (treated as absent) |
| Re-enrollment changes recovery generation | Yes — re-enrollment invalidates legacy references; new generation starts empty |
| Old reference reuse | Rejected (invalidated) |
| Single-use semantics | Future references: single-use nonce, consumed (marked used, signed) on successful recovery |
| Database-specific | Yes — bound to `(dev, ino, path)` |
| Role-specific | Yes — bound to `role` |
| Sequence-specific | Yes — bound to expected predecessor sequence |
| Concurrent consumption | Lock serializes recovery; nonce single-use under lock |
| Missing high-water | Fail closed (`DatabaseIdentityError`) |
| Malformed high-water | Fail closed (`DatabaseIdentityError`) |
| Backward sequence | Rejected (`new_sequence = max(published, high_water) + 1`, never lower) |

---

## 18. High-water sequence model

| Property | Specification |
|---|---|
| Sequence ownership | Per database identity |
| Sequence scope | Per database + per role (identity entry) |
| Database identity binding | `dev:ino` + fingerprint + canonical path |
| Role binding | Entry `role` field |
| Manifest generation binding | Top-level `sequence` in signed payload |
| Recovery generation binding | If references introduced, bound to recovery generation |
| Increment rules | `new_sequence > high_water`; `new_sequence = high_water + 1` on advancement; `max(published, high_water) + 1` on recovery |
| Duplicate prevention | Equality or regression → `DatabaseIdentityError` |
| Rollback detection | Monotonic enforcement on every read and write |
| Recovery behavior | Fail closed on missing/malformed high-water; never reset to 0 |

**Monotonicity across restart and concurrency:** Sequence stored in signed state file under `integrity:<dev>:<ino>` key; read-modify-write under per-database lock; `flock` serializes cross-process access; strict `>` comparison prevents duplicates.

---

## 19. Enrollment protocol (F-06)

| Scenario | Behavior |
|---|---|
| First-time enrollment | Two-phase intent → DB txn → baseline → manifest → mark complete |
| Interrupted enrollment | Intent remains pending; startup reconciliation completes or rolls back |
| Retry | Idempotent; must not report success while baseline missing |
| Concurrent enrollment | Per-database lock serializes |
| Re-enrollment | Idempotent; no relabel; legacy references invalidated |
| Existing manifest | Entry present → validate, never overwrite |
| Missing database | Fail closed |
| Existing database with malformed state | Fail closed |
| Existing key with invalid permissions | Fail closed |
| Manifest present but incomplete | Reconcile or roll back |
| Partial enrollment cleanup | Startup reconciliation removes partial state |
| Success guarantee | Successful return ⇒ every required persistent artifact valid and mutually consistent |

---

## 20. Concurrency model (F-04, F-07)

| Scenario | Lock ownership | Ordering | Conflict behavior | Retry | Sequence behavior | Manifest consistency | Journal consistency |
|---|---|---|---|---|---|---|---|
| Two threads, one process | Same lock (fd) | Serialized | Second waits | Backoff | Monotonic | Consistent | Consistent |
| Two processes | Different fds, same lock file | Serialized by kernel | Second waits/backoff | Bounded retry | Monotonic | Consistent | Consistent |
| Two different roles | Same database lock | Serialized | Contention | Backoff | Monotonic per entry | Consistent | Consistent |
| Two databases, shared manifest | Different locks | Independent per DB | Manifest write re-read under lock | Backoff | Independent per DB | Per-entry consistent | Per-intent consistent |
| Mutation + recovery | Same lock | Serialized | Recovery waits | Backoff | Monotonic | Consistent | Consistent |
| Mutation + enrollment | Same lock | Serialized | Enrollment waits | Backoff | Monotonic | Consistent | Consistent |
| Mutation + re-enrollment | Same lock | Serialized | Re-enroll waits | Backoff | Monotonic | Consistent | Consistent |
| Mutation + key rotation | N/A (key read-only) | N/A | No contention | N/A | N/A | Consistent | Consistent |

**No authenticated manifest entry lost:** All writes under lock; manifest re-read under lock before write; `_atomic_write_json` atomic replacement.
**No duplicate sequence values:** Strict `new_sequence > high_water` under lock; sequence incremented once per publication.
**Serialization boundary explicit:** Per-database `fcntl.flock(LOCK_EX)` held across verify→mutate→commit→publish.

---

## 21. SQLite error-handling model (F-08)

| Property | Specification |
|---|---|
| Busy timeout | Explicit `timeout=` (e.g., 30s) + `PRAGMA busy_timeout` on every connection (`ApexDB.__enter__` :144, `get_connection` :833) |
| Connection timeout | Same as busy timeout |
| Lock retry policy | Bounded retry with exponential backoff for transient contention |
| Retry limits | Defined at implementation (bounded, not infinite) |
| Retry delay | Exponential backoff, bounded by total timeout |
| Transaction rollback behavior | `ApexDB.__exit__` rolls back on exception; commit on success |
| Error translation | `sqlite3.OperationalError` containing "database is locked"/"busy" → `DatabaseIdentityError` |
| Exception boundaries | SQLite errors translated at the connection/DAV boundary; domain exceptions propagate |
| Logging requirements | Every `DatabaseIdentityError` logged with context; raw SQLite errors logged before translation |
| Recovery behavior | Transient errors retried; non-transient fail closed |

**Distinguished error classes:**
- `SQLITE_BUSY` → transient, retry with backoff
- `SQLITE_LOCKED` → transient, retry with backoff
- Database corruption → fail closed, no retry
- I/O error → fail closed, no retry
- Permission error → fail closed, no retry
- Disk full → fail closed, no retry
- Connection interruption → fail closed, no retry
- Transaction failure → rollback, fail closed

**Never retry an operation that may already have committed without first determining its actual transaction outcome.** Preserve original exception as `__cause__` where appropriate.

---

## 22. Database identity model (F-09)

| Property | Specification |
|---|---|
| Canonical path handling | `os.path.realpath(db_path)` before any key construction |
| Device number | `st.st_dev` from `os.stat()` |
| Inode number | `st.st_ino` from `os.stat()` |
| Symlink handling | `os.path.realpath` resolves; `_read_json_file` rejects symlinks via `O_NOFOLLOW` |
| Hard-link behavior | Shared inode → shared high-water state (intended) |
| Database replacement | New inode → dev:ino changes → identity mismatch → fail closed |
| Database rename | Canonical path changes; dev:ino unchanged → same identity |
| Database copy | New inode/path → not found → fail closed as unregistered |
| Database restoration | New inode or mismatched fingerprint → fail closed |
| Identity persistence | Fingerprint = `PRAGMA application_id`; dev:ino in manifest entry |
| Identity change detection | Fingerprint + dev:ino checked on every `validate_database_identity` |

**One canonical identity key:** `f"{dev}:{ino}"` via `_state_key(canonical_path, identity)`. Every reader and writer must use it consistently:
- `enroll_database()` (:491) must read `state.get(_state_key(canonical_path, identity), ...)` instead of `state.get(canonical_path, ...)`.
- `_check_rollback` must read the dev:ino key, never the path key.
- `_record_sequence` already writes the dev:ino key (:424).

**Identity consistency across artifacts:** Manifest, journal, lock, high-water entry, recovery reference, mutation authorization context all bound to the same `(dev, ino, path, fingerprint)` identity.

**Unexpected identity change:** `DatabaseIdentityError`, fail closed, preserve evidence.

---

## 23. Security invariants

| # | Invariant | Enforcing component | Relevant source functions | Positive test | Negative test | Failure response |
|---|---|---|---|---|---|---|
| 1 | Unauthorized DB mutations never become authenticated baselines | `_advance_integrity_baseline` + predecessor continuity | `content_integrity.py:461-528`, `db.py:876-903` | SQL tamper + advance API → `DatabaseIdentityError` | Same → baseline published | `DatabaseIdentityError`, baseline preserved |
| 2 | Every advancement verifies predecessor continuity | `_advance_integrity_baseline` | `content_integrity.py:461-528` | Authorized mutation → successor published | Stale/drifted state → rejected | `DatabaseIdentityError` |
| 3 | Every advancement causally tied to authorized mutation | Lock + `verify_integrity_baseline` | `content_integrity.py:308-372`, `db.py` | Lock held + predecessor verified → publish | No lock / no verify → fail closed | `DatabaseIdentityError` |
| 4 | Malformed authenticated state fails closed | Strict schema validation | `database_identity.py:398-418`, `content_integrity.py:173-196` | Valid int accepted | `''`/`'abc'`/`-5`/`True`/`1.5`/`[]`/`{}` → rejected | `DatabaseIdentityError` |
| 5 | Missing high-water never silently becomes zero | Fail-closed missing check | `content_integrity.py:173-196`, `:206-214` | Missing → `DatabaseIdentityError` | Missing → default to 0 | `DatabaseIdentityError` |
| 6 | Sequence numbers monotonic | Strict `>` comparison | `database_identity.py:421-432`, `content_integrity.py:440-458` | `new > high_water` accepted | `new <= high_water` rejected | `DatabaseIdentityError` |
| 7 | Recovery never authorizes arbitrary contents | Hash-proven recovery | `content_integrity.py:531-639` | Hash match → recovery | Hash mismatch → rejected | `DatabaseIdentityError` |
| 8 | Journal not an authorization bypass | Predecessor check at publication | `content_integrity.py:461-528` | Intent + hash match → republish | Intent alone → rejected | Fail closed |
| 9 | Cross-process mutation doesn't lose manifest updates | Per-database `flock` | `fcntl.flock(LOCK_EX)` | Two processes → both entries present | One entry lost | Lock serializes |
| 10 | Concurrent accepted mutations don't duplicate sequences | Strict monotonicity under lock | `:421-432`, `:440-458` | Two mutations → seq N, N+1 | Two mutations → same seq | `DatabaseIdentityError` |
| 11 | Database identity consistent across all artifacts | Unified `_state_key` / identity binding | `database_identity.py:386-396`, `:551-640` | Same dev:ino everywhere | Path key vs dev:ino mismatch | Fail closed |
| 12 | Legacy references don't survive invalidation | Policy invalidation on load | `database_identity.py:485-486`, `content_integrity.py:571-593` | Legacy ref → rejected | Legacy ref → accepted | `DatabaseIdentityError` |
| 13 | Enrollment success ⇒ complete state | Two-phase intent + reconciliation | `database_identity.py:434-522` | Complete enrollment → all artifacts valid | Partial → success | Fail on incomplete |
| 14 | Crash → recoverable or fail-closed | Intent journal + matrix | `content_integrity.py` journal | Crash at boundary → reconciled or blocked | Crash → unhealthy state | Fail closed / preserve evidence |
| 15 | Key loss/auth failure → no silent trust regeneration | Key custody fail-closed | `config.py:239-297` | Missing key → `RuntimeError` | Missing key → new key generated | `RuntimeError` |
| 16 | No internal function bypasses invariants | Predecessor backstop on all entry points | `content_integrity.py:461-528` | All APIs enforce | `_advance_integrity_baseline` skips check | Fix required |

---

## 24. Finding-to-code-to-test traceability matrix

| ID | Sev | Original description (exact) | Verified root cause | Affected file | Function | Current behavior | Required invariant | Remediation | Positive test | Negative test | Adversarial test | Concurrency test | Crash test | Acceptance criteria | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F-01 | High | Actual high-water values are not authenticated | `_state_payload()` signs constant | `database_identity.py:281-295` | `_state_payload`/`_verify_state_signature`/`_write_state` | Signature covers `{"version":1,"entries":{}}`; values unsigned | MAC signs actual per-DB values | Sign real payload; v2; refuse v1 | `test_tampered_high_water_state_rejected` extended to value tampering | Lower value → rejected | Whole-state restore accepted → must reject | N/A | Cross-process state race | State restored → verified rejected | Design addresses | OPEN |
| F-02 | High | Malformed high-water values bypass validation | Coercion `last=None` disables check | `database_identity.py:405-418`; `content_integrity.py:173-196` | `_check_rollback`/`_check_integrity_rollback` | `''`/`'abc'`/`-5`/`True`/`1.5`/`[]`/`{}` accepted | Strict non-boolean int >= 0; reject all malformed | Replace coercion with `DatabaseIdentityError` | 13 malformed values all rejected | One accepted | Malformed injected + advance attempted | N/A | N/A | 0 accepted of 13 | OPEN |
| F-03 | High | Legacy recovery references survive re-enrollment | Re-enrollment preserves refs | `database_identity.py:434-522` | `enroll_database` `:485-486` | Refs preserved verbatim | Legacy refs invalidated on load | Invalidate legacy refs; nonce + single-use | Every reference rejected (`test_recovery_requires_independent_authorization`) | One accepted | Legacy ref + tampered hash → recovery | Concurrent consumption | Sequence reset on recovery | No legacy ref honored | OPEN |
| F-04 | High | Missing cross-process synchronization | No `flock`/`fcntl` in `app/` | `database_identity.py:149-193` | `_atomic_write_json` | Atomic file, not atomic read-modify-write | Lock serializes all trust-state writes | `fcntl.flock(LOCK_EX)` per database | C2/C3 cross-process tests | Lost entry accepted | Two processes same manifest → lost update | C2/C3 `spawn` | N/A | 0 lost updates | OPEN |
| F-05 | High | Crash between DB commit and publication | Separate COMMIT → external publish | `db.py:529+`, `content_integrity.py:432-524` | Publication callers | Crash wedges system | Bounded window + intent reconciliation | Lock-bounded window + intent journal | Crash after commit before publication | Wedge accepted as healthy | Crash → auto-bless | N/A | Crash at each boundary | Recoverable or fail-closed | OPEN |
| F-06 | Medium | Enrollment is not atomic | Sequential writes, no intent | `database_identity.py:434-522` | `enroll_database` | Retry reports OK with missing baseline | Success ⇒ complete state | Two-phase intent + reconciliation | `init_db` fails on incomplete | `init_db` OK with missing baseline | Crash between steps → false success | Concurrent enrollment | Crash during enrollment | All artifacts valid on success | OPEN |
| F-07 | Medium | Concurrent authorized mutations lost | Publication window race | `db.py:529+`, `content_integrity.py:366` | Mutation callers | Writer B rejected (false positive) | Lock serializes verify→mutate→commit→publish | Per-database lock around critical section | C3: both trades recorded | One trade lost | Concurrent + stale manifest | C3 `spawn` | Crash during publication | 0/80 failures | OPEN |
| F-08 | Medium | SQLite lock errors escape raw | No `timeout=`; `OperationalError` escapes | `db.py:144`, `:833` | `ApexDB.__enter__`/`get_connection` | Raw `OperationalError` after 5s | Translate to `DatabaseIdentityError`; bounded retry | Add `timeout=`/`busy_timeout`; translate | `database is locked` → `DatabaseIdentityError` | Raw `OperationalError` accepted | Contention → wrong exception type | Concurrent connections | N/A | Domain exception only | OPEN |
| F-09 | Medium | Path-vs-inode sequence-key mismatch | Enroll reads path key; record writes dev:ino | `database_identity.py:489-494` vs `:421-432` | `enroll_database`/`_record_sequence` | Sequence always 1; rollback inert | Read same dev:ino key everywhere | Fix key construction; strict monotonicity | Sequence > 1 after re-enroll | Sequence stays 1 | Pre-seeded path key → seq jump | N/A | N/A | Monotonic per identity | OPEN |
| F-10 | Low | Manifest counters unauthenticated/unused | Top-level `sequence` not signed/read | Manifests (`json/manifest.py`) | Manifest load/write | Counter tampered to 99999 accepted | Sign top-level counter; verify on load | Sign `sequence` in payload | Tampered counter rejected | Counter tamper accepted | Counter rollback | N/A | N/A | 0 tamper accepted | OPEN |
| R701-01 | High | Alternate advancement-path bypass | `_advance_integrity_baseline` no predecessor check | `content_integrity.py:461-528` | `_advance_integrity_baseline` | Tamper + direct call blesses tampered hash | Predecessor continuity on every entry | Add predecessor check inside `_advance_integrity_baseline` | SQL tamper + `_advance_integrity_baseline` → rejected | Tamper → blessed | Forged/stale/wrong-db/wrong-role context | Concurrent advancement | Crash during advancement | 0 unauthorized advancements | OPEN |
| R701-02 | Medium | Missing high-water defaults to zero | `state.get(key,0) or 0` in `_record_integrity_sequence` | `content_integrity.py:206-214` | `_record_integrity_sequence` | Missing → 0; sequence rollback to 1 | Fail closed on missing; never default to 0 | Fail-closed missing high-water | Missing → `DatabaseIdentityError` | Missing → defaults to 0 | Missing + recovery → seq lowered | N/A | Recovery with missing HW | Never 0 default | OPEN |

**Status labels used:** `DESIGN ADDRESSES — OPEN` (design addresses the finding; not implemented; not independently verified). No finding uses `CLOSED` or `INDEPENDENTLY VERIFIED` because REV3 is read-only.

---

## 25. Complete test architecture

Tests are specified but **not written or modified** during this assignment (read-only restriction).

### 25.1 Manifest tests
Valid manifest; invalid HMAC; wrong key; wrong database; wrong role; wrong version; missing field; extra field; duplicate key; non-canonical encoding; malformed sequence; rollback; replay; truncated manifest; atomic replacement failure. Expected: all invalid → `DatabaseIdentityError`; valid → accepted.

### 25.2 Advancement tests
Valid authorized mutation; unauthorized direct SQL mutation; direct private advancement call (`_advance_integrity_baseline`); direct `_record_integrity()` call; forged context; replayed context; stale context; wrong database context; wrong role context; wrong predecessor; wrong successor; concurrent advancement. Expected: every unauthorized attempt fails; original baseline unchanged; tampered DB detectable.

### 25.3 Journal tests
Every state transition and crash point. Modified journal; removed journal; replayed journal; wrong database; wrong role; wrong predecessor; wrong successor; interrupted recovery; repeated recovery; multiple conflicting journals. Expected: per §15.2 state machine; fail closed on invalid.

### 25.4 Recovery-reference tests
Legacy reference invalidation; re-enrollment; single-use semantics; concurrent consumption; missing high-water; malformed high-water; backward sequence; wrong database; wrong role; replay. Expected: legacy rejected; new nonce single-use; backward sequence rejected.

### 25.5 Concurrency tests
Real separate processes (`multiprocessing.spawn`), not only threads. Deterministic synchronization for reproducible races. Multiple databases sharing the same manifest. Tests must not accidentally serialize through fixtures or single process. C2 (cross-process enrollment), C3 (concurrent authorized mutations), lock-holder-killed, waiting-process-killed, lock-timeout, lock-file-replacement, database-replacement-while-lock-held, concurrent enrollment, concurrent recovery.

### 25.6 Crash-consistency tests
Process termination at controlled persistence boundaries (per §16 matrix, all 20 points). Distinguish Python exception / process termination / abrupt OS termination / filesystem persistence limitations. Do not claim power-loss durability unless tested/documented.

### 25.7 Mutation testing
Security mutations to detect: remove predecessor validation; bypass authorization validation; accept missing high-water; accept malformed high-water; remove lock acquisition; remove journal authentication; skip journal state-transition validation; permit recovery-reference reuse; skip database identity verification; permit sequence rollback. Each mutation must be killed by the corresponding negative/adversarial test. Surviving mutations = security gap.

---

## 26. Dependency-aware implementation sequence

| Phase | Dependencies | Source files | Objective | Required tests | Security invariants | Evidence artifacts | Review checkpoint | Exit criteria | Blocking |
|---|---|---|---|---|---|---|---|---|---|
| A Security primitives | None | `database_identity.py`, `content_integrity.py` | Canonical manifest, auth, key custody, strict validation | Manifest tests §25.1, malformed matrix | 2, 4, 5 | Signed state/manifest samples | Independent review of manifest format | All manifest tests green | F-01/F-02 unimplemented |
| B Identity & locks | A | `database_identity.py`, new lock module | Identity consistency, lock lifecycle, ordering | Identity tests §25.x, concurrency C2 | 6, 9, 11 | Lock file samples | Lock design review | Lock serializes cross-process | F-04/F-09 unimplemented |
| C Authorized mutation | A, B | `content_integrity.py`, `db.py` | Predecessor continuity, mutation auth, advancement API | Advancement tests §25.2, R701-01 adversarial | 1, 3, 16 | Tamper+advance traces | Bypass reproduction | 0 unauthorized advancements | R701-01 unimplemented |
| D Journal & recovery | A, B, C | New journal module | Authenticated intent, state machine, recovery | Journal tests §25.3, crash tests §25.6 | 7, 8, 14 | Crash matrix evidence | Recovery replay review | All crash states handled | F-05 unimplemented |
| E Recovery refs & high-water | A, D | `content_integrity.py` | Legacy invalidation, monotonicity, strict recovery | Recovery-ref tests §25.4 | 5, 12 | Recovery traces | F-03 chain review | No legacy ref honored | F-03 unimplemented |
| F Enrollment & SQLite | B, D | `database_identity.py`, `db.py` | Atomic enrollment, error handling, safe retry | Enrollment tests §25.x, F-08 error tests | 13, 9 | Enrollment crash traces | Enrollment review | Success ⇒ complete | F-06/F-08 unimplemented |
| G Integrated validation | A–F | All + tests | Full matrix, mutation tests, cross-process, crash | All §25 tests, mutation testing §25.7 | All | Full test report | Independent adversarial review | All green; mutations killed | None |
| H Independent review | G | N/A | Reproduce all critical attacks | N/A | All | Review report | N/A | Reviewer sign-off | None |

**Shared files / merge-conflict risk:** `app/database_identity.py` (touched by F-01, F-02, F-09, F-10, F-04, F-03) — highest conflict risk; serialize changes here. `app/content_integrity.py` (R701-01, R701-02, F-02). `app/db.py` (F-05, F-07, F-08).

**No phase is authorized to start as part of this assignment.** REV3 is read-only.

---

## 27. Explicit design decision register

| Decision | Required outcome | Status |
|---|---|---|
| Lock granularity | Per-database `fcntl.flock(LOCK_EX)` at `~/.config/apex-1m/<db-stem>.lock`; rationale: preserves shared manifest, bounds blast radius, single-host SHADOW_SIM | RESOLVED |
| Manifest canonicalization | UTF-8 JSON, `sort_keys=True`, `(",",":")`, `allow_nan=False`, trailing newline, duplicate-key rejection, unknown-version refusal | RESOLVED |
| HMAC | HMAC-SHA256; canonical JSON bytes; domain separation via version + scope; covers all security fields | RESOLVED |
| Key custody | Existing `app.config` custody; 32-byte key at `~/.config/apex-1m/audit_hmac.key`; mode 0600; fail-closed on missing/malformed; no silent regeneration | RESOLVED |
| Mutation authorization | Strategy C: predecessor-continuity backstop (primary) + lock as authorization context (defense in depth); explicit token optional | RESOLVED |
| Predecessor continuity | Mandatory inside `_advance_integrity_baseline` (`current == predecessor.canonical_hash`) before advancing; identical to `publish_integrity_baseline` line 434 | RESOLVED |
| Journal state machine | ABSENT → INTENT_PREPARED → DATABASE_COMMITTED → MANIFEST_PUBLISHED → FINALIZED; INVALID/DISCARDED; no ambiguous transitions | RESOLVED |
| Recovery authorization | HMAC proves authorized creator; hash-proven recovery proves committed state matches intent; else fail closed | RESOLVED |
| Legacy references | Invalidated on load; treated as unauthorized unless new-format binding; no operator-approval invented | RESOLVED |
| Missing high-water | Fail closed (`DatabaseIdentityError`); never default to 0 | RESOLVED |
| Enrollment atomicity | Two-phase intent; startup reconciliation; success ⇒ complete consistent state | RESOLVED |
| SQLite retries | Explicit `timeout=`/`busy_timeout`; translate locked/busy to `DatabaseIdentityError`; bounded retry; no retry after possible commit | RESOLVED |
| Database identity | Canonical `dev:ino` + fingerprint + `realpath`; one key namespace everywhere; replacement detected → fail closed | RESOLVED |
| Platform support | POSIX only (`fcntl.flock`); macOS/Linux target; no cross-platform implied | RESOLVED |
| CI environment | Python 3.12 per CI; `requirements-ci.txt` pins `pytest==8.4.2`; environment default pytest 9.2.0; run from worktree root `APEX-1M-Foundation-Remediated-v0.3.0/`; `.github/workflows/offline-quality.yml` | RESOLVED (environment facts) |
| Missing evidence | `B18_R7_ADDITIONAL_CODE_PATH_INVESTIGATION.md` and `R7_01_REMEDIATION_REPORT.md` absent; not reconstructed; claims secondary/unverified | RESOLVED (dispositioned) |
| Mutation-authorization token | Explicit token/context left as implementation decision (defense in depth only; backstop alone sufficient) | RESOLVED WITH DOCUMENTED LIMITATION |
| Lock granularity alternative (global lock) | Rejected; per-database selected | RESOLVED |
| Option B (DB-backed staging) | Rejected — violates baseline-outside-DB boundary | RESOLVED |
| Option A journal-as-authorization | Rejected — journal does not close bypass without predecessor continuity | RESOLVED |

---

## 28. Operational assumptions

- Single-host SHADOW_SIM deployment; multi-process is the only mode where F-04/F-07 defects are reachable.
- Local POSIX filesystem with `fcntl.flock` advisory locks and atomic `os.replace()` + directory `fsync` (macOS APFS/HFS+ satisfied).
- HMAC key available at `~/.config/apex-1m/audit_hmac.key`; key custody per `app.config`.
- No operator-approval mechanism exists and none is invented by REV3.
- Recovery is offline/manual; `reestablish_integrity_baseline` fails closed for every reference.
- G1 remains BLOCKED; Phase 2.3 NOT AUTHORIZED; no broker/MT5/XM connection; no live execution; no VPS modification.
- PR #1 and PR #3 remain open, draft, unmerged.
- B-18 remains BLOCKED pending B-17.

---

## 29. Implementation acceptance criteria

1. Every baseline-advancement entry point enforces predecessor continuity (`current == predecessor.canonical_hash`).
2. `_state_payload()` signs actual per-database high-water values, not a constant; v2 format; v1 refused.
3. All malformed high-water values (`''`/`'abc'`/`-5`/`True`/`1.5`/`[]`/`{}`/null) → `DatabaseIdentityError`; never default to 0.
4. Missing high-water on advancement/recovery path → `DatabaseIdentityError`.
5. Strict sequence monotonicity (`new > high_water`); equality/regression → `DatabaseIdentityError`.
6. Top-level manifest `sequence` signed and verified on load.
7. `enroll_database()` reads `_state_key()` dev:ino key, not path key.
8. Per-database `fcntl.flock(LOCK_EX)` serializes all trust-state read-modify-write.
9. `sqlite3.connect()` has explicit `timeout=`/`PRAGMA busy_timeout`; `OperationalError` locked/busy → `DatabaseIdentityError`.
10. Enrollment success ⇒ all persistent artifacts valid and mutually consistent; retry never falsely succeeds.
11. Crash at every §16 boundary → recoverable via intent journal or fail-closed; no automatic blessing.
12. Recovery never blesses arbitrary DB contents; hash-proven.
13. All §25 tests green (regression, adversarial, concurrency via `spawn`, crash, mutation).
14. CI-equivalent run from worktree root with `requirements-ci.txt` (`pytest==8.4.2`) green; ≥20 consecutive clean runs of concurrency tests.
15. Independent reviewer reproduces R701-01 bypass on old commit and demonstrates failure on remediated commit; independently attempts all F-01–F-10 attacks.

---

## 30. Independent-review requirements

The independent reviewer must receive:
- Exact implementation commit and parent commit.
- Source diff.
- Finding matrix (§24).
- Test reports (regression, adversarial, concurrency, crash injection).
- Crash-injection evidence.
- Concurrency evidence (real separate processes).
- Static audit results (`tools/static_audit.py`).

The reviewer must:
- Reproduce the original R7-01 bypass (`_advance_integrity_baseline`/`_record_integrity` tamper→bless) against the old commit (`d4a40d7`) and demonstrate it fails against the remediated commit.
- Independently attempt all original F-01–F-10 attacks.
- Confirm a passing test suite alone is not sufficient.

---

## 31. Final readiness verdict

### READY WITH CONDITIONS

The architecture (Option C, fully specified) is technically sound and closes the R701-01 bypass, preserves the baseline-outside-DB boundary, and addresses all F-01–F-10 plus R701-01/R701-02 at the design level. However, implementation has **not** started; no source code has been modified; all 12 findings remain OPEN; and implementation-critical conditions remain unresolved.

**Blocking conditions (implementation must remain blocked until every one is closed):**

| # | Condition | Owner / role | Required evidence | Acceptance criterion |
|---|---|---|---|---|
| 1 | Implement predecessor-continuity backstop in `_advance_integrity_baseline` (closes R701-01) | Implementation engineer | Tamper+advance adversarial test | 0 unauthorized advancements across all entry points |
| 2 | Implement F-01: sign actual high-water payload; v2; refuse v1 | Implementation engineer | Tampered-value rejection test | Value tamper → `DatabaseIdentityError`; v1 refused |
| 3 | Implement F-02: strict malformed-value validation; never default to 0 | Implementation engineer | 13-value malformed matrix | 0 accepted of 13 |
| 4 | Implement F-09: fix path→dev:ino key mismatch; strict monotonicity | Implementation engineer | Sequence > 1 after re-enrollment | Monotonic per identity |
| 5 | Implement F-10: sign top-level manifest sequence; verify on load | Implementation engineer | Counter tamper rejection | 0 tamper accepted |
| 6 | Implement F-04: per-database `fcntl.flock(LOCK_EX)` around trust-state writes | Implementation engineer | C2/C3 cross-process tests via `spawn` | 0 lost updates; 0 duplicate sequences |
| 7 | Implement F-05/F-07: lock-bounded commit→publish + intent journal recovery | Implementation engineer | Crash matrix (all 20 points) | Recoverable or fail-closed at every boundary |
| 8 | Implement F-06: two-phase enrollment + startup reconciliation | Implementation engineer | Partial-enrollment detection | Success ⇒ complete state |
| 9 | Implement F-08: `timeout=`/`busy_timeout`; translate `OperationalError` | Implementation engineer | Locked → `DatabaseIdentityError` | Domain exception only |
| 10 | Implement R701-02: fail-closed missing high-water on advancement/recovery | Implementation engineer | Missing → `DatabaseIdentityError` | Never defaults to 0 |
| 11 | Run CI-equivalent tests from worktree root with `requirements-ci.txt` (`pytest==8.4.2`) | QA / implementation | Full suite report | ≥20 consecutive clean concurrency runs |
| 12 | Independent reviewer reproduces R701-01 bypass on old commit; demonstrates failure on remediated; independently attempts all F-01–F-10 attacks | Independent reviewer | Review report | Reviewer sign-off |

Until conditions 1–12 are closed, the verdict remains **NOT READY FOR IMPLEMENTATION**. REV3 documents the design that, once conditions are closed, supports implementation. This is not READY FOR IMPLEMENTATION merely because the document is detailed; the standard is security completeness.

---

## 32. Restrictions confirmation

- No source code changed. ✓ Confirmed.
- No tests changed. ✓ Confirmed.
- No implementation occurred. ✓ Confirmed.
- No Git commit, push, merge, rebase, reset, or force-push occurred. ✓ Confirmed.
- No deployment occurred. ✓ Confirmed.
- No broker/MT5/XM connection occurred. ✓ Confirmed.
- SHADOW_SIM remains unchanged. ✓ Confirmed.
- G1 remains BLOCKED. ✓ Confirmed.
- Phase 2.3 remains NOT AUTHORIZED. ✓ Confirmed.
- B-18 remains BLOCKED until its required security gates are satisfied. ✓ Confirmed.
- The only new artifact is `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV3.md`. ✓ Confirmed.

---

## 33. Next authorized step

The next safe action is to **begin implementation of Phase A (security primitives)** — specifically the predecessor-continuity backstop in `_advance_integrity_baseline` (R701-01) and the authenticated high-water state (F-01/F-02) — subject to the independent-review gate in §30 and the user's explicit authorization to proceed. This assignment itself is read-only and ends here.

---

### Appendix A — SHA-256 of the completed REV3 artifact

To be computed after `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV3.md` is written to disk.

| Document | Path | SHA-256 |
|---|---|---|
| REV3 artifact | `B18_R7_INTEGRATED_REMEDIATION_PLAN_REV3.md` | *(computed on write)* |
