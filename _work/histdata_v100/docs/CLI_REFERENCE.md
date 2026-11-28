# CLI reference — `tools/binance_historical_acquisition.py`

```
python3 tools/binance_historical_acquisition.py --symbol SYMBOL [options]
```

## Options

| Flag | Type | Default | Meaning |
|---|---|---|---|
| `--symbol` | str, required | — | `BTCUSDT` or `ETHUSDT` only. Any other value is rejected before any file or socket is touched. |
| `--interval` | str | `1m` | Only `1m` is supported in this stage. |
| `--start` | `YYYY-MM` | 24 months before the latest complete UTC month | First requested month (inclusive). |
| `--end` | `YYYY-MM` | latest complete UTC month | Last requested month (inclusive). Future or incomplete months are rejected. |
| `--dry-run` | flag | off | Resolves and prints every URL, checksum URL and expected coverage. **Performs no download and writes nothing.** |
| `--verify-only` | flag | off | Re-verifies already acquired months from disk. No network call; raw data untouched. |
| `--output-dir` | path | `data/historical` | Root of the `raw/`, `normalized/`, `manifests/`, `reports/` tree. |
| `--max-bytes` | int | transport default | Per-archive byte ceiling; a larger document is refused as `too_large`, never truncated into a valid-looking archive. |
| `--attempts` | int | 3 | Bounded retry count for transient failures only (408, 425, 429, 5xx, connection errors). `404`/`410` are never retried. |
| `--timeout` | int | 30 | Per-request socket timeout in seconds. |
| `--json` | path | off | Writes a machine-readable run summary (per-month statuses plus the coverage totals) to that path. |

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Every requested month is `VERIFIED` or `ALREADY_VERIFIED`. |
| `1` | At least one requested month ended in a non-verified status (partial failure); the summary names each one. |
| `2` | Usage/validation error: unknown symbol, unsupported interval, malformed month, empty or reversed range, future/incomplete month. |

Partial failures are never hidden: the summary prints a per-month line with the status and the
detail string, and the process exits non-zero.

## Examples

```bash
# 1. plan only
python3 tools/binance_historical_acquisition.py --symbol BTCUSDT --interval 1m \
    --start 2024-11 --end 2026-10 --dry-run

# 2. one-month controlled sample
python3 tools/binance_historical_acquisition.py --symbol BTCUSDT --interval 1m \
    --start 2026-10 --end 2026-10

# 3. full 24-month acquisition, machine-readable summary
python3 tools/binance_historical_acquisition.py --symbol ETHUSDT --interval 1m \
    --start 2024-11 --end 2026-10 --json reports/ethusdt-run.json

# 4. offline re-verification of what is already stored
python3 tools/binance_historical_acquisition.py --symbol ETHUSDT \
    --start 2024-11 --end 2026-10 --verify-only

# 5. alternative dataset root
python3 tools/binance_historical_acquisition.py --symbol BTCUSDT --interval 1m \
    --start 2026-10 --end 2026-10 --output-dir /tmp/apex-historical
```

## Companion tools

| Command | Purpose |
|---|---|
| `python3 tools/historical_data_download.py --url … --destination … [--expected-sha256 …]` | Single-archive transport primitive: HTTPS-only, host allowlist, bounded retries, no-clobber publication. Returns its own exit code map (`0` downloaded/retained, `2` checksum mismatch, `3` failure/publication conflict, `4` not published, `5` refused/too large). |
| `python3 tools/verify_binance_acquisition.py [--symbol …] [--data-root …]` | Independent, stdlib-only reproduction of every digest, CRC, row count and boundary timestamp from disk. Exit `0` on agreement, `1` on any drift, `2` if no manifests exist. |
