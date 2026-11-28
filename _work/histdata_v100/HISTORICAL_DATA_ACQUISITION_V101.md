# APEX-1M — Historical Data Acquisition v1.0.1 (Binance Spot)

Stage 1 deliverable: provider-specific historical acquisition for **Binance Spot BTCUSDT and
ETHUSDT M1**. This module does not provide XM CFD data and does not establish trading
profitability. APEX remains **SHADOW_SIM ONLY**; G1 remains **BLOCKED**; Phase 2.3 remains
**NOT AUTHORIZED**.

## A. Implementation

### Modules created

| Path | Purpose |
|---|---|
| `app/historical_data/providers/__init__.py` | Provider package marker |
| `app/historical_data/providers/binance/__init__.py` | Public surface of the Binance provider |
| `app/historical_data/providers/binance/exceptions.py` | `BinanceProviderError`, resolution/extraction/checksum/kline errors |
| `app/historical_data/providers/binance/archive_resolver.py` | Symbol/interval/month validation, official URL construction, month iteration |
| `app/historical_data/providers/binance/checksum.py` | CHECKSUM document parsing and comparison |
| `app/historical_data/providers/binance/zip_extractor.py` | Hardened single-CSV extraction |
| `app/historical_data/providers/binance/kline_reader.py` | Provider row parsing (Decimal, UTC, physical row numbers) |
| `app/historical_data/providers/binance/normalizer.py` | Canonical CSV emission and re-reading |
| `app/historical_data/providers/binance/manifest.py` | Acquisition manifest, quality and coverage documents |
| `app/historical_data/providers/binance/client.py` | Per-month orchestration with an injected transport |
| `tools/binance_historical_acquisition.py` | CLI |
| `tools/verify_binance_acquisition.py` | Independent offline verifier (stdlib only) |
| `tools/build_histdata_package.py` | Release packager |
| `tests/historical_data/test_binance_provider.py` | 98 provider tests (resolver, transport, ZIP, reader, duplicates/gaps, manifest, end-to-end, CLI) |
| `docs/` (10 files) | Provider, acquisition, CLI, schema, identity, checksums, quality, limitations, troubleshooting |

### Modules changed

| Path | Change |
|---|---|
| `app/historical_data/models.py` | `CandleRecord` carries quote/taker-buy volumes with validation; `DatasetManifest` carries `unverified_closure_minutes` |
| `app/historical_data/csv_reader.py` | Physical source line numbers for HistData and Binance readers; `parse_binance_open_time` accepts ms (13-digit) and µs (16-digit) and rejects non-whole minutes |
| `app/historical_data/validation.py` | Duplicate detection compares all execution-relevant fields; conflicting groups (including A/B/A) classified consistently; exact duplicates resolved by record identity so the first row survives |
| `app/historical_data/gap_detector.py` | Confirmed vs unverified closure classes; `unverified_closure_minutes` reported separately |
| `app/historical_data/provider_registry.py` | Binance identity corrected to `BTCUSDT`/`ETHUSDT` + `MarketType.SPOT` (no USDT→USD relabelling) |
| `app/historical_data/market_calendar.py` | `BTCUSDT`/`ETHUSDT` mapped to `CRYPTO_CALENDAR` |
| `tools/historical_data_download.py` | Rewritten: HTTPS-only, host allowlist, unique temp names, atomic no-clobber publication, bounded retries with `Retry-After`, length checks, `fetch_text` for checksums |

### Architecture decisions

* **Offline core, network at the edge.** `client.py` receives `fetch_archive`/`fetch_checksum`
  callables; `app/` never imports `urllib`, so `tools/static_audit.py` stays clean and the core
  is testable without a network.
* **Canonical identity, not relabelling.** `BTCUSDT` stays `BTCUSDT` with `quote_asset=USDT`,
  `market_type=SPOT`. The USDT→USD mapping that the earlier review flagged is gone.
* **Verification is not a claim.** The manifest constructor raises if a `VERIFIED`/
  `ALREADY_VERIFIED` status arrives without `official_checksum_status == VERIFIED`. A checksum
  that cannot be fetched yields `DOWNLOADED`, never `VERIFIED`.
* **Raw data is immutable.** Unique temp file → checksum → atomic `os.link` publication; an
  existing archive or extracted CSV is never overwritten, so a re-run can only report
  `ALREADY_VERIFIED` or a conflict.
* **Unverified closures are not closures.** `CRYPTO_CALENDAR` declares no scheduled closures,
  so a missing BTCUSDT/ETHUSDT minute stays an unexplained data gap; the separate
  `unverified_closure_minutes` field exists precisely so an untrusted calendar can never
  reduce reported completeness.

## B. Data acquisition (2026-11-28)

| Metric | BTCUSDT | ETHUSDT |
|---|---|---|
| Requested months | 24 (2024-11 … 2026-10) | 24 (2024-11 … 2026-10) |
| Verified archives | 24 | 24 |
| Failed / unavailable | 0 | 0 |
| Candles | 1 051 200 | 1 051 200 |
| First timestamp | 2024-11-01T00:00:00Z | 2024-11-01T00:00:00Z |
| Last timestamp | 2026-10-31T23:59:00Z | 2026-10-31T23:59:00Z |
| Missing minutes | 0 | 0 |
| Duplicates / conflicts / invalid rows | 0 / 0 / 0 | 0 / 0 / 0 |
| Completeness | 100.0000 % per month | 100.0000 % per month |
| Provider checksum | `VERIFIED` for all 24 | `VERIFIED` for all 24 |
| Archive bytes (sum) | see manifests | see manifests |

48 monthly archives were downloaded. `2026-10` was acquired first as the controlled sample for
each symbol and was reported `ALREADY_VERIFIED` on the full-range re-run, which confirms the
no-overwrite path on real data. Both timestamp eras are covered: the 2024-11/2024-12 archives
use 13-digit millisecond epochs, 2025-01 onward use 16-digit microsecond epochs.

Independent reproduction (`tools/verify_binance_acquisition.py`, no `app` import): all 48
manifests reproduced — archive SHA-256, ZIP CRC, extracted CSV SHA-256, CSV line count,
normalized SHA-256 and row count, boundary timestamps.

## C. Verification

| Check | Command | Result |
|---|---|---|
| Provider/Historical Data tests | `python3 -m pytest tests/historical_data -q` | **127 passed** |
| Full project tests | `python3 -m pytest tests -q` | **851 passed** |
| Static audit | `python3 tools/static_audit.py` | **PASS** (102 app modules; offline boundary clean) |
| Compilation | `python3 -m compileall -q app tools tests` | **OK** |
| Protected files | SHA-256 of all 13 Foundation files | **13/13 byte-identical** |
| Independent artifact audit | `python3 tools/verify_binance_acquisition.py` | **PASS**, 48 manifests |
| Offline re-verification | `--verify-only` | 24/24 `ALREADY_VERIFIED` |
| Dry run | `--dry-run` | correct URLs, exit 0, nothing downloaded |
| Clean extraction retest | extract ZIP to a temp dir, rerun tests there | see handover report |

## D. Deliverables

* ZIP: `APEX-1M-Historical-Data-Acquisition-v1.0.1.zip` (source, tests, docs, manifests,
  quality and coverage reports; raw archives and normalized CSVs excluded by design).
* Its SHA-256, entry count and integrity result are recorded outside the package so the digest
  is not self-referential.
* Dataset paths:
  * raw: `data/historical/raw/binance/spot/{BTCUSDT,ETHUSDT}/1m/{YYYY}/{MM}/`
  * normalized: `data/historical/normalized/binance/spot/{BTCUSDT,ETHUSDT}/1m/`
* Manifests: `data/historical/manifests/binance/` (48 files).
* Reports: `data/historical/reports/binance/` (48 quality reports + 2 coverage reports).

## E. Remaining issues

1. Only 24 months per symbol are acquired; earlier history is available upstream but was not
   requested.
2. No cross-month continuity check exists — gaps are detected per month, so a missing month is
   visible only as an absent manifest/coverage entry, not as a gap record.
3. Resumption is whole-archive only; byte-range resume is intentionally not implemented.
4. Coverage reports are regenerated per run, so the latest run's `ALREADY_VERIFIED` status
   replaces the earlier `VERIFIED` label for months that were not re-downloaded (the archive and
   its checksum are unchanged; only the label reflects the last verification pass).
5. Provider klines expose no bid/ask, so execution-cost modelling remains a downstream concern.
6. No scheduler/daemon: refreshes are manual.
7. HistData and Dukascopy providers are not implemented; they must wait for independent review.
8. Nothing here establishes profitability or production readiness; APEX stays SHADOW_SIM ONLY.

## F. Recommendation

Stage 1 is **CONDITIONALLY ACCEPTED** pending independent review of this package. The provider,
tests, audits, protected-file comparison and real acquisition evidence are all present and
reproducible, but acceptance is a review decision, not a self-certification. Do not start
HistData or Dukascopy until that review is complete.
