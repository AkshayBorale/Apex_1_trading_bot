# Market Data integration assessment

## Existing integration points

`app/db.py` supplies the existing SQLite WAL connection, transactions, migration path, and `ApexDB` context manager. `app/models.py` and `app/symbol_validator.py` contain risk-engine-specific symbol contracts; they are not reused as market-data metadata because they require broker-provided fields and use float-oriented legacy interfaces. The new engine exposes Decimal metadata for a later adapter to risk validation.

Application modules, risk invariants, baseline EA behavior, Magic Numbers 1001/2002, and all evidence-interface/harness packages remain untouched. There was no market-data module, provider, candle builder, source abstraction, or snapshot contract to reuse.

## Components and change scope

New: `app/market_data` provides local CSV/synthetic providers, typed data models, tick/candle processing, quality states, snapshots, replay, and a repository. New tests are `tests/test_market_data_engine.py`.

Modified: no existing database migration. `MarketDataRepository` creates its two market-data tables through the caller-owned existing `ApexDB` connection and its outer transaction. It deliberately stores metadata and quality events only; raw CSV/synthetic ticks remain source/replay artifacts so the risk database is not used as an unbounded tick store.

## Compatibility, persistence, and test plan

Repository initialization uses `CREATE TABLE IF NOT EXISTS` on the existing connection and the `ApexDB` outer transaction, without altering existing tables or schema version. Risks: future callers need explicit symbol mapping and metadata; no broker-specific assumptions are made. Tests cover CSV parsing/rejections, synthetic determinism, ticks, spread units, candles, gaps, quality isolation, snapshots, replay, and SQLite repository use.

Execution, baseline EA, broker connectivity, strategy signals, and trade simulation are outside scope.
