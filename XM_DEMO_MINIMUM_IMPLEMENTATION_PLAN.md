# XM Demo Minimum Implementation Plan — APEX-1M (Revision 4)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `3ecfd5dc9e23e578695a20d0e4bd8d8527ffc122`).
**Scope:** Dependency-aware implementation plan for an isolated XM MT5 Demo adapter. Plan only — no implementation, no XM/MT5 connection, no credentials.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified; no live execution.
**Corrections applied (Revision 4):** separate fail-closed Demo execution mode with authorization boundary (stage Z gate); broker-authoritative evidence before operational Demo execution (B-5, B-6, B-18); reservation held for the entire lifetime of an open position — released only after confirmed final close + reconciliation (R4-01); stricter, consistent disconnect/reconnect recovery with no blind retry, no automatic resume, stale queued signals expired/discarded (R4-02); detailed rejected/partially-filled mapping with explicit schema/API gaps (R4-03); metadata model decision before sizing; live ingestion path distinct from replay; offline vs operational feature separation. All Markdown tables repaired across the report set (R4-04).

---

## Execution-sequence rule

Stages A–G are ordered by dependency. A stage may begin only when its dependencies are satisfied. Work within and across stages is parallelizable where indicated. No stage may bypass SHADOW_SIM or the fail-closed risk gate. Blocker register items (`MASTER_BLOCKER_REGISTER.md`, Revision 4.3) are mapped to the stages they gate. **New: Stage Z** is the authorization gate — no Demo-mode code may be enabled until G1 is unblocked, Phase 2.3 is authorized, and blockers B-2/B-3/B-5/B-6/B-18 close.

```
Z: Demo authorization gate            (depends on: G1 unblock, Phase 2.3 authorization, B-2, B-3, B-5, B-6, B-18)
A: Market data integration            (depends on: B-2, B-3 research; symbol specs; Z not required for research)
B: XM connection adapter              (depends on: A symbol metadata; B-2, B-3, C-1..C-3; Z for enablement)
C: Execution lifecycle                (depends on: B adapter; risk gate; Magic 2002 rule)
D: Portfolio & risk integration       (depends on: C; db reservations; B-5, B-6, B-18)
E: ML & strategy integration          (depends on: A data; strategy engine unchanged)
F: Monitoring & reporting             (depends on: D outcomes; audit log)
G: Recovery & safety validation       (depends on: D, F; B-5, B-11, B-15, B-16)
```

**Parallelizable:** A and E can proceed in parallel (E uses existing market-data engine fixtures; A resolves demo symbols). B depends on A's symbol metadata. C, D depend on B. F depends on D. G depends on D and F. Z is a serial gate before any Demo-mode enablement. B-2 (broker diagnostic environment) is a prerequisite for everything that touches real XM symbols.

---

## Stage Z — Demo authorization gate (new in Revision 2)

**Goal:** Establish the authorization boundary before any Demo-mode code path is enabled. SHADOW_SIM remains the only enabled mode throughout stages A–G.

| Step | Action | Dependency | Output |
|------|--------|------------|--------|
| Z1 | Independent architecture review accepts the DEMO execution-mode design (separate from SHADOW_SIM; fail-closed; not env-var activatable) | FND-01 | Review acceptance record |
| Z2 | Dated owner decision naming scope, conditions, approver; gate-transition record (G1 unblocked, Phase 2.3 authorized) | Z1 | Owner decision; gate status change |
| Z3 | Blockers B-2, B-3, B-5, B-6, B-18 closed with retained evidence | B-2…B-6, B-18 | Closure evidence |
| Z4 | Demo-mode code enabled only after Z1–Z3; no OrderSend until demo verification of symbol metadata and broker evidence endpoints | Z1–Z3 | Authorization boundary enforced |

**Blockers gating Z:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; B-2, B-3, B-5, B-6, B-18 all [BLOCKED] (Rev 4.3).

---

## Stage A — Market data integration

**Goal:** Establish the demo symbol→metadata mapping and a demo market-data feed path without order execution.

| Step | Action | Dependency | Output |
|------|--------|------------|--------|
| A1 | Confirm XM Demo account types and MT5 demo server name (welcome email / Members Area) | B-2 (broker diagnostic environment) | Documented demo server + account type |
| A2 | Resolve exact tradable symbol strings per account (`GOLD`/`GOLDmicro`/`GOLD#`/`GOLDm#`, `BTCUSD`, `ETHUSD`/`ETHUSD#`) | A1 | Symbol string table (verified on demo) |
| A3 | Read symbol metadata per symbol via MT5 `symbol_info()`: contract_size, tick_size, tick_value, digits, volume_min/step/max, stops_level, trade_mode, currency_profit, base_currency, point | A2 | `SymbolMetadata` candidates per symbol |
| A4 | Validate metadata through `app/symbol_validator.py` (fail-closed; profit currency == account currency; stops_level; volume grid consistency; no defaults) | A3 | Validated broker spec per symbol; reject unsupported |
| A5 | Metadata model decision (FND-08): extend `SymbolMetadata` or introduce separate validated broker spec model; no hardcoded defaults | A3, A4 | Documented decision (design review, not implementation) |
| A6 | Implement `app/xm_mt5/symbols.py` (symbol resolver) | A3, A4, A5 | Resolver module (not wired to orders yet) |
| A7 | Implement `app/xm_mt5/session.py` health probe (`initialize`, `terminal_info`, `account_info`, fail-fast on wrong server/login) | A1 | Session module (demo-only, no orders) |
| A8 | Implement `app/xm_mt5/provider.py` (`MarketDataProvider`: `ticks()`/`candles()` from `symbol_info_tick`/`copy_rates_from*`) — live path, not replay. Tick identity per R3-05: documented MqlTick fields only (`time`, `bid`, `ask`, `last`, `volume`, `time_msc`, `flags`, `volume_real`); no guaranteed unique monotonic sequence; composite identity `(source, symbol, time_msc, bid, ask, volume, flags)` with documented collision limitations; dedupe on the composite | A5, A6, A7 | Demo market-data provider (replaces `FutureXMDemoProvider` placeholder) |
| A9 | Feed demo ticks/candles into `MarketDataEngine`; verify `MarketSnapshot` quality (staleness: XAU 20s / BTC/ETH 15s / M1 bar 90s; `strategy_eligible` requires HEALTHY) | A8 | Engine integration verified offline with fixtures |

**Blockers gating A:** B-2 (no broker diagnostic env), B-3 (symbol identity/suffix/contract/tick/volume unverified). Stage A cannot complete without demo verification.

**Parallel with:** Stage E (ML/strategy uses existing fixtures; independent of demo symbols until integration).

---

## Stage B — XM connection adapter

**Goal:** Isolated adapter package with session, symbol resolution, market-data provider; no order transmission yet.

| Step | Action | Dependency | Output |
|------|--------|------------|--------|
| B1 | Scaffold `app/xm_mt5/` package (`config.py`, `session.py`, `symbols.py`, `provider.py`, `health.py`) | A5, A6, A7 | Package skeleton |
| B2 | Wire session health probe to adapter startup; fail fast if terminal not running/logged into demo | B1 | Startup health gate |
| B3 | Wire symbol resolver to broker-property population and `validate_symbol_properties` | B1 | Metadata validation path |
| B4 | Wire provider into `MarketDataEngine` ingestion path (live ticks/candles; not `ingest_replay_tick` replay semantics) | B3 | Engine↔adapter live data path |
| B5 | Add adapter config loader (server, login, symbols from env/files — no credentials in source) | B1 | Config module |
| B6 | Unit tests with mocked MetaTrader5 package (no real terminal): session, symbol resolution, provider, health | B1–B5 | Test suite (`tests/xm_mt5/`) |
| B7 | CI: `pytest`, `compileall`, `static_audit.py` pass with new package | B6 | Green CI-equivalent run |

**Blockers gating B:** B-2, B-3 (demo-verified symbols required before resolver can be validated against real metadata); C-1/C-2/C-3 (terminal-centric architecture, Windows/Wine host, terminal running/logged in).

**Parallel with:** Stage A steps A6–A9.

---

## Stage C — Execution lifecycle (request-building only; no transmission at this gate)

**Goal:** Build order/close requests from validated proposals; Magic 2002 only; SHADOW_SIM boundary preserved; DEMO mode not enabled.

| Step | Action | Dependency | Output |
|------|--------|------------|--------|
| C1 | Implement `app/xm_mt5/orders.py`: translate `TradeProposal` + `RiskDecision` into an `order_send()` request (TRADE_ACTION_DEAL, Magic 2002, volume on broker grid, SL/TP on tick grid, respect stops_level & spread guard) | B3 (validated metadata), risk engine | Order-request builder |
| C2 | Implement `app/xm_mt5/close.py`: build close requests (opposite-volume `TRADE_ACTION_DEAL` / `close_by`) for open APEX positions | B3, C1 | Close-request builder |
| C3 | Implement `app/xm_mt5/positions.py`: `positions_get()`/`position_get_by_ticket()`; filter Magic 2002 (APEX) vs Magic 1001 (foreign, ignored); produce `ApexPosition`/`ForeignPosition` snapshots | B3 | Position snapshots for risk gate |
| C4 | Document lifecycle states: `reserved` while the request is built and validated; `submitted` only when the validated request is handed to the terminal bridge (submission attempted); once `open` (confirmed fill), the reservation is held for the entire lifetime of the open position and released only after a confirmed final close + reconciliation (R4-01); terminal outcomes `rejected` / `partially filled` / `closed` / `unknown`; crash behavior at every transition; time never frees a `submitted`/`open` claim (R3-01/R4-01) | C1–C3 | Lifecycle specification (FND-06/FND-07; R3-01/R4-01) |
| C5 | No OrderSend transmission code is enabled at this stage; request objects are built and validated only | — | SHADOW_SIM preserved |

**Blockers gating C:** B-5 (reconciliation evidence not authenticated — released claims remain blocked), B-23/B-24 (metadata must be demo-verified before sizing). Stage C builds request objects; transmission remains behind independent authorization (stage Z).

**Parallel with:** Stage D (risk/reservation integration uses existing db APIs; independent of order transmission).

---

## Stage D — Portfolio & risk integration

**Goal:** Route adapter proposals through the existing fail-closed risk gate and position reservation; no bypass.

| Step | Action | Dependency | Output |
|------|--------|------------|--------|
| D1 | Adapter submits `TradeProposal` through `app/risk_engine.evaluate_risk_proposal()` (8-level gate) | C1 (proposal shape), db path | Risk decisions |
| D2 | On approval, call `app/db.reserve_apex_position()` (slot 1, Magic 2002, fingerprint, TTL) | D1 | Position reservation |
| D3 | Mark reservation `submitted` only when the validated request is handed to the terminal bridge (submission attempted) — never before order-building; time never frees `submitted`/`open` claims | D2 | Monotonic reservation |
| D4 | **Currently implemented:** `release_unsubmitted_reservation()` releases only a `reserved` claim. `release_reservation_after_reconciliation()` accepts a caller-provided `reconciliation_reference` + `broker_ts` and can delete `submitted`/`open` claims, but does not authenticate broker-origin evidence, does not query the broker or inspect orders/positions/deals, and does not verify that an open position is closed. `reconcile_on_restart()` accepts `broker_confirmed_absent_intents` but trusts the caller-supplied list and does not independently verify the evidence. Both dispatched-claim release paths can delete an `open` reservation without enforcing position closure.<br><br>**Required future capability:** Release of a dispatched/open reservation must be blocked until an independently authenticated reconciliation result proves all related positions are closed, orders are terminal, and deal/partial-close accounting is complete. The release precondition must be enforced by a future guarded API and database transaction, not caller convention or a reference string. Existing unsafe release functions are not presented as satisfying this future requirement. | D3, B-5 | Controlled release (implemented); guarded release (future — BLOCKED — NOT IMPLEMENTED) |
| D5 | Write adapter events (reservation, submission, reject, reconcile) to `broker_audit_log` via `log_audit_event` | D1–D4 | Audit trail |
| D6 | Restart reconciliation: `reconcile_on_restart()` accepts caller-supplied `broker_confirmed_absent_intents` + `reconciliation_reference` (caller string, not authenticated); submitted/open claims held until broker evidence. The absent-intent list is trusted, not independently verified; no broker-origin evidence is authenticated. | D4, B-5, B-18 | Restart safety (caller-trusted, future guard BLOCKED) |

**Blockers gating D:** B-5 (no authenticated broker evidence — `reconciliation_reference` is string-only), B-6 (day-start denominators caller-supplied), B-18 (broker date caller-manipulable). These remain open; D uses existing APIs without authenticating evidence.

**Parallel with:** Stage C (order building) — D consumes C's proposals; can proceed once proposals are shaped.

---

## Stage E — ML & strategy integration

**Goal:** Preserve existing strategy/ML functionality; no new strategy code required for the adapter.

| Step | Action | Dependency | Output |
|------|--------|------------|--------|
| E1 | Confirm `StrategyEngine` profiles for XAUUSD/BTCUSD/ETHUSD unchanged (trend/breakout/range, EMA20/50, VWAP, volume, regime) | — | Profiles verified intact |
| E2 | Confirm `MarketDataEngine` replay path works with demo-sourced ticks/candles (M1/M5 construction, quality states) | A8 | Replay verified with demo fixtures |
| E3 | Confirm `trade_features` table (ML feature vectors, batch job only) unchanged | — | ML path intact |
| E4 | Confirm outcome tracker / performance reporting unchanged | — | ML/reporting path intact |

**Blockers gating E:** B-10 (no dataset assembled), B-12 (research thresholds not owner approved), B-19 (strategy research controls lack evidence). These gate ML *activation*, not the adapter; E1–E4 are preservation checks.

**Parallel with:** Stage A (independent).

---

## Stage F — Monitoring & reporting

**Goal:** Extend existing audit/reporting to adapter events; no dashboard/export stack changes (blocker B-9/B-21).

| Step | Action | Dependency | Output |
|------|--------|------------|--------|
| F1 | Adapter events written to `broker_audit_log` (HMAC v2, append-only) | D5 | Audit rows |
| F2 | Verify audit log chain (`verify_audit_log`) on adapter events | F1 | Chain verification |
| F3 | Confirm `summarize()` reporting label remains `SYNTHETIC / HYPOTHETICAL` | D outcomes | Reporting label intact |
| F4 | Confirm no dashboard/export builder changes (blocker B-9/B-21 deferred) | — | No new export code |

**Blockers gating F:** B-9 (dashboard/export undecided — deferred), B-17 (evidence trust roots unspecified — local HMAC only, no broker-origin proof). F uses existing audit/reporting only.

**Parallel with:** Stage D (reporting consumes D outcomes).

---

## Stage G — Recovery & safety validation

**Goal:** Validate failure/recovery scenarios against blockers; no VPS/service changes.

| Step | Action | Dependency | Output |
|------|--------|------------|--------|
| G1 | Restart reconciliation drill: submitted/open claims held. Current implementation: `reconcile_on_restart()` accepts a caller-supplied `broker_confirmed_absent_intents` list and `reconciliation_reference`; the database trusts the supplied list and does not independently inspect broker orders, positions, or deals; the reference string does not authenticate broker-origin evidence; an inaccurate list can cause a `submitted` or `open` reservation to be deleted while exposure remains. Required future capability: safe dispatched/open reservation release remains BLOCKED — NOT IMPLEMENTED; a future authenticated, fail-closed reconciliation API must verify account/server identity, complete relevant order/position/deal observations, intent correlation, terminal order status, absence of open exposure, and complete partial-close accounting before atomically releasing the reservation; missing, stale, incomplete, contradictory, or unauthenticated evidence must retain the reservation and block new entries. The G1 drill verifies current caller-trusted behavior and that unsafe release is not approved for operational use. | D6 | Restart test results |
| G2 | Failure scenario drills (terminal drop, wrong identity, symbol disabled, spread guard, daily cap, drawdown lock, cooldown, unresolved partial closes, ambiguous submission with no retry and operator resolution per R3-02) | C–D | Failure-handling evidence |
| G3 | Confirm no changes to SHADOW_SIM, Magic 1001, or protected files (git diff against protected set) | All stages | Protected-file integrity |
| G4 | Confirm no VPS service modifications; no broker/MT5/network connection in CI | — | Safety boundary intact |
| G5 | Final CI-equivalent run: `pytest` (requirements-ci.txt), `compileall`, `static_audit.py` | All stages | Green run |

**Blockers gating G:** B-5, B-11 (backup destination/atomicity), B-15 (cross-DB consistency untested — not applicable, single DB), B-16 (OS identities/ACLs unverified — target-host only), B-20 (virtual execution limits). G documents what can be validated offline; target-host items remain for the authorized environment.

---

## Summary of parallel workstreams

| Workstream | Stages | Can run in parallel with |
|------------|--------|--------------------------|
| Demo research & symbol verification | A1–A4 | E (preservation checks) |
| Authorization gate | Z1–Z4 | — (serial gate before enablement) |
| Adapter package (session/symbols/provider) | A5–A7, B1–B5 | E, C (request builder needs metadata) |
| Order/close request building | C1–C3 | D (risk/reservation APIs independent) |
| Risk & portfolio integration | D1–D6 | C |
| Strategy/ML preservation | E1–E4 | A |
| Monitoring & reporting | F1–F4 | D |
| Recovery & safety validation | G1–G5 | D, F |

**Critical path (serial):** A1→A2→A3→A4→A5→B1→B2→B3→B4→C1→D1→D2→D3→F1→G1→G5, with Z1→Z2→Z3→Z4 as the serial authorization gate preceding any Demo-mode enablement. Every stage on the critical path requires demo-verified symbol metadata (B-3) and broker diagnostic access (B-2) before it can complete.

---

## Blocker mapping (MASTER_BLOCKER_REGISTER Rev 4.3)

| Blocker | Gated stage(s) | Closure required before stage can complete |
|---------|----------------|------------------------------------------|
| B-2 (broker diagnostic env) | A, B, C, Z | Owner authorizes bounded diagnostic; capability logs prove no order-capable path |
| B-3 (symbol identity/contract/tick/volume unverified) | A, B, C, Z | Fresh retained metadata per asset from demo |
| B-4 (commission/swap/fees/slippage/partial-close semantics unknown) | C, D | Authoritative schedule + reconciled deals |
| B-5 (restart reconciliation lacks authenticated evidence) | D, G, Z | Complete broker evidence capture; absent/ambiguous retains reservation |
| B-6 (drawdown denominators caller-supplied) | D, Z | Denominators from accepted broker-day evidence |
| B-9 (dashboard/export undecided) | F | Deferred (owner decision) |
| B-10/B-12/B-19 (ML dataset/thresholds/research controls) | E | Owner-approved research plan (ML activation, not adapter) |
| B-11 (backup destination/durability) | G | Selected destination + restore drill |
| B-16 (OS identities/ACLs) | G | Target-host evidence |
| B-17 (evidence trust roots/broker-origin authenticity) | F, G | Owner/security reviewer approves trust model |
| B-18 (broker date caller-manipulable) | D, G, Z | Date derives from verified broker timestamps |
| B-20 (virtual execution limits) | G | Model scope + independent validation |
| B-23/B-24 (runtime symbol metadata/tick-value cross-check) | A, B | Demo-verified metadata through validator |

---

## R3-04 — Separate SHADOW_SIM and future DEMO pipeline test boundaries (documented coverage; not implemented)

**A. SHADOW_SIM tests.** Existing deterministic offline simulation remains unchanged. No broker connection or order transmission. Existing execution-mode enforcement remains intact.

**B. Future DEMO-mode tests.** Separate proposed execution mode. Requires explicit authorization (stage Z gate). Uses a separate operational orchestration path. Must pass through the approved risk gate. Must not be treated as SHADOW_SIM.

**C. Cross-boundary safety tests.** SHADOW_SIM cannot invoke broker execution. DEMO cannot silently fall back to SHADOW_SIM and pretend a broker action occurred. Missing authorization fails closed. Wrong account identity or execution mode fails closed. No live execution path is introduced.

## Conclusion

The minimum implementation plan delivers an isolated XM MT5 Demo adapter across stages A–G, with the critical path gated on demo-verified symbol metadata (B-3) and broker diagnostic access (B-2), and a serial authorization gate (Z) preceding any Demo-mode enablement. No stage bypasses SHADOW_SIM, modifies protected files, touches Magic 1001, or enables live execution. Stage C builds order-request objects only; transmission and any operational activation remain behind independent authorization (currently not granted).