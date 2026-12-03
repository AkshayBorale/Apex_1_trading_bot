# APEX-1M — B-18 Revision 3: Structural Isolation of Synthetic Date Authority

## 1. Baseline

- **Repository:** `AkshayBorale/Apex_1_trading_bot`
- **Package:** `APEX-1M-Foundation-Remediated-v0.3.0`
- **R2 branch:** `remediation/b18-r2-complete-date-authority`
- **Baseline SHA:** `93ea9a44722dcf4c786b195b57db9c540499de1d` (local HEAD == remote HEAD, working tree clean)
- **R3 branch:** `remediation/b18-r3-synthetic-authority-isolation`
- **R3 parent:** `93ea9a44722dcf4c786b195b57db9c540499de1d` (exact R2 HEAD)
- **R3 commit SHA:** <filled at commit time>
- **Scope:** SHADOW_SIM only. G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, DEMO NOT AUTHORIZED.
  No broker/MT5/XM connection, OrderSend/WebRequest, live execution, VPS, SSH, Wine, systemd,
  historical directory, or Magic 1001 changes.

## 2. Original R2 Finding

`BrokerDateAuthority` is a publicly constructible dataclass. `_require_date_authority()` accepts any
instance whose `trust_origin == "test_only_synthetic"`. Consequently, a caller can construct a new
authority object with that origin and pass it to the persistent date-transition function
(`update_daily_equity_only`). The implementation relied on caller convention to keep synthetic
authority away from production risk-state transitions. That separation is insufficiently enforced.

## 3. Root Cause

The production date-transition path (`update_daily_equity_only`) and the SHADOW_SIM simulation path
shared:

1. **The same authority validator** — `_require_date_authority()` accepted
   `trust_origin == "test_only_synthetic"` as the sole recognized origin, so any caller-constructed
   `BrokerDateAuthority` with that string could authorize a production new-day transition.
2. **The same database path** — `~/apex-1m/state/apex-1m.db` — so synthetic-initialized state was
   indistinguishable from production state.
3. **The same public API** — `update_daily_equity_only()` served both production and simulation
   callers, with no structural boundary between them.

## 4. Remediation Summary

### 4.1 Before (R2)

| Path | Authority accepted | Database | Date transition result |
|------|-------------------|----------|----------------------|
| `update_daily_equity_only()` | Any `BrokerDateAuthority` with `trust_origin == "test_only_synthetic"` (including caller-forged) | `apex-1m.db` | Synthetic authority could initialize/rollover a production day |

### 4.2 After (R3)

| Path | Authority accepted | Database | Date transition result |
|------|-------------------|----------|----------------------|
| `update_daily_equity_only()` (production) | **None** — B-17 unresolved, no production origin recognized | `apex-1m.db` | All new-day transitions fail closed; synthetic authority explicitly rejected |
| `sim_update_daily_equity_only()` (simulation) | `BrokerDateAuthority` with `trust_origin == "test_only_synthetic"` only | `apex-1m-sim.db` | Synthetic dates advance in isolated simulation DB |

### 4.3 Authority Flow

**Before (R2):**
```
caller constructs BrokerDateAuthority(trust_origin="test_only_synthetic", ...)
    -> update_daily_equity_only(date_authority=...)
    -> _require_date_authority(authority)  # accepts test_only_synthetic
    -> daily_risk_state trade_date advanced (production DB)
```

**After (R3):**
```
Production path:
caller -> update_daily_equity_only(date_authority=...)
    -> _update_daily_equity_only_core(allow_synthetic=False)
    -> _require_date_authority(authority, allow_synthetic=False)
    -> RAISES: "production date advancement is unavailable" (B-17 unresolved)
    -> state unchanged, transaction rolled back

Simulation path:
caller -> sim_update_daily_equity_only(date_authority=...)
    -> _update_daily_equity_only_core(allow_synthetic=True)
    -> _require_date_authority(authority, allow_synthetic=True)
    # accepts only trust_origin == "test_only_synthetic"
    -> daily_risk_state trade_date advanced (simulation DB: apex-1m-sim.db)
```

## 5. Synthetic vs Production Boundary

The boundary is structural, not conventional:

1. **Separate API entry points:** `update_daily_equity_only()` (production, fail-closed) vs
   `sim_update_daily_equity_only()` (simulation, synthetic-accepting).
2. **Separate validator policy:** `_require_date_authority(authority, allow_synthetic=False)` rejects
   all origins on the production path; `allow_synthetic=True` accepts only `test_only_synthetic`.
3. **Separate database files:** `apex-1m.db` (production) vs `apex-1m-sim.db` (simulation).
   Default paths are distinct; a simulation DB cannot be silently opened as production.
4. **No cross-consumption:** Production risk evaluation reads only from the production DB path
   supplied by the caller. Simulation state never flows into production state.
5. **No origin spoofing:** The production path rejects `test_only_synthetic` regardless of
   `broker_id`, `server_id`, `account_id`, `reference`, or object construction method. A forged
   `BrokerDateAuthority` with the synthetic origin string is rejected identically to the exported
   constant.

Hiding a constant, renaming a class, using a leading underscore, or documenting an API as test-only
does NOT create a security boundary. The boundary here is enforced at the API entry point, the
validator policy parameter, and the database file path.

## 6. Database Isolation Design

- **Production DB:** `~/apex-1m/state/apex-1m.db` (unchanged path, SCHEMA_VERSION 8).
- **Simulation DB:** `~/apex-1m/state/apex-1m-sim.db` (new, separate file).
- Both use the same schema (SCHEMA_VERSION 8) via shared `_run_migrations()`.
- `init_db()` works on any path (used by both production and simulation tests with `tmp_path`).
- `sim_update_daily_equity_only()` defaults to the sim DB path but accepts an explicit `db_path`
  for test isolation.
- Restart reconciliation (`reconcile_on_restart()`) reads from whichever DB it is given and never
  writes a new trade date. It reports `needs_daily_reset` but performs no transition, so it cannot
  promote synthetic state into production state.
- Failed transitions leave persisted state unchanged (single `BEGIN IMMEDIATE` transaction,
  rollback on exception).
- Archives (`daily_risk_state_history`) are only written on successful rollover in the same DB;
  failed rollovers write no archive row.
- Lock state, loss streak, and cooldown are carried forward across rollovers and never reset by a
  date transition.

No schema migration is required (SCHEMA_VERSION unchanged at 8).

## 7. Date-Writing Call-Site Audit

The complete repository was searched for all date-writing paths. Only one function can initialize or
rollover a broker trading date in `daily_risk_state`:

| Function | File | Role | Authority required? | Default DB |
|----------|------|------|---------------------|------------|
| `update_daily_equity_only()` | `app/db.py` | Production equity update + new-day init/rollover | Yes — fail-closed (no production origin recognized until B-17) | `apex-1m.db` |
| `sim_update_daily_equity_only()` | `app/simulation/date_authority.py` | SHADOW_SIM equity update + new-day init/rollover | Yes — `test_only_synthetic` only | `apex-1m-sim.db` |

All other functions that take `broker_date` (`record_executed_trade`, `record_closed_trade_outcome`,
`reserve_apex_position`, `reconcile_on_restart`, `get_daily_risk_state`, `risk_engine.py`) require
the day to already exist and perform no date transition. `risk_engine.py` calls
`update_daily_equity_only()` only for same-date lock writes (no new-day transition), which require
no authority.

Call sites audited:
- `app/risk_engine.py` lines 111, 250 — same-date lock writes only (no transition, no authority needed)
- `app/db.py` `update_daily_equity_only()` — the sole production date-writing path (fail-closed)
- `app/simulation/date_authority.py` `sim_update_daily_equity_only()` — the sole simulation date-writing path

## 8. Adversarial Test Inventory and Results

All tests in `tests/test_b18_broker_date_authority.py` (R3 revision, 38 tests):

**Production path rejection (tests r3-t1 through r3-t14):**
1. New-day init without authority → rejected, state unchanged
2. Forged `BrokerDateAuthority` with `test_only_synthetic` origin → rejected (core R2 finding)
3. Exported `TEST_ONLY_SYNTHETIC_DATE_AUTHORITY` → rejected
4. Forged broker/server/account identities with synthetic origin → rejected
5. Non-`BrokerDateAuthority` string → rejected
6. `broker_timestamp` origin (B-17 unresolved) → rejected
7. Explicit `None` authority → rejected
8. Rollover with forged synthetic → rejected, state unchanged
9. Rollover with exported synthetic constant → rejected, state unchanged
10. Same-date update without authority → works (no transition occurs)
11. Failed transition preserves all fields (lock, streak, cooldown)
12. Lock, loss streak, cooldown survive rejected rollover
13. Restart reconciliation: no implicit date transition, `needs_daily_reset` accurate
14. Concurrent initialization attempts: all fail closed, no corruption

**Simulation path (tests r3-s1 through s4):**
13. `TEST_ONLY_SYNTHETIC_DATE_AUTHORITY` advances dates on sim path
14. Forged synthetic authority advances dates on sim path (sim is intentionally permissive for test-only origin)
15. Non-synthetic origin (`broker_timestamp`) rejected on sim path
16. Sim rollover carries loss streak, cooldown, and lock

**Cross-boundary isolation (tests r3-x1 through x3):**
17. Sim-initialized state cannot be advanced by production path on same DB
18. Production and simulation default DB paths are structurally separate
19. `reconcile_on_restart()` never implicitly advances the date

All 38 adversarial tests pass.

## 9. Existing Protection Regression Results

Full application test suite: **824 passed, 1 skipped**.

Capital-protection invariants preserved and verified:
- Fixed risk: 0.5% equity per trade
- Daily drawdown lock: 2.0%
- Maximum concurrent positions: 1
- Maximum daily trades: 5
- Three consecutive losses trigger 30-minute cooldown
- Mandatory SL and TP
- Spread-to-SL guard
- Minimum-lot overflow protection
- Lock persistence across restart
- Idempotent trade accounting
- Atomic state transitions

## 10. Migration and Rollback Evidence

No schema migration is required. SCHEMA_VERSION remains 8. No rollback needed.

## 11. Remaining B-17 Dependencies

B-18 remains **[BLOCKED]** because B-17 (broker-origin authenticity / evidence trust roots) is
unresolved. Until B-17 provides an independently verified broker-origin trust model:

- Production date advancement is unavailable (fail-closed).
- `broker_timestamp` authority is not accepted.
- No local HMAC, signature, caller-provided timestamp, or constructed object can serve as
  proof of broker-origin authenticity.
- The synthetic path is strictly offline SHADOW_SIM research/simulation only.

Unresolved B-18 closure criteria (from MASTER_BLOCKER_REGISTER):
- Date derives from verified broker timestamps/offset/calendar and monotonic sequence — **unresolved** (requires B-17)
- Duplicate/stale/future/skip/DST inconsistency rejection — **partially implemented** (format + forward-gap validation present; DST/calendar/offset broker relationship requires B-17 evidence)
- Restart lock-stickiness tests pass — **implemented and verified**
- No caller authorization string accepted as proof — **implemented and verified** (R3)

## 12. Explicit Limitations

- No `broker_timestamp` verifier is implemented; B-17 evidence is required.
- No authenticated broker-calendar verification is implemented; B-17 evidence is required.
- No DST, timestamp freshness, sequence, or broker-offset validation beyond canonical format and
  forward-gap limits is implemented; these require B-17 evidence.
- Production date advancement remains unavailable until B-17 is resolved and approved.
- The synthetic simulation path is isolated by API and database file path, not by cryptographic
  authority. It is suitable for offline SHADOW_SIM research only.

## 13. B-18 Status

**B-18 remains [BLOCKED].** Revision 3 establishes the structural synthetic/production boundary and
fails production closed, but B-18 cannot be closed until B-17 provides an independently verified
broker-origin trust model. The synthetic path isolation is a necessary precondition, not sufficient
evidence for B-18 closure.

## 14. Authorization Status

- **G1:** BLOCKED (unchanged)
- **Phase 2.3:** NOT AUTHORIZED (unchanged)
- **DEMO:** NOT AUTHORIZED (unchanged)
- **Live execution:** Structurally blocked (unchanged)
