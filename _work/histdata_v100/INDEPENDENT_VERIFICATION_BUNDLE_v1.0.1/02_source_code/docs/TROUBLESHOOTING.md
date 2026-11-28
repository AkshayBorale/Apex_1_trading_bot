# Troubleshooting guide

| Symptom | Likely cause | Action |
|---|---|---|
| `usage: … error: argument --symbol: …` / exit `2` | unsupported symbol or interval | Only `BTCUSDT`/`ETHUSDT` and `1m` exist in this stage. Nothing was downloaded. |
| Exit `2` with "not a complete UTC month" | `--end` points at the current or a future month | Use the latest complete month. Monthly files appear on the first Monday of the following month. |
| `NOT_AVAILABLE` for an old month | archive never published for that symbol/interval, or the symbol did not exist then | The month stays visible as unavailable; it is not skipped silently. Check the archive browser for that symbol. |
| `DOWNLOAD_FAILED` with `HTTP 403`/`404` | wrong host or wrong path | The transport only allows `data.binance.vision`; verify the URL with `--dry-run`. 404/410 are never retried by design. |
| `DOWNLOAD_FAILED` after retries, `URLError`/timeout | network outage or DNS/proxy problem | Re-run the same command; already verified months are re-checked and left untouched. |
| `too_large` | `--max-bytes` below the real archive size | Raise `--max-bytes`; the file is refused, never truncated. |
| `publication_conflict` | another process published the same archive first | Nothing was overwritten. Inspect the retained file and re-run; the existing archive is verified instead. |
| `CHECKSUM_FAILED` | provider digest does not match the downloaded bytes (truncated download, proxy rewriting, upstream revision) | Delete nothing blindly. Re-run; if it persists, compare with the `.CHECKSUM` document manually and treat the month as unverified. |
| `official_checksum_status: UNAVAILABLE` | CHECKSUM document missing/unreachable | The archive is `DOWNLOADED`, not `VERIFIED`. Re-run later to authenticate it; do not describe the month as verified. |
| `EXTRACTION_FAILED` | ZIP corrupt, CRC mismatch, or a member that fails the safety rules (path traversal, absolute path, unexpected extension, too many members, oversized, suspicious compression ratio) | The archive is retained for inspection. Do not bypass the extractor. |
| `VALIDATION_FAILED` | wrong column count, bad timestamp, invalid decimal, zero/negative price, high < low, negative volume, empty CSV | The month is not normalized. Inspect the failing rows in the raw CSV; malformed rows are reported, never dropped. |
| `quality_label: WITH_GAPS` | missing minutes inside the month | Expected for genuinely thin markets; for BTCUSDT/ETHUSDT a gap is a data gap, not a closure. Keep it visible downstream. |
| `quality_label: PARTIAL` | duplicates, conflicts or invalid rows | Read `validation_codes` and the quality report before using the month. |
| `quality_label: UNVERIFIED` | checksum unavailable | Same as above; do not treat as authenticated. |
| `--verify-only` reports `ALREADY_VERIFIED` for every month | normal | It re-read the archive, extracted CSV and normalized CSV from disk and matched all three digests. |
| `--verify-only` says "missing" | manifest without raw archive, or `--output-dir` pointing elsewhere | Confirm `--output-dir`; raw data lives under `data/historical/raw/binance/spot/…`. |
| `verify_binance_acquisition.py` exits `1` | an artifact changed on disk, a manifest edit, or a stale normalized file | The failing lines name the month and the field. Re-run the acquisition for that month to regenerate derived output; never edit manifests by hand. |
| `verify_binance_acquisition.py` exits `2` | no manifests under the given `--data-root` | Pass the correct `--data-root` or acquire data first. |
| `static_audit.py` fails after an edit | network/`pandas`/`socket`/`eval` import added under `app/` | Move transport code to `tools/`; the core must stay offline. |
| `python3` not found | interpreter not on PATH | Use the interpreter that runs the project's tests (`python3` on this host). |

## Invariants to check before reporting a failure as a bug

1. A `VERIFIED` month always has `official_checksum_status == VERIFIED`.
2. `record_count` equals both the raw CSV line count and the normalized data-row count.
3. `first_timestamp_utc`/`last_timestamp_utc` equal the first/last raw open times converted from
   ms or µs as appropriate.
4. Raw archives are never modified by any command in this repository.
5. `expected_minutes` for a month equals the number of minutes in that UTC calendar month.
