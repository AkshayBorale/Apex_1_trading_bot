# XM Architecture Review Resolution — APEX-1M (Revision 4)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `3ecfd5dc9e23e578695a20d0e4bd8d8527ffc122`).
**Companion reports:** `XM_INTEGRATION_FEASIBILITY_REPORT.md` (Revision 4), `XM_SYMBOL_SPECIFICATIONS.md` (Revision 2, unchanged — no terminology change required), `XM_ADAPTER_ARCHITECTURE.md` (Revision 4), `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` (Revision 4), `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` (Revision 4).
**Historical records preserved:** `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` (Revision 2 record, FND-01…FND-12) and `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` (Revision 3 record, R3-01…R3-05) are kept unchanged in Git history. This document (Revision 4) supersedes its findings where they overlap and does not rewrite or erase previous findings.
**Scope:** Resolution register for Revision 4 of the independent architecture review of the proposed XM MT5 Demo adapter. Documentation and audit record only. No code implementation. No XM/MT5 connection. No order transmission. No merge. No deployment.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified.
**Safety status must remain:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM unchanged and only supported mode; DEMO a proposed future separate mode, not implemented or enabled.
**Finding status distinctions used:** Documentation corrected / Source implementation absent / Broker verification required / Blocked pending schema/API changes / Independent review pending.

---

## 1. Purpose and how to read this register

Revision 4 resolves four findings (R4-01…R4-04) identified in the independent Revision 3 review. For every finding this register gives:

- **Original defect** — what the review found wrong.
- **Why it matters** — capital-protection and system-correctness impact.
- **Exact documentation correction** — the precise change adopted.
- **Files and sections changed** — where the correction lives.
- **Actual repository source inspected** — source verified against the working tree.
- **Current schema/API capability** — what the existing code can and cannot safely do.
- **Remaining limitations** — gaps that remain.
- **Future implementation changes required** — documented only; not implemented in this revision.
- **Acceptance criteria** — what must hold before the capability is considered resolved.
- **Blockers that remain open** — blocker-register items retained.

No finding is marked "fully resolved" where the underlying source implementation is still missing or insufficient. File paths are relative to the repository root unless prefixed with the source tree `APEX-1M-Foundation-Remediated-v0.3.0/`. Every cited path was inspected in the working tree before this report was written.

---

## 2. Findings summary

| ID | Area | Status | Corrected in |
|----|------|--------|--------------|
| R4-01 | Reservation lifetime while position open | Documentation corrected; source implementation absent; blocked pending schema/API changes | `XM_ADAPTER_ARCHITECTURE.md` §6; `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` Stage C/D; Feature Matrix S-5 |
| R4-02 | Disconnect/reconnect recovery | Documentation corrected; source implementation absent; broker verification required | `XM_ADAPTER_ARCHITECTURE.md` §7; `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` Stage G2 |
| R4-03 | Rejected/partially-filled mapping | Documentation corrected; source implementation absent; blocked pending schema/API changes | `XM_ADAPTER_ARCHITECTURE.md` §8; `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` |
| R4-04 | Markdown table formatting | Documentation corrected (tables repaired and validated) | All six reports |

---

## 3. R4-01 — Reservation lifetime while position open (critical)

### Original defect

Revision 3 event 8 ("Position opened or partially filled") stated that a fully filled position's reservation may be released after reconciliation, even though the position is still open. This conflicts with:

- The one-concurrent-position invariant (`app/config.py` `max_concurrent_positions == 1`; `app/risk_engine.py` `P1: maximum one APEX position already open` at two gate locations), and
- Event 9's closure-based release.

Releasing a reservation while the position is still open would free the single slot, permitting a second APEX entry and breaking the one-position limit.

### Why it matters to capital protection and system correctness

A reservation is the mechanism that guarantees only one APEX position can exist at a time. If the slot is released as soon as a fill is acknowledged, nothing prevents a second order from being submitted while the first position is still open. That violates the agreed one-concurrent-position rule and the risk engine's `P1` guard, exposing the account to concurrent positions and double risk.

### Exact documentation correction

`XM_ADAPTER_ARCHITECTURE.md` §6 (R4-01) now states the core invariant explicitly:

> **A reservation representing an open APEX position must remain held for the entire lifetime of that open position.**

The reservation is not released merely because:
- the order was acknowledged,
- the order was filled,
- the position appeared in `positions_get()`, or
- an initial reconciliation completed.

Release is permitted only after a sufficiently authoritative reconciliation establishes that the APEX position is closed and all related orders/deals and partial-close accounting are resolved under the approved evidence policy (R3-02/R3-03).

The ten-event lifecycle table was reworked so that:
- Event 8 (full fill / position opened): transitions to `open`, reservation **held**, not released.
- Event 8b (partial fill): `partially_filled` not representable; claim retained; new entries blocked.
- Event 8c (partial close): position still open; reservation **not** released; unresolved partial closes block new entries.
- Event 9 (fully closed or rejected): release only after reconciliation-gated confirmation of final close.

The invariant is restated: `release_unsubmitted_reservation()` only operates on `reserved`, so a `submitted`/`open` claim can never be freed by timeout; the one-position limit is enforced by `app/risk_engine.py` `P1` while any APEX position is open.

### Files and sections changed

- `XM_ADAPTER_ARCHITECTURE.md` §6 (lifecycle table events 8/8b/8c/9, core invariant, schema-limitation note).
- `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` Stage C4 and Stage D3/D4 (reservation held for open-position life; `submitted` marked at hand-off, not before order-building).
- `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` S-5 (reservation held for full open-position life).

### Actual repository source inspected

- `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py`: `max_concurrent_positions: int = 1`; `POSITION_RESERVATION_TTL_SECONDS = 30.0` (broker-time lease before submission only).
- `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py`: `if len(apex_positions) >= _config.RISK_LIMITS.max_concurrent_positions:` → `P1: maximum one APEX position already open` (lines ~140 and ~277).
- `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py`: `position_reservations.state` CHECK `IN ('reserved','submitted','open')`; `transition_position_reservation` allows reserved→submitted, submitted→open only; `release_unsubmitted_reservation()` deletes only WHERE state=`reserved`; `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts, db_path=None)` requires state in {'submitted','open'} plus a `reconciliation_reference` (≤200 chars) and `broker_ts` — it takes no `broker_confirmed_absent_intents`, queries no broker, inspects no positions/orders/deals, authenticates nothing, and writes `RESERVATION_RECONCILED` before deleting the reservation; `reconcile_on_restart(db_path, conn, broker_trade_date, broker_ts, broker_confirmed_absent_intents, reconciliation_reference)` is the API that accepts an absent-intent collection.

### Current schema/API capability

Schema v8 can represent `reserved`, `submitted`, `open`. It **cannot**:
- Enforce that an `open` reservation is released only after the position is confirmed closed (no position-closed precondition on release).
- Distinguish `partially_filled`, `partially closed`, `fully closed`, or `reconciled` at the reservation level.
- Prevent a caller from invoking `release_reservation_after_reconciliation()` on an `open` claim while the position is still open — that enforcement is policy, not code.

### Remaining limitations

- The DB does not enforce the open-position lifetime hold; it must be implemented by the adapter's reconciliation gate plus future schema/API changes.
- `release_reservation_after_reconciliation()` can technically be called on an `open` claim today; the docs now prohibit it until confirmed close, but code does not enforce it.

### Future implementation changes required (documented only — not implemented)

- Extend `position_reservations.state` CHECK or add a sidecar to represent `partially_filled`/`closed`/`unknown`; add broker correlation columns to `order_intents`.
- Add a release precondition verifying the APEX position is closed before an `open` claim is freed.
- Add APIs: `mark_submission_attempted(intent_id)`, `record_broker_outcome(...)`, `reconcile_on_restart()` requiring an authenticated broker snapshot.
- All behind blockers B-2/B-3/B-5/B-6/B-18 and the DEMO authorization boundary. **Not implemented.**

### Acceptance criteria

- Every lifecycle event has an explicit "may the reservation be released?" answer; event 8 (full fill) answers **No**.
- No document states that a filled position's reservation may be released merely on fill or acknowledgement.
- The one-position limit (`P1`, `max_concurrent_positions == 1`) is described as blocking any second entry while a position is open.

### Blockers that remain open

B-5 (authenticated restart reconciliation evidence), B-18 (broker date authority).

---

## 4. R4-02 — Disconnect/reconnect recovery (critical)

### Original defect

Revision 3 contained inconsistent guidance:
- One section ("Network/terminal mid-session drop") said a drop should "pause order-building; queue; resume on reconnect."
- R3-02 correctly said ambiguous submitted orders must retain their reservation, stop new entries, and reconcile before resuming.

The "resume on reconnect" language risked describing reconnect as automatic permission to resume execution, and could permit blind retry or stale queued-signal replay after a disconnect.

### Why it matters to capital protection and system correctness

A disconnect in the middle of a submission leaves the outcome ambiguous — the broker may have accepted the order. Automatically resuming or retrying on reconnect could submit a duplicate order for a position the broker already holds, or release a slot while a broker order is live. Either case breaches the one-position limit and risks duplicate execution.

### Exact documentation correction

`XM_ADAPTER_ARCHITECTURE.md` §7 now states a stricter, consistent disconnect/reconnect policy:

1. On terminal/network disconnect, immediately stop new order submissions.
2. Any request already handed to the terminal bridge is treated as potentially accepted unless conclusively classified.
3. Retain every reservation associated with a possibly submitted order.
4. Do not blindly retry.
5. Do not release submitted/open claims based on timeout or missing local observations.
6. On reconnect, verify terminal identity, account identity, server, permissions, and health before any operational activity.
7. Reconcile outstanding orders, positions, deals, and account state before considering new entries.
8. If the outcome remains ambiguous, retain the reservation and keep new entries blocked.
9. Require operator intervention if reliable classification cannot be established.
10. Never automatically replay stale queued trading signals after reconnect. A queued signal must be expired or discarded per documented policy and, if appropriate, re-evaluated from fresh market data and a fresh risk decision only after reconciliation has completed.

A new failure/recovery scenarios table (R4-02) specifies, for each scenario, whether entries remain blocked and whether the reservation remains held:

| Scenario | Reservation held? | New entries blocked? |
|----------|-------------------|----------------------|
| Disconnect before terminal hand-off | Yes — claim still `reserved` | Yes |
| Disconnect during hand-off | Yes — claim `submitted` | Yes |
| Terminal accepted request, response lost | Yes — claim `submitted` | Yes |
| Terminal restarted with unresolved submitted claim | Yes — claim `submitted`/`open` | Yes |
| Reconnect with matching broker order | Yes (until classified) | Yes until classified |
| Reconnect with matching position | Yes — claim `open` | Yes — `P1: maximum one APEX position already open` |
| Reconnect with partial-fill evidence | Yes | Yes — unresolved partial closes block new entries |
| Reconnect with no matching observation, incomplete history | Yes — claim `submitted` | Yes |
| Reconnect with contradictory/insufficient evidence | Yes | Yes |

Reconnect is never automatic permission to resume execution. Queued signals are expired or discarded, never auto-replayed.

### Files and sections changed

- `XM_ADAPTER_ARCHITECTURE.md` §7 (stricter policy + failure/recovery scenarios table).
- `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` Stage G2 (failure drills reference R4-02).

### Actual repository source inspected

- `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py`: `reconcile_on_restart()` sets `reservation_requires_broker_reconciliation=true` for `submitted`/`open` claims; release requires `broker_confirmed_absent_intents` + `reconciliation_reference`.
- `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py`: `P1: maximum one APEX position already open` blocks new entries while `len(apex_positions) >= 1`; stale unresolved closing deals block new entries (`P1: unresolved closing deals exceed the reconciliation window`).

### Current schema/API capability

Schema v8 cannot represent `unknown`/`ambiguous` as a distinct reservation state; the claim stays `submitted`. No existing API auto-retries or auto-resumes on reconnect — all such behavior is absent by design (no implementation exists).

### Remaining limitations

- Reconciliation still relies on `broker_confirmed_absent_intents` + caller `reconciliation_reference` (not broker-authenticated — blocker B-5).
- No code exists for the reconnect identity/permission/health verification sequence; it is planned in `app/xm_mt5/health.py`/`session.py` (not implemented).

### Future implementation changes required (documented only — not implemented)

- Reconnect health probe verifying terminal identity, account identity, server, permissions.
- Correlation-matching logic on `(magic, comment, symbol, volume, price window, time window)` with explicit `unknown` outcome.
- Queued-signal expiry/discard policy.
- All behind B-2/B-3/B-5 and stage Z. **Not implemented.**

### Acceptance criteria

- No document describes reconnect as automatic permission to resume execution.
- Every disconnect scenario retains the reservation and blocks new entries until reconciliation.
- Stale queued signals are never automatically replayed.

### Blockers that remain open

B-2 (broker diagnostic environment), B-3 (symbol metadata), B-5 (authenticated restart reconciliation evidence).

---

## 5. R4-03 — Rejected/partially-filled mapping (critical)

### Original defect

Revision 3 admitted schema v8 cannot represent several logical states, but some lifecycle descriptions still implied that existing APIs can complete transitions that are not safely represented. There was no per-outcome mapping distinguishing broker-rejected, accepted-not-filled, fully filled, partially filled, partially closed, fully closed, unknown, and reconciliation-completed outcomes.

### Why it matters to capital protection and system correctness

Conflating outcomes (e.g., treating rejection as proof no position exists, or a partial fill as a full fill, or a partial close as a completed trade) risks releasing a reservation while exposure remains, double-counting PnL, or submitting a duplicate order. Each outcome must map to an explicit, safely supported transition or be labeled BLOCKED.

### Exact documentation correction

`XM_ADAPTER_ARCHITECTURE.md` §8 (R4-03) now provides a detailed per-outcome mapping table. For each outcome it documents: logical state, existing `position_reservations` state, existing `order_intents.status`, existing trade/deal records, the exact existing API that can safely perform the transition, whether the reservation may remain held or be released, restart behavior, and whether additional schema/API support is required.

Key constraints honored throughout:
- `order_intents.status='rejected'` does **not** automatically make reservation release safe.
- Order rejection is **not** proof that no position or deal exists.
- A partial fill is **not** a full fill.
- A partial close is **not** a completed logical trade.
- A reservation is **not** released while any corresponding exposure or unresolved deal remains.
- A caller-provided string is **not** authenticated broker evidence (R3-03).
- Where the existing schema/API cannot safely express a transition, the outcome is labeled BLOCKED pending future schema/API changes.

### Files and sections changed

- `XM_ADAPTER_ARCHITECTURE.md` §8 (per-outcome mapping table + constraints).

### Actual repository source inspected

- `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py`: `position_reservations` CHECK constraint; `order_intents.status` (`pending`/`executed`/`rejected`/`expired`); `release_reservation_after_reconciliation()`; `reconcile_on_restart()`; `processed_deals`/`logical_trade_outcomes`/`executed_trades`.
- `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py`: unresolved-deal rejection gates; `P1: unresolved closing deals exceed the reconciliation window; new entries blocked`.

### Current schema/API capability

| Capability | Present? | Notes |
|------------|----------|-------|
| `reserved`→`submitted`→`open` monotonic transition | Yes | Enforced by `transition_position_reservation` |
| Release only `reserved` by timeout | Yes | `release_unsubmitted_reservation()` deletes only state=`reserved` |
| Release `submitted`/`open` on broker evidence | Yes | `release_reservation_after_reconciliation()` — but no position-closed precondition |
| Distinct `partially_filled`/`reconciled`/`unknown` reservation state | No | CHECK constraint lacks them |
| Broker correlation columns (ticket/deal/position/comment) on `order_intents` | No | Not present in schema v8 |
| Authenticated broker-evidence release precondition | No | `reconciliation_reference` is a caller string (B-5) |

### Remaining limitations

- No transition is safely representable for `partially_filled`, `reconciled`, or `unknown` at the reservation level.
- Release of an `open` claim is not gated on confirmed position close in code.
- Broker origin of evidence is not authenticated (B-5/B-18).

### Future implementation changes required (documented only — not implemented)

- Add `partially_filled`/`closed`/`unknown`/`rejected` to `position_reservations.state` (or sidecar `submission_outcome`).
- Add broker correlation columns to `order_intents`.
- Add intent-outcome/ambiguous-submission evidence table keyed by `intent_id`.
- Add release precondition verifying position closed before freeing an `open` claim.
- All behind B-2/B-3/B-5/B-6/B-18 and stage Z. **Not implemented.**

### Acceptance criteria

- Every outcome has an explicit "may the reservation remain held / be released?" answer.
- No document equates order rejection with proof of no position/deal, partial fill with full fill, or partial close with completed trade.
- All schema/API-unsupported transitions are labeled BLOCKED with future requirements stated.

### Blockers that remain open

B-5 (authenticated restart reconciliation evidence), B-18 (broker date authority).

---

## 6. R4-04 — Markdown table formatting (high)

### Original defect

Revision 3 introduced malformed Markdown table delimiters, including rows such as `||| Component | Path | Role in adapter design |||` (triple leading/trailing pipes) and separator/header mismatches, across `XM_ADAPTER_ARCHITECTURE.md` and `XM_INTEGRATION_FEASIBILITY_REPORT.md`.

### Why it matters to capital protection and system correctness

Malformed tables are not a direct capital-protection risk, but they undermine the review record's reliability: misaligned columns can obscure or misstate lifecycle rules, recovery policies, and blocker mappings. A clean, machine-checkable table format is a prerequisite for an auditable architecture document.

### Exact documentation correction

All tables in the six changed reports were repaired so that every table has:
- a valid header row,
- a valid separator row,
- consistent column counts across all rows,
- no malformed leading/trailing pipe delimiters (`|||` reworded to avoid literal pipe runs inside cells).

Validation was performed with a custom Python parser (`.hermes/cache/scratch/validate_md_tables.py`) that ignores fenced code blocks, checks header presence, separator validity, and per-row column counts.

### Files and sections changed

- `XM_ADAPTER_ARCHITECTURE.md` — all 10 tables rewritten with correct `|` delimiters.
- `XM_INTEGRATION_FEASIBILITY_REPORT.md` — all 5 tables rewritten with correct `|` delimiters.
- `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md`, `APEX1M_FEATURE_COMPLETENESS_MATRIX.md`, `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md`, `XM_ARCHITECTURE_REVIEW_RESOLUTION.md`, `XM_SYMBOL_SPECIFICATIONS.md` — inspected; already clean (0 errors). `XM_SYMBOL_SPECIFICATIONS.md` not modified (no defect found).

### Actual repository source inspected

None required for this formatting correction; all tables are documentation-only.

### Current schema/API capability

N/A (documentation formatting only).

### Remaining limitations

None — all tables validated clean.

### Future implementation changes required (documented only — not implemented)

None.

### Acceptance criteria

- Custom parser reports 0 errors across all changed reports (column counts, header, separator, no malformed delimiters).

### Blockers that remain open

None.

---

## 7. Markdown table validation results

Validated with `.hermes/cache/scratch/validate_md_tables.py` (ignores fenced code blocks; checks header, separator, per-row column counts, malformed delimiters):

| Report | Tables | Rows checked | Errors |
|--------|--------|--------------|--------|
| `XM_ADAPTER_ARCHITECTURE.md` | 10 | 95 | 0 |
| `XM_INTEGRATION_FEASIBILITY_REPORT.md` | 5 | 66 | 0 |
| `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` | 10 | 85 | 0 |
| `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` | 10 | 98 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` | 5 | 51 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` | 3 | 35 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` | 2 | 23 | 0 |
| `XM_SYMBOL_SPECIFICATIONS.md` | 7 | 96 | 0 |
| **Total** | **52** | **549** | **0** |

`git diff --check` passes with no trailing-whitespace errors (verified at delivery).

---

## 8. Cross-document consistency

The following terms were searched across all changed reports; every occurrence is consistent with the corrected lifecycle and recovery policy:

| Term | Consistency check |
|------|-------------------|
| `release_reservation` | Only `release_reservation_after_reconciliation()` (reconciliation-gated) and `release_unsubmitted_reservation()` (`reserved`-only). No document suggests releasing an `open` claim on fill/acknowledgement/timeout. |
| `submitted` | Marked only at hand-off to the terminal bridge (after order-building + validation), never before. Never released by timeout. |
| `partially_filled` | Marked as not representable in schema v8; claim retained; new entries blocked. |
| `partially_closed` | Position remains `open`; reservation not released; unresolved partial closes block new entries. |
| `reconciliation` | `release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts)` releases `submitted`/`open` on a recorded `reconciliation_reference` alone (no absent-intent collection, no broker query); `reconcile_on_restart(..., broker_confirmed_absent_intents, reconciliation_reference)` releases absent intents named by the caller; the `reconciliation_reference` labels evidence but does not authenticate it (R3-03). |
| `ambiguous` | Outcome remains `unknown`; reservation retained; new entries blocked; operator resolution required. Absence never inferred from silence. |
| `disconnect` / `reconnect` | Stop new submissions; retain reservations; no blind retry; verify identity/account/server/permissions/health; reconcile before new entries; stale queued signals expired/discarded, never auto-replayed. |
| `queue` / `retry` | No automatic resume/retry on reconnect; queued signals expired or discarded per policy. |
| `position already open` | `P1: maximum one APEX position already open` (`max_concurrent_positions == 1`) blocks any second entry while a position is open. |
| `MAX_CONCURRENT_POSITIONS` | = 1 in `app/config.py`; enforced in `app/risk_engine.py`. |
| `DEMO` | Proposed future separate mode, not implemented or enabled; not classified as SHADOW_SIM. |
| `SHADOW_SIM` | Only enabled mode; unchanged; not bypassed. |
| `G1` / `Phase 2.3` | G1 BLOCKED; Phase 2.3 NOT AUTHORIZED throughout. |

---

## 9. Feature and safety preservation

The full agreed APEX-1M scope remains represented in `APEX1M_FEATURE_COMPLETENESS_MATRIX.md`: XAUUSD/BTCUSD/ETHUSD; hybrid trend/breakout/range strategies; M5 direction and M1 entry; EMA20/EMA50/VWAP/volume indicators; ML prediction/training/learning (partially implemented, tables only); portfolio-level risk management; 0.5% risk per trade; minimum R:R 1:2; 2% daily drawdown lock; one concurrent position; maximum five trades per day; three consecutive losses → 30-minute cooldown; spread-to-SL ratio ≤ 20%; mandatory SL/TP; no martingale/grid/recovery sizing; broker reconciliation; monitoring/reporting; SQLite evidence; recovery/backup/restore/emergency controls; automated XM Demo execution as a future agreed capability, not yet implemented.

No future operational capability is marked implemented merely because offline simulation has similar functionality. G1 remains BLOCKED; Phase 2.3 remains NOT AUTHORIZED; SHADOW_SIM remains the only supported execution mode; DEMO remains a proposed future separate mode, not implemented or enabled.

---

## 10. Gate status and unresolved blockers

**Execution mode:** SHADOW_SIM only. `app/config.py` `ExecutionMode` = `SHADOW_SIM` / `LIVE_BLOCKED`; no `DEMO` mode implemented. `LIVE_BLOCKED` structural; `is_live_account_blocked()` returns True for any non-`SHADOW_SIM` env value.

**Authorization:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED. No owner decision, gate-transition record, or independent review acceptance exists for Demo execution.

**Blockers (`MASTER_BLOCKER_REGISTER.md` Rev 4.3) relevant to this review, all [BLOCKED]:** B-2, B-3, B-4, B-5, B-6, B-9, B-11, B-15, B-16, B-17, B-18, B-20, B-23, B-24, B-25, B-26.

**Unresolved after this revision:** every blocker above; DEMO execution-mode design (FND-01/R3-04/R4-02); metadata model option (a)/(b) (FND-08); XM Demo-account verification of all Demo-only values (§6 of `XM_SYMBOL_SPECIFICATIONS.md`; R3-02/R4-02 correlation guarantees; R3-05 terminal behavior).

**What this revision does not do:** no code implementation, no XM/MT5 connection, no credentials, no OrderSend, no order transmission, no modification of `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/symbol_validator.py`, `app/simulation/engine.py`, Magic 1001, SHADOW_SIM, VPS services, or execution boundaries; no merge; no deployment; no G1 or Phase 2.3 authorization; no new broker guarantees invented. All proposed future changes remain documentation only.

---

## 11. Validation notes

- Code-path verification: `app/db.py` schema v8 reservation states, `order_intents.status`, `make_intent_id()`, `release_unsubmitted_reservation()`, `release_reservation_after_reconciliation()`, `reconcile_on_restart()`; `app/risk_engine.py` `P1: maximum one APEX position already open` (`max_concurrent_positions == 1`); `app/config.py` `ExecutionMode`, `max_concurrent_positions`, `POSITION_RESERVATION_TTL_SECONDS`, `UNRESOLVED_DEAL_MAX_AGE_SECONDS` — all inspected in the working tree and match the claims in §3–§5.
- CI workflow: `.github/workflows/apex-offline-quality.yml` (working directory `APEX-1M-Foundation-Remediated-v0.3.0`): `pytest`, `compileall app tests tools`, `tools/static_audit.py`, `requirements-ci.txt` (pytest==8.4.2).
- Markdown table validation: 50 tables, 532 rows, 0 errors (see §7).
- Official MetaQuotes documentation consulted for MT5 tick/order structures (MqlTick, symbol_info_tick, copy_ticks_from/copy_ticks_range, MqlTradeRequest, MqlTradeResult, OrderSend, CopyTicks). All XM Demo-terminal behavior labeled requires-Demo-verification.
- Classification of claims: verified (repository source inspected), documented-API (official MetaQuotes docs), inferred (reasoned from documented fields — labeled), requires-Demo-verification (XM terminal behavior not confirmed).
