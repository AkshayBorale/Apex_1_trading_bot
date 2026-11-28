# Market Data quality and snapshot rules

Quality is evaluated per canonical symbol. The deterministic precedence, lowest to highest, is:

`HEALTHY < DEGRADED < INCOMPLETE < STALE < DATA_GAP < INVALID < RECOVERY_REQUIRED`

All active reasons are retained. Unknown reason codes fail closed as `INVALID`; `RECOVERY_REQUIRED` remains explicit. `HEALTHY` requires an eligible current tick, effective metadata, a fresh complete M1, a fresh complete M5 when `require_m5=True`, valid spread metrics, no active gap, and no rejected-record count. The configured freshness and spread thresholds are carried into `MarketSnapshot`, allowing its public constructor to verify those claims directly.

- `DEGRADED`: rejected records without a higher-severity condition.
- `INCOMPLETE`: missing tick, metadata, M1, or required M5.
- `STALE`: required observation exceeds its configured freshness limit.
- `DATA_GAP`: active tick gap or missing continuity within a closed M5 interval.
- `INVALID`: missing/not-effective metadata, misalignment, rejected spread, future/invalid input, duplicate/out-of-order record, snapshot integrity failure, or repository/replay validation error.
- `RECOVERY_REQUIRED`: explicit recovery condition and highest severity.

`SpreadMetrics` carries `price`, `ticks`, `points`, a state, and units. The snapshot checks price against the tick, ticks against metadata `tick_size`, broker points against `10^-digits`, quote-currency unit, and the configured warning/reject thresholds. Spread rejection must appear in quality reasons.

## Live time authority

The engine's injected `Clock.now()` is the only authority for live evaluation and metadata selection. Live APIs are `quality_live`, `snapshot_live`, `spread_live`, `complete_live_candles`, and `complete_candles_live`. Compatibility methods without a time argument call those live methods. Supplying caller time to `quality`, `snapshot`, `spread`, or `complete_candles` raises `ValueError`, including when a custom production clock is injected. Replay has separate APIs with explicit virtual time.

Live quality, spread, and snapshots filter observations and events to the captured evaluation time. A tick accepted within configured future ingest skew remains invisible to live quality/snapshot/spread until its source timestamp is reached. Completed candles and metadata must not lie after evaluation. No timestamp is rewritten. A local process clock is only as trustworthy as its host and does not prove broker-origin authenticity.

## Snapshot integrity contract

`MarketSnapshot` enforces its own invariants even when constructed directly:

- Each component must be the expected domain model and use the snapshot symbol.
- The `m1` slot contains exactly a complete, aligned M1; `m5` contains exactly a complete, aligned M5. End times cannot exceed evaluation time.
- `require_m5` is explicit. A healthy snapshot cannot omit M5 when required.
- Tick/candle prices are checked against metadata. The snapshot validates freshness, current metadata, spread arithmetic/state, rejection counters, gap reasons, quality counters/reasons, and known missing/stale components.
- Provenance must contain exactly the deduplicated source IDs derived from tick, candles and metadata. Missing, duplicate, malformed or unrelated extra labels fail construction. The engine does not authenticate provider identity cryptographically.
- `strategy_eligible` is derived from a valid `HEALTHY` state and the mandatory components/policy. It is not a constructor field and cannot be overridden.

Incomplete/nonhealthy snapshots may be represented when their quality evidence is coherent; they are never strategy-eligible. A corrupted or internally inconsistent object is rejected at construction.

## Replay and timestamp bounds

`HistoricalReplay` requires timezone-aware UTC-normalizable `start` and `end` values and validates `start <= end` before iterating input. Bounds are inclusive. Symbol filters are exact collection membership; string/bytes filters, empty collections, blank IDs and duplicate IDs are rejected. Historical replay uses its own virtual clock and does not change the injected live clock.

See `MARKET_DATA_TEST_REPORT.md` for the executed command results and `MARKET_DATA_FINAL_COMPLETENESS_AUDIT.md` for source/test references and known limitations.
