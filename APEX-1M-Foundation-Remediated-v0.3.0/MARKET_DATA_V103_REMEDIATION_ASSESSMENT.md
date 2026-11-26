# APEX-1M Market Data Engine v1.0.3 Remediation Assessment

Branch inspected: `feature/market-data-engine-v1.0.0`.

Assessment prepared before v1.0.3 implementation. The working tree already contains uncommitted project artifacts and edits; those are preserved. The current public surface is used only by Market Data tests and fixtures. `ApexDB` is caller-owned and commits or rolls back at its context-manager boundary; `MarketDataRepository` executes statements on the supplied connection and must keep doing so.

## Existing implementation

`app/market_data/` contains six modules:

- `__init__.py` exports immutable market tick/candle/metadata/quality/snapshot models, the engine and local CSV/synthetic providers.
- `config.py` defines `MarketDataConfig` for symbol allowlist, freshness, gaps, price basis, spread thresholds, duplicate policy, retention, skew and M5 requirement.
- `models.py` defines `QualityState`, `CandleStatus`, `MarketTick`, `MarketCandle`, `SymbolMetadata`, `DataQuality` and `MarketSnapshot`.
- `providers.py` defines `MarketDataProvider`, `CSVMarketDataProvider`, `SyntheticMarketDataProvider`, the `FutureXMDemoProvider` placeholder, and CSV parsing helpers.
- `engine.py` defines `MarketDataEngine` and `HistoricalReplay`; the engine ingests ticks, creates M1/M5 candles, evaluates quality, builds snapshots and reports spread.
- `repository.py` defines `MarketDataRepository` for metadata and quality events on an existing SQLite connection.

Current public constructors and operations include: `MarketDataConfig(...)`; model constructors; `MarketDataEngine(config, clock=None)`, `set_metadata`, `ingest_tick`, `ingest_replay_tick`, `complete_candles(now)`, `quality(symbol, now)`, `snapshot(symbol, now)`, `spread`; `HistoricalReplay(ticks, start, end, symbols, speed)`, `step`, `pause`, `resume`, `stop`, `progress`; CSV provider constructor/`load`/`ticks`/`candles`; synthetic provider constructor/`ticks`/`candles`; repository constructor/`save_metadata`/`save_quality`; and the provider protocol. Existing module-private helpers are not part of the intended consumer contract.

## Findings and proposed implementation

| Finding | Existing defect and affected API | Proposed correction | Regression and integration coverage |
|---|---|---|---|
| MD-11 | `quality`, `snapshot` and `complete_candles` accept caller time. Clock use is not unified across evaluation. `HistoricalReplay` does not own a progressing virtual-time controller. | Add a small `Clock` protocol with UTC `now`, `SystemClock`, and replay clock. Live public operations acquire one trusted engine clock value and expose replay-only time-taking operations. Snapshot passes one captured time to all checks; candle completion uses interval end. Keep compatibility wrappers only where they cannot confer live clock authority. | Forged past/future arguments, stale tick/M1/M5, replay evaluation, early completion, one-read snapshot clock tests. |
| MD-12 | CSV tick import never checks future time, unlike candles. CSV provider lacks symbol allowlist context and has provider-defined live clock. | Add shared UTC observation-time validation and apply it to CSV tick and candle rows. Keep row-specific errors and explicit import/replay reference. Validate per row; preserve timestamps. | Future/permitted/historical timestamp rows, naive timestamps, row numbers, independent symbols and end-to-end CSV tick path. |
| MD-13 | `MarketCandle` checks duration only, not aligned starts. Tick builder and M5 grouping assume alignment. | Implement one interval validator used by model, CSV, tick-built M1, M5 aggregation and replay. Normalize comparisons to UTC and reject instead of rounding. | M1/M5 aligned boundaries, seconds/microseconds, offsets, duration and CSV rejection. |
| MD-14 | `MarketSnapshot` validates only its evaluation timestamp. It can combine symbols and inconsistent quality or provenance. | Add one snapshot invariant validator for symbol identity, observation timing and references. Permit documented mixed sources only when component/source contracts are compatible. Preserve immutable nested values and reject invalid construction. | Correct/mismatched components, missing tick, provenance compatibility, invalid quality snapshots and consumer-facing pipeline. |
| MD-15 | `save_metadata` persists only broker symbol/source, preventing reconstruction. No read method or format version exists. | Add versioned JSON serializer/deserializer with Decimal strings and canonical aware UTC times. Add `load_metadata(broker_symbol, version=None)` and explicit legacy-incomplete handling. Continue using supplied connection and its transaction. | Full round trip, exact decimals, currencies/options, malformed/legacy payloads, rollback and reopen on existing `ApexDB`. |
| MD-16 | `speed` is stored but has no effect; ticks are processed one at a time using source timestamp as replay time. | Replace sorted tuple replay with a deterministic, step-driven replay controller. Virtual time advances by source elapsed time divided by speed; pause/resume/stop/progress are explicit and no real sleeping is used. | 1x/2x, unequal source intervals, lifecycle/progress/empty/completed/repeat determinism. |
| MD-17 | Tick dedup/order compares only latest tick; equal-time sequence regressions and old duplicates may pass. Sequence scope is implicitly symbol-only. | Validate per `(source, symbol)` stream. Track sequence/timestamp, reject repeated/regressed sequence and equal-time regressions; bound live dedup memory while replay checks full replay scope. No fabricated sequence for absent values. Document source reset behavior. | Sequence 10/9, duplicate after intervening records, equal timestamps, different sources, absent sequence and reset. |
| MD-18 | Metadata registration overwrites the current map without revalidating retained observations or honoring effective time. | Retain accepted observations/candles needed for validation, revalidate prices on metadata registration/replacement, track invalidation reasons and metadata versions, and select effective metadata for replay time. Snapshots remain immutable and refer to the metadata used for validation. | Pre-metadata tick, valid/misaligned retained ticks/candles, replacement, future-effective metadata and replay across versions. |
| MD-19 | Config validation misses type errors, mutable symbol input, duplicate/blank symbols, bool integers, float spread values and several ranges. | Freeze and defensively tuple-copy symbols; enforce normalized symbol policy without undocumented case changes; validate exact types, units, ranges and cross-field relations. Validate provider/replay configuration at construction too. | Invalid type/bool/float, blank/duplicate/mutable symbols, ranges, threshold relation and immutable valid config. |
| MD-20 | `HistoricalReplay` sorts all input by timestamp/sequence, hiding source ordering defects. It also merges streams across source/symbol before processing. | Preserve original ordinal and stream identity. Strict mode rejects order defects and duplicates without sorting. If explicit normalization is retained, report reorder counts and original positions; default remains strict. | Ordered, reversed, duplicate, multiple-symbol/source input, explicit normalization and synthetic out-of-order scenario. |

## Cross-component and public API test plan

Add integration tests using actual provider, engine, repository and model objects for CSV tick, CSV candle, synthetic M1/M5, metadata lifecycle, persisted reconstruction, replay lifecycle, invalid replay, and stale downstream quality. Extend the API inventory with validation, clock authority, failure behavior, output contract and test coverage. Trace CSV, synthetic, model normalization, symbol/tick validation, aggregation, spread, quality, snapshots, persistence/reconstruction, replay and future consumer paths.

## Integration and compatibility impact

Only `app/market_data/`, Market Data tests, and the five requested Market Data documents plus three v1.0.3 reports are in scope. Existing `app/db.py`, risk engine, baseline EA, trust harnesses and evidence-interface implementation remain untouched. `MarketDataRepository` continues to accept the caller's SQLite connection, issues no transaction control, and stores complete payloads in its existing module-owned table. No schema change is planned for core APEX tables. Existing method names can remain as wrappers where they capture injected time and cannot accept external live time; arbitrary caller timestamps are retained only on clearly replay-specific methods.

## Known limitations and open verification points

- The system clock is host-local trust and cannot authenticate broker-origin observations.
- `FutureXMDemoProvider` remains a placeholder; XM/MT5/network/credentials/execution are unsupported.
- Tick-derived volume is unavailable; strategy signals and ML remain out of scope.
- SQLite `ApexDB` transaction ownership stays with the caller. Tests must demonstrate rollback at the context boundary and no nested commit from the repository.
- Concurrent calls are not currently synchronized. This implementation will document single-writer expectations and test atomic snapshot capture only if the existing product requires concurrent ingestion; no broad lock architecture is assumed.
- Replay speed is deterministic virtual-time scaling, not wall-clock playback or real-time pacing.

Assessment completed before implementation. The delivered implementation adds `clock.py` and `validation.py`, makes configuration and domain values immutable/validated, adds live and replay clock APIs, strict stream-aware ingestion and replay, aligned candle validation, complete metadata persistence, quality precedence, and snapshot provenance/identity checks. Current public API and verification results are summarized in `MARKET_DATA_HANDOVER.md` and `MARKET_DATA_TEST_REPORT.md`.
