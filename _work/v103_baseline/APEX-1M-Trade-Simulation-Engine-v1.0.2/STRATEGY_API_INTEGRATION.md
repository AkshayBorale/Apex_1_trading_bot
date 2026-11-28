# APEX-1M Strategy Engine — Market Data Integration (v1.0.1)

The Strategy Engine consumes the existing Market Data Engine **as-is**. No file
under `app/market_data/` was modified. Nothing here invents an interface.

---

## 1. Exact APIs used

| Purpose | Symbol | Module |
|---|---|---|
| Validated snapshot | `MarketSnapshot` | `app.market_data.models` |
| Completion status | `CandleStatus.COMPLETE` | `app.market_data.models` |
| Completed bar | `MarketCandle` (OHLC, `start_time`, `end_time`, `volume`, `source_provenance`) | `app.market_data.models` |
| Current quote | `MarketTick` (`bid`, `ask`, `source_timestamp`) | `app.market_data.models` |
| Instrument contract data | `SymbolMetadata` (`tick_size`, `digits`, `contract_size`, `version`, `validate_price`) | `app.market_data.models` |
| Data quality | `DataQuality`, `QualityState` | `app.market_data.models` |
| Spread state | `SpreadMetrics` | `app.market_data.models` |
| Live/replay snapshots | `MarketDataEngine.snapshot_live`, `snapshot_at_replay_time` | `app.market_data.engine` |
| Historical replay | `HistoricalReplay` (`advance`, `step`, `progress`) | `app.market_data.*` |
| Persistence | `MarketDataRepository` | `app.market_data.repository` |

Snapshot fields the engine relies on: `strategy_eligible`, `quality`,
`snapshot_timestamp`, `spread`, `metadata_version`,
`observation_metadata_version`, `source_provenance`, `mode`.

---

## 2. Entry points

```python
from app.strategy import StrategyEngine

engine = StrategyEngine()                      # default configuration

# 1) Already-built context (tests, tooling)
result = engine.evaluate_context(ctx)          # -> ScanResult

# 2) Market Data objects
result = engine.evaluate_symbol(snapshot, m1_series, m5_series)

# 3) Straight from the Market Data Engine (latest snapshots only)
result = engine.evaluate_engine_snapshot(market_engine, snapshot)

# 4) Portfolio instant (one APEX position across symbols)
market = engine.evaluate_market({symbol: (snapshot, m1, m5), ...})
#    -> MarketScanResult(results, selected, signals, no_trade)
```

Replay:

```python
from app.strategy.replay import ReplayFrame, run_replay, run_portfolio_replay

frames = [ReplayFrame(snapshot, m1_series, m5_series), ...]
results = run_replay(engine, frames)            # non-decreasing time required
instants = run_portfolio_replay(engine, frames) # grouped by evaluation instant
```

`ReplayFrame` validates that both series belong to the snapshot's symbol and are
evaluated at `snapshot.snapshot_timestamp`, so replay cannot mix times.

Every entry point applies the same canonical construction: the configured
symbol profile is authoritative, indicators/regime/structure are recalculated
from the validated series, and caller-supplied derived values are ignored.
`evaluate_context(ctx)` does **not** trust `ctx.profile`,
`ctx.m1_indicators`, `ctx.m5_indicators`, `ctx.regime` or `ctx.metadata`.

---

## 3. History provider and exact snapshot anchoring

`app/strategy/history_provider.py` is the isolated boundary for completed
candle history. `MarketDataHistoryProvider` owns the only knowledge that the
Market Data Engine stores candles in `engine.m1[symbol]` / `engine.m5[symbol]`.
It validates structure and returns only `CandleStatus.COMPLETE` candles ending
at or before the cutoff. A changed internal structure raises a typed
`HistoryProviderError`; it never silently returns partial or substituted
history. If the foundation later publishes a public history accessor, only
this module changes.

`app/strategy/market_adapter.py` builds a `StrategyContext` from a
`MarketSnapshot` plus `MarketSeries`. It is read-only and contains no business
rules. A timestamp is not candle identity: the last supplied M1 and M5 candles
must be exactly `snapshot.m1` / `snapshot.m5` on **every** identity field
(symbol, timeframe, OHLC, volume, start/end, status, price basis, source and
source provenance). Historical lookback must be complete, UTC-aware, strictly
ordered, duplicate-free and non-overlapping. A strategy-eligible canonical
context additionally requires HEALTHY quality and both timeframes.

Explicit replay series injection is supported (`context_from_series`), with the
same validation; only the source of the candles differs.

---

## 4. Metadata handling

Prices are validated against `SymbolMetadata.tick_size` and `digits`; the
adapter never hardcodes contract size, tick value, lot size, pip value, account
currency or symbol suffix.

`snapshot.metadata_version` is recorded on every candidate and signal, and
`validate_signal` reports `METADATA_VERSION_MISMATCH` when the version used at
decision time differs from the version presented for validation. Historical
metadata is never silently replaced by the latest metadata.

---

## 5. Persistence

The engine itself does not write to the database and does not modify `app/db.py`.

---

## 6. v1.0.1 integration notes

* `evaluate_context`, `evaluate_symbol`, `evaluate_engine_snapshot`,
  `evaluate_market`, `evaluate_market_engine`, `run_replay` and
  `run_portfolio_replay` all route through canonical construction; there is no
  alternative bypass.
* `StrategySignal` requires `evaluation_time == source_snapshot_timestamp` and
  `source_snapshot_quality == "HEALTHY"`. `validate_signal` also reports
  non-UTC timestamps, missing metadata versions, symbol/profile mismatch and
  missing identity.
* `track_outcome` validates the full forward M1 sequence and rejects a candle
  that starts before the signal, even if it ends after evaluation.
* `track_outcome`/`summarize` use only supplied evaluation and resolution
timestamps; no wall clock is consulted.
* The standalone documentation audit is
  `python3 tools/strategy_documentation_audit.py`; foundation audits remain
  separate and are not required for this package.
Candidates, signals, traces and outcomes are plain frozen dataclasses returned in
`ScanResult` / `MarketScanResult`; they can be persisted by a separate,
versioned repository using the deterministic `candidate_id` / `signal_id` as the
idempotency key. This milestone ships the models, not a new database schema.

---

## 6. Safety

No MT5, XM, broker API, `OrderSend`, `WebRequest`, socket, HTTP client,
subprocess or environment mutation exists anywhere in `app/strategy/`
(verified by `tests/strategy/test_safety_boundaries.py`). The module cannot
execute, size or approve a trade; the risk engine keeps that authority.
