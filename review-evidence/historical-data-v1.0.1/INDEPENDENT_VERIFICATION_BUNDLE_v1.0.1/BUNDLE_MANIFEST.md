# Bundle Manifest — APEX-1M Historical Data Acquisition v1.0.1

Prepared 2026-11-28. Evidence only; this bundle does not assert acceptance.

## Release identity

| Field | Value |
|---|---|
| Release | APEX-1M Historical Data Acquisition v1.0.1 |
| Artifact | `APEX-1M-Historical-Data-Acquisition-v1.0.1.zip` |
| SHA-256 | `663d7d9a29b25cd44685ca7ce8a0204d92953ceb07b507997ee47e0790b20449` |
| Size | 573,892 bytes |
| ZIP entries | 309 |
| ZIP integrity | `testzip()` OK, no duplicate member names |
| Pipeline version | 1.0.1 |
| Manifest schema | 1.0 |
| Provider | Binance Spot (`data.binance.vision`), monthly klines, `1m` |
| Symbols | BTCUSDT, ETHUSDT |
| Acquired range | 2024-11 … 2026-10 (24 completed UTC months per symbol) |

## Bundle contents

| Directory | Files | Bytes | Contents |
|---|---|---|---|
| `01_release/` | 2 | 574,005 | The complete release ZIP plus its `.sha256` sidecar |
| `02_source_code/` | 185 | 1,371,667 | `app/`, `tools/`, `tests/`, `docs/`, `requirements.txt`, `requirements-ci.txt` |
| `03_manifests/` | 48 | 96,403 | All 48 acquisition manifests |
| `04_reports/` | 52 | 53,558 | 48 monthly quality reports + 4 coverage reports (identified below) |
| `05_verification/` | 10 | 93,596 | Verification evidence (indexed below) |
| `06_reviewer_notes/` | 4 | 20,652 | Instructions, handover, limitations, protected-hash report |
| `README.md` | 1 | 5,163 | Bundle entry point |
| `BUNDLE_MANIFEST.md` | 1 | 5,227 | This file |
| `SHA256SUMS.txt` | 1 | 35,491 | Checksums of every other file; excludes itself |
| **Total** | **304** | **2,255,762** = 2.151 MiB | |

Two figures are worth stating exactly, because earlier summaries of this bundle
quoted them imprecisely:

- **File count is 304, not 303.** `SHA256SUMS.txt` has 303 *lines* because it
  excludes itself; "303" is a line count, not a file count.
- **Size is 2,255,762 bytes (2.151 MiB), not 2.8 MB.** `du -sk` reports 2880 KiB
  because APFS allocates a 4 KiB block per file across 304 small files. The byte
  sum above is authoritative.

## Verification evidence index (`05_verification/`)

| File | What it establishes |
|---|---|
| `01_release_zip_integrity.md` | Release ZIP size, SHA-256, entry count, `testzip()` result, full 309-entry inventory |
| `02_protected_13_file_comparison.md` | All 13 protected Foundation files, baseline vs recomputed SHA-256, 13/13 UNCHANGED |
| `03_independent_manifest_verification.txt` | Captured output of `tools/verify_binance_acquisition.py`: 48/48 manifests reproduced from disk, stdlib-only |
| `04_full_test_suite.txt` | Captured output of `python3 -m pytest tests -q`: 851 passed |
| `05_static_audit.txt` | Captured output of `python3 tools/static_audit.py`: PASS, 102 app modules, offline boundary clean |
| `06_compileall.txt` | Captured output of `python3 -m compileall -q app tools tests`: exit 0, no errors |
| `07_dataset_file_inventory.csv` | 244 dataset files with path, byte size and SHA-256 |
| `08_dataset_structure.txt` | Exact `data/historical/` directory tree |
| `09_coverage_summary.md` | All 48 months tabulated from the manifests, with per-symbol totals |
| `10_clean_extraction_retest.md` | Release ZIP from inside this bundle extracted to a temp dir: 851 passed, audit PASS, 308/308 package hashes OK, 13/13 protected files |

## Manifests and reports

### The two synthetic test fixtures: in this bundle, not in the release ZIP

`02_source_code/tests/fixtures/market_data/` holds exactly two files that the
release ZIP does not contain, and the release ZIP contains **no** `fixtures/`
path at all:

| File | Bytes | SHA-256 |
|---|---|---|
| `sample_m1.csv` | 163 | `9c81c9c2f72b3193897ab3943955354c18358b105e6156af54fa4f42e85d5004` |
| `sample_ticks.csv` | 122 | `fb24b216e9be73ed2907949994c0cf8d45e7f434eac6cfdf70b5fd99e4375c58` |

285 bytes in total.

**Why they are in this bundle.** This bundle is asked to carry the full source and
test tree as it existed in the working tree, not the packaged subset, so that a
reviewer can answer "what did the tree actually contain?" without inference.

**Why they are not in the release ZIP.** They are unreferenced. No module in
`app/`, `tests/` or `tools/` loads either file by path: they are not `conftest.py`
inputs, not `pytest` data files, and no test asserts against their contents. The
packager ships what the suite loads, so it left them out. The extracted release
still runs the full suite — **851 passed** with no fixtures present.

**This is not a discrepancy to resolve.** The suite passes 851/851 in the working
tree (fixtures present) and 851/851 from a clean extraction of the release
ZIP (fixtures absent) — see `05_verification/04_full_test_suite.txt` and
`05_verification/10_clean_extraction_retest.md`. The only consequence is that a
`diff -r` of `02_source_code/` against an extracted release is clean for `app/`,
`tools/` and `docs/`, and clean for `tests/` **except these two added files**.
That is the single source-level difference in the whole bundle, and it is
synthetic-only.

They are synthetic and must never be presented as market data.

### Manifests

`03_manifests/binance/` holds 24 `BTCUSDT-1m-YYYY-MM.manifest.json` and 24
`ETHUSDT-1m-YYYY-MM.manifest.json` files — 48 in total, one per acquired month,
covering `2024-11` … `2026-10`.

### Reading `acquisition_status`

`acquisition_status` is one of `VERIFIED`, `ALREADY_VERIFIED`, `DOWNLOADED` or
`DOWNLOAD_FAILED`. **`VERIFIED` and `ALREADY_VERIFIED` are both acceptable success
statuses**, and an acceptance check must accept the set, not the single string:

- `VERIFIED` — the provider's published `.CHECKSUM` matched the archive on this run.
- `ALREADY_VERIFIED` — the month had already been verified and the no-overwrite rule
  left the archive and extracted CSV untouched.

Both require `official_checksum_status = VERIFIED`; the manifest constructor rejects
either status without it. In the shipped dataset the split is **46 `VERIFIED` +
2 `ALREADY_VERIFIED`** (`BTCUSDT` and `ETHUSDT` for `2026-10`, acquired first as the
controlled sample). Testing `status == "VERIFIED"` alone will wrongly fail two
complete, correctly verified months.

### The four coverage reports, identified individually

`04_reports/binance/` holds the 48 matching `.quality.json` files plus **four**
coverage reports. They are not four equivalent documents — each has a different
scope, and only one covers the full acquired range with data:

| # | File | Requested range | Months | Candles | Role |
|---|---|---|---|---|---|
| 1 | `BTCUSDT-1m-coverage-2024-11_2026-10.json` | 2024-11 … 2026-10 | **0** | **0** | Intended full-range report — **empty artifact, see below** |
| 2 | `ETHUSDT-1m-coverage-2024-11_2026-10.json` | 2024-11 … 2026-10 | **24** | 1,051,200 | The real full-range report |
| 3 | `BTCUSDT-1m-coverage-2026-10_2026-10.json` | 2026-10 only | 1 | 44,640 | Leftover single-month sample run |
| 4 | `ETHUSDT-1m-coverage-2026-10_2026-10.json` | 2026-10 only | 1 | 44,640 | Leftover single-month sample run |

**Reports 3 and 4 are leftover single-month reports, not acceptance evidence.**
They come from the controlled `2026-10` sample run that preceded the full
acquisition (`run_timestamp_utc` 2026-11-28T15:33:01Z and 15:33:20Z). Each has
`months_requested = 1` and therefore says nothing about the other 23 months. They
are retained rather than deleted so that the run history is not rewritten. **Do not
delete them without approval.**

**Report 1 is empty and must not be read as coverage evidence.** Its
`months_requested`, `months_verified`, `complete_months` and `candles_total` are all
`0`, and its `months` array is empty, even though `requested_start_month = 2024-11`
and `requested_end_month = 2026-10`. Its `run_timestamp_utc` is
2026-11-28T15:37:25Z — later than the ETHUSDT full-range run at 15:34:44Z — which is
consistent with an invocation that resolved zero targets and wrote an empty report.
It is a **blank report, not a failed acquisition**: BTCUSDT's 24 months are complete
on disk and in the manifests (24/24, 1,051,200 candles, 0 missing minutes), and
`05_verification/09_coverage_summary.md` — derived from the manifests, not from this
file — tabulates all 48 months correctly.

**What to use for coverage evidence instead:** `05_verification/09_coverage_summary.md`
for all 48 months, and report 2 above for the ETHUSDT full-range document. Report 1
is declared here so that a reviewer inspecting the directory is not misled into
thinking BTCUSDT coverage was never computed.

## Reviewer notes

- `REVIEWER_INSTRUCTIONS.md` — step-by-step reproduction, including optional
  URL re-resolution and the list of points worth scrutiny.
- `HISTORICAL_DATA_ACQUISITION_V101.md` — the A–F handover as delivered.
- `LIMITATIONS.md` — the release's own limitations statement.
- `STRATEGY_PROTECTED_HASH_COMPARISON_V101.md` — the baseline comparison record
  that `02_protected_13_file_comparison.md` re-verifies.

## Dataset inventory summary

`data/historical/` contains 244 files totalling 863,007,229 bytes:

| Group | Files | Bytes |
|---|---|---|
| `raw/binance/spot/BTCUSDT/1m/` | 48 | 51,074,153 |
| `raw/binance/spot/ETHUSDT/1m/` | 48 | 49,285,687 |
| `normalized/binance/spot/BTCUSDT/1m/` | 24 | 220,204,511 |
| `normalized/binance/spot/ETHUSDT/1m/` | 24 | 217,023,051 |
| `manifests/binance/` | 48 | 96,403 |
| `reports/binance/` | 52 | 53,558 |

Each raw month directory holds the archive and its `.CHECKSUM` sidecar (2 files
per month, 48 per symbol). Raw archives and normalized CSVs are not copied into
this bundle; they remain in the release's `data/` tree and are fully described by
the inventory.

## Integrity of this bundle

`SHA256SUMS.txt` lists the SHA-256 of every file in this bundle except itself.
Verify with:

```bash
shasum -a 256 -c SHA256SUMS.txt
```

All lines must report `OK`. The bundle was generated by copying from the accepted
working tree without editing any release artifact; the source copy was confirmed
byte-identical with `diff -r` for `app/`, `tests/`, `tools/` and `docs/`.

## Scope

Historical-data-only. No broker, MT5, XM, SSH or VPS integration; no order path;
no live execution. APEX remains SHADOW_SIM ONLY, G1 BLOCKED, Phase 2.3 not
authorized. No HistData or Dukascopy work started. No commit, push or merge
performed.
