# XM Architecture Review Resolution — APEX-1M (Revision 3)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `fbdc1d63333b38f4451791b423cc1d04fe6affc9`).
**Companion reports:** `XM_INTEGRATION_FEASIBILITY_REPORT.md` (Revision 3), `XM_SYMBOL_SPECIFICATIONS.md` (Revision 2, unchanged — no terminology change required), `XM_ADAPTER_ARCHITECTURE.md` (Revision 3), `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` (Revision 3), `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` (Revision 3).
**Revision 2 record:** `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` is kept unchanged in Git history; this document (Revision 3) supersedes its findings R3-01…R3-05 where they overlap and leaves FND-01…FND-12 as the historical Revision 2 record.
**Scope:** Resolution register for Revision 3 of the independent architecture review of the proposed XM MT5 Demo adapter. Documentation and audit record only. No code implementation. No XM/MT5 connection. No order transmission. No merge. No deployment.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified. All 26 entries of `MASTER_BLOCKER_REGISTER.md` Revision 4.3 remain [BLOCKED].
**Safety status must remain:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM unchanged and only supported mode; DEMO a proposed future separate mode, not implemented or enabled.

---

## 1. Purpose and how to read this register

Revision 3 resolves five findings (R3-01…R3-05) carried over from the Revision 2 independent review (FND-01…FND-12, recorded in `XM_ARCHITECTURE_REVIEW_RESOLUTION.md`). For every finding this register gives:

- **Original issue** — what the review found.
- **Exact correction** — the precise documentation change adopted.
- **Relevant source files** — verified against the repository working tree.
- **Evidence and source references** — official MetaQuotes documentation, repository source, and secondary sources, each labeled verified / documented-API / inferred / requires-Demo-verification.
- **Remaining uncertainties** — what is not yet known and must not be assumed.
- **Required future implementation changes** — documented only; not implemented in this revision.
- **Acceptance criteria** — what must hold before the corresponding capability can be considered resolved.
- **Blockers that remain open** — blocker-register items retained.

File paths are relative to the repository root unless prefixed with the source tree `APEX-1M-Foundation-Remediated-v0.3.0/`. Every cited path was inspected in the working tree before this report was written.

---

## 2. Findings summary

| ID | Area | Summary | Corrected in |
|----|------|---------|--------------|
| R3-01 | Reservation & order lifecycle | Exact ten-event lifecycle with per-event DB-state mapping, durability, crash recovery, and release rules. Schema v8 cannot represent `request_prepared`, `submission_attempted`/`unknown`, `partially_filled`, reservation `rejected`, or `reconciled`; that gap is stated explicitly. `submitted` is marked only at hand-off to the terminal bridge, never before order-building. | `XM_ADAPTER_ARCHITECTURE.md` §6; `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` Stage C; Feature Matrix S-5 |
| R3-02 | Ambiguous submission & duplicate prevention | Strict recovery policy: `make_intent_id()` generated before submission; correlation via Magic 2002 + comment + broker ticket/deal/position; MT5 exposes no reliable client-supplied identifier across all history objects; ambiguous submissions are never blindly retried; the reservation is retained, new entries stop, reconciliation first; evidence required to conclude non-acceptance. | `XM_ADAPTER_ARCHITECTURE.md` §7; Feature Matrix F-8 |
| R3-03 | Broker evidence trust model | Three non-equivalent categories: terminal-returned observation, locally HMAC-captured evidence, independently authenticated broker-origin evidence (none available — B-5/B-6/B-18 retained). `reconciliation_reference` labels evidence but does not authenticate it. Absence cannot be proved from a missing local snapshot or incomplete history window. | `XM_ADAPTER_ARCHITECTURE.md` §1–2; Feature Matrix R-6 |
| R3-04 | SHADOW_SIM vs future DEMO test boundaries | Three separate documented boundaries: A) SHADOW_SIM tests (existing, unchanged), B) future DEMO-mode tests (explicit authorization, separate path, risk gate), C) cross-boundary safety tests (fail-closed). Documented coverage only; not implemented. | `XM_ADAPTER_ARCHITECTURE.md` §8; Demo Plan §R3-04 |
| R3-05 | Live tick identity, ordering, recovery | Documented MqlTick fields (`time`, `bid`, `ask`, `last`, `volume`, `time_msc`, `flags`, `volume_real`); no guaranteed unique monotonic sequence; composite identity `(source, symbol, time_msc, bid, ask, volume, flags)` with collision limitations; dedupe, out-of-order, gap detection, reconnect, backfill, staleness, strategy-evaluation preconditions — all documented, not broker-authenticated. | `XM_ADAPTER_ARCHITECTURE.md` §3; Demo Plan Stage A8; Feature Matrix M-1 |

---

## 3. R3-01 — Reservation lifecycle contradiction (critical)

### Original issue

Revision 2 contained a contradiction:

- §4 / execution-boundary table of `XM_ADAPTER_ARCHITECTURE.md` said the reservation becomes `submitted` before order-building.
- §6 said request preparation occurs while the reservation is `reserved` (transition `Reserved → request prepared`: order request built from validated proposal + metadata).
- Existing schema v8 only supports `position_reservations.state` ∈ {`reserved`, `submitted`, `open`} and `order_intents.status` ∈ {`pending`, `executed`, `rejected`, `expired`}; no state maps request-building or submission-attempted outcomes.

### Exact correction

`XM_ADAPTER_ARCHITECTURE.md` §6 now documents the exact ten-event lifecycle. `submitted` means **"submission attempted — the validated request has been handed to the terminal bridge"**. Request-building and validation occur while the claim is `reserved`. The claim transitions `reserved` → `submitted` only at hand-off, and `submitted` → `open` only on broker-confirmed fill. A `submitted`/`open` claim is never released by timeout.

For each of the ten events the register specifies: logical state, existing DB state if representable, required DB operation, durability, crash recovery behavior, and whether the reservation may be released:

| # | Logical event | Logical state | DB state representable in schema v8? | Release allowed? |
|---|---------------|---------------|--------------------------------------|------------------|
| 1 | Risk approval granted | `risk_approved` (in-memory) | No — no reservation row yet | N/A |
| 2 | Position slot reserved | `reserved` | Yes (`position_reservations.state='reserved'`, slot 1, TTL) | Yes — `release_unsubmitted_reservation()` while `reserved` |
| 3 | Order request constructed | `request_prepared` | **No** — no state between `reserved` and `submitted` | Yes — still `reserved` |
| 4 | Request validated | `request_validated` | **No** | Yes — still `reserved` |
| 5 | Request handed to terminal bridge | `submitted` | Yes (`state='submitted'`) | **No** — reconciliation-gated only |
| 6 | Submission outcome received or ambiguous | `acknowledged` or `unknown` | **No** — `unknown` not representable | **No** |
| 7 | Broker acknowledgement confirmed | `acknowledged` (filled/rejected/expired) | **No** pre-resolution | Rejected: yes after reconciliation; filled: proceed to event 8 |
| 8 | Position opened or partially filled | `open` / `partially_filled` | `open` yes; `partially_filled` **no** | Full fill: yes after reconciliation; partial fill: **no** |
| 9 | Position closed or rejected | `closed` / `rejected` | Reservation `rejected` **no** (CHECK constraint lacks it) | Yes — only after reconciliation-gated release |
| 10 | Reconciliation completed | `reconciled` | **No** — no reconciliation-completed marker | Release already occurred at event 7 or 9 |

### Relevant source files

- `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` — schema v8: `position_reservations` (CHECK `state IN ('reserved','submitted','open')`), `order_intents` (`status` `pending`/`executed`/`rejected`/`expired`), `reserve_apex_position`, `transition_position_reservation`, `release_unsubmitted_reservation`, `release_reservation_after_reconciliation`, `reconcile_on_restart`, `make_intent_id`.
- `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` — `evaluate_risk_proposal()` (fail-closed gate that includes the atomic reservation).

### Evidence and source references

- Repository source inspected: `app/db.py` schema v8 (verified: CHECK constraint, monotonic transitions, `release_unsubmitted_reservation` rejects non-`reserved` states, restart reconciliation requires `broker_confirmed_absent_intents` + `reconciliation_reference`).
- No external source required; this is a schema/lifecycle documentation correction.

### Remaining uncertainties

None for the documentation itself. The following remain unimplemented and unimplementable without schema changes: distinct states for request-prepared, submission-attempted, unknown, partially filled, reservation-rejected, reconciled; broker correlation columns on `order_intents`.

### Required future implementation changes (documented only)

- Extend `position_reservations.state` CHECK with `preparing`, `submitting`, `partially_filled`, `rejected`, `closed`, `unknown` (or a sidecar `submission_outcome` column); add broker correlation columns to `order_intents` (`broker_ticket`, `broker_deal`, `broker_position`, `correlation_comment`, `submission_attempted_ts`, `outcome_source`).
- Add APIs: `mark_submission_attempted(intent_id)`, `record_broker_outcome(intent_id, outcome, ticket, deal_id, source)`; `reconcile_on_restart()` requiring an authenticated broker snapshot rather than a caller string only.
- All behind blockers B-2/B-3/B-5/B-6/B-18 and the DEMO authorization boundary. **Not implemented in this revision.**

### Acceptance criteria

- Every lifecycle event above has exactly one logical state and an explicit "may the reservation be released?" answer.
- `submitted` is never marked before order-building; no timeout ever frees a `submitted`/`open` claim.
- Schema v8 limitations are stated explicitly; no claim that schema v8 fully supports the lifecycle.

### Blockers that remain open

B-5 (authenticated restart reconciliation evidence), B-18 (broker date authority).

---

## 4. R3-02 — Ambiguous submission and duplicate prevention (critical)

### Original issue

The architecture relies on `make_intent_id()` and broker snapshots for recovery, without analyzing the case where:

- Client submits a request → terminal or network connection drops → the broker may have accepted the order → the client does not receive the response → the application restarts.

There was no policy for whether a retry is permitted, what correlates a broker-side order to the local intent, or what evidence proves non-acceptance.

### Exact correction

Strict recovery policy (`XM_ADAPTER_ARCHITECTURE.md` §7):

1. **Identifier generated before submission:** `make_intent_id()` (`app/db.py`) = `APEX1M_<ASSET>_<PLAYBOOK>_<BAR_TS>_<DIR>`, generated client-side before order-building; stored in `order_intents.intent_id` and `position_reservations.intent_id`.
2. **Correlation fields:** Magic 2002 (APEX), `comment` carrying the intent id/hash (MT5 64-char limit), broker-assigned `ticket`/`order`/`deal`/`position` (known only after acceptance), and terminal `request_id` (assigned at dispatch, held in terminal memory).
3. **MT5 exposes no reliable client-supplied identifier across all relevant history objects:** `orders_get`, `history_orders_get`, `history_deals_get`, `positions_get` return broker ticket, magic, comment (where preserved), and times; there is no guaranteed persistent client intent ID across orders, deals, and positions; terminal `request_id` is held in terminal memory and is not broker-authenticated. **Unverified MT5/XM behavior — comment preservation across history objects, ticket stability, and `request_id` persistence require official MetaQuotes documentation or XM Demo verification.**
4. **Sufficiency:** comment (64 chars, not guaranteed unique), magic (shared across EAs/strategies on the account), and ticket (known only post-acceptance) are each insufficient alone. Correlation is best-effort on `(magic, comment, symbol, volume, price window, time window)`.
5. **No reliable correlation:** outcome remains `unknown`; reservation retained; new entries blocked; operator resolution required. Absence is never inferred from silence — a missing order in a local snapshot or an incomplete history window is not proof the broker never accepted it.
6. **Retry is prohibited:** while any `submitted`/`open` claim is unresolved; while broker state is ambiguous; after restart until reconciliation completes.
7. **Evidence required to conclude an order was NOT accepted:** an authenticated broker snapshot (orders + positions + deals over the correlation window) proving no order, position, or deal matches the intent's correlation set, recorded with a `reconciliation_reference`. The reference labels the evidence; it does not authenticate it (blocker B-5 open).

### Mandatory safety rule

An ambiguous submission must never be blindly retried. Retain the reservation, stop new entries as required, and reconcile first. If the evidence cannot establish the outcome, remain blocked for operator resolution.

### Relevant source files

- `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` — `make_intent_id()`, `insert_intent()`, `position_reservations.intent_id`, `reconcile_on_restart()`, `broker_audit_log`.
- `APEX-1M-Foundation-Remediated-v0.3.0/app/xm_mt5/` (planned): `orders.py`, `reconcile.py`, `positions.py` — not implemented.

### Evidence and source references

- Repository source inspected: `app/db.py` idempotency and reservation APIs (verified).
- Official MetaQuotes documentation: `MqlTradeRequest` has **no client intent ID field** — `comment` and `magic` only (https://www.mql5.com/en/docs/constants/structures/mqltraderequest); `MqlTradeResult` returns broker `deal`/`order` plus terminal `request_id` ("stored in the terminal memory", https://www.mql5.com/en/docs/constants/structures/mqltraderesult); `OrderSend()` returning `true` means accepted for further processing, **not** necessarily filled (https://www.mql5.com/en/docs/trading/ordersend).
- MT5/XM terminal behavior (comment persistence across `history_orders_get`/`history_deals_get`, ticket stability, `request_id` persistence across restarts) is **not covered by the official docs reviewed** — label requires-Demo-verification.

### Remaining uncertainties

- Whether XM's MT5 terminal/build preserves `comment` in history orders/deals; whether `request_id` survives terminal restart; history depth and window for `history_orders_get`/`history_deals_get` on the target demo account.

### Required future implementation changes (documented only)

- Intent-outcome / ambiguous-submission evidence table keyed by `intent_id`.
- Correlation-matching logic on `(magic, comment, symbol, volume, price window, time window)` with explicit `unknown` outcome.
- All behind blockers B-2/B-3/B-5/B-6/B-18 and stage Z authorization. **Not implemented.**

### Acceptance criteria

- No code path retries a submission while the corresponding `position_reservations` claim is `submitted`/`open`.
- A `submitted`/`open` claim on restart blocks new entries until `reconcile_on_restart()` completes with broker evidence.
- The policy text labels all unverified MT5/XM behavior as requiring Demo verification.

### Blockers that remain open

B-2 (broker diagnostic environment), B-3 (symbol metadata), B-5 (authenticated restart reconciliation evidence).

---

## 5. R3-03 — Broker evidence trust model (critical)

### Original issue

FND-02 through FND-05 and B-5/B-6/B-18 treated broker evidence as a single class. The architecture did not distinguish terminal-returned observations, locally captured evidence, and independently authenticated broker-origin evidence; `reconciliation_reference` (a caller string) risked being mistaken for authentication of broker evidence.

### Exact correction

Three categories are distinguished everywhere (`XM_ADAPTER_ARCHITECTURE.md` §1 and §2):

1. **Terminal-returned observation** — data returned by the locally logged-in MT5 terminal: `account_info()`, `positions_get()`, `orders_get()`, `history_orders_get()`, `history_deals_get()`. Unauthenticated by the adapter; may be stale, partial, or limited by terminal history window.
2. **Locally captured evidence** — terminal observations persisted to `broker_audit_log` under the HMAC-SHA256 chain (`sign_payload`/`verify_hmac`, v2 signatures, append-only triggers). Authenticates local capture integrity and time-ordering only; does not prove broker origin and does not bind to the broker's own records.
3. **Independently authenticated broker-origin evidence** — evidence whose origin and integrity can be independently established (e.g., broker-signed attestations). **None currently available; blockers B-5, B-6, B-18 remain [BLOCKED].**

Specific points addressed:

- `account_info()` / `positions_get()` / `orders_get()` / `history_orders_get()` / `history_deals_get()` — terminal-returned observations only (category 1).
- Broker timestamps and trading dates — must derive from verified broker/terminal server time; `broker_trade_date` is caller-supplied and format-validated only (B-18, retained).
- Account equity and day-start equity — caller-supplied denominators with plausibility checks only, not broker authority (B-6, retained).
- Absent-order confirmation — cannot be established from a local snapshot; missing order in local history or incomplete history window ≠ proof the broker never accepted it.
- A locally generated `reconciliation_reference` (caller string, ≤200 chars, recorded in the audit log) **labels** evidence; it does not **authenticate** it.

### Relevant source files

- `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` — `broker_audit_log` (HMAC v2, append-only triggers), `reconcile_on_restart()` (accepts `broker_confirmed_absent_intents` + `reconciliation_reference` strings), `update_daily_equity_only()` (caller-supplied day-start equity).
- `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` — mandatory broker context (broker date, equity, timestamps).
- `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` — HMAC key custody (`~/.config/apex-1m/audit_hmac.key`).

### Evidence and source references

- Repository source inspected: `app/db.py` audit-log and reconciliation APIs (verified: reference is a caller string recorded in audit detail; no broker-origin signature exists in-tree).
- Official MetaQuotes documentation: `account_info()`, `positions_get()`, `orders_get()`, `history_orders_get()`, `history_deals_get()` are terminal-mediated queries (https://www.mql5.com/en/docs/python_metatrader5); none provides broker-authenticated evidence to the Python client.

### Remaining uncertainties

- What independent broker-origin attestation mechanism XM/XM MT5 offers (none identified in public docs reviewed).
- Freshness/completeness requirements for broker snapshots used in restart reconciliation.

### Required future implementation changes (documented only)

- Authenticated broker-evidence capture spanning dispatch-to-capture; absent-order confirmation via authenticated snapshot.
- Day-start denominators sourced from accepted broker-day evidence; broker date from verified broker timestamps.
- All behind B-2/B-3/B-5/B-6/B-18 and stage Z. **Not implemented; no trust mechanism invented.**

### Acceptance criteria

- No report or code treats terminal observations, local HMAC capture, and broker-origin authentication as equivalent.
- `reconciliation_reference` is never described as authenticating broker evidence.
- B-5, B-6, B-18 retained as open [BLOCKED] blockers until closure evidence exists.

### Blockers that remain open

B-5, B-6, B-18 (also B-17 evidence trust roots per `MASTER_BLOCKER_REGISTER.md` Rev 4.3).

---

## 6. R3-04 — Separate SHADOW_SIM and future DEMO pipeline behavior (high)

### Original issue

Revision 2 stated that adapter signals may be consumed in SHADOW_SIM without separating the three test boundaries, leaving ambiguity about whether Demo-mode testing could bleed into the offline simulation path or vice versa.

### Exact correction

`XM_ADAPTER_ARCHITECTURE.md` §8 documents three separate test boundaries; `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` §R3-04 restates them:

**A. SHADOW_SIM tests.** Existing deterministic offline simulation remains unchanged. No broker connection or order transmission. Existing execution-mode enforcement remains intact.

**B. Future DEMO-mode tests.** Separate proposed execution mode. Requires explicit authorization (stage Z gate). Uses a separate operational orchestration path. Must pass through the approved risk gate. Must not be treated as SHADOW_SIM.

**C. Cross-boundary safety tests.** SHADOW_SIM cannot invoke broker execution. DEMO cannot silently fall back to SHADOW_SIM and pretend a broker action occurred. Missing authorization fails closed. Wrong account identity or execution mode fails closed. No live execution path is introduced.

### Relevant source files

- `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` — `ExecutionMode` (`SHADOW_SIM`/`LIVE_BLOCKED` only; no `DEMO` member implemented).
- `APEX-1M-Foundation-Remediated-v0.3.0/app/pipeline/orchestrator.py` — execution-mode enforcement.
- `APEX-1M-Foundation-Remediated-v0.3.0/app/risk_engine.py` — fail-closed gate (mode-agnostic; accepts `DEMO`/`SHADOW_SIM` `account_trade_mode`, rejects `REAL`).

### Evidence and source references

- Repository source inspected: `app/config.py` ExecutionMode as cited in `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` FND-01 (Revision 2 record).
- No implementation exists; all three boundaries are required future test coverage, documented only.

### Remaining uncertainties

- Orchestration-path separation mechanics (separate process/service vs in-process mode gate) — design decision for the authorized Demo implementation.

### Required future implementation changes (documented only)

- Test suites for boundaries A/B/C (no source changes in this revision).
- DEMO mode member + authorization boundary in `app/config.py` (design decision; not implemented; behind stage Z).

### Acceptance criteria

- SHADOW_SIM tests never reference the MT5 package, terminals, or broker endpoints.
- DEMO-mode tests are gated behind explicit authorization and cannot run in the SHADOW_SIM CI job.
- Cross-boundary tests prove fail-closed behavior for missing authorization and wrong account identity/mode.

### Blockers that remain open

G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; B-2 (broker diagnostic environment).

---

## 7. R3-05 — Live tick identity, ordering, and recovery (high)

### Original issue

Revision 2 suggested using tick volume or a terminal-assigned monotonic sequence as `source_sequence` without establishing that MT5 exposes such an identifier, and without specifying dedupe, out-of-order, gap detection, reconnect, backfill, or staleness behavior.

### Exact correction

From official MetaQuotes documentation (MqlTick structure, `symbol_info_tick`, `copy_ticks_from`/`copy_ticks_range`, CopyTicks book):

- **Broker/source timestamp:** `time` (datetime, seconds since epoch) — time of the last prices update; `time_msc` (long) — time of last price update in milliseconds.
- **Local receipt timestamp:** `received_at` — recorded by the adapter/engine when the tick is received (local clock, UTC, `require_utc`).
- **Available tick fields:** `symbol`, `bid`, `ask`, `last`, `volume`, `time_msc`, `flags` (TICK_FLAG_BID/ASK/LAST/VOLUME/BUY/SELL), `volume_real`. Python `symbol_info_tick()` returns a tuple with these fields; `copy_ticks_from()`/`copy_ticks_range()` return arrays with named columns (time, bid, ask, last, flags; volume/time_msc/volume_real per examples).
- **Reliable unique monotonic sequence:** **None is exposed.** Multiple ticks can arrive at the same millisecond; the CopyTicks dedup algorithm itself notes it may skip same-millisecond ticks unless the count of ticks at that time is tracked. Tick `volume` is not unique and may be 0 on info ticks. `source_sequence` in `app/market_data/models.py` (`MarketTick`) is therefore **not** a broker-authenticated or terminal-guaranteed ID.
- **Conservative composite identity:** `(source, symbol, time_msc, bid, ask, volume, flags)` — collision limitations documented: same-`time_msc` ticks with identical bid/ask/volume/flags (e.g., repeating quote ticks) collide; volume may be 0; composite is deduplication aid only, never proof of uniqueness.
- **Deduplication:** exact composite match within the receive window; repeated quotes with identical fields collapse.
- **Out-of-order handling:** ticks arriving outside the expected skew window are marked `DATA_GAP`/`INVALID`; strategy evaluation is prohibited unless `MarketSnapshot.strategy_eligible` (HEALTHY).
- **Gap detection:** compare `time_msc` progression against expected cadence; gaps trigger `DATA_GAP` and `RECOVERY_REQUIRED` quality states.
- **Reconnect behavior:** health probe (`initialize`/`terminal_info`/`account_info`), backoff, resume from the last confirmed tick; reconnect can redeliver ticks — dedupe handles redelivery.
- **Historical backfill limitations:** `copy_ticks_from`/`copy_ticks_range` bounded by terminal tick database depth and Market Watch selection; backfill supplements but never replaces the live feed; missing ticks are not synthesized.
- **Staleness handling:** per `_STALENESS_BY_BASE` (XAU 20s, BTC/ETH 15s) vs `received_at`; M1 bar `M1_BAR_STALE_AFTER_SECONDS` 90s; quality states `STALE`/`DATA_GAP`/`RECOVERY_REQUIRED`.
- **Conditions that prohibit strategy evaluation:** snapshot not HEALTHY (STALE, DATA_GAP, INVALID, RECOVERY_REQUIRED, DEGRADED); terminal not logged into the configured demo; wrong symbol; spread beyond guard.

**Do not describe an inferred sequence as broker-authenticated or terminal-guaranteed.** All MT5 terminal behavior (tick delivery guarantees, history depth, symbol availability per server, reconnect redelivery) is labeled requires-XM-Demo-validation.

### Relevant source files

- `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/models.py` — `MarketTick` (`source_timestamp`, `received_at`, `source_sequence` Optional[int]), `QualityState`, `MarketSnapshot.strategy_eligible` (HEALTHY).
- `APEX-1M-Foundation-Remediated-v0.3.0/app/market_data/providers.py` — `FutureXMDemoProvider` NotImplementedError placeholder; planned `app/xm_mt5/provider.py` (not implemented).
- `APEX-1M-Foundation-Remediated-v0.3.0/app/config.py` — `_STALENESS_BY_BASE`, `M1_BAR_STALE_AFTER_SECONDS`.

### Evidence and source references

- Official MetaQuotes documentation consulted:
  - MqlTick structure: https://www.mql5.com/en/docs/constants/structures/mqltick (fields `time`, `bid`, `ask`, `last`, `volume`, `time_msc`, `flags`, `volume_real`; no per-tick unique ID).
  - `symbol_info_tick` (Python): https://www.mql5.com/en/docs/python_metatrader5/mt5symbolinfotick_py (tuple fields and example output).
  - `copy_ticks_from` / `copy_ticks_range` (Python): https://www.mql5.com/en/docs/python_metatrader5/mt5copyticksfrom_py , https://www.mql5.com/en/docs/python_metatrader5/mt5copyticksrange_py (no monotonic per-tick ID).
  - CopyTicks book: https://www.mql5.com/en/book/applications/timeseries/timeseries_ticks_mqltick (several ticks can share one timestamp; dedup caveats; tick-base synchronization from the trade server).
- All labeled MetaQuotes-docs (documented API behavior); XM Demo-terminal confirmation (delivery guarantees, history depth, symbol set) requires-Demo-verification.

### Remaining uncertainties

- XM demo terminal tick delivery rate, history depth, and whether ticks are redelivered on reconnect — requires Demo validation.
- Whether `volume` is populated on info ticks for XAUUSD/BTCUSD/ETHUSD on the target server — requires Demo validation.

### Required future implementation changes (documented only)

- `app/xm_mt5/provider.py`: composite tick identity, dedupe, out-of-order/gap quality states, reconnect with backoff, staleness enforcement. **Not implemented.**
- No broker-authenticated sequence claim may appear in code or docs.

### Acceptance criteria

- No documentation describes `source_sequence`, tick volume, or `time_msc` as a unique monotonic broker-guaranteed ID.
- Composite-identity collision limitations are stated wherever tick identity is discussed.
- Strategy evaluation precondition (HEALTHY snapshot) documented and tied to `_STALENESS_BY_BASE`.

### Blockers that remain open

B-3 (symbol metadata), B-26 (per-symbol timestamp freshness policy).

---

## 8. Findings mapped to reports and sections

| Finding | Report | Section |
|---------|--------|---------|
| R3-01 | `XM_ADAPTER_ARCHITECTURE.md` | §6 (lifecycle table), §7 (release rules) |
| R3-01 | `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` | Stage C (C4/C5) |
| R3-01 | `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` | S-5 |
| R3-02 | `XM_ADAPTER_ARCHITECTURE.md` | §7 (strict recovery policy) |
| R3-02 | `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` | F-8 |
| R3-03 | `XM_ADAPTER_ARCHITECTURE.md` | §1 (evidence trust model), §2 (HMAC row) |
| R3-03 | `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` | R-6 |
| R3-04 | `XM_ADAPTER_ARCHITECTURE.md` | §8 (test boundaries A/B/C) |
| R3-04 | `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` | §R3-04 |
| R3-05 | `XM_ADAPTER_ARCHITECTURE.md` | §3 (provider row) |
| R3-05 | `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` | Stage A (A8) |
| R3-05 | `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` | M-1 |
| Register cross-reference | `XM_INTEGRATION_FEASIBILITY_REPORT.md` | §3 finding register (FND-01…FND-12 + R3-01…R3-05) |
| Revision 2 record | `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` | unchanged (FND-01…FND-12) |

`XM_SYMBOL_SPECIFICATIONS.md` was inspected; no change required — the symbol metadata gap (FND-08) and Demo-verification labeling already exist in Revision 2 and R3-05 concerns tick transport identity, not symbol contract metadata.

---

## 9. Gate status and unresolved blockers

**Execution mode:** SHADOW_SIM only. `app/config.py` `ExecutionMode` = `SHADOW_SIM` / `LIVE_BLOCKED`; no `DEMO` mode implemented. `LIVE_BLOCKED` structural.

**Authorization:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED. No owner decision, gate-transition record, or independent review acceptance exists for Demo execution.

**Blockers (`MASTER_BLOCKER_REGISTER.md` Rev 4.3) relevant to this review, all [BLOCKED]:** B-2, B-3, B-4, B-5, B-6, B-9, B-11, B-15, B-16, B-17, B-18, B-20, B-23, B-24, B-25, B-26.

**Unresolved after this revision:** every blocker above; DEMO execution-mode design (FND-01/R3-04); metadata model option (a)/(b) (FND-08); XM Demo-account verification of all Demo-only values (§6 of `XM_SYMBOL_SPECIFICATIONS.md`; R3-02 correlation guarantees; R3-05 terminal behavior).

**What this revision does not do:** no code implementation, no XM/MT5 connection, no credentials, no OrderSend, no order transmission, no modification of `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/symbol_validator.py`, `app/simulation/engine.py`, Magic 1001, SHADOW_SIM, VPS services, or execution boundaries; no merge; no deployment; no G1 or Phase 2.3 authorization; no new broker guarantees invented.

---

## 10. Validation notes

- Code-path verification: `app/db.py` schema v8 reservation states, `order_intents.status`, `make_intent_id()`, `release_unsubmitted_reservation()`, `release_reservation_after_reconciliation()`, `reconcile_on_restart()`; `app/market_data/models.py` `MarketTick`/`QualityState`/`MarketSnapshot`; `app/config.py` `ExecutionMode`, `_STALENESS_BY_BASE`, `M1_BAR_STALE_AFTER_SECONDS` — all inspected in the working tree and match the claims in §3–§7.
- CI workflow: `.github/workflows/apex-offline-quality.yml` (working directory `APEX-1M-Foundation-Remediated-v0.3.0`): `pytest`, `compileall app tests tools`, `tools/static_audit.py`, `requirements-ci.txt` (pytest==8.4.2).
- Official sources consulted: MetaQuotes MqlTick structure, `symbol_info_tick`, `copy_ticks_from`/`copy_ticks_range`, `MqlTradeRequest`, `MqlTradeResult`, `OrderSend`, CopyTicks tick-base documentation (URLs listed in §4, §5, §7). All XM Demo-terminal behavior labeled requires-Demo-verification.
- Classification of claims: verified (repository source inspected), documented-API (official MetaQuotes docs), inferred (reasoned from documented fields — labeled), requires-Demo-verification (XM terminal behavior not confirmed).
