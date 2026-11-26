# Market Data Engine MD-21 to MD-27 pre-change assessment

## Identity and baseline

- Project root: `APEX-1M-Foundation-Remediated-v0.3.0`.
- Branch: `feature/market-data-engine-v1.0.0`.
- Market Data package version documented in the current handover: v1.0.3.
- Runtime checked: Python 3.9.6; declared dependency: `pytest>=8.0.0`.
- Pre-change targeted Market Data suite: 79 passed, 0 failed, 0 skipped (pytest quiet summary).
- Pre-change full application suite: 326 passed, 0 failed, 0 skipped (pytest quiet summary).
- Protected hashes captured before code changes: `app/db.py` = `dd736483106f3efbd511a4e89bf26927dea39f163be4aa42e2cbf3fbd3d6bd7c`; `app/risk_engine.py` = `990d240df07f0e84743d391f4f7437ceaac735639a323dde5e135b67ebf3b550`. `git diff HEAD` for both was clean.
- The starting worktree already contained uncommitted artifacts and unrelated modified files (`../.DS_Store`, `../APEX-1M-Foundation-Remediated-v0.3.0.zip`, `tools/static_audit.py`) and untracked previous Market Data/evidence artifacts. They are preserved.
- The repository inventory contains no `.mq4` or `.mq5` baseline EA files; no EA, terminal, deployment, network, risk, or core database files are needed for this scope.

## Existing public surface and flow

The public Market Data module exposes `Clock`, `SystemClock`, `ReplayClock`, `MarketDataConfig`, `QualityState`, `CandleStatus`, `MarketMode`, `MarketTick`, `MarketCandle`, `SymbolMetadata`, `DataQuality`, `SpreadMetrics`, `MarketSnapshot`, `MarketDataEngine`, `HistoricalReplay`, `MarketDataProvider`, `CSVMarketDataProvider`, `SyntheticMarketDataProvider`, `FutureXMDemoProvider`, `MetadataLoadResult`, `MarketDataRepository`, the metadata serializer/deserializer, and timestamp/candle validators.

The engine exposes live and replay ingestion, completion, quality, and snapshot APIs plus compatibility methods `complete_candles`, `quality`, `snapshot`, and `spread`. Replay exposes `step`, `advance`, lifecycle controls and progress. The repository uses the caller's SQLite connection and persists metadata to module-owned tables.

Actual implemented flow: local CSV parses CSV rows and validates timestamps/models before returning immutable tick/candle values; synthetic provider creates deterministic ticks; callers pass values to `MarketDataEngine` live or replay ingestion; the engine validates timestamps, symbol, stream sequence, metadata alignment and candle interval, builds M1/M5, computes spread/quality, then returns a `MarketSnapshot`. Repository persistence/reconstruction is a separate explicit caller action; it is not automatically wired into engine ingestion. There is no Strategy Consumer implementation in this repository; `MarketSnapshot.strategy_eligible` is the future handoff contract.

## MD-21 through MD-27 findings observed before change

| Finding | Root cause and location | Required correction |
|---|---|---|
| MD-21 | In `engine.py`, legacy `quality`, `snapshot`, and `complete_candles` gate caller times on `isinstance(clock, SystemClock)`, so custom production clocks are treated as replay permission. `spread(symbol, now)` always accepts a caller reference, and `_spread` selects metadata at that time. Live `_tick_at` returns `latest` without filtering against evaluation time. | Live wrappers delegate to injected-clock APIs and reject caller timestamps for every clock implementation. Add explicit replay spread/completion entry points. Filter future observations from all live decisions. |
| MD-22 | In `models.py`, `MarketSnapshot` verifies component symbols and some time constraints but does not require M1/M5 timeframe/status correctness, does not carry explicit M5 policy, accepts extra provenance labels through subset validation, and only checks healthy core component presence/spread. It does not reconcile healthy claims with gaps/rejection counters. | Make snapshot validate its own component, time, quality, gap/rejection and exact provenance invariants; carry the engine's `require_m5` policy; derive eligibility only from validated state. |
| MD-23 | In `providers.py`, CSV tick stream state is assigned `(timestamp, sequence)` after each accepted row, overwriting a last non-null sequence with `None`. | Keep last timestamp and last non-null sequence independently, and update only after successful row validation. |
| MD-24 | In `repository.py`, the version table stores one row per canonical symbol/version, but only `load_metadata` exists and returns a single record. No full-history validation/result is provided. | Add atomic all-version retrieval, deterministic effective-time ordering, per-record/domain validation, conflict detection and explicit failure rather than partial history. Preserve `load_metadata`. |
| MD-25 | In `engine.py`, `HistoricalReplay` accepts `symbols` without validating collection type; a string therefore performs substring membership. `start/end` are validated during/after row selection rather than before processing. | Validate aware UTC interval and symbol collection before iteration; use exact membership and explicit inclusive boundaries. |
| MD-26 | In `models.py`, `SymbolMetadata` derives precision from the raw Decimal exponent, rejecting insignificant trailing zeros. | Count significant fractional scale after trimming trailing coefficient zeros without changing the Decimal value or using float. |
| MD-27 | The current `MARKET_DATA_FINAL_COMPLETENESS_AUDIT.md` is a requirements checklist and is not implementation-level evidence. | Replace it with source references, API/clock/failure/persistence/concurrency/dataflow reviews and per-finding test evidence tied to executed results. |

## Baseline tests reviewed

Existing tests include `tests/test_market_data_engine.py`, `tests/test_market_data_v101_remediation.py`, `tests/test_market_data_v102_remediation.py`, and `tests/test_market_data_v103_remediation.py`. The v1.0.3 tests cover MD-11..20 and provider-to-engine/repository/snapshot flows. The baseline test run above occurred before any v1.0.4 remediation edits.
