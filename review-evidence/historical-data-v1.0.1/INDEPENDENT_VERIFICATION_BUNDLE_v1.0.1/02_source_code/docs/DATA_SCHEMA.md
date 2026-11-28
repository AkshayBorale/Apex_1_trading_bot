# Data schema

## 1. Raw provider CSV (immutable, headerless)

`data/historical/raw/binance/spot/{SYMBOL}/1m/{YYYY}/{MM}/{SYMBOL}-1m-{YYYY}-{MM}.csv`

| # | Column | Example (2026-10) | Notes |
|---|---|---|---|
| 0 | open_time | `1790812800000000` | epoch; **µs from 2025-01-01**, ms before |
| 1 | open | `83623.59000000` | provider decimal text, 8 dp |
| 2 | high | `83660.01000000` | |
| 3 | low | `83578.00000000` | |
| 4 | close | `83578.01000000` | |
| 5 | volume | `28.93519000` | base asset volume |
| 6 | close_time | `1790812859999999` | open_time + 59 999 ms |
| 7 | quote_volume | `2419857.11622310` | |
| 8 | trades | `4552` | integer count |
| 9 | taker_buy_base_volume | `14.59132000` | |
| 10 | taker_buy_quote_volume | `1220287.66989310` | |
| 11 | ignore | `0` | reserved by Binance |

Files are never modified, reordered or rewritten. The adjacent `.zip` is the authoritative
artifact and its SHA-256 is recorded in the manifest. Physical line numbers start at 1 for the
first data row (there is no header).

## 2. Canonical normalized CSV (derived, reproducible)

`data/historical/normalized/binance/spot/{SYMBOL}/1m/{SYMBOL}-1m-{YYYY}-{MM}.csv`

```
symbol,source_symbol,provider,market_type,timeframe,timestamp_utc,open,high,low,close,
base_volume,quote_volume,trades,taker_buy_base_volume,taker_buy_quote_volume,
price_basis,source_file,source_row
```

| Column | Meaning |
|---|---|
| `symbol` | APEX instrument identity, e.g. `BTCUSDT` (identical to the source symbol for this provider; never re-labelled to `BTCUSD`) |
| `source_symbol` | provider symbol from the archive filename |
| `provider` | `binance` |
| `market_type` | `SPOT` |
| `timeframe` | `M1` |
| `timestamp_utc` | candle **open** time, ISO-8601 with `Z`, always a whole minute |
| `open`…`close` | `Decimal` rendered with `format(value, "f")`, exact provider text retained |
| `base_volume`, `quote_volume`, `taker_buy_*` | `Decimal`, never binary float |
| `trades` | integer trade count |
| `price_basis` | `TRADES` (provider kline prices for this market) |
| `source_file` | originating provider CSV filename |
| `source_row` | physical 1-based row number inside that CSV |

Normalized output is derived state: it is regenerated from the raw archive, and its SHA-256 is
recorded in both the manifest and the quality report. Deleting it loses nothing that the raw
archive cannot reproduce.

## 3. Acquisition manifest

`data/historical/manifests/binance/{SYMBOL}-1m-{YYYY}-{MM}.manifest.json` — deterministic JSON
(sorted keys, one trailing newline).

Groups of fields:

* **Identity** — `manifest_schema_version`, `acquisition_id`, `provider`, `market_type`,
  `symbol`, `base_asset`, `quote_asset`, `timeframe`, `year`, `month`, `month_key`,
  `pipeline_version`.
* **Source** — `source_url`, `checksum_url`, `download_timestamp_utc`, `archive_filename`,
  `archive_bytes`, `archive_sha256`.
* **Integrity** — `official_checksum_filename`, `official_checksum_value`,
  `official_checksum_status` (`VERIFIED` / `MISMATCH` / `UNAVAILABLE`),
  `extracted_filename`, `extracted_csv_sha256`, `normalized_filename`, `normalized_sha256`.
* **Versions** — `provider_schema_version`, `normalizer_version`, `validation_version`.
* **Coverage** — `record_count`, `expected_minutes`, `observed_minutes`, `first_timestamp_utc`,
  `last_timestamp_utc`, `missing_minute_count`, `unexplained_missing_minutes`,
  `unverified_closure_minutes`, `max_gap_minutes`, `gap_count`, `completeness_percentage`,
  `duplicate_count`, `conflicting_timestamp_count`, `invalid_row_count`, `validation_codes`,
  `quality_label`.
* **Outcome** — `acquisition_status`, `detail`, `warnings`.

Invariants enforced by the manifest constructor:

* `market_type` must be `SPOT`, `timeframe` must be `M1`.
* `official_checksum_status == VERIFIED` is the **only** way to reach `VERIFIED` or
  `ALREADY_VERIFIED`; a manifest cannot claim verification without a matched provider digest.
* `record_count`, `observed_minutes`, duplicate/invalid/gap counts are non-negative integers.

## 4. Quality report

`data/historical/reports/binance/{SYMBOL}-1m-{YYYY}-{MM}.quality.json`

`report_type: BINANCE_SPOT_M1_MONTHLY_QUALITY`, plus `expected_m1_intervals`,
`observed_m1_intervals`, `missing_m1_intervals`, `exact_duplicate_rows`,
`conflicting_timestamp_rows`, `invalid_rows`, `quarantined_rows`, `first_valid_timestamp_utc`,
`last_valid_timestamp_utc`, `max_gap_minutes`, `gap_count`, `data_completeness_percentage`,
`source_archive_verification_status`, `quality_label`, `unexplained_missing_minutes`,
`unverified_closure_minutes`, `validation_codes`, `warnings`.

## 5. Coverage report

`data/historical/reports/binance/{SYMBOL}-1m-coverage-{START}_{END}.json`

`report_type: BINANCE_SPOT_M1_COVERAGE` with `symbol`, `interval`, `market_type`,
`requested_start_month`, `requested_end_month`, `months_requested`, `months_verified`,
`months_failed_or_unavailable`, `complete_months`, `candles_total`, `missing_minutes_total`,
`first_timestamp_utc`, `last_timestamp_utc`, `run_timestamp_utc` and a `months` array carrying
one entry per requested month (`month_key`, `acquisition_status`, `record_count`,
`expected_minutes`, `observed_minutes`, `missing_minute_count`, `max_gap_minutes`,
`completeness_percentage`, `official_checksum_status`, `quality_label`).

The first and last timestamps are the observed boundaries of the acquired data, not the
theoretical boundaries of the requested range.
