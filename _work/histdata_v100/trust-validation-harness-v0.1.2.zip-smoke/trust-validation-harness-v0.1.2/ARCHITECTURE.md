# Architecture — v0.1.2

SYNTHETIC TEST DATA — NOT BROKER EVIDENCE.

The copied v0.1.1 immutable evidence models and offline scenarios remain in place. Validators now reject malformed objects before sorting sequences, reading timestamps, normalizing costs, or calculating risk. `Outcome` precedence is explicit and deterministic.

## Reservation consumption

`reconcile` validates reservation, capture, all three complete streams, their expected account/server/stream context, records, timestamps, sequence, and content hashes before calling `AtomicReservationStore`. The store uses SQLite `BEGIN IMMEDIATE`, a version compare-and-swap, monotonic capture high-water, uniqueness constraints for reservation/capture/payload/deal/order/position IDs, and one transaction for consumption rows plus state version. A separate test-only JSON checkpoint detects a restored older SQLite snapshot. The anchor is advanced before SQLite commit; any cross-file interruption leaves a mismatch and fails closed. This models refusal under the test sequence; it is not a production atomicity guarantee or an externally trusted hardware anchor.

## Evidence boundary binding

`validate_completeness` requires expected account, server, and stream arguments at each use. `validate_position_capture` and `validate_deal_capture`, ownership, reservation, and drawdown consumers independently recheck context and payload hash. The expected context comes from the synthetic consuming operation/state, not from the evidence object itself.

## Freshness

The injected clock is used for account snapshot, every position, every deal and each market-data symbol. `FreshnessPolicy` names account, position, deal, market-data-by-symbol, and FX age limits as test values only. The drawdown check also bounds the capture window. No timestamp is borrowed from another surface.

## Failures

Malformed synthetic inputs yield typed rejection reasons. Expected invalid evidence is distinct from unexpected programming exceptions. An injected setup exception is run as a nested pytest probe and reported as one pytest error, zero failures and zero passes; it is not counted as a successful negative security scenario.

## Independent package

Only Python standard-library modules and pytest are used. No `app.*` imports, config/database initialization, broker adapter, network, MT5, or execution path exists in this package.
