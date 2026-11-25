# Remediation Report — v0.1.2

SYNTHETIC TEST DATA — NOT BROKER EVIDENCE.

## TVH-121 — Reservation evidence replay

**Original defect:** the same reservation, capture, and original reconciliation state could be accepted repeatedly. **Reproduction:** `reports/pre-fix-reproduction.json` records both baseline calls accepted. **Root cause:** the validator returned a decision without atomically consuming identity or advancing caller-visible state. **Correction:** `reservation.py` validates the full evidence set and calls `AtomicReservationStore`, which commits capture, reservation, order/deal/position identities, sequence, consumed state, and version with SQLite transaction/CAS and unique constraints. A separate synthetic checkpoint makes older DB restoration fail closed. **Tests:** A01–A10 cover first accept, replay, reservation reuse, deal conflict, altered payload, restart, failed state preservation, competing attempts, old snapshot, account/server mismatch. **Mutation:** killed; see `reports/mutation-results.json`.

## TVH-122 — Evidence identity binding

**Original defect:** completeness validation accepted foreign account/server and unknown stream records; point-of-use consumers did not check completeness context. **Reproduction:** baseline tests recorded all three accepted and ownership accepted foreign completeness. **Correction:** `validate_completeness` requires expected account/server/stream; position/deal capture, ownership, reservation, and drawdown boundaries revalidate their own context and payload identity. **Tests:** B01–B12 cover positive, account/server/stream mismatches, each consumer, post-validation payload changes, hash mismatch, and missing expected context. **Mutation:** killed.

## TVH-123 — Malformed evidence and unexpected errors

**Original defect:** mixed page sequences raised TypeError; missing timestamps raised AttributeError. **Reproduction:** exact exception types are in the pre-fix JSON and JUnit file. **Correction:** top-level and field types are checked before sort, timestamp access, Decimal math, or range comparisons. Expected malformed data produces deterministic decisions; errors from programming faults are left visible to pytest. **Tests:** C01–C15 cover sequence, timestamp, identity, page count, Decimal invalid/NaN/infinities, malformed record, and an injected setup exception. Nested pytest records the injected RuntimeError as `errors=1`, `failures=0`; it is not treated as a passed rejection. **Mutation:** killed.

## TVH-124 — Drawdown freshness

**Original defect:** stale positions and deals could reach drawdown while account data was fresh. **Reproduction:** both baseline validators accepted five-day-old position/deal evidence. **Correction:** account, each position, deal capture and each deal use the injected clock and independently named age policies; market data is checked per symbol; FX conversion has its own age check; capture windows are bounded without timestamp fallback. **Tests:** D01–D15 cover fresh positive, stale/future/missing evidence, per-symbol BTC/ETH/XAU, window mismatch, no fallback, and stale FX. **Mutation:** killed.

## Regression and test preservation

All 32 v0.1.1 scenarios are retained in `tests/test_scenarios.py` and pass with explicit consumer context and structured deal captures. Changes to its C02, D04, reservation, completeness, and drawdown calls adapt to mandatory context/state APIs while preserving their threat assertions; added tests strengthen state, context, and freshness assertions. v0.1.1 remains unchanged.

## Verification

Exact commands, dynamically parsed counts, nested exception report, mutation results, isolation and hash results are in `TEST_RESULTS.md` and `reports/test-results.json`. No app file, app test, existing audit, schema, migration, configuration, or release artifact was changed.
