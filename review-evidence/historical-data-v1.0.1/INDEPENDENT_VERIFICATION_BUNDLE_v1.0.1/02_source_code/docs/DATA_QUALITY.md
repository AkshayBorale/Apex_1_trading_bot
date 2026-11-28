# Data quality model

## 1. Duplicates

The existing validation module (`app/historical_data/validation.py`) is used unchanged in
behaviour; this stage only guarantees the data it feeds it is complete and correctly numbered.

Two rows sharing a timestamp are compared on **all execution-relevant fields**: open, high, low,
close, base volume, quote volume, trade count and the taker-buy volumes. Comparing OHLC alone
would hide a genuine conflict such as identical prices with a different volume.

| Case | Classification |
|---|---|
| every execution field identical | exact duplicate |
| any execution field differs | conflicting duplicate |
| A, B, A with B conflicting | conflict — A is retained once, B is preserved in the conflict record |
| same OHLC, different volume | conflicting duplicate |
| same OHLC, different trade count | conflicting duplicate |

Conflicts are never resolved silently: the offending rows are reported in
`conflicting_timestamp_count` / `validation_codes` and the month can no longer be labelled
`COMPLETE`.

## 2. Gaps

`app/historical_data/gap_detector.py` classifies each missing interval against the symbol's
explicit calendar. For `BTCUSDT`/`ETHUSDT` the calendar is `CRYPTO_CALENDAR`, which declares no
scheduled closures, so:

* every missing minute is an **unexplained** missing minute;
* `unverified_closure_minutes` stays `0`;
* nothing is forward-filled, interpolated, zero-filled or invented;
* the original observed candles are untouched and the gap remains visible to consumers.

The detector can still label a missing interval as an *unverified* closure for symbols whose
calendar is not trusted; those minutes are counted separately and never reduce the reported
completeness in a way that implies confirmed closure. For these two symbols that path is never
taken.

Each gap is reported with its start, end, missing-minute count and duration; `max_gap_minutes`
records the worst case for the month.

## 3. Quality labels

`completeness_label()` derives one label per month without ever promoting partial data:

| Label | Condition |
|---|---|
| `COMPLETE` | verified, non-empty, no missing minutes, no duplicates, no conflicts, no invalid rows |
| `WITH_GAPS` | verified but at least one missing minute |
| `PARTIAL` | verified, fully covered, but duplicates / conflicts / invalid rows were found |
| `UNVERIFIED` | acquired but not checksum-verified (e.g. provider checksum unavailable) |
| `FAILED` | not available, download/checksum/extraction/validation failure, or zero records |

Completeness is `observed ÷ expected × 100`, rendered as a fixed 4-decimal string derived from
`Decimal` arithmetic; `expected` is the exact number of minutes in the calendar month (for
example 44 640 for a 31-day month, 40 320 for February 2025).

## 4. Validation and quarantine

`validate_dataset` keeps the invariant `valid + quarantined == total_rows − duplicate_rows`.
Quarantined rows (zero or negative prices, high < low, high < open/close, low > open/close,
negative volume or trade count) are counted in `invalid_row_count` / `quarantined_rows` and
excluded from the normalized output, and the month can never be `COMPLETE`.

## 5. Current measured state

Both symbols, 2024-11 … 2026-10 (24 months): 24/24 months `VERIFIED`, provider checksum matched
for every archive, 1 051 200 candles each, 0 missing minutes, 0 duplicates, 0 conflicts, 0
invalid rows, 100.0000 % completeness per month. These figures are the output of the manifests
and were independently reproduced by `tools/verify_binance_acquisition.py`.
