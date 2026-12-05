# B-5 / S-5 Remediation Design — Reservation Release Authorization

## 1. Reservation-release APIs and callers

| API | Location | Prior behavior | Callers |
|---|---|---|---|
| `reserve_apex_position` | app/db.py | Atomic slot claim (`reserved`). | risk_engine on approval |
| `transition_position_reservation` | app/db.py | Monotonic `reserved→submitted→open`. | dispatch/open paths |
| `release_unsubmitted_reservation` | app/db.py | Deletes only `state='reserved'`. | timeout/reject paths |
| `release_reservation_after_reconciliation` | app/db.py | Deleted `submitted`/`open` on caller string. | restart/manual reconciliation |
| `reconcile_on_restart` | app/db.py | Deleted `submitted`/`open` for caller-supplied absent intents + string. | daemon restart |

No other module releases reservations. `risk_engine` only reserves.

## 2. State-transition model

States: `reserved`, `submitted`, `open`. Transitions (monotonic, enforced): `reserved→submitted`, `submitted→open`. Release (delete) only:
- `reserved` via `release_unsubmitted_reservation` (time/expiry).
- `submitted`/`open` only via synthetic SHADOW_SIM reconciliation (production blocked) with replay protection.

No transition to an unprotected/downgraded state exists. `open` reservations are never auto-expired.

## 3. SHADOW_SIM vs future authenticated broker reconciliation

- SHADOW_SIM: simulation-only; release of dispatched claims is explicitly synthetic and never presented as broker-authenticated. Gated by persistent DB role `SHADOW_SIM`.
- Production (`PRODUCTION` role): no broker evidence source exists (G1 BLOCKED). Release of `submitted`/`open` fails closed (returns False, no deletion).

## 4. Evidence authorization mechanism

- Caller-supplied strings, UUIDs, references, booleans, hashes, and assertions never authorize release in production.
- A future `BrokerPositionSnapshot` + `verify_broker_position_snapshot` contract is defined; its verifier raises (fail closed) until a genuine broker source exists.
- Replay protection ledger `reservation_reconciliation_evidence` prevents a reference consumed for one intent being reused for another.

## 5. Database transaction and concurrency design

- All release paths use `BEGIN IMMEDIATE` write serialization + integrity baseline verification.
- Single slot (`slot=1`) + UNIQUE intent prevents duplicate reservation.
- Concurrent attempts serialize on the write lock; second reservation rejected while first claim unresolved.

## 6. Crash consistency and integrity publication

- State mutation and audit event occur in one transaction; integrity baseline published only after commit.
- Crash before commit leaves reservation retained (fail safe).
- Integrity publication failure does not delete the reservation.

## 7. Backward compatibility and migration

- Schema v8 → v9 adds `reservation_reconciliation_evidence` (additive, no data loss).
- Existing `release_unsubmitted_reservation` (reserved-only) unchanged.
- SHADOW_SIM legitimate lifecycle preserved.

## 8. Failure behavior

Missing, stale, malformed, oversized, future-dated, replayed, conflicting, or incomplete evidence retains the reservation. Production always retains. No silent downgrade. Final status: IMPLEMENTATION COMPLETE — PENDING INDEPENDENT REVIEW.
