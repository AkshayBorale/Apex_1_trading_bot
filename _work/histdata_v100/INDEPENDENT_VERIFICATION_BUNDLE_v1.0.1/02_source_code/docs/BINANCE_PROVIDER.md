# Binance Spot provider — architecture and verified source facts

## 1. Research record

| Item | Value |
|---|---|
| Provider | Binance (Spot) |
| Official archive host | `data.binance.vision` (HTTPS only) |
| Official documentation | <https://github.com/binance/binance-public-data> |
| Archive browser | <https://data.binance.vision/?prefix=data/spot/monthly/klines> |
| Research date | **2026-11-28** (UTC) |
| Verified by | live archive resolution and 48 successful monthly acquisitions on that date |
| Latest complete UTC month at research time | **2026-10** |

Facts confirmed against the official repository documentation and against the archives
themselves:

1. Monthly Spot kline URL pattern:
   `https://data.binance.vision/data/spot/monthly/klines/{SYMBOL}/{INTERVAL}/{SYMBOL}-{INTERVAL}-{YYYY}-{MM}.zip`
2. Symbols are upper-case, concatenated base+quote with no separator (`BTCUSDT`, `ETHUSDT`).
   A separate `BTCUSD` (stablecoin-quoted) market also exists and is **not** used here.
3. Interval folder for this stage is exactly `1m`. Other intervals exist (`3m`, `5m`, …) and
   are rejected by the resolver.
4. Each archive is a ZIP containing exactly one headerless CSV named
   `{SYMBOL}-{INTERVAL}-{YYYY}-{MM}.csv`.
5. CSV column order (12 columns, no header) is the `/api/v3/klines` order:
   `open_time, open, high, low, close, volume, close_time, quote_volume, trades,
   taker_buy_base_volume, taker_buy_quote_volume, ignore`.
6. **Timestamp unit:** epoch **milliseconds** before 2025-01-01 and epoch **microseconds**
   from 2025-01-01 onwards (stated in the official README and reproduced in the acquired
   data: a 2024-12 row starts with 13 digits, a 2026-10 row with 16 digits).
7. `close_time` equals `open_time + 59 999 ms`; it is the last millisecond of the minute, not
   the next minute.
8. Integrity sidecar: any archive URL plus `.CHECKSUM` returns a single line
   `"<sha256-hex>  <filename>"`. The digest covers the ZIP bytes.
9. Monthly archives are published on the **first Monday of the following month**; a month is
   therefore requested only after it is complete in UTC. The resolver refuses future or
   incomplete months instead of producing a URL that would 404.
10. Revisions: Binance re-publishes a monthly file only rarely; the site exposes `Last-Modified`
    and the `.CHECKSUM` digest changes if the bytes change. Because the pipeline never
    overwrites a raw archive, a changed upstream digest surfaces as a checksum mismatch on a
    later verification run rather than silently replacing accepted data.

No unofficial mirror, GitHub dataset, Google Drive copy, broker dataset or futures archive is
used. `data/futures/**` is explicitly out of scope for this Spot stage.

## 2. Module responsibilities

| Module | Responsibility |
|---|---|
| `archive_resolver.py` | Validates symbol/interval/month, builds `ArchiveTarget` (URL, checksum URL, filenames, expected minute count, first/last expected timestamps), iterates month ranges, refuses incomplete months |
| `checksum.py` | Parses the two-field CHECKSUM document, compares digests, never invents a result |
| `zip_extractor.py` | Opens the ZIP, rejects traversal/absolute/extra/oversized/over-compressed members, verifies CRC, writes one CSV into a scratch directory, records its SHA-256 |
| `kline_reader.py` | Parses rows into `KlineRow` with `Decimal` values, aware UTC timestamps, physical source row numbers; rejects malformed rows instead of skipping them |
| `normalizer.py` | Emits the canonical APEX CSV with provider identity and provenance |
| `manifest.py` | Builds the acquisition manifest, quality document and coverage document; enforces that a verified status implies a matched provider checksum |
| `client.py` | Orchestrates one month: resolve → fetch → checksum → extract → parse → validate → normalize → manifest → report |

`client.py` never imports `urllib`. The transport is passed in as a callable (defaulting to the
`tools` implementation), which keeps the core importable and testable without a network.

## 3. Storage layout

```
data/historical/raw/binance/spot/{SYMBOL}/1m/{YYYY}/{MM}/{SYMBOL}-1m-{YYYY}-{MM}.zip
data/historical/raw/binance/spot/{SYMBOL}/1m/{YYYY}/{MM}/{SYMBOL}-1m-{YYYY}-{MM}.csv
data/historical/normalized/binance/spot/{SYMBOL}/1m/{SYMBOL}-1m-{YYYY}-{MM}.csv
data/historical/manifests/binance/{SYMBOL}-1m-{YYYY}-{MM}.manifest.json
data/historical/reports/binance/{SYMBOL}-1m-{YYYY}-{MM}.quality.json
data/historical/reports/binance/{SYMBOL}-1m-coverage-{START}_{END}.json
```

This mirrors the repository's existing `data/` convention and keeps raw, normalized,
manifests and reports separated as required.
