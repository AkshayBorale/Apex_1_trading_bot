# Reviewer Instructions — How to Reproduce the Evidence

Everything below runs offline except step 4, which is optional and only needed if
you want to re-download from Binance. No broker, MT5, VPS or SSH access is
required or expected. `python3` is assumed; the release targets Python 3.11+.

## 0. Confirm the bundle is intact

```bash
shasum -a 256 -c SHA256SUMS.txt
```

Every line must report `OK`. This covers the release ZIP, the source tree, the
manifests, the reports and the evidence files.

## 1. Confirm the release ZIP

```bash
shasum -a 256 01_release/APEX-1M-Historical-Data-Acquisition-v1.0.1.zip
```

Expected: `663d7d9a29b25cd44685ca7ce8a0204d92953ceb07b507997ee47e0790b20449`.
This must equal the value in `01_release/APEX-1M-Historical-Data-Acquisition-v1.0.1.zip.sha256`
and the value recorded in the accepted release. The comparison table is in
`05_verification/01_release_zip_integrity.md`.

## 2. Extract and test from a clean directory

```bash
TMP=$(mktemp -d)
unzip -q 01_release/APEX-1M-Historical-Data-Acquisition-v1.0.1.zip -d "$TMP"
cd "$TMP"
python3 -m pytest tests -q
python3 tools/static_audit.py
python3 -m compileall -q app tools tests
```

Expected: `851 passed`, `STATIC AUDIT: PASS (102 app modules parsed; offline
boundary and migration call graph clean)`, and compileall silent with exit 0.
The in-package `HISTDATA_PACKAGE_SHA256.txt` lists 308 file hashes; verify with
`shasum -a 256 -c HISTDATA_PACKAGE_SHA256.txt`.

This is the same retest that was performed when the release was built. Running it
yourself is the point — the shipped `05_verification/04_full_test_suite.txt` is a
record, not a substitute.

## 3. Re-verify the 48 manifests against the data on disk

Inside the release's working tree (where `data/historical/` exists):

```bash
python3 tools/verify_binance_acquisition.py
```

Expected: `VERIFICATION PASS: 48 manifest(s) reproduced from disk`, plus one
summary line per symbol. This tool imports nothing from `app/` — it re-reads the
raw archives, the normalized CSVs and the manifests with the standard library
only, so it is an independent cross-check of the pipeline's own claims.

## 4. Optional: confirm the source URLs still resolve

The manifests record `source_url` and `checksum_url` per month. A `--dry-run`
prints the resolved URLs without downloading anything:

```bash
python3 tools/binance_historical_acquisition.py \
  --symbol BTCUSDT --interval 1m --start 2024-11 --end 2026-10 --dry-run
```

Exit code 0 and no network access. Re-running the real acquisition is not
required, and would not overwrite the existing artifacts: the pipeline reports
`ALREADY_VERIFIED` and leaves files untouched. That no-overwrite behaviour was
demonstrated on real data during the build (2026-10 was acquired first as a
sample, then re-reported as `ALREADY_VERIFIED` on the full run).

**`VERIFIED` and `ALREADY_VERIFIED` are both acceptable.** If you re-run
`--verify-only`, months that are already present are reported `ALREADY_VERIFIED`
instead of `VERIFIED`; nothing is re-downloaded and the archives and checksums are
unchanged. Both statuses require `official_checksum_status = VERIFIED`. Expect
`{VERIFIED, ALREADY_VERIFIED}` — never test for the single string `VERIFIED`.

**A caution about running `--verify-only` yourself:** it performs live `.CHECKSUM`
fetches and rewrites the manifests and coverage reports in `data/historical/`. Run it
against a copy, not against the shipped evidence tree, or you will change the very
files you are trying to verify.

## 5. Check the protected files

`05_verification/02_protected_13_file_comparison.md` lists all 13 Foundation
files with baseline and recomputed SHA-256. Recompute them yourself from
`02_source_code/`:

```bash
cd 02_source_code
shasum -a 256 app/config.py app/models.py app/db.py app/risk_engine.py \
  app/symbol_validator.py app/market_data/__init__.py app/market_data/clock.py \
  app/market_data/config.py app/market_data/engine.py app/market_data/models.py \
  app/market_data/providers.py app/market_data/repository.py \
  app/market_data/validation.py
```

All 13 must match the baseline column. The same hashes are asserted by
`tests/strategy/test_safety_boundaries.py`, so a green suite already covers them.

## 6. Audit the data itself

`05_verification/07_dataset_file_inventory.csv` gives size and SHA-256 for all
244 dataset files. A worked example of a manual spot check:

1. Open `03_manifests/binance/BTCUSDT-1m-2024-11.manifest.json`.
2. Read `archive_sha256`; compare with
   `shasum -a 256 data/historical/raw/binance/spot/BTCUSDT/1m/2024/11/BTCUSDT-1m-2024-11.zip`.
3. Read `extracted_csv_sha256`; compare with the CSV extracted from that ZIP.
4. Read `normalized_sha256`; compare with
   `shasum -a 256 data/historical/normalized/binance/spot/BTCUSDT/1m/BTCUSDT-1m-2024-11.csv`.
5. Confirm `first_timestamp_utc` / `last_timestamp_utc` and `record_count`
   against the CSV's first and last rows and its line count.

Repeat for any month. `05_verification/09_coverage_summary.md` tabulates all 48
months in one table if you want to scan for anomalies first.

### Which coverage report is the coverage evidence

`04_reports/binance/` contains four coverage reports with two different scopes:

| File | Scope | Months | Candles |
|---|---|---|---|
| `ETHUSDT-1m-coverage-2024-11_2026-10.json` | full range | 24 | 1,051,200 |
| `BTCUSDT-1m-coverage-2024-11_2026-10.json` | full range | **0** | **0** |
| `BTCUSDT-1m-coverage-2026-10_2026-10.json` | 2026-10 only | 1 | 44,640 |
| `ETHUSDT-1m-coverage-2026-10_2026-10.json` | 2026-10 only | 1 | 44,640 |

The two `2026-10_2026-10` files are leftover single-month sample-run reports and are
not acceptance evidence. The BTCUSDT full-range file is an **empty artifact**
(`months_requested = 0`) written by an invocation that resolved no targets; it is not
evidence that BTCUSDT coverage failed, because the 24 BTCUSDT manifests and CSVs are
complete. **Use `05_verification/09_coverage_summary.md`** for all 48 months: it is
derived from the manifests, not from these JSON files. Nothing was deleted.

## 7. Points worth your attention

These are the places where an independent reviewer's judgement adds the most:

- **Checksum provenance.** `acquisition_status` is `VERIFIED` only when the
  provider's published `.CHECKSUM` digest matched the downloaded archive. A
  manifest cannot claim `VERIFIED` without that match — the constructor rejects
  it. Confirm the rule in `app/historical_data/providers/binance/client.py` and
  its tests in `tests/historical_data/test_binance_provider.py`.
- **Timestamp eras.** 2024-11 and 2024-12 archives carry 13-digit millisecond
  open times; 2025-01 onward carry 16-digit microsecond times. Both eras are
  covered by the acquired range and by tests. Check `kline_reader.py` handles
  both without silent truncation.
- **Calendar honesty.** Binance Spot trades continuously, so no closure calendar
  is applied. The code must not invent closures, and an unverified calendar must
  never yield a confirmed closure. See `app/historical_data/market_calendar.py`
  and the `unverified_closure_minutes` field in every manifest.
- **Decimal discipline.** Prices and volumes are `Decimal`, timestamps are
  timezone-aware UTC. Grep for `float(` in `app/historical_data/` to confirm the
  boundary is respected.
- **Offline boundary.** `app/` must not import `urllib`, `requests`, `pandas`,
  `socket` or `eval`. `tools/static_audit.py` enforces this; transport lives in
  `tools/historical_data_download.py`.
- **No-overwrite.** Raw archives are never overwritten. Publication uses unique
  temp files plus a no-clobber rename. See `_publish_no_clobber` in
  `tools/historical_data_download.py` and its tests.

## 8. Known limitations to weigh

`06_reviewer_notes/LIMITATIONS.md` carries the release's own 21 limitations verbatim,
plus three reviewer clarifications appended during the independent audit (items 22–24):
M1→M5 aggregation exists as a library function but is not integrated into the
acquisition pipeline; `VERIFIED` and `ALREADY_VERIFIED` are both acceptable statuses;
and live provider checksum verification was not re-performed during the offline audit.
The release's own `docs/LIMITATIONS.md` — mirrored at `02_source_code/docs/LIMITATIONS.md`
and shipped inside the release ZIP — is unchanged.

The headline items: only two symbols and only `1m`; only completed UTC months;
no cross-venue comparison; Binance's own historical revision policy is outside
this pipeline's control; and the pipeline verifies integrity and completeness but
not the economic correctness of Binance's published prices.

## 9. What this bundle does not claim

It does not claim the release is accepted. It does not claim any check was run
that is not recorded here. It does not extend to HistData or Dukascopy work,
which has not started. A reviewer's independent result — including a negative
one — is the intended outcome of this bundle.

Specifically, it does **not** claim that the provider's published digests were
re-fetched live during the independent audit: that audit was offline, and the
`--verify-only` path was deliberately not run. Reproducing 48/48 manifests from local
bytes confirms internal consistency, not present-day availability at Binance.
