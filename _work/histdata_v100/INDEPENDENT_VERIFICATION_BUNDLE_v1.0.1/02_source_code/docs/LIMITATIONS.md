# Known limitations

## Scope

1. Only Binance **Spot** `BTCUSDT` and `ETHUSDT` at **1m** are supported. Any other symbol or
   interval is rejected; nothing is silently substituted.
2. Only monthly archives are used. Daily archives, trades and aggTrades datasets are out of
   scope, so a partial trailing month is not assembled from daily files.
3. No USD-quoted market is acquired and no USDT→USD conversion exists anywhere in the pipeline.
4. No futures, perpetual, options, mark-price, index-price or funding-rate data is acquired.
5. No XM, MetaTrader, CFD or broker data is produced. This stage says nothing about XM XAUUSD
   or any broker instrument.
6. No M5 or higher timeframe is produced or claimed.

## Data truth

7. The provider's own aggregation is taken as published. A matched checksum proves the bytes are
   what Binance published, not that Binance's aggregation is economically correct.
8. Spot klines contain no bid/ask, no spread and no depth, so any downstream simulation of
   execution cost must model spread and slippage itself.
9. Completeness is measured against the theoretical minutes in a UTC month. It cannot detect a
   candle that the exchange published with real but erroneous prices.
10. `close_time` is the last millisecond of the minute (`open_time + 59 999 ms`), not the next
    minute. Consumers must key on the open time.
11. Gap detection can only report what the archive lacks; it cannot tell a genuine no-trade
    minute that the exchange omitted from a pipeline outage at Binance.

## Operational

12. Acquisition requires outbound HTTPS to `data.binance.vision`; without it only the offline
    tests and `--verify-only` can run.
13. Resumable downloads are limited to whole-archive granularity: an interrupted archive is
    re-downloaded rather than byte-range resumed, because a partially published archive is never
    trusted. Temporary files are unique per attempt and removed on failure.
14. Retries are bounded (default 3 attempts with exponential backoff). A sustained outage ends
    the month as `DOWNLOAD_FAILED`; it is never retried indefinitely.
15. Provider checksum availability is not guaranteed. When the CHECKSUM document cannot be
    fetched the archive is retained as `DOWNLOADED` and the month is not reported as verified.
16. No background scheduler, daemon or automatic refresh exists; acquisition is an explicit
    operator-run command.
17. Normalized data is derived state and is regenerated per month; there is no cross-month
    compaction, database load or M1→M5 aggregation step.

## Claims explicitly not made

18. This stage does not establish trading profitability, edge, or production readiness.
19. No conclusion is drawn about the APEX strategy, risk rules or capital protection.
20. APEX remains **SHADOW_SIM ONLY**; G1 remains **BLOCKED**; Phase 2.3 remains **NOT
    AUTHORIZED**. Nothing in this module places, routes or simulates an order.
21. HistData and Dukascopy providers are not implemented. They must not be started until this
    stage has been independently reviewed.
