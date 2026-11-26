# APEX-1M Market Data Engine v1.0.3 architecture

The Market Data Engine is an offline, single-writer subsystem. It consumes local CSV or deterministic synthetic observations, validates them into immutable Decimal domain objects, records them in the in-memory engine, and exposes quality-checked `MarketSnapshot` values. Metadata persistence is an explicit repository operation on the caller's SQLite connection. No Strategy Engine implementation exists here; the snapshot is the intended future handoff contract.

```mermaid
flowchart LR
  CSV[Local CSV] --> Parse[Parse rows]
  Synthetic[Seeded synthetic provider] --> Domain[Validated immutable Decimal values]
  Parse --> Validate[UTC, symbols, order, sequence, candle interval]
  Validate --> Domain
  Domain --> Engine[MarketDataEngine]
  Clock[Injected live Clock] --> Engine
  Replay[HistoricalReplay virtual time] --> Engine
  Engine --> Candles[Completed M1 and M5]
  Engine --> Spread[SpreadMetrics and units]
  Candles --> Quality[Per-symbol DataQuality]
  Spread --> Quality
  Engine --> Snapshot[Validated immutable MarketSnapshot]
  Metadata[Versioned SymbolMetadata] --> Engine
  Metadata --> Repository[MarketDataRepository]
  Repository --> SQLite[(Market Data-owned tables)]
  Repository --> History[Reopened metadata history]
```

## Implemented data path

1. `CSVMarketDataProvider.load()` parses source rows in order, captures one trusted import-clock instant or explicit replay reference, validates time/skew, symbol allowlist, duplicates/chronology/sequence, candle interval and domain fields, and exposes accepted immutable rows plus `(row_number, reason)` rejections.
2. `SyntheticMarketDataProvider` creates seeded `MarketTick` values. It has no network or terminal integration.
3. `MarketTick`, `MarketCandle`, and `SymbolMetadata` validate their domain invariants. The engine applies effective metadata at each observation time, tracks per `(source, symbol)` sequences, creates M1 OHLC, and derives M5 only from five consecutive completed M1 intervals.
4. `MarketDataEngine` evaluates quality and spread at one captured live clock value, or at an explicit replay time. Snapshots include the `require_m5` policy and freshness/spread thresholds needed to validate the public integrity claim.
5. `MarketDataRepository` persists full versioned metadata in module-owned SQLite tables. Callers explicitly reload and register each version into an engine; repository access is not implicitly part of tick ingestion.
6. The future consumer boundary is `MarketSnapshot.strategy_eligible`. No strategy consumer is implemented in this repository, and snapshot eligibility does not authorize execution.

## Live and replay clock contract

The injected engine clock is the sole live evaluation authority. `quality_live`, `snapshot_live`, `spread_live`, and both live candle-completion names (`complete_live_candles`, `complete_candles_live`) capture `self.clock.now()`. Compatibility methods `quality(symbol)`, `snapshot(symbol)`, `spread(symbol)`, and `complete_candles()` behave as live methods. If a caller supplies a time to one of those wrappers, it raises `ValueError` regardless of the injected clock's concrete type. It never converts a wrapper call into replay.

Replay time is explicit on `quality_at_replay_time`, `snapshot_at_replay_time`, `spread_at_replay_time`, `complete_replay_candles` / `complete_candles_at_replay_time`, and replay ingestion APIs. These methods do not advance or replace the live clock. Live selection excludes future ticks and candles, including observations accepted only within configured ingest skew, until their timestamps are reached. Host-clock trust is bounded by the host and is not broker-origin authentication.

`HistoricalReplay` validates UTC-aware start/end bounds before reading records. Bounds are inclusive. `symbols` is `None` or a non-empty collection of exact identifiers; strings and bytes are rejected. Replay is strict about original order unless explicit normalization is requested. `step`, `advance`, `pause`, `resume`, `stop`, and `progress` operate on mutable controller state and are not synchronized across threads.

## Metadata time and database behavior

Metadata versions are ordered by their UTC effective-from timestamps. For the current metadata contract, each version is effective on the half-open interval from its effective timestamp to the next version's effective timestamp; the final version has no end. No explicit `effective_to` field exists in the current model/schema. Repository `load_metadata_versions` returns a validated all-or-failure history and exposes derived effective intervals. A versioned repository migration adds a broker-symbol lookup column to the Market Data-owned history table and records its schema version. It does not modify `app/db.py` or APEX core tables.

`ApexDB` owns commit/rollback at its context boundary. `MarketDataRepository` issues SQL on the connection it receives and does not commit, roll back, open another connection, or retry SQLite failures.

## Concurrency and boundaries

- `MarketDataEngine` explicitly supports a single writer; its dictionaries, sequence windows, in-memory candles and snapshots use no locks.
- A `CSVMarketDataProvider` instance mutates its accepted/rejected lists during `load()` and is not safe for concurrent loads. Separate instances have isolated state.
- `SyntheticMarketDataProvider` creates a local seeded PRNG per call, so independent calls are deterministic and do not share RNG state.
- `HistoricalReplay` is a mutable single-controller iterator; concurrent calls can race and are unsupported.
- `MarketDataRepository` relies on SQLite and caller-owned connection/transaction semantics. No concurrent multi-writer safety or retry behavior is claimed or tested.
- Source IDs and metadata are local provider claims. Provenance is checked against the exact snapshot component source set, but no signature or broker-origin authenticity is provided.
- No Strategy Engine, risk calculation, order, terminal, account, XM, MT5, network, or live/Demo execution code is implemented. G1 remains BLOCKED, Phase 2.3 remains NOT AUTHORIZED, and execution remains SHADOW_SIM ONLY.
