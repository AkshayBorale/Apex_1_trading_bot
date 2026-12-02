# XM Architecture Review Resolution — APEX-1M (Revision 6)

**Project:** APEX-1M trading bot (repo: `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`, source tree `APEX-1M-Foundation-Remediated-v0.3.0/`).
**Branch:** `feature/xm-demo-feasibility-audit` (base commit `ed1796d00f0c06c37a38dd3df69c446d63cc5678` = Revision 5 HEAD).
**Companion reports:** `XM_ADAPTER_ARCHITECTURE.md` (Revision 4), `XM_INTEGRATION_FEASIBILITY_REPORT.md` (Revision 4), `XM_SYMBOL_SPECIFICATIONS.md` (Revision 2, unchanged), `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` (Revision 4, corrected in R6-01), `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` (Revision 4, corrected in R6-02), `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md`, `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV5.md` (Rev5 errata added in R6-04).
**Historical records preserved:** `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` (Revision 2) and `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` (Revision 3) are unchanged. `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV5.md` is preserved with a labeled errata section added (R6-04), not rewritten.
**Scope:** Documentation and audit record only. Revision 6 corrects remaining inconsistencies between documentation and the actual `app/db.py` reservation-release implementation, makes the implemented-vs-future distinction unambiguous, and records errata against the Revision 5 delivery. No source code is implemented or modified.
**Gate status:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM only; Magic 1001 untouched; SHADOW_SIM not modified.
**Safety status must remain:** G1 BLOCKED; Phase 2.3 NOT AUTHORIZED; SHADOW_SIM unchanged and only supported mode; DEMO a proposed future separate mode, not implemented or enabled.

---

## 1. Purpose

Revision 5 correctly identified that the existing reservation-release APIs do not authenticate broker evidence or verify position closure. However, some documents still described release as though the intended safety policy is already enforced by the current implementation. Revision 6:

- Corrects Stage D4 of the implementation plan (R6-01).
- Downgrades matrix rows S-5 and R-5 from `Implemented` to `Partially implemented` (R6-02).
- Makes the lifecycle/outcome mapping distinguish intended policy from current implementation (R6-03).
- Adds a labeled errata section to the Revision 5 record correcting inconsistent delivery metadata (R6-04).

This is not authorization to implement the XM adapter or change any trading code.

---

## 2. R6-01 — Corrected implementation-plan Stage D4

**File:** `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md`, Stage D — Portfolio & risk integration, row D4.

**Before (misleading):**
> `Release only via release_reservation_after_reconciliation()` with recorded `reconciliation_reference`, or `release_unsubmitted_reservation()` for unsubmitted claims

**After (precise distinction):**
- **Currently implemented:** `release_unsubmitted_reservation()` releases only a `reserved` claim. `release_reservation_after_reconciliation()` accepts a caller-provided `reconciliation_reference` + `broker_ts` and can delete `submitted`/`open` claims, but does not authenticate broker-origin evidence, does not query the broker or inspect orders/positions/deals, and does not verify that an open position is closed. `reconcile_on_restart()` accepts `broker_confirmed_absent_intents` but trusts the caller-supplied list and does not independently verify the evidence. Both dispatched-claim release paths can delete an `open` reservation without enforcing position closure.
- **Required future capability:** Release of a dispatched/open reservation must be blocked until an independently authenticated reconciliation result proves all related positions are closed, orders are terminal, and deal/partial-close accounting is complete. The release precondition must be enforced by a future guarded API and database transaction, not caller convention or a reference string. Existing unsafe release functions are not presented as satisfying this future requirement.

**Row D6** was also clarified to state that `broker_confirmed_absent_intents` is caller-supplied and trusted, not independently verified, and that no broker-origin evidence is authenticated.

**Dependencies/deliverables:** D4 dependencies (D3, B-5) and deliverable label updated to "Controlled release (implemented); guarded release (future — BLOCKED — NOT IMPLEMENTED)." The future guard is not marked implemented.

---

## 3. R6-02 — Corrected Feature Completeness Matrix rows S-5 and R-5

**File:** `APEX1M_FEATURE_COMPLETENESS_MATRIX.md`.

**S-5 (Position reservation):** status changed from `Implemented` to **Partially implemented**.

**Implemented components:**
- Single reservation slot.
- Atomic `BEGIN IMMEDIATE` reservation creation.
- Monotonic `reserved → submitted → open` transitions.
- Unsubmitted-only release via `release_unsubmitted_reservation()`.
- Broker-time expiry for `reserved` claims.
- Durable reservation state.

**Not implemented / blocked:**
- Authenticated broker-evidence validation.
- Verification that an open position is actually closed before release (the existing release functions can delete a `submitted`/`open` reservation without verifying position closure or authenticating broker evidence).
- Complete order/position/deal correlation at release time.
- Atomic close-accounting plus guarded release.
- Protection against caller-supplied inaccurate absent-intent lists.
- Release of a dispatched/open reservation is BLOCKED — NOT IMPLEMENTED pending a future guarded API and schema/API changes.

**R-5 (Position reservation & release):** status changed from `Implemented` to **Partially implemented**, with the same implemented-components / not-enforced split, and explicit statement that `release_reservation_after_reconciliation()` can delete `submitted`/`open` claims without authenticating broker-origin evidence or verifying position closure, and that `reconcile_on_restart()` trusts caller-supplied `broker_confirmed_absent_intents`.

**R-6** was already `Partially implemented` and correctly describes `reconciliation_reference` as string-only and not authenticated (blocker B-5); no change required.

No unrelated features were downgraded or removed.

---

## 4. R6-03 — Corrected lifecycle and outcome mapping

**File:** `XM_ADAPTER_ARCHITECTURE.md`, §6 lifecycle table (events 5, 7, 8, 8b, 8c, 9, 10) and §8 outcome mapping table.

**Intended policy preserved:**
- A reservation for a live open position must remain held for the entire position lifetime.
- Acknowledgement does not permit release.
- Full fill does not permit release.
- Partial fill does not permit release.
- Partial close does not permit release.
- Timeout, disconnect, reconnect, or missing observations do not permit release.
- Final closure requires complete reconciliation of all related orders, positions, deals, and partial-close accounting.

**Policy vs. implementation distinction added (layer table):**

| Layer | Correct description |
|---|---|
| Intended policy | Release only after authenticated evidence proves final closure and all related execution accounting is resolved |
| Current source | Existing release functions can delete `submitted`/`open` reservations without verifying position closure or authenticating broker evidence |
| Future requirement | New guarded, fail-closed release API and database-enforced preconditions |
| Current approval status | BLOCKED — NOT IMPLEMENTED |

**Specific cell corrections:**
- Event 5: already documents that `release_reservation_after_reconciliation()` takes no `broker_confirmed_absent_intents`, queries no broker, inspects no positions/orders/deals, authenticates nothing, and can delete an `open` claim while its position is still open. Retained.
- Event 9: changed "confirming final close" to "(intended to confirm final close; `release_reservation_after_reconciliation()` itself does NOT verify position closure or authenticate broker evidence)".
- Event 10: added "(reference labels evidence; the release API does not authenticate broker-origin evidence or verify closure)".
- Outcome mapping row "Broker-rejected request": clarified the API does not verify absence/query the broker/authenticate evidence; future position-closure precondition marked BLOCKED.
- Outcome mapping row "Fully closed position": clarified the API does not verify closure/authenticate evidence; position-closure precondition marked BLOCKED — NOT IMPLEMENTED.

**Warning added near the lifecycle table:**

> **The current database API does not enforce the intended open-position release invariant.** The lifecycle table describes the required future operational policy, not a guarantee provided by schema v8 or the existing release functions. Existing `release_reservation_after_reconciliation()` and `reconcile_on_restart()` can delete `submitted`/`open` reservations without verifying position closure or authenticating broker-origin evidence; neither compensates for the other, and the P1 risk gate cannot compensate for a live-position reservation being deleted incorrectly.

**Constraints retained (not weakened):**
- `order_intents.status='rejected'` does not automatically make reservation release safe.
- Order rejection is not proof that no position or deal exists.
- A partial fill is not a full fill; a partial close is not a completed logical trade.
- A reservation is not released while any corresponding exposure or unresolved deal remains.
- A caller-provided string is not authenticated broker evidence (R3-03).
- The P1 risk gate does not compensate for a deleted live-position reservation.

---

## 5. R6-04 — Revision 5 audit-record errata

**File:** `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV5.md` (labeled errata section appended; historical narrative preserved).

**Corrections:**
- **Revision 5 commit SHA:** `ed1796d00f0c06c37a38dd3df69c446d63cc5678` (resolves the "to be set at commit" placeholder).
- **Revision 5 changed-file list:** exactly three files — `XM_ADAPTER_ARCHITECTURE.md`, `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md`, `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV5.md`.
- **Markdown validation totals (Revision 5 validator run):** 58 tables, 607 rows, 0 errors. Supersedes the earlier §9 figure of "55 tables, 573 rows" (attributed to the Revision 5 validator run; not independently reproduced by Revision 6).
- **CI workflow (Revision 5):** not executed locally; not claimed — no GitHub Actions workflow run was found for commit `ed1796d...` (no GitHub API/network access).
- **Protected-file diff (Revision 5):** no changes to `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/symbol_validator.py`, `app/simulation/engine.py`.

---

## 6. Exact source facts supporting each correction

Verified against `APEX-1M-Foundation-Remediated-v0.3.0/app/db.py` (executable source, not docstrings):

**`release_reservation_after_reconciliation(intent_id, reconciliation_reference, broker_ts, db_path=None)` (db.py:1018-1048):**
- Validates `intent_id` non-empty, `reconciliation_reference` non-empty ≤200 chars, `broker_ts` finite positive.
- Opens `BEGIN IMMEDIATE` transaction, looks up the reservation row.
- Returns `False` if no row; raises `RuntimeError` if state not in `{'submitted','open'}`.
- Writes one `RESERVATION_RECONCILED` audit event (`detail="broker-confirmed absent (%s): %s"`), then deletes the reservation row; returns `True`.
- Does **not** accept `broker_confirmed_absent_intents`.
- Does **not** query the broker or inspect positions/orders/deals.
- Does **not** authenticate the caller-provided reference.
- Can delete an `open` reservation while its position remains open.

**`reconcile_on_restart(db_path, conn, broker_trade_date, broker_ts, broker_confirmed_absent_intents, reconciliation_reference)` (db.py:318-455):**
- When `broker_confirmed_absent_intents is not None`, requires non-empty `reconciliation_reference` (≤200 chars), validates each intent id is non-empty, then for each absent intent whose claim is `submitted`/`open` writes `RESERVATION_RECONCILED` and deletes the reservation.
- Does **not** check broker positions/orders/deals itself; relies entirely on caller-supplied absent-intent list.
- Does **not** authenticate broker-origin evidence.
- If `broker_confirmed_absent_intents is None`, the absent-intent release branch is skipped entirely.
- Can delete an `open` reservation named in an inaccurate caller-supplied list without verifying closure.

**`release_unsubmitted_reservation(intent_id, db_path=None)` (db.py:1009-1015):**
- Deletes only WHERE `intent_id=? AND state='reserved'`; returns whether exactly one row deleted.
- Operates only on `reserved` claims; cannot free `submitted`/`open`.

**Risk engine P1 guard (risk_engine.py:140, 277):**
- `P1: maximum one APEX position already open` (`max_concurrent_positions == 1`) blocks new entries while `len(apex_positions) >= 1`.
- P1 is separate from the reservation slot; P1 cannot compensate for a reservation being deleted incorrectly.

---

## 7. Implemented vs. partially implemented vs. blocked capability distinctions

| Capability | Status | Basis |
|---|---|---|
| Single reservation slot (slot 1) | Implemented | `position_reservations` table, slot=1 |
| Atomic reservation creation | Implemented | `reserve_apex_position()` `BEGIN IMMEDIATE` |
| Monotonic `reserved → submitted → open` | Implemented | `transition_position_reservation()` enforced transitions |
| Unsubmitted-only release | Implemented | `release_unsubmitted_reservation()` only on `state='reserved'` |
| Broker-time expiry for `reserved` claims | Implemented | `reconcile_on_restart()` deletes `reserved` where `expires_broker_ts <= broker_ts` |
| Durable reservation state | Implemented | committed SQLite rows |
| Release of `submitted`/`open` via recorded reference | Partially implemented | `release_reservation_after_reconciliation()` exists but does not verify closure/authenticate evidence |
| Absent-intent release on restart | Partially implemented | `reconcile_on_restart()` trusts caller list; no independent verification |
| Authenticated broker-evidence validation | Blocked | Not implemented; future guarded API required |
| Verification that open position is closed before release | Blocked | Not enforced by any existing API |
| Complete order/position/deal correlation at release | Blocked | `order_intents` has no broker correlation columns |
| Atomic close-accounting plus guarded release | Blocked | Future schema/API changes required |
| Protection against inaccurate absent-intent lists | Blocked | Caller-trusted list; no verification |

---

## 8. Exact current API limitations

- Neither `release_reservation_after_reconciliation()` nor `reconcile_on_restart()` queries the broker, inspects broker positions/orders/deals, or authenticates broker-origin evidence.
- `release_reservation_after_reconciliation()` does not accept `broker_confirmed_absent_intents`; it releases on a caller-provided `reconciliation_reference` (≤200 chars) + `broker_ts` alone.
- `reconcile_on_restart()` trusts the caller-supplied `broker_confirmed_absent_intents` list; an inaccurate list naming a live-position intent will delete that reservation without closure verification.
- Both paths can delete an `open` reservation while the position remains open.
- Local HMAC-SHA256 audit integrity (`RESERVATION_RECONCILED`) attests local capture only, not broker origin.
- No broker connectivity or broker verification has been tested.
- The P1 risk gate cannot compensate for a live-position reservation being deleted incorrectly.

---

## 9. Required future guarded release contract

**Future work only — not implemented by Revision 6, and not present in current source.** The future adapter must not directly call the existing release function to free an open-position reservation without a verified close decision. The future API must require:

1. An authenticated reconciliation evidence object, not merely a caller-provided string.
2. Verified terminal/account/server identity.
3. Complete-enough order, position, and deal observations for the relevant intent and broker identifiers.
4. Reliable intent-to-broker correlation (order/deal/position identifiers).
5. Proof that no corresponding APEX position remains open.
6. Confirmation that related orders are terminal and no unresolved execution outcome remains.
7. Complete partial-close and deal accounting.
8. A durable reconciliation result and audit record.
9. Atomic release only after all release preconditions pass.
10. Fail-closed behavior for incomplete history, missing correlation, contradictory observations, stale data, or unauthenticated evidence.

**For an open reservation:**
- Full fill does not permit release.
- Initial position observation does not permit release.
- Partial close does not permit release.
- Missing position observation does not prove closure.
- Timeout does not permit release.
- Reconnect does not permit release by itself.
- Only verified final closure plus complete reconciliation can permit release.

**Schema/API:** if the existing database cannot enforce this (schema v8 cannot — no position-closed precondition on release, no `partially_filled`/`closed`/`unknown`/reconciled reservation states, no broker correlation columns on `order_intents`), schema/API changes are mandatory before adapter implementation.

---

## 10. Feature completeness preservation

All agreed APEX-1M features are preserved: risk limits (0.5% fixed risk per trade, 2% daily drawdown lock, max 1 concurrent position, max 5 trades/day, 3 consecutive losses → 30-min cooldown, spread-to-SL ratio ≤20%, mandatory SL/TP, no martingale/grid/recovery sizing), XAUUSD/BTCUSD/ETHUSD support, hybrid trend/breakout/range strategy, M5 direction and M1 entry, EMA20/EMA50/VWAP/volume, ML prediction/training/learning scope, monitoring/reporting/recovery/backup/restore/emergency controls, and the feature completeness matrix scope. None are removed, weakened, or silently deferred.

---

## 11. Validation results

| # | Check | Result |
|---|---|---|
| 1 | `git diff --check` | PASS — no whitespace errors |
| 2 | Markdown table validation (excl. fenced code blocks) | PASS — see totals below |
| 3 | Cross-document search for all API names and reconciliation terms | PASS — all occurrences consistent post-correction |
| 4 | No document says an existing release API verifies final position closure | PASS — clarified in R6-03 |
| 5 | No document claims caller-supplied evidence is authenticated by the database | PASS — clarified in R6-01/R6-02 |
| 6 | Exact changed-file list | PASS — 5 docs only |
| 7 | Protected source files have zero diff | PASS |
| 8 | Unrelated untracked files remain untouched | PASS |
| 9 | GitHub Actions for resulting commit SHA | No run found; not claimed (no network/GitHub API access) |

**Markdown table validation totals (all relevant reports):**
| Report | Tables | Rows | Errors |
|---|---|---|---|
| `XM_ADAPTER_ARCHITECTURE.md` | 10 | 95 | 0 |
| `XM_INTEGRATION_FEASIBILITY_REPORT.md` | 5 | 66 | 0 |
| `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` | 10 | 85 | 0 |
| `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` | 10 | 98 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV6.md` | 4 | 45 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV5.md` | 6 | 58 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV4.md` | 5 | 51 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV3.md` | 3 | 35 | 0 |
| `XM_ARCHITECTURE_REVIEW_RESOLUTION.md` | 2 | 23 | 0 |
| `XM_SYMBOL_SPECIFICATIONS.md` | 7 | 96 | 0 |
| **Total** | **62** | **652** | **0** |

Validator: custom parser ignoring fenced code blocks; checks header row, separator row, consistent per-table column counts, malformed leading/trailing pipe delimiters, and literal pipe characters inside cells.

**`git diff --check`:** PASS.

**Protected-file diff:** empty — `app/config.py`, `app/db.py`, `app/risk_engine.py`, `app/symbol_validator.py`, `app/simulation/engine.py` unmodified.

**CI workflow:** `.github/workflows/apex-offline-quality.yml` (working directory `APEX-1M-Foundation-Remediated-v0.3.0`); `requirements-ci.txt` pins pytest==8.4.2. Not executed locally; not claimed — no GitHub Actions workflow run exists for the resulting commit SHA (no network/GitHub API access).

---

## 12. Exact changed-file list

Only documentation files are staged and committed:
1. `XM_DEMO_MINIMUM_IMPLEMENTATION_PLAN.md` (R6-01: D4 + D6)
2. `APEX1M_FEATURE_COMPLETENESS_MATRIX.md` (R6-02: S-5 + R-5)
3. `XM_ADAPTER_ARCHITECTURE.md` (R6-03: lifecycle/outcome mapping + warning)
4. `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV5.md` (R6-04: errata section)
5. `XM_ARCHITECTURE_REVIEW_RESOLUTION_REV6.md` (R6-05: new this document)

No source, test, configuration, database, execution-mode, or protected files are changed.

---

## 13. Final commit SHA

Revision 6 final commit SHA: `c3a3ceb79c8efc664873b44ad91f3c778528f806`. Local and remote branch SHA verified equal after push.

---

## 14. CI status

Not executed locally; not claimed. No GitHub Actions workflow run exists for the resulting commit SHA (no GitHub API/network access). Local CI-equivalent commands were not re-run because no source code changed.

---

## 15. Safety and authorization status

- No source code changes occurred.
- No test changes occurred.
- No broker connectivity, order transmission, or execution-mode changes occurred.
- No schema changes occurred.
- SHADOW_SIM remains unchanged and the only supported execution mode.
- DEMO remains a proposed future separate mode, not implemented or enabled.
- No XM/MT5 connection; no credentials; no `order_send()`/OrderSend; no broker WebRequest; no Magic 1001 changes; no VPS/service changes; no merge or deployment.
- **G1 remains BLOCKED.**
- **Phase 2.3 remains NOT AUTHORIZED.**

**STOP after Revision 6 documentation delivery. Do not begin adapter implementation. Independent review is required before any implementation authorization.**
