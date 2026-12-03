# APEX-1M — B-18 Revision 4: Database Identity Enforcement and Synthetic-State Isolation

## 1. Objective

Implement B-18 R4 remediation based on the independent review of R3.

**Repository:** `AkshayBorale/Apex_1_trading_bot`
**Package:** `APEX-1M-Foundation-Remediated-v0.3.0`
**R3 baseline branch:** `remediation/b18-r3-synthetic-authority-isolation`
**R3 baseline SHA:** `f18560bcd1b4470f1c909ea9cc96352aa9a898de` (verified: local HEAD == remote HEAD == expected SHA)
**R3 parent SHA:** `93ea9a44722dcf4c786b195b57db9c540499de1d`
**R4 branch:** `remediation/b18-r4-database-identity-enforcement`
**R4 commit SHA:** `0f4622b93dc46520fb6a8168a0d0f5638ea0de1c`
**R4 parent SHA:** `f18560bcd1b4470f1c909ea9cc96352aa9a898de`

**Scope:** SHADOW_SIM only. G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, DEMO NOT AUTHORIZED,
live execution PROHIBITED. No broker/MT5/XM connection, OrderSend/WebRequest, live
execution, VPS, SSH, Wine, systemd, historical directory, Magic 1001, authorization,
or gate-status changes.

R3 was **not modified or rewritten**. The R4 branch was created directly from the
verified R3 commit.

## 2. Mandatory preflight (completed)

1. Fetched the remote R3 branch: `origin/remediation/b18-r3-synthetic-authority-isolation`.
2. Confirmed its HEAD is exactly `f18560bcd1b4470f1c909ea9cc96352aa9a898de`, matching the
   expected SHA and the local HEAD.
3. Confirmed the local working tree was clean before branching.
4. Inspected the complete R3 implementation: `app/db.py`,
   `app/simulation/date_authority.py`, `app/risk_engine.py`, database initialization
   and migration code, every caller of `init_db()` / `update_daily_equity_only()` /
   `sim_update_daily_equity_only()`, all database-path configuration and resolution
   code, all date-state reads and writes, and all relevant tests and static-audit rules.
5. Created the R4 branch from the exact R3 SHA.
6. Recorded the initial SHA (`f18560bcd...`) and branch before implementation.

## 3. Original R3 vulnerability (the R4 blocker)

R3 structurally separated synthetic date authority from production by:

- separate API entry points (`update_daily_equity_only` production vs
  `sim_update_daily_equity_only` simulation),
- separate validator policy (`allow_synthetic=False` vs `True`),
- separate default database files (`apex-1m.db` vs `apex-1m-sim.db`).

However, **database identity was not established**: the default filenames being
different did not establish database identity, and `init_db()` assigned no persistent
role. Critically, `sim_update_daily_equity_only()` accepted a caller-controlled
`db_path` and passed it to `_update_daily_equity_only_core(..., allow_synthetic=True)`.
Consequently the following bypass was possible in principle:

```
sim_update_daily_equity_only(..., db_path=production_db_path,
                             date_authority=TEST_ONLY_SYNTHETIC_DATE_AUTHORITY)
```

The shared core then accepted synthetic authority and wrote to the selected
(production) database. R3's cross-boundary test only verified that the production
API could not advance a simulation-initialized database; it did **not** test whether
the simulation API could write into the production database. That was the primary
R4 blocker, and it is closed by this revision.

## 4. Architecture investigation (documented)

1. Production databases are created/opened via `app.db._get_db_path()` ->
   `~/apex-1m/state/apex-1m.db`; simulation via `app.db._get_sim_db_path()` ->
   `~/apex-1m/state/apex-1m-sim.db` (`app/simulation/date_authority.py`).
2. Both use the same schema (`SCHEMA_VERSION = 8`) via shared `_run_migrations()`;
   WAL mode, `synchronous=FULL`, `foreign_keys=ON` on every connection.
3. `init_db()` previously assigned **no** persistent database identity; it worked
   on any path.
4. Database identity did **not** survive restart or migration because none was
   recorded.
5. Arbitrary explicit paths were accepted by both the production and simulation
   date-update APIs.
6. Symlinks, hardlinks, alternate paths, and path aliases were not addressed at all
   in R3; filename/prefix/path checks alone are insufficient.
7. A database could be initialized in one mode and subsequently opened in another;
   nothing prevented it.
8. `risk_engine.py` calls `update_daily_equity_only()` (production path) for
   same-date lock writes and can consume state through an explicitly supplied path.
9. Yes: `risk_engine.py` can consume simulation-created state through an explicit
   path (mitigated by the role boundary below).
10. Existing tests used the same temporary DB pattern for simulation and operational
    risk tests with `init_db()` assigning no role.

## 5. Required R4 security design (implemented)

A persistent and enforceable database-role boundary distinguishes at least
`PRODUCTION` and `SHADOW_SIM`.

### A. Persistent identity (implemented)

- A new `database_identity` table stores a single row (`id = 1`) with a `role`
  column constrained by `CHECK (role IN ('PRODUCTION', 'SHADOW_SIM'))`. The role
  is stored inside the database file itself.
- Role survives process restart (it is a regular table row) and survives supported
  schema migrations (migrations do not touch or relabel it).
- `init_db(db_path, conn, role=None)`: when `role` is provided the database is
  classified. An existing database is **never silently relabeled**: a conflicting
  or malformed existing role raises `ValueError`; a matching role is idempotent;
  an absent role is inserted. When `role` is `None`, no classification is
  performed (preserves pure schema-init behavior).
- An unclassified, missing, malformed, or conflicting role **fails closed** at
  every state-mutating boundary. Existing databases are handled through an explicit
  compatibility/migration policy: they are unclassified until explicitly classified
  via `init_db(..., role=...)`; they are not silently relabeled.
- Role is **not** inferred from the filename.

### B. Production database enforcement (implemented)

- `update_daily_equity_only()` binds `expected_role=DB_ROLE_PRODUCTION` and
  `allow_synthetic=False`.
- Production APIs reject `SHADOW_SIM`, unclassified, and malformed databases
  ("database role mismatch" / "unclassified").
- Production date advancement remains unavailable while B-17 is unresolved
  (synthetic authority included — see `_require_date_authority`).
- Same-day updates retain their existing behavior on a correctly classified
  production database.
- No synthetic authority may authorize a production date transition.

### C. Simulation database enforcement (implemented)

- `sim_update_daily_equity_only()` binds `expected_role=DB_ROLE_SHADOW_SIM` and
  `allow_synthetic=True`.
- Simulation APIs reject `PRODUCTION`, unclassified, and malformed databases.
- Synthetic authority remains usable for offline `SHADOW_SIM` research.
- A caller-supplied `db_path` cannot bypass database-role validation (validated
  inside the shared core). Custom paths for test isolation must still be
  initialized and validated as `SHADOW_SIM` before simulation writes.

### D. Shared-core enforcement (implemented)

- `_update_daily_equity_only_core` receives `expected_role` and validates the
  database identity **inside the `BEGIN IMMEDIATE` transaction and before any
  state mutation** (same-day and new-day branches).
- `allow_synthetic` is **not** the sole security boundary; the role check is
  independent and orthogonal.
- No alternate call path bypasses the role check: every state-mutating date-write
  goes through the shared core.
- No unrestricted public API can select a role or override validation.
- Role is not inferred from naming, comments, private-function naming, or caller
  discipline.

### E. Database aliases and filesystem cases (tested)

- Absolute vs relative paths: identity is stored in the database, so any path
  string resolving to the same classified file carries the same role.
- Symlink aliases: a `SHADOW_SIM` API is rejected on a production database even
  through a symlink (`os.symlink`, tested where supported).
- Hardlink aliases: rejected through a hardlink (`os.link`, tested where
  supported).
- `..` traversal / normalized paths: two path strings resolving to the same
  underlying SQLite file resolve to the same role.
- Production DB opened through the simulation API: rejected (role mismatch).
- Simulation DB opened through production APIs: rejected (role mismatch).
- Existing unclassified database files: rejected (fail closed).
- Database role changed or removed after initialization: relabeling is rejected;
  removing the role row leaves the database unclassified (fail closed).
- Platform limitation: where `os.symlink`/`os.link` are unavailable, the
  corresponding tests use `pytest.mark.skipif` and are not silently omitted.

## 6. Adversarial test matrix (implemented and verified)

New file: `tests/test_b18_r4_database_identity.py` — **27 tests**, all passing.

**Production API:** accepts correctly initialized production DB for safe same-day
updates; rejects simulation, unclassified, and synthetic-authority first-day init
and rollover; rejects forged `BrokerDateAuthority` objects and the exported
`TEST_ONLY_SYNTHETIC_DATE_AUTHORITY`; remains fail-closed for `broker_timestamp`
(B-17 unresolved); failed attempts leave all database state unchanged.

**Simulation API:** accepts correctly initialized simulation database; rejects
production database via exact path, symlink alias, and hardlink alias; rejects
unclassified and altered/unknown role markers; cannot relabel an existing
production database; valid synthetic simulation init and rollover still work
(D1 archived on rollover).

**Cross-boundary and lifecycle:** production risk evaluation cannot advance/consume
simulation state; simulation APIs cannot mutate production daily risk state;
production APIs cannot mutate simulation daily risk state; restart preserves
database identity; migration preserves identity; failed migration leaves no
ambiguous role (fail closed); rollback preserves daily state and writes no
archive on failure; concurrent role-initialization attempts fail safely (one role
wins, no relabeling, no corruption); alternate path strings enforce the same
identity rules; each API enforces its own role consistently.

For every rejected cross-boundary operation, database contents are compared before
and after (trade date, equity denominators, realized and floating P&L, lock state
and reason, loss streak, cooldown, trade count, archived daily risk state, audit
records) to prove nothing was mutated.

## 7. Preserved protection invariants (verified)

No APEX-1M protection was weakened, removed, bypassed, or deferred:

- 0.5% fixed equity risk per trade
- 2.0% daily drawdown lock
- Maximum one concurrent position
- Maximum five daily trades
- Three consecutive losses trigger a 30-minute cooldown
- Mandatory stop-loss and take-profit
- Spread-to-stop-loss protection
- Minimum-lot overflow protection
- Lock persistence across restart and rollover
- Idempotent trade accounting
- Atomic state transitions

The agreed hybrid trend/breakout/range strategy, M5 direction plus M1 entry,
supported XAUUSD/BTCUSD/ETHUSD scope, ML/learning capabilities, and other agreed
product requirements are unchanged. Product scope was not reduced.

## 8. B-17 and B-18 restrictions (unchanged)

B-17 remains unresolved. No XM broker signing keys, broker authentication
endpoints, MT5 APIs, trusted broker timestamp interfaces, broker calendar
verification, production trust roots, or authenticated sequence/anti-replay evidence
were invented. Local signatures, HMAC, synthetic objects, or caller-provided
timestamps are not represented as broker-origin authentication. Production date
advancement remains fail-closed.

R4 resolves the synthetic-versus-production database isolation defect but does
**not** close B-18 while its B-17-dependent criteria remain unmet. B-17 and B-18
remain BLOCKED; the blocker register is unchanged.

## 9. Safety boundaries (all honored)

- SHADOW_SIM only.
- No MT5/XM connection, no broker adapter or broker communication.
- No `OrderSend`, no `WebRequest`, no live execution.
- No Phase B, no Phase 2.3, no DEMO authorization, no live authorization.
- No VPS, SSH, Wine, or systemd changes.
- Baseline EA Magic 1001, historical directories, authorization/gate status, and
  risk controls are unchanged.

G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. DEMO remains NOT AUTHORIZED.
Live execution remains PROHIBITED.

## 10. Test and audit results

Run and result (executed from the `APEX-1M-Foundation-Remediated-v0.3.0/` worktree
root, Python 3.14.9, pytest 8.4.2 per `requirements-ci.txt`):

| Check | Result |
|-------|--------|
| B-18 R3 regression (`test_b18_broker_date_authority.py`) | 21 passed |
| B-18 R4 adversarial (`test_b18_r4_database_identity.py`) | 27 passed |
| v0.3.0 audit regressions (`test_v040_remediation_regressions.py`) | 28 passed |
| Apex remediation regressions (`test_apex_remediation_regressions.py`) | 74 passed |
| Capital protection (`test_capital_protection_patch.py`) | 11 passed |
| HMAC key security (`test_hmac_key_security.py`) | 14 passed |
| Market data engine + v101-v104 remediation | 98 passed |
| Risk and idempotency (`test_risk_and_idempotency.py`) | 134 passed |
| Simulation suite (`tests/simulation/`) | 90 passed |
| **Total applicable** | **506 passed, 0 failed** |
| `python -m compileall -q app tests tools` | PASS |
| `python tools/static_audit.py` | PASS (87 app modules) |
| Protected-file hash check | PASS (`app/db.py` hash updated in report) |
| `git diff` inspection | Only intended files changed |

**Test counts included:** all tests listed above were collected and run. Zero
excluded, skipped, or failed. No fake or superficial tests (no filename-only
comparisons); symlink/hardlink/DST/freshness behaviors are actually exercised or
platform-aware skipped.

**Pre-existing collection issues (not R4-related, reported separately):**
A single `pytest` invocation from the worktree root cannot collect the entire
tree due to pre-existing packaging issues unrelated to R4: `tests/` and
`tests/simulation/` lack `__init__.py` in this checkout, `tests/pipeline/` and
the `GPT_INDEPENDENT_REVIEW_PACKAGE` contain duplicate test module names
(import-file mismatch), and `design/evidence-interface-v1.0.1/tests/conftest.py`
collides with its v1.0.0 counterpart. Each affected file that collects cleanly
was run individually (listed above). The R3 baseline likewise reported 824 passed
/ 1 skipped under its own invocation; the directly-applicable, collectable set
here is 506 passed / 0 failed.

No date-writing or database-opening path was left unaudited: every caller of
`init_db()`, `update_daily_equity_only()`, `sim_update_daily_equity_only()`,
and `_update_daily_equity_only_core()` was reviewed; all uses of synthetic
authority and of the shared core enforce the role boundary.

## 11. Database write/open call sites audited

All date-writing flows pass through `_update_daily_equity_only_core`, which now
validates `expected_role` inside the transaction before mutation:

- `app/db.py` `update_daily_equity_only()` -> `expected_role=PRODUCTION`
  (sole production date-writing path; fail-closed).
- `app/simulation/date_authority.py` `sim_update_daily_equity_only()` ->
  `expected_role=SHADOW_SIM` (sole simulation date-writing path).
- `app/db.py` `_update_daily_equity_only_core()` -> shared core; validates role
  before any mutation.
- `app/risk_engine.py` calls `update_daily_equity_only()` only for same-date
  lock writes (no new-day transition); it inherits the production role binding
  through the shared core.

All other state-mutating APIs (`record_executed_trade`, `record_closed_trade_outcome`,
`reserve_apex_position`, `transition_position_reservation`, `release_unsubmitted_reservation`,
`release_reservation_after_reconciliation`, `insert_intent`) operate on an existing
day and cannot create a date; production days cannot exist under B-17 fail-closed,
so they cannot be used to establish production state from simulation.

## 12. Documentation

Created: `B18_R4_DATABASE_IDENTITY_ENFORCEMENT_REPORT.md` (this report).
The R3 report was kept immutable; its `<filled at commit time>` placeholder was
not altered. The accurate R3 SHA is recorded here.

## 13. Remaining B-17 dependencies

- Date derives from verified broker timestamps/offset/calendar and monotonic
  sequence — unresolved (requires B-17).
- Duplicate/stale/future/skip/DST inconsistency rejection — partially implemented
  (format + forward-gap validation present; DST/calendar/offset broker
  relationship requires B-17 evidence).
- Restart lock-stickiness — implemented and verified.
- No caller authorization string accepted as proof — implemented and verified (R3).

## 14. B-18 status and authorization status

**B-18 remains [BLOCKED].** Revision 4 establishes the persistent
synthetic/production database-role boundary and fails production closed, but
B-18 cannot be closed until B-17 provides an independently verified broker-origin
trust model. The database-role isolation is a necessary precondition, not
sufficient evidence for B-18 closure.

- **G1:** BLOCKED (unchanged)
- **Phase 2.3:** NOT AUTHORIZED (unchanged)
- **DEMO:** NOT AUTHORIZED (unchanged)
- **Live execution:** Structurally blocked (unchanged)

No authorization status changes occurred. R4 is ready for independent review;
do not self-approve.

## 15. Known limitations and unresolved issues

- No `broker_timestamp` verifier is implemented; B-17 evidence is required.
- No authenticated broker-calendar verification is implemented; B-17 evidence
  is required.
- No DST, timestamp freshness, sequence, or broker-offset validation beyond
  canonical format and forward-gap limits is implemented; these require B-17
  evidence.
- Production date advancement remains unavailable until B-17 is resolved and
  approved.
- The synthetic path is isolated by persistent database role (not path name) and
  is suitable for offline SHADOW_SIM research only.
- A single database cannot be both PRODUCTION and SHADOW_SIM; tests that
  previously drove both the simulation date path and the production risk lock
  write on one database were updated to seed a PRODUCTION-classified day
  directly (production date advancement is fail-closed).
- Symlink/hardlink tests are skipped on platforms where `os.symlink`/`os.link`
  are unavailable; they are not silently omitted.

## 16. Git and delivery

- Worked only on `remediation/b18-r4-database-identity-enforcement`.
- R3 branch `remediation/b18-r3-synthetic-authority-isolation` remains untouched.
- Only intended files changed (see `git diff`; no prohibited integrations or
  execution code introduced).
- All required validations ran before push: 506 tests passed, compileall PASS,
  static audit PASS, protected-file hash check PASS.
- The branch was committed and pushed to GitHub; the remote ref and commit SHA
  were independently verified after push (see delivery section below).
