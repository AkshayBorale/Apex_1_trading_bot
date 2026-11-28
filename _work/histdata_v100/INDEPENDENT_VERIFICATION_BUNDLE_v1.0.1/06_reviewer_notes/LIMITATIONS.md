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

## Reviewer clarifications (added 2026-11-28 during the independent filesystem audit)

These notes annotate the limitations above. The 21 numbered items are preserved
verbatim and were not edited. This file is the reviewer-facing copy under
`06_reviewer_notes/`; the release's own `docs/LIMITATIONS.md`, which ships inside
the release ZIP and is mirrored at `02_source_code/docs/LIMITATIONS.md`, is
unchanged.

22. **M1→M5 aggregation exists as a library function, and is not integrated into the
    acquisition pipeline.** `app/historical_data/aggregation.py` implements
    `aggregate_m1_to_m5()` with an `AggregationPolicy` (default `MARK_INCOMPLETE`),
    `M5_MINUTES = 5`, an explicit completeness rule ("all five M1 intervals present"),
    lineage to the source M1 rows, and a reported reason listing the absent M1 offsets.
    It is exercised by `tests/historical_data/test_historical_data_pipeline.py`.
    It is **not** called by the acquisition client, the CLI
    (`tools/binance_historical_acquisition.py`) or the packager
    (`tools/build_histdata_package.py`), and no acquisition run writes an M5 file.
    Items 6 and 17 above therefore remain true of the *pipeline*: no M5 or higher
    timeframe is produced, and there is no M1→M5 aggregation step in the acquisition
    path. The function exists so a later stage can aggregate without re-deriving the
    completeness rules. Its output has **not** been independently validated, and no
    claim is made here about its economic correctness.

23. **`VERIFIED` and `ALREADY_VERIFIED` are both acceptable manifest statuses.**
    A month is `VERIFIED` when the provider's published `.CHECKSUM` digest matched the
    downloaded archive during that run. It is `ALREADY_VERIFIED` when the same month had
    already been verified and the no-overwrite rule left the archive and extracted CSV
    untouched. Both statuses require `official_checksum_status = VERIFIED`, which the
    manifest constructor enforces — it rejects either status without that field.
    In the shipped dataset **46 manifests are `VERIFIED` and 2 are `ALREADY_VERIFIED`**
    (`BTCUSDT` and `ETHUSDT` for `2026-10`, acquired first as the controlled sample and
    re-reported on the full-range run). An acceptance check must test membership in
    `{VERIFIED, ALREADY_VERIFIED}`; an equality test against the string `VERIFIED`
    will wrongly fail two complete, correctly verified months.

24. **Live provider checksum verification was not re-performed during the offline
    audit.** The independent filesystem audit of 2026-11-28 reproduced all 48 manifests
    from local bytes — including comparing each manifest's `official_checksum_value`
    and `archive_sha256` against the archives actually on disk — but made **no** network
    call to `data.binance.vision`. The `--verify-only` code path performs live `.CHECKSUM`
    fetches and rewrites manifests and coverage reports, so it was deliberately not
    executed under the audit's no-network and no-modification rules. Consequently the
    statement "the provider's published digest matched on the day of acquisition" rests
    on the recorded manifest fields and this pipeline's own checksum rule, not on an
    independent live re-fetch during the audit. A reviewer who wants that confirmation
    must run `--verify-only` or a real acquisition with network access. Absence of live
    re-verification is a gap in audit coverage, not evidence of a mismatch.
