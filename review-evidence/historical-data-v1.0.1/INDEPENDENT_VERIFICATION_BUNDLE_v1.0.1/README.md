# APEX-1M Historical Data Acquisition v1.0.1 — Independent Verification Bundle

**Purpose:** supply the evidence an external reviewer needs to reach an independent
acceptance decision on the APEX-1M Binance Spot M1 historical data acquisition
release v1.0.1. This bundle is evidence only. It does not declare the release
accepted, and nothing in it has been modified since the release was built.

**Release under review:** `APEX-1M-Historical-Data-Acquisition-v1.0.1.zip`
**SHA-256:** `663d7d9a29b25cd44685ca7ce8a0204d92953ceb07b507997ee47e0790b20449`
**ZIP size:** 573,892 bytes · **entries:** 309 · **`testzip()`:** OK

## Contents

| Directory | What it holds |
|---|---|
| `01_release/` | The complete v1.0.1 ZIP, byte-identical to the delivered release, plus its sidecar `.sha256` file. |
| `02_source_code/` | Full source tree as shipped: `app/` (including `app/historical_data/`), `tools/`, `tests/`, `docs/`, and the two requirements files. |
| `03_manifests/` | All 48 Binance acquisition manifests (`BTCUSDT` ×24, `ETHUSDT` ×24). |
| `04_reports/` | 48 monthly quality reports and 4 coverage reports produced by the pipeline. One coverage report is empty and two are single-month sample runs; see "Two things to read correctly" below. |
| `05_verification/` | Independently produced verification evidence: ZIP integrity, protected-file comparison, manifest re-verification, full test run, static audit, compileall, coverage summary, dataset structure/inventory, and the clean-extraction retest. |
| `06_reviewer_notes/` | Reviewer instructions, the A–F handover document, and the known limitations. |
| `SHA256SUMS.txt` | SHA-256 of every file in this bundle (generated last; it excludes itself). |

## One difference worth knowing about

`02_source_code/tests/` contains two extra files that the release ZIP does not:
`tests/fixtures/market_data/sample_ticks.csv` (122 bytes) and `sample_m1.csv`
(163 bytes) — 285 bytes in total. They live in the working tree but are not
referenced by any module path in `app/`, `tests/` or `tools/`, so the release
packager, which ships what the suite loads, left them out; the release ZIP
contains no `fixtures/` path at all. The release ZIP still runs 851 tests without
them, and the working tree also runs 851 with them, so their presence changes no
result. They are included here because this bundle carries the full source and
test tree rather than the packaged subset — and the difference is declared rather
than hidden. They are synthetic and must never be presented as market data.
Everything else in `02_source_code/` is byte-identical to the release (`diff -r`
clean for `app/`, `tools/`, `docs/`, and `tests/` apart from those two files).

## Two things to read correctly

**`VERIFIED` and `ALREADY_VERIFIED` are both acceptable.** `acquisition_status` is
`VERIFIED` when the provider's published `.CHECKSUM` matched the archive on that run,
and `ALREADY_VERIFIED` when the month had already been verified and the no-overwrite
rule left it untouched. Both require `official_checksum_status = VERIFIED`. The
shipped split is **46 `VERIFIED` + 2 `ALREADY_VERIFIED`**, so an acceptance check must
accept `{VERIFIED, ALREADY_VERIFIED}` rather than the single string `VERIFIED`.

**Of the four coverage reports, only one covers the full range with data.**
`ETHUSDT-1m-coverage-2024-11_2026-10.json` has 24 months and 1,051,200 candles.
`BTCUSDT-1m-coverage-2024-11_2026-10.json` is an **empty artifact** (0 months, 0
candles) from an invocation that resolved no targets — not a failed acquisition, since
BTCUSDT is complete in the manifests. The two `*-1m-coverage-2026-10_2026-10.json`
files are **leftover single-month sample-run reports**. Use
`05_verification/09_coverage_summary.md` for all-48-month coverage. Nothing was
deleted; see `BUNDLE_MANIFEST.md` for the per-file identification.

## What is *not* in the bundle, and why

The acquired raw archives (48 ZIPs, 100,359,840 bytes) and the normalized CSVs
(48 files, 437,227,562 bytes) are **not** copied into the bundle. They are 513 MB
of market data that already ships inside the release's documented `data/`
directory and is fully described by the manifests. Instead the bundle ships the
exact directory structure and a per-file inventory with size and SHA-256 for all
244 dataset files, so a reviewer can confirm every artifact without moving
half a gigabyte. See `05_verification/08_dataset_structure.txt` and
`05_verification/07_dataset_file_inventory.csv`.

## Fastest path to a decision

1. `shasum -a 256 01_release/APEX-1M-Historical-Data-Acquisition-v1.0.1.zip`
   and compare with `663d7d9a…b20449`.
2. Unzip to a temporary directory and read its own `HISTORICAL_DATA_ACQUISITION_V101.md`.
3. Run its tests and audits there — see `06_reviewer_notes/REVIEWER_INSTRUCTIONS.md`.
4. Spot-check three manifests against the raw archives under `data/`.
5. Compare the 13 protected files against `05_verification/02_protected_13_file_comparison.md`.

## Evidence summary as built

| Check | Result | File |
|---|---|---|
| ZIP SHA-256 | `663d7d9a…b20449` — matches the accepted value | `05_verification/01_release_zip_integrity.md` |
| ZIP integrity | 309 entries, `testzip()` OK, 0 duplicate names | `05_verification/01_release_zip_integrity.md` |
| Protected 13 files | 13/13 byte-identical to baseline | `05_verification/02_protected_13_file_comparison.md` |
| Independent manifest verification | PASS — 48/48 reproduced from disk | `05_verification/03_independent_manifest_verification.txt` |
| Full test suite | 851 passed | `05_verification/04_full_test_suite.txt` |
| Static audit | PASS — 102 app modules, offline boundary clean | `05_verification/05_static_audit.txt` |
| Compileall | exit 0, no errors | `05_verification/06_compileall.txt` |
| Coverage | 24/24 months per symbol, 1,051,200 candles each, 100.0000 % | `05_verification/09_coverage_summary.md` |
| Dataset inventory | 244 files, 863,007,229 bytes | `05_verification/07_dataset_file_inventory.csv` |
| Clean-extraction retest | 851 passed, audit PASS, 308/308 package hashes, 13/13 protected files | `05_verification/10_clean_extraction_retest.md` |

These are reported as produced. The reviewer is expected to reproduce them
independently; nothing here substitutes for that.

### What this bundle does not establish

- **No live provider verification during the offline audit.** All 48 manifests were
  reproduced from local bytes, including each manifest's `official_checksum_value`
  against the archive on disk, but no network call was made to `data.binance.vision`.
  The `--verify-only` path performs live `.CHECKSUM` fetches and rewrites manifests and
  coverage reports, so it was deliberately not run under the audit's no-network and
  no-modification rules. A reviewer wanting that confirmation must run it themselves.
- **M1→M5 aggregation was not exercised.** `app/historical_data/aggregation.py` provides
  `aggregate_m1_to_m5()` as a library function only; it is not called by the acquisition
  pipeline, the CLI or the packager, and no acquisition run produces an M5 file. No claim
  is made about its economic correctness.
- **No economic correctness claim.** A matched checksum proves the bytes are what Binance
  published, not that Binance's aggregation is economically correct.

## Scope statement

The release and this bundle are historical-data-only. They contain no broker,
MT5, XM or SSH integration, no order path and no live execution. APEX remains
SHADOW_SIM ONLY; G1 remains BLOCKED; Phase 2.3 is not authorized. No HistData or
Dukascopy work was started. No commit, push or merge was performed.
