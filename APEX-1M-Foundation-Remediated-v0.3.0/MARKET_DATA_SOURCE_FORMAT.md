# Market Data source format

`CSVMarketDataProvider` reads local UTF-8 CSV. It preserves input row order and stores rejected records as `(one_based_csv_row, reason)`; headers are row 1, so the first data row is row 2. It never sorts malformed input into acceptance.

## Tick CSV

Default columns: `timestamp,symbol,bid,ask,sequence`. `sequence` is optional. Prices parse to finite `Decimal` before constructing `MarketTick`; bool-like, non-finite, invalid bid/ask, or malformed sequence values reject. Timestamp examples use ISO-8601 with an offset, such as `2026-02-02T12:00:00Z` or `2026-02-02T13:00:00+01:00`. Naive timestamps reject.

The provider captures its injected import clock once per load, or receives explicit `replay_clock` for historical replay. Each timestamp is compared as a UTC instant with configured clock skew. `received_at` is never a clock authority. The optional `symbols` allowlist rejects unconfigured rows as `SYMBOL_NOT_ENABLED`. Duplicate sequence identifiers and per-stream source-order regressions reject with observable row reasons.

Example column mapping: `{"timestamp":"ts","symbol":"instrument"}`. The mapping is defensively copied at provider construction.

## Candle CSV

Default columns: `symbol,timeframe,open,high,low,close,start_time,end_time,status,volume`. Supported timeframes are `M1` and `M5`; status is `COMPLETE` or `INCOMPLETE`.

- M1 starts on a UTC minute boundary and ends exactly one minute later.
- M5 starts on a UTC five-minute boundary and ends exactly five minutes later.
- Both start and end must be within the import clock's configured skew.
- OHLC values must be positive finite Decimals with consistent highs/lows; volume, when supplied, is a nonnegative finite Decimal.
- A candle timestamp is never rounded, shifted or forward-filled.

Repeated intervals, reversed source order and overlapping intervals reject per symbol/timeframe. If a previously imported incomplete interval is later completed, the completion must use the same source and exact interval. Candle-to-engine ingestion rechecks time, alignment, symbols and metadata tick-size alignment before the snapshot can use the candle.

## Synthetic fixtures

`SyntheticMarketDataProvider` accepts a seed, named scenario, symbol, aware UTC start and nonnegative record count. It includes deterministic `out_of_order_ticks` and `duplicate_ticks` scenarios so strict replay can exercise rejection. `invalid_bid_ask` deliberately raises at the domain-model boundary because a crossed quote cannot be represented as a valid `MarketTick`. Values are fabricated fixtures and are not XM/broker data. Example files remain under `tests/fixtures/market_data/`.

## Sequence-state continuity

CSV tick sequence state is isolated by `(source, symbol)`. Blank sequence cells still undergo timestamp chronology checks and do not erase the last non-null sequence. A later present sequence must advance beyond that retained value. A rejected row does not update accepted timestamp or sequence state. Duplicate sequence values continue to follow the existing duplicate-record rejection policy.
