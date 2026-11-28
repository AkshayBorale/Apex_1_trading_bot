# Market identity and source documentation

## 1. What this data is

| APEX identity | Provider symbol | Market | Quote asset | Timeframe |
|---|---|---|---|---|
| `BTCUSDT` | `BTCUSDT` | Binance **Spot** | USDT | M1 |
| `ETHUSDT` | `ETHUSDT` | Binance **Spot** | USDT | M1 |

Both are centralised-exchange **spot** instruments quoted in **USDT**. Prices come from the
provider's own kline aggregation of executed trades, which is why the canonical rows carry
`price_basis = TRADES`.

## 2. What this data is not

* It is **not** `BTCUSD` or `ETHUSD`. Binance also lists USD-quoted spot markets; those are
  different instruments with different order books and are not used here. The pipeline never
  maps `BTCUSDT` onto `BTCUSD`, never rewrites `source_symbol`, and never converts USDT to USD.
* It is **not** a futures, perpetual or options market. `data/futures/**` is out of scope; no
  funding rate, mark price, index price or premium index is acquired.
* It is **not** XM `XAUUSD`/`BTCUSD`/`ETHUSD` CFD data, not MetaTrader data, and not a broker
  feed. Those instruments have different sessions, spreads, contract sizes and tick behaviour.
* It is **not** evidence of profitability, edge or readiness to trade. Historical candles say
  nothing about execution quality, slippage, spread, latency or capital risk.

## 3. How downstream engines must distinguish it

Every canonical row carries `provider`, `market_type`, `symbol`, `source_symbol`, `timeframe`,
`price_basis`, `source_file` and `source_row`. Any consumer that mixes providers must branch on
`(provider, market_type)` and must not assume:

* 24/7 continuous trading (XM CFDs have sessions and holidays; see the market calendar);
* a fixed contract size or tick value (spot quantities are base-asset amounts);
* that a spread exists in the data (spot klines carry no bid/ask);
* that a missing minute is a market closure — for crypto it is a data gap until proven
  otherwise (see [DATA_QUALITY.md](DATA_QUALITY.md)).

The existing market calendar maps `BTCUSDT`/`ETHUSDT` to `CRYPTO_CALENDAR`, which declares no
scheduled closures, so a missing minute can never be classified as a confirmed closure for
these symbols.

## 4. Aggregation note

This stage does not aggregate to M5 or any higher timeframe. If a consumer requires M5, it must
aggregate only five consecutive valid M1 rows and must refuse to emit a candle from incomplete
input. No aggregated artifact is produced or claimed here.
