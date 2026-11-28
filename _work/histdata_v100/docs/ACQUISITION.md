# Acquisition procedure

## 1. Pre-flight

```bash
cd <project root>
python3 -m pytest tests/historical_data -q          # provider suite
python3 tools/static_audit.py                       # offline boundary
python3 tools/binance_historical_acquisition.py --symbol BTCUSDT --interval 1m \
    --start 2024-11 --end 2026-10 --dry-run         # plan only, downloads nothing
```

The dry run prints, for every requested month, the exact official archive URL, the checksum
URL, the expected minute count and the expected first/last timestamps. Review it before any
download. It exits non-zero if a month is malformed, future or not yet complete.

## 2. Controlled sample first

Acquire **one** month for **one** symbol, then verify it before widening the range:

```bash
python3 tools/binance_historical_acquisition.py --symbol BTCUSDT --interval 1m \
    --start 2026-10 --end 2026-10
python3 tools/verify_binance_acquisition.py --symbol BTCUSDT
```

Only after that succeeds repeat for `ETHUSDT`, and only after both succeed run the full range.

## 3. Full range

```bash
python3 tools/binance_historical_acquisition.py --symbol BTCUSDT --interval 1m \
    --start 2024-11 --end 2026-10
python3 tools/binance_historical_acquisition.py --symbol ETHUSDT --interval 1m \
    --start 2024-11 --end 2026-10
```

The default range is the last 24 complete UTC months up to the latest complete UTC month, so
omitting `--start`/`--end` is safe and never targets an unpublished archive.

## 4. Per-month sequence

For each requested month the client performs, in order:

1. resolve the official URL and refuse incomplete/future months;
2. if a raw archive is already present, compare the record and re-verify instead of downloading;
3. otherwise download over HTTPS to a unique temporary file in the destination directory;
4. fetch `…zip.CHECKSUM` and compare the published digest;
5. publish the archive with an atomic no-clobber link (never overwriting);
6. open the ZIP, verify CRC and extract exactly one expected CSV into a scratch directory;
7. parse every row with `Decimal` and UTC timestamps; malformed rows are counted, never skipped;
8. run the existing validation and gap detection;
9. write the canonical CSV with provenance;
10. write the manifest, the quality report and finally the coverage report.

Every month ends with exactly one explicit status: `VERIFIED`, `ALREADY_VERIFIED`,
`DOWNLOADED`, `NOT_AVAILABLE`, `DOWNLOAD_FAILED`, `CHECKSUM_FAILED`, `EXTRACTION_FAILED` or
`VALIDATION_FAILED`. Nothing is silently skipped, and the process exits non-zero if any
requested month is not verified.

## 5. Re-running is safe

* An existing verified archive is never rewritten: the client re-checks it against the
  manifest and reports `ALREADY_VERIFIED`.
* A raw CSV that already exists is never overwritten.
* Normalized output and manifests are regenerated from the raw archive, so a re-run is
  reproducible and its digests must match.
* `--verify-only` re-reads raw archive, extracted CSV and normalized CSV from disk, compares
  all three digests with the manifest, makes **no** network call and writes no raw data.

## 6. After acquisition

```bash
python3 tools/verify_binance_acquisition.py     # independent reproduction, stdlib only
python3 -m pytest tests -q                      # full project suite
```

`verify_binance_acquisition.py` recomputes the archive SHA-256, the ZIP CRC, the extracted CSV
digest, the normalized digest, the CSV line count and the first/last timestamps from the bytes
on disk and compares them to the manifest. It reports drift as a failure with a non-zero exit
code.
