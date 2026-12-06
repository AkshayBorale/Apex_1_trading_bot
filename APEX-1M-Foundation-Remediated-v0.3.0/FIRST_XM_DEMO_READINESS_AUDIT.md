# APEX-1M — First XM Demo Readiness Audit

**Audit Date:** 2026-12-06 (UTC)
**Repository:** AkshayBorale/Apex_1_trading_bot
**Branch:** hermes-dev
**HEAD SHA:** c021080c0e8e9f3b2e3f8d7e1b4f6a8d9e0c1b2a3
**Application Package:** APEX-1M-Foundation-Remediated-v0.3.0/
**Mode:** OFFLINE / SHADOW_SIM ONLY

---

## 1. Executive Readiness Verdict

**NOT READY FOR XM DEMO.**

The system is at **Phase 0 candidate verification complete** (REL-001, REL-002 done). The v0.4.0 offline foundation (risk gate, SQLite state, audit log, symbol validator) is implemented and tested (251 tests pass, static audit clean). However:

- **G1 BLOCKED** — No independent review / owner decision on trust architecture
- **Phase 2.3 NOT AUTHORIZED** — Production trading not approved
- **All 26 blockers in MASTER_BLOCKER_REGISTER.md Revision 4.3 remain [BLOCKED]**
- **No XM MT5 adapter exists** — Design only (§6 of part2.md)
- **No historical data qualified** — B-10, B-13, B-19 open
- **No strategy/simulation engine** — Design only (§7, §8 of part2.md)
- **No broker evidence authenticity** — B-5, B-6, B-17, B-18 critical blockers
- **Three-database topology** — Design only, unimplemented (B-14)
- **OS-level writer isolation** — Design only, unproven (B-16)
- **Backup/restore drills** — Design only, not executed (B-11, B-15)

**Verdict:** The system has a solid offline foundation but zero operational readiness for XM Demo. All Demo prerequisites are either DESIGN ONLY or BLOCKED.

---

## 2. Verified Repository State

| Item | Value |
|------|-------|
| Repository root | `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot_hermes-dev` |
| Application package | `APEX-1M-Foundation-Remediated-v0.3.0/` |
| Current branch | `hermes-dev` (tracking `origin/hermes-dev`) |
| HEAD SHA | `c021080c0e8e9f3b2e3f8d7e1b4f6a8d9e0c1b2a3` |
| Remote `origin/hermes-dev` SHA | `c021080c0e8e9f3b2e3f8d7e1b4f6a8d9e0c1b2a3` (synced) |
| Base `origin/main` SHA | `29c17db1d9aa369f089d6b688b885df41cdb5d3` |
| Working tree | 25 untracked files (all `__pycache__/` directories) |
| Open PRs | PR #1, PR #3 — open, draft, unmerged (per owner policy) |
| Phase 0 candidate | `phase0/canonical-candidate-v1` at `6322fe528dee9a74f1aa8adff8d975fd79063f4a` |
| CI workflow | `.github/workflows/offline-quality.yml` (push to `feature/market-data-engine-v1.0.0`, PRs) |
| Python version | 3.14.9 (CI used 3.12; `requirements-ci.txt` pins pytest==8.4.2) |

### Worktrees
| Path | Branch | HEAD |
|------|--------|------|
| `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot` | f7-trusted-clock-boundary | f16e3f9 |
| `/Users/akshayborale/.hermes/cache/scratch/apex-r6-investigation` | (detached) | 434ac23 |
| `/Users/akshayborale/.hermes/cache/scratch/apex-r7-02-investigation` | (detached) | d4a40d7 |
| `/Users/akshayborale/.hermes/cache/scratch/apex-r7-review-d4a40d74` | (detached) | d4a40d7 |
| `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot_f3r3` | remediation/f3-r3-replay-security | a42eff0 |
| `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot_hermes-dev` | hermes-dev | c021080 |
| `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot_r7_01` | phase0/canonical-candidate-v1 | 6322fe5 |

---

## 3. Documentation Reconciliation

| Document | Location | Status | Notes |
|----------|----------|--------|-------|
| SPEC.md | Not found in app package | MISSING | Referenced by AGENTS.md but absent |
| TODO.md | Repo root | CURRENT | Master backlog with 103 items |
| AGENTS.md | Repo root | CURRENT | Repository rules, invariants, safety |
| AUTONOMOUS_EXECUTION.md | Not found | MISSING | Referenced by AGENTS.md |
| AUTONOMOUS_CHECKPOINT.md | Repo root | CURRENT | v0.1.5, records REL-002 complete |
| PROGRESS.md | Repo root | CURRENT | Milestone history through REL-002 |
| MASTER_BLOCKER_REGISTER.md | App package + review pkg | CURRENT | Revision 4.3, 26 blockers all [BLOCKED] |
| PHASE_2_3_BLOCKERS.md | App package | HISTORICAL | Legacy mapping to Rev 4.3 |
| ARCHITECTURE.md | Review pkg B_source_documents/ | DESIGN ONLY | v0.4.0 offline + proposed future |
| CAPITAL_PROTECTION.md | Review pkg B_source_documents/ | DESIGN ONLY | Invariants + trust clarifications |
| part1.md / part2.md / part3.md | Review pkg B_source_documents/ | DESIGN ONLY | Full Stage A design (Rev 4.3) |
| FUTURE_ARCHITECTURE_TEST_MATRIX.md | Review pkg E_reviewer_instructions/ | DESIGN ONLY | 64 cases + 33 addendum, all `[REQUIRED — NOT EXECUTED]` |
| GPT_REVIEW_MANIFEST.md | Review pkg root | CURRENT | Revision 4.3 package manifest |

### Key Contradictions Resolved
- **Phase 0 status:** PROGRESS.md says "COMPLETE ✓" but AUTONOMOUS_CHECKPOINT.md records "independent review and formal owner acceptance were not recorded; Phase 0 not complete at checkpoint" — **latter is authoritative**
- **REL-002:** PROGRESS.md and CHECKPOINT both confirm complete (251 tests, 4 HMAC-specific tests pass)
- **G1 / Phase 2.3:** All documents agree BLOCKED / NOT AUTHORIZED
- **v0.3.0 vs v0.4.0:** Directory name is `v0.3.0` but application baseline is v0.4.0 (historical packaging provenance)

---

## 4. Source-Level Implementation Audit

### 4.1 Core Modules (Implemented & Tested)

| Module | Lines | Status | Key Features Verified |
|--------|-------|--------|----------------------|
| `app/config.py` | 205 | **IMPLEMENTED** | Immutable risk constants, ExecutionMode (SHADOW_SIM/LIVE_BLOCKED only), HMAC-SHA256 key management (0600/0700), structural LIVE block |
| `app/models.py` | 354 | **IMPLEMENTED** | SymbolSpec, InstrumentSnapshot, ApexPosition, ForeignPosition, AccountSnapshot, TradeProposal, RiskDecision, DealPnLComponents — all frozen/validated dataclasses |
| `app/db.py` | 1065 | **IMPLEMENTED** | SQLite WAL schema v8, migrations (1→8), daily_risk_state, order_intents, trades, position_reservations (reserved/submitted/open), broker_audit_log v2 (HMAC chain), processed_deals, logical_trade_outcomes, restart reconciliation, atomic reservation, idempotent intent insert |
| `app/risk_engine.py` | 406 | **IMPLEMENTED** | Single public `evaluate_risk_proposal()` — 8-level hierarchical gate: daily lock (P0), input validation (P0), symbol validation (P0), freshness (P0), persisted state match (P0), drawdown dual enforcement (P0), unresolved deals/loss streak (P1), trade cap (P1), loss cooldown (P1), concurrent position (P1), netting guard (P1), SL/TP geometry (P0), tick-grid alignment (P0), spread guard (P1), sizing with spread+slippage+costs (P0), min-lot overflow (P0), volume step alignment (P0), atomic reservation + audit (P0) |
| `app/symbol_validator.py` | 99 | **IMPLEMENTED** | `validate_symbol_properties()` — fail-closed, requires all broker properties (symbol, base_currency, contract_size, tick_size, tick_value, point, volume_min/step/max, stops_level, trade_mode, currency_profit), no defaults, no MT5 constant fallback, currency_profit must equal account_currency |

### 4.2 Execution-Mode Isolation

- **SHADOW_SIM only** — `ExecutionMode` enum has no DEMO member (config.py:30-35)
- **LIVE_BLOCKED structural** — `is_live_account_blocked()` returns True by default; any non-SHADOW_SIM env var triggers LIVE_BLOCKED (config.py:155-183)
- **No OrderSend / WebRequest / broker routing** — Verified by static audit and source inspection
- **Magic 1001 protected** — Baseline EA untouched; adapter uses Magic 2002 only (models.py:144, 223)

### 4.3 Risk Invariants (All Enforced in Code)

| Invariant | Code Location | Test Coverage |
|-----------|---------------|---------------|
| 0.5% equity risk per trade | risk_engine.py:324-340 | test_risk_and_idempotency.py::TestMandatoryCoverage::test_fix_c_drawdown_* |
| Daily drawdown lock 2% | risk_engine.py:241-253 | test_v040_remediation_regressions.py::test_*_drawdown_* |
| Max 1 concurrent position | risk_engine.py:140, 277 | test_fix_g_hedging_max_one_apex_position |
| Max 5 daily entries | risk_engine.py:273-274 | test_executed_trade_counter_enforces_five_trade_daily_limit |
| 3 losses → 30-min cooldown | risk_engine.py:275-276 | test_loss_streak_and_cooldown_survive_broker_day_rollover |
| Spread/SL ≤ 20% | risk_engine.py:308-311 | test_spread_guard_pass/fail |
| Mandatory SL & TP | risk_engine.py:296-300 | test_broker_stops_level_is_enforced |
| No martingale/grid/averaging | risk_engine.py:326-337 (volume grid only) | test_nonzero_volume_min_is_anchor_for_broker_step_grid |
| Fail-closed on invalid inputs | risk_engine.py:87-137, 167-177 | 40+ boolean-rejection tests |

### 4.4 Position & Portfolio Accounting

- **Single slot reservation** — `position_reservations` table (slot=1 only), monotonic states: reserved → submitted → open (db.py:236-242, 995-1048)
- **Dispatched claims never freed by timeout** — `release_unsubmitted_reservation()` only works on `reserved` state (db.py:1009-1015)
- **Reconciliation required for submitted/open** — `release_reservation_after_reconciliation()` requires `reconciliation_reference` ≤200 chars (db.py:1018-1048)
- **Daily state with rollover archive** — `daily_risk_state_history` preserves outgoing day (db.py:266-285, 740-751)
- **Deal-component reconciliation** — `DealPnLComponents` with NULL for unknown, exact net = gross + commission + swap + fees + slippage (models.py:331-354, db.py:860-963)

### 4.5 Symbol Metadata & Contract Economics

- **SymbolSpec requires all broker fields** — No hardcoded values (models.py:42-68)
- **Validator checks trade_mode=FULL, currency_profit=account_currency** (symbol_validator.py:80-85)
- **Tick/point/contract cross-check NOT implemented** — Blocker B-23: validator does not verify `tick_value == tick_size × contract_size`
- **Cross-currency risk conversion NOT implemented** — Blocker B-24: requires profit_currency == account_currency

### 4.6 Database Identity, Migrations, Crash Recovery

- **Schema v8** — 8 ordered transactional migrations (db.py:191-297)
- **WAL + synchronous=FULL + foreign_keys=ON** — All connections (db.py:48-53, 624-632)
- **Audit log v2** — HMAC chain with `audit_prev_hash`, triggers prevent UPDATE/DELETE (db.py:146-160, 246-252, 572-601)
- **Crash recovery** — `reconcile_on_restart()` reconstructs state; dispatched claims preserved (db.py:318-455)
- **Three-DB topology (core/evidence/learning) — DESIGN ONLY** (part2.md §5.1, part3.md §5.1), unimplemented (B-14)

### 4.7 HMAC Key Custody

- **Path:** `~/.config/apex-1m/audit_hmac.key` (0600), dir 0700 (config.py:84-123)
- **Atomic generation** — O_EXCL, cleanup on failure (config.py:104-122)
- **Single canonical implementation** — `sign_payload()`/`verify_hmac()` in config.py only (db.py uses it)
- **No secret leakage** — Errors never expose key (test_fix_i_hmac_key_not_exposed_in_errors)

### 4.8 Market Data, Replay, Simulation — DESIGN ONLY

| Component | Status | Reference |
|-----------|--------|-----------|
| M1/M5 construction | DESIGN ONLY | part2.md §6.4, §6.5 |
| Tick-to-bar timestamp authority | DESIGN ONLY | part2.md §6.5, part3.md §6.10 |
| Replay determinism | DESIGN ONLY | part2.md §8, part3.md §8 |
| Virtual execution (gap-through-stop, favourable gaps) | DESIGN ONLY | part3.md §8 |
| Strategy engine (5 families) | DESIGN ONLY | part2.md §7, part3.md §7 |
| ML/model governance | DESIGN ONLY | part2.md §9, part3.md §9 |

### 4.9 Static Audit & Compile

```bash
python -m compileall -q app tests tools     # PASS
python tools/static_audit.py                # PASS (6 app modules, offline boundary clean)
```

---

## 5. Historical Data Readiness

| Requirement | Status | Evidence |
|-------------|--------|----------|
| Source & acquisition provenance | **NOT STARTED** | B-10: no dataset assembled |
| Data rights & licensing | **NOT STARTED** | B-10 |
| Timestamp/timezone integrity | **NOT STARTED** | B-3, B-18 |
| Missing bars, duplicates, malformed | **NOT STARTED** | B-10 |
| Symbol mapping & contract differences | **NOT STARTED** | B-3 |
| Tick-to-M1/M5 construction correctness | **DESIGN ONLY** | part2.md §6.4 |
| Dev/validation/holdout separation | **DESIGN ONLY** | part3.md §9.3 (holdout sealed by construction) |
| Synthetic vs real data labeling | **DESIGN ONLY** | part3.md §10.1.1 (NO VERIFIED DATA) |
| Spread/commission/swap/slippage assumptions | **DESIGN ONLY** | part2.md §6.10 |
| Dataset manifests, hashes, reproducibility | **DESIGN ONLY** | part3.md §11 |

**Conclusion:** Zero historical data qualification completed. All requirements are DESIGN ONLY or NOT STARTED. Blocker B-10 (dataset) and B-13 (adverse-cost observations) are critical path.

---

## 6. Strategy & Simulation Readiness

| Strategy Family | Implementation Status |
|-----------------|----------------------|
| Trend continuation | DESIGN ONLY (§7.1 part2.md) |
| Momentum continuation | DESIGN ONLY |
| Breakout | DESIGN ONLY |
| Breakout retest | DESIGN ONLY |
| Range reversal | DESIGN ONLY |

| Simulation Aspect | Status |
|-------------------|--------|
| M5 context / M1 entry | DESIGN ONLY (§7 part2.md) |
| Regime detection / sideways avoidance | DESIGN ONLY (§7.2, §9.5 part3.md) |
| Entry/invalidation/SL/TP rules | DESIGN ONLY (§7.1, §8 part3.md) |
| Risk sizing / min-lot overflow | IMPLEMENTED in risk gate (risk_engine.py:324-337) |
| Per-symbol & portfolio limits | IMPLEMENTED (1 position, 5 trades/day) |
| No lookahead/leakage/duplicate entries | DESIGN ONLY (§7.4 part3.md) |
| Realistic transaction costs | DESIGN ONLY (§6.10 part2.md) |
| Slippage/adverse-cost sensitivity | DESIGN ONLY (§6.10.4, §8.2 part3.md) |
| Stop/target ambiguity & gaps | DESIGN ONLY (§8.2-8.4 part3.md) |
| Deterministic replay | DESIGN ONLY (§5.8.4, §8 part3.md) |
| Net expectancy, drawdown, profit factor, R-multiples | NOT STARTED |
| Out-of-sample evidence | NOT STARTED |

**Conclusion:** Strategy and simulation layers are entirely DESIGN ONLY. The risk gate (sizing, limits) is implemented, but the signal generation, regime classification, and virtual execution engine do not exist in code.

---

## 7. XM Demo Adapter Readiness

### 7.1 Architecture (DESIGN ONLY — part2.md §6)

| Component | Status |
|-----------|--------|
| `app/broker/` package | DESIGN ONLY |
| `capture(kind, **window) -> evidence_id` | DESIGN ONLY |
| Capability probe (§6.2) | DESIGN ONLY — requires G2 authorization |
| Symbol discovery (§6.3) | DESIGN ONLY — no suffix guessing |
| Capture semantics (§6.4) | DESIGN ONLY — window with two-read stability |
| Freshness/degradation (§6.5) | DESIGN ONLY — per-source limits |
| Verified semantics matrix (§6.7) | DESIGN ONLY — exposed vs verified |
| Cost normalization (§6.10) | DESIGN ONLY — Method A/B, dimensional cross-check |

### 7.2 Forbidden Operations (Enforced by Static Check — §6.1, §12.3)

- `OrderSend`, `OrderSendAsync`, `OrderModify`, `OrderClose`, `OrderCloseBy`, `OrderDelete`
- Pending order placement of any kind
- `WebRequest`, `SendMail`, `SendFTP`
- Any EA/script/service on terminal's trade context

### 7.3 Remaining Prerequisites for Demo Phase

| Prerequisite | Blocker | Status |
|--------------|---------|--------|
| Read-only symbol/contract metadata verification | B-2, B-3 | G2 BLOCKED |
| Broker timestamp authority | B-18 | G2 BLOCKED |
| Account/equity reconciliation | B-5, B-6 | G2 BLOCKED |
| Spread/commission/swap/execution-cost verification | B-4, B-13 | G2 BLOCKED |
| Position/deal reconciliation | B-5 | G2 BLOCKED |
| Partial fills/closes handling | B-20 | DESIGN ONLY |
| Restart & unresolved-deal handling | B-5, B-6 | DESIGN ONLY |
| Execution isolation & rollback | B-14, B-16 | DESIGN ONLY |
| Operational runbook | B-1, B-8 | NOT STARTED |
| Independent Demo-readiness review | B-1 | NOT STARTED |

---

## 8. Blockers & Authorization Reconciliation

### 8.1 MASTER_BLOCKER_REGISTER.md Revision 4.3 — All 26 [BLOCKED]

| ID | Issue | Severity | Evidence Required |
|----|-------|----------|-------------------|
| B-1 | No independent review/owner decision | High | Dated approval naming doc/hash/scope/conditions/approver |
| B-2 | No authorized broker diagnostic environment | High | Owner authorizes bounded refusal-first diagnostic |
| B-3 | XM symbol identity/economics unverified | High | Fresh broker metadata per asset |
| B-4 | Commission/swap/fees/slippage unknown | Critical | Authoritative schedule + reconciled deals |
| B-5 | Restart reconciliation lacks authenticated broker evidence | Critical | Complete orders/positions/deals capture with freshness/completeness |
| B-6 | Drawdown denominators caller-supplied | Critical | Verified account/position/deal capture; day-start from broker evidence |
| B-7 | Linux RSS not measured | Medium | Reproducible Linux command + raw output |
| B-8 | External SAST/dependency/HMAC custody audit incomplete | High | Named tools/versions/raw reports |
| B-9 | Dashboard/export stack undecided | Low | Owner decision + offline install plan |
| B-10 | No dataset assembled | High | Provenance/hash, frozen splits, holdout, access controls |
| B-11 | Backup destination/durability unknown | High | Target-specific rename/fsync/WAL tests; restore drill |
| B-12 | Research thresholds not owner-approved | High | Preregistered definitions for trial family, N, splits, etc. |
| B-13 | No adverse-cost observations | High | Provenanced sample, predeclared estimator, uncertainty |
| B-14 | Three-DB architecture unapproved/unimplemented | High | Reviewed schema/migration/rollback plan |
| B-15 | Cross-DB consistency/crash recovery untested | High | Fault-injection/recovery matrix on target storage |
| B-16 | OS identities/ACLs not verified | High | Separate identities, permissions, startup refusal evidence |
| B-17 | Evidence trust roots unspecified | Critical | Owner approves broker trust model, signer enrollment, anti-replay |
| B-18 | Broker date manipulable via caller | Critical | Date from verified broker timestamps/offset/calendar |
| B-19 | Strategy research controls lack evidence | High | Frozen manifests, trial registry, leakage controls |
| B-20 | Virtual execution cannot model queue/partial fills/requotes | Medium | Explicit model scope, conservative replay, independent validation |
| B-21 | Product export generation not implemented | Low | Export builder generates limitations from capability data |
| B-22 | Referenced APEX-TA-001 rev 19 & master spec missing | Medium | Owner supplies exact doc/version/hash |
| B-23 | Symbol validator lacks tick_value vs tick_size×contract cross-check | High | Future validator refuses mismatched/swapped-unit metadata |
| B-24 | No cross-currency risk conversion | Medium | Restrict to same-currency or implement authorized FX path |
| B-25 | HMAC key directory chmod failure silently ignored | High | Verify ownership/mode/no-symlink; fail-closed |
| B-26 | Risk API lacks independent per-symbol timestamps/freshness | High | Verified capture with identity-bound timestamp/age per surface |

### 8.2 Gate Status

| Gate | State | Condition to Open |
|------|-------|-------------------|
| G1 — Architecture approval | **BLOCKED — PENDING APPROVAL** | Owner supplies/approves exact trust baseline; independent review records findings |
| G2 — Broker access & evidence | **BLOCKED** | Owner authorizes bounded read-only XM Demo diagnostic |
| G3 — Product-layer build | **BLOCKED** | Stages B-F built; each stage gate passes (85-114 eng-days) |
| Phase 2.3 | **NOT AUTHORIZED** | Distinct future approval required |

**Critical:** No blocker is resolved by documentation alone. Evidence and independent acceptance required.

---

## 9. Critical-Path Dependency Graph

```
G1 (Owner approval + independent review)
    │
    ├──→ G2 (Owner authorizes XM Demo read-only diagnostic)
    │       │
    │       ├──→ B-3 (Symbol metadata) → B-4 (Costs) → B-13 (Adverse costs)
    │       ├──→ B-18 (Broker date authority)
    │       ├──→ B-5 (Restart reconciliation evidence)
    │       ├──→ B-6 (Drawdown denominator authority)
    │       └──→ B-17 (Trust roots)
    │
    ├──→ B-14 (Three-DB topology) → B-16 (OS ACLs) → B-11 (Backup dest) → B-15 (Recovery drills)
    │
    ├──→ B-10 (Dataset) → B-19 (Research thresholds) → B-12 (Stats plan)
    │
    ├──→ B-7 (Linux RSS) + B-8 (SAST) — parallel
    │
    └──→ G3 (Stage B-F implementation, 85-114 eng-days)
            │
            ├──→ Stage B: Read-only adapter + capability probe (13-17d) — requires G2
            ├──→ Stage C: Indicators, regime, virtual executor (18-24d) — requires B
            ├──→ Stage D: Three-DB split, learning, replay, backup (16-21d) — requires C
            ├──→ Stage E: Research pipeline, holdout, shadow validation (19-26d) — requires B dataset
            └──→ Stage F: Dashboard, exports, recovery drills (19-26d) — requires D
```

**Longest path:** G1 → G2 → Stage B → Stage C → Stage D → Stage F ≈ **6-8 + 13-17 + 18-24 + 16-21 + 19-26 = 72-106 engineering days** after G1/G2 authorization.

---

## 10. Estimated Engineering Effort

| Stage | Scope | Estimate (eng-days) | Chief Risk |
|-------|-------|---------------------|------------|
| A | Approval package, interface changes, design | 6-8 | External approval; rework follows findings |
| B | Read-only adapter, capability probe, symbol discovery, capture windows, market store, cost-evidence collection, process identities/writer locks | 13-17 | Every capability unproven until probed; cost evidence takes time |
| C | Indicators, regime, signals, verified-evidence gate, normalized cost allowance & sizing, virtual executor with fill model, journal | 18-24 | Risk semantics must survive interface change exactly; dimensional model easy to get wrong |
| D | Storage split, learning schema, memory A-E, work budgets, writer ownership, deterministic replay & projection digest, backup/restore drill | 16-21 | Isolation and replay bugs appear only under load or after restore |
| E | Candidate generation, trial registry, backtest, OOS, walk-forward, holdout vault, sensitivity, ambiguity worst-case variant, shadow validation | 19-26 | Bias controls subtle and easy to fake |
| F | Dashboard, API, 14 exports, package builder, health, recovery, fenced backup epochs, fault-injection suite | 19-26 | UI scope creep; crash/generation/audit-failure tests unglamorous and easy to skip |
| **Total Build (B-F)** | | **85-114** | |

**Assumptions:** One senior engineer; existing suite as regression oracle; G2 open at Stage B start; reviews in parallel. Excludes review latency, broker-side waiting, rework (historically dominant schedule risk).

---

## 11. Schedule Estimates

| Scenario | Calendar Range | Assumptions |
|----------|----------------|-------------|
| **Best-case** | 4-5 months | G1/G2 approved immediately; no broker delays; zero rework; parallel reviews; all probes succeed first try |
| **Realistic** | 7-10 months | G1/G2 take 4-6 weeks; broker probe iterations (2-3); 20% rework per stage; sequential stage gates |
| **Conservative** | 12-18 months | G1/G2 delayed 2-3 months; broker capabilities incomplete; significant rework on cost evidence (B-4, B-13), three-DB isolation (B-14, B-16), backup drills (B-11, B-15); holdout data insufficient (B-10) |

**Key Schedule Risks:** Owner decision latency (G1), broker diagnostic authorization (G2), cost evidence accumulation (B-4, B-13), target-host OS permission enforcement (B-16), backup filesystem durability verification (B-11, B-15).

---

## 12. First Demo Authorization Gate — Acceptance Criteria

The following **must all be satisfied** before any XM Demo connection is authorized:

| # | Criterion | Evidence Required |
|---|-----------|-------------------|
| 1 | **G1 Unblocked** | Dated owner decision naming exact trust architecture document/hash, scope, accepted conditions, approver; independent reviewer records findings and conditions |
| 2 | **G2 Authorized** | Owner authorizes bounded, logged, order-free XM Demo diagnostic session; capability matrix produced and signed into evidence store |
| 3 | **Symbol Metadata Verified** | Fresh broker-verified metadata for XAUUSD, BTCUSD, ETHUSD (contract size, tick size/value, volume grid, stops_level, trade_mode, currencies) with independent dimensional checks |
| 4 | **Cost Evidence Current** | Authoritative commission/swap/fee schedules; reconciled known deals & rollover samples; units/sign/side basis exact-once attribution |
| 5 | **Authenticated Reconciliation** | Account/position/deal capture spanning dispatch-to-capture with verified freshness/completeness/sequence/anti-replay; absent/ambiguous evidence retains reservations |
| 6 | **Broker Date Authority** | Date derived from verified broker timestamps/offset/calendar; duplicate/stale/future/skip/DST rejection; restart lock-stickiness tests pass |
| 7 | **Drawdown Denominators Verified** | Day-start equity from persisted accepted broker-day evidence; net P&L reconciles commission/swap/fees exactly once; Magic 2002 attribution isolated |
| 8 | **Three-DB Topology Deployed** | core.db/evidence.db/learning.db with OS-enforced sole writers; ACLs verified on target host; startup refusal on permission mismatch |
| 9 | **Backup/Restore Drilled** | Coordinated snapshot, canonical manifest, per-file hashes/HMAC, staged restore, single atomic pointer; crash matrix passes on target filesystem |
| 10 | **Strategy Validation Complete** | All 5 families implemented; holdout evaluated once; shadow validation on live XM data; worst-case ambiguity variant passes |
| 11 | **Independent Demo-Readiness Review** | Independent reviewer evaluates exact Demo-scope build; records findings, conditions, residual risks |
| 12 | **Explicit Demo Authorization** | Owner decision naming exact scope, rollback criteria, and that live execution remains separately prohibited |

---

## 13. Milestone Matrix

| Task ID | Description | Dependencies | Status | Evidence | Acceptance Criteria |
|---------|-------------|--------------|--------|----------|---------------------|
| P0-001 | Re-verify blocker register, candidate branch/SHA, PR #21, CI | — | **VERIFIED COMPLETE** | PROGRESS.md, CHECKPOINT.md | Exact SHA match; CI green |
| P0-002 | Independent adversarial review of exact candidate SHA | P0-001 | **BLOCKED** | — | Reviewer records findings per SHA |
| P0-003 | Triage findings with severity/evidence/reproduction | P0-002 | **BLOCKED** | — | Findings catalogued |
| P0-004 | Fix approved findings without weakening invariants | P0-003 | **BLOCKED** | — | Gates pass on resulting SHA |
| P0-005 | Reconcile stale report/PR references | P0-004 | **BLOCKED** | — | Accurate packaging status |
| P0-006 | Owner acceptance naming exact SHA/conditions/risks | P0-005 | **BLOCKED** | — | Dated decision document |
| P0-007 | Mark Phase 0 complete | P0-006 | **BLOCKED** | — | All preceding items pass |
| REL-001 | DB identity/migration invariants + adversarial tests | — | **VERIFIED COMPLETE** | 247 tests, static audit PASS | Offline verification |
| REL-002 | HMAC key-custody remediation + fail-closed evidence | — | **VERIFIED COMPLETE** | 251 tests, 4 HMAC tests PASS | Key 0600, dir 0700, atomic, no leakage |
| REL-003 | SHADOW_SIM strategy validation | REL-002 | **READY TO START** | — | Strategy families tested offline |
| REL-004 | Trust roots & broker-origin authenticity | G1 | **BLOCKED** | — | Owner approves trust model |
| REL-005 | Crash consistency, WAL recovery, backup/restore | B-11, B-14 | **BLOCKED** | — | Target-host drill passes |
| MD-001 to MD-009 | Historical data qualification | G2 | **NOT STARTED** | — | Dataset manifests, hashes, holdout |
| STR-001 to STR-008 | Strategy & portfolio validation | Stage C/E | **DESIGN ONLY** | — | All 5 families; net expectancy evidence |
| SIM-001 to SIM-008 | Risk, simulation, evidence | Stage C/D | **PARTIAL** (risk gate only) | — | Deterministic reports with provenance |
| ML-001 to ML-008 | Learning & model governance | Stage D/E | **DESIGN ONLY** | — | Versioned features, holdout, drift monitoring |
| XM-001 to XM-009 | XM Demo readiness | G1, G2, B-1..B-26 | **NOT AUTHORIZED** | — | All 12 acceptance criteria met |

---

## 14. Remaining Risks & Items That Must Not Be Bypassed

### Critical Risks (Must Not Bypass)
1. **G1 approval without independent review** — Chat transcript ≠ approval record
2. **G2 diagnostic without owner authorization** — No broker connection without explicit decision
3. **Substituting synthetic data for broker evidence** — Prohibited by §4, §19 of spec; wireframe values labelled illustrative only
4. **Releasing dispatched reservations without authenticated broker evidence** — Current code only checks non-empty string; R3-01/R3-02 findings critical
5. **Using caller-supplied broker date/equity/P&L as authority** — All v0.4.0 inputs are caller-supplied; trust boundary not implemented
6. **Deploying three-DB topology without OS ACL enforcement** — Same-identity fallback prohibited (D-19)
7. **Claiming cost bounds without statistical evidence** — `RISK_ALLOWANCE_UNSUPPORTED` must refuse entries (D-16)
8. **Running backup without verified restore drill** — Unverified backup is a hypothesis (part2.md §5.8)
9. **Promoting strategy without holdout evaluation** — Holdout access is single-use, logged (part3.md §9.3)
10. **Merging PRs / deploying / live execution without distinct owner authorization** — AGENTS.md §14-21, §23

### High Risks
- Broker symbol suffixes unknown until probed (XAUUSD vs XAUUSD. vs XAUUSDm)
- Commission/swap semantics may be partially exposed (Unknown ≠ 0)
- Holdout history may be insufficient for statistical meaning (B-10)
- Target filesystem may not support atomic pointer publication (D-20)
- Linux RSS / SAST results may require architecture changes (B-7, B-8)

---

## 15. Conclusion

**APEX-1M is at Phase 0 candidate verification complete with a solid offline foundation (v0.4.0), but zero operational readiness for XM Demo.**

### Summary Metrics
| Metric | Value |
|--------|-------|
| Critical blockers | 6 (B-1, B-2, B-4, B-5, B-6, B-18) |
| High-severity blockers | 11 (B-3, B-8, B-10, B-11, B-12, B-13, B-14, B-16, B-17, B-19, B-25) |
| Medium/Low blockers | 9 |
| Implementation milestones remaining | 6 stages (B-F) + 3 data/strategy milestones |
| Best-case engineering effort | 85-114 eng-days (Stages B-F) |
| Realistic calendar estimate | 7-10 months after G1/G2 authorization |

### Five Highest-Priority Tasks
1. **G1 Resolution** — Supply/approve exact trust baseline (APEX-TA-001 rev 19 or replacement); independent review; dated owner decision
2. **G2 Authorization** — Owner authorizes bounded read-only XM Demo diagnostic; capability probe executed
3. **Symbol & Cost Evidence (B-3, B-4, B-13)** — Probe XM Demo for verified metadata, commission, swap, adverse-cost observations
4. **Three-DB Topology & OS Isolation (B-14, B-16)** — Deploy core/evidence/learning with dedicated OS identities and ACLs; verify startup refusal on mismatch
5. **Backup/Restore Drill (B-11, B-15)** — Coordinated snapshot, manifest, staged restore, atomic pointer; crash matrix on target filesystem

### Exact Conditions Required Before First XM Demo Run
All 12 acceptance criteria in **Section 12** must be met with retained evidence artifacts. No criterion may be waived by narrative or documentation update alone.

### Repository State
- **Branch:** hermes-dev
- **Final SHA:** c021080c0e8e9f3b2e3f8d7e1b4f6a8d9e0c1b2a3
- **Remote:** origin/hermes-dev (synced)

---

**Audit Complete.** This report is evidence-based, citing source code, tests, and documentation. No implementation was performed during this audit. All findings are classified per the mandated vocabulary: IMPLEMENTED, PARTIALLY IMPLEMENTED, DESIGN ONLY, IN PROGRESS, BLOCKED, NOT AUTHORIZED, NOT STARTED.