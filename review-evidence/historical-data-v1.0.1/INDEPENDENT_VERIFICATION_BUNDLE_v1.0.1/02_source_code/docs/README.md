# APEX-1M Historical Data Acquisition — Documentation

**Stage 1 scope statement (applies to every document in this folder):**

> This stage acquires **Binance Spot BTCUSDT and ETHUSDT historical M1 data**. It does not
> provide XM CFD data and does not establish trading profitability.

The pipeline is offline-first. Everything in `app/historical_data/` runs without a network.
The only network code lives in `tools/historical_data_download.py`, which the provider client
receives as an injected transport, and which the static audit (`tools/static_audit.py`)
forbids inside `app/`.

## Documents

| Document | Contents |
|---|---|
| [BINANCE_PROVIDER.md](BINANCE_PROVIDER.md) | Provider architecture, verified archive facts, source record and research date |
| [ACQUISITION.md](ACQUISITION.md) | How to run an acquisition, storage layout, re-run semantics |
| [CLI_REFERENCE.md](CLI_REFERENCE.md) | Every flag, exit code and example invocation |
| [DATA_SCHEMA.md](DATA_SCHEMA.md) | Raw CSV, canonical CSV, manifest, quality and coverage report fields |
| [MARKET_IDENTITY.md](MARKET_IDENTITY.md) | BTCUSDT ≠ BTCUSD, SPOT ≠ futures ≠ XM CFD; downstream distinction |
| [CHECKSUM_VERIFICATION.md](CHECKSUM_VERIFICATION.md) | Provider CHECKSUM, local SHA-256, no-clobber publication, independent verifier |
| [DATA_QUALITY.md](DATA_QUALITY.md) | Duplicates, gaps, closures, completeness and quality labels |
| [LIMITATIONS.md](LIMITATIONS.md) | Everything this stage does not do or cannot prove |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Symptom → cause → action |

## Quick start

```
# resolve only; never downloads
python3 tools/binance_historical_acquisition.py --symbol BTCUSDT --interval 1m \
    --start 2024-11 --end 2026-10 --dry-run

# acquire, verify and normalize the range
python3 tools/binance_historical_acquisition.py --symbol BTCUSDT --interval 1m \
    --start 2024-11 --end 2026-10

# re-verify what is on disk without any network call
python3 tools/binance_historical_acquisition.py --symbol BTCUSDT \
    --start 2024-11 --end 2026-10 --verify-only

# independent digest/CRC/row-count reproduction straight from disk
python3 tools/verify_binance_acquisition.py
```

## Module map

```
app/historical_data/providers/binance/
    archive_resolver.py   symbol/interval/month validation and official URL construction
    checksum.py           provider CHECKSUM parsing and comparison
    zip_extractor.py      hardened ZIP extraction (traversal, counts, sizes, CRC)
    kline_reader.py       Binance kline CSV -> provider rows (Decimal, UTC, row numbers)
    normalizer.py         provider rows -> canonical APEX CSV (DEX + provenance)
    manifest.py           AcquisitionManifest, quality and coverage documents
    client.py             orchestration of one month; no network calls of its own
    exceptions.py         provider error types
tools/
    historical_data_download.py         HTTPS transport, retries, no-clobber publication
    binance_historical_acquisition.py   CLI
    verify_binance_acquisition.py       independent offline verifier
```
