# Market Data Engine v1.0.3 MD-21–MD-27 verification report

**Verification date:** 2026-11-26  
**Project root:** `APEX-1M-Foundation-Remediated-v0.3.0`  
**Branch:** `feature/market-data-engine-v1.0.0`  
**Environment:** CPython 3.9.6; pytest 8.4.2; SQLite 3.54.0; `requirements.txt` declares `pytest>=8.0.0`.  
**Counting:** Ordinary pytest collected cases shown by pytest summary; parameter instances are counted as pytest cases. No subtest count is added separately.

## Baseline and final regression results

| Suite | Exact command / working directory | Exit | Passed | Failed | Skipped | Warnings |
|---|---|---:|---:|---:|---:|---:|
| Pre-change Market Data baseline | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q tests/test_market_data_engine.py tests/test_market_data_v101_remediation.py tests/test_market_data_v102_remediation.py tests/test_market_data_v103_remediation.py` from project root | 0 | 79 | 0 | 0 | 0 reported |
| Pre-change full application baseline | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q tests` from project root | 0 | 326 | 0 | 0 | 0 reported |
| Final Market Data suite | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q -ra tests/test_market_data_engine.py tests/test_market_data_v101_remediation.py tests/test_market_data_v102_remediation.py tests/test_market_data_v103_remediation.py tests/test_market_data_v104_remediation.py` from project root | 0 | 105 | 0 | 0 | 0 reported |
| Final application suite | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q -ra tests` from project root | 0 | 352 | 0 | 0 | 0 reported |
| Clean extracted package application suite | `tmpdir=$(mktemp -d /tmp/apex-md-v104-package.XXXXXX) && unzip -q APEX-1M-Market-Data-Engine-v1.0.3-MD21-27.zip -d "$tmpdir/project" && cd "$tmpdir/project" && PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q -ra tests` | 0 | 352 | 0 | 0 | 0 reported |
| Trust Validation Harness v0.1.0 | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q -ra` from `trust-validation-harness-v0.1.0` | 0 | 191 | 0 | 0 | 0 reported |
| Trust Validation Harness v0.1.1 | same command from `trust-validation-harness-v0.1.1` | 0 | 32 | 0 | 0 | 0 reported |
| Trust Validation Harness v0.1.2 | `tmpdir=$(mktemp -d /tmp/apex-trust-v012.XXXXXX) && cp -R trust-validation-harness-v0.1.2 "$tmpdir/harness" && cd "$tmpdir/harness" && PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q -ra` | 0 | 90 | 0 | 0 | 0 reported |
| Evidence Interface v1.0.0 | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q -ra` from `design/evidence-interface-v1.0.0` | 0 | 88 | 0 | 0 | 0 reported |
| Evidence Interface v1.0.1 in final standalone ZIP extraction | `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v -ra` from extracted `design/evidence-interface-v1.0.1` | 0 | 115 | 0 | 1 | 0 reported |

Harness v0.1.2 was copied to a disposable directory because its internal probe writes a report into its test tree. No harness or evidence-interface source/test file was modified. The pre-change baseline values were captured before Market Data source edits; prior final v1.0.3 ZIP SHA-256 was `3e6d26cecf589ea466dea1398eea21a24d6e9af651f789e494dad77f5c0a99f5`.

## MD-27 evidence correction — independent review

The earlier 116 passed, 0 skipped entry came from running the v1.0.1 suite in the full working tree, where `APEX-1M-Trust-Validation-Harness-v0.1.2.zip` is present and satisfies the suite's skip condition. The final standalone product ZIP intentionally excludes that historical release archive. Reproducing the suite from a fresh extraction of the final ZIP therefore yields **115 pytest test cases passed, 1 skipped, 0 failed**. The skip is exactly `tests/test_isolation/test_historical_harness_isolation.py:14`: “standalone package intentionally excludes historical harness release archive”. The skip condition and test were not changed.

The separate subtest instrumentation observed **107 completed unittest subtest contexts** during a successful run; these are not additional pytest test cases. The complete verbose pytest output, including collection and skip reason, is retained in `MARKET_DATA_MD27_EVIDENCE_V101_PYTEST.txt`.

Protected manifest reconciliation was performed entry-by-entry against the final product ZIP: **345** entries remain in the manifest; **343** corresponding ZIP files are present and SHA-256 matched; **2** historical evidence ZIPs are intentionally excluded; **0** unexpected missing files; **0** included-file hash mismatches. The excluded archive files were separately found in the working tree and their local hashes match the manifest; that local verification is not a claim about bytes contained in the product ZIP. Paths, hashes and classifications are recorded in `MARKET_DATA_MD27_MANIFEST_CLASSIFICATION.md`. The full 345-entry manifest is unchanged.

## MD-21 through MD-26 test references

- **MD-21:** `test_md21_custom_clock_controls_live_legacy_and_spread_apis`; `test_md21_future_caller_completion_rejected_and_replay_does_not_change_live_clock`; `test_md21_future_tick_within_ingest_skew_is_not_used_by_live_quality`.
- **MD-22:** `test_md22_valid_public_snapshot_and_explicit_m5_policy`; `test_md22_rejects_wrong_or_incomplete_timeframe_fields`; `test_md22_rejects_future_completed_candle_and_invalid_evaluation_times`; `test_md22_quality_rejections_gaps_and_provenance_must_match_evidence`.
- **MD-23:** `test_md23_csv_sequence_state_survives_missing_values_and_rejections`; `test_md23_csv_accepts_increment_after_missing_but_rejects_duplicate_sequence`; `test_md23_csv_sequence_and_timestamp_state_isolated_per_symbol`.
- **MD-24:** `test_md24_persists_and_reopens_complete_metadata_history_and_replay`; `test_md24_corrupted_history_fails_atomically_and_conflicts_are_rejected`; `test_md24_versioned_migration_adds_broker_index_to_existing_history`.
- **MD-25:** `test_md25_replay_rejects_invalid_symbol_filter_before_processing`; `test_md25_replay_uses_exact_symbol_membership_and_inclusive_utc_boundaries`; `test_md25_replay_rejects_naive_or_reversed_times_before_filtering`.
- **MD-26:** `test_md26_tick_size_precision_uses_numeric_significance_without_rounding`.
- MD-11 through MD-20 regressions remain in `test_market_data_v101_remediation.py`, `test_market_data_v102_remediation.py`, and `test_market_data_v103_remediation.py`; existing public-pipeline integration tests still run in the complete Market Data suite.

## Static, offline, migration, import and compilation checks

| Check | Command | Result |
|---|---|---|
| Recursive project static/offline audit | `PYTHONDONTWRITEBYTECODE=1 python3 tools/static_audit.py` | PASS; 14 application modules parsed; offline boundary and migration call graph clean. |
| Compile application and tests | `python3 -c 'from pathlib import Path; files=sorted(Path("app").rglob("*.py"))+sorted(Path("tests").rglob("*.py")); [compile(p.read_bytes(), str(p), "exec") for p in files]; print("compiled", len(files), "application/test files")'` | PASS; 23 files compiled. |
| Evidence compile check | `PYTHONDONTWRITEBYTECODE=1 python3 design/evidence-interface-v1.0.1/tools/compile_check.py` | PASS; 47 files compiled, 0 errors. |
| Import check | `PYTHONDONTWRITEBYTECODE=1 python3 -c 'import app.market_data as m; print("Market Data import OK:", m.MarketDataEngine.__name__, m.MetadataHistoryLoadResult.__name__)'` | PASS. |
| Market Data migration/restart/corruption | Included in targeted and full Market Data pytest commands. | PASS; migration v2, close/reopen history, all-or-failure corruption, transaction rollback covered. |
| Protected core hashes | `sha256sum app/db.py app/risk_engine.py` | PASS; values match expected hashes, also matched pre-change v1.0.3 archive. |
| Git whitespace | `git diff --check` | PASS. |
| Final archive | `unzip -t APEX-1M-Market-Data-Engine-v1.0.3-MD21-27.zip` | PASS; 570 files, no nested ZIPs; outer SHA is recorded in the adjacent package checksum sidecar and final handover. |
| Protected trust/evidence manifest | Entry-by-entry SHA-256 comparison of all manifest paths against final ZIP | PASS; 343 included matches, 2 documented exclusions, 0 unexpected missing, 0 mismatches. |

Additional final checks:

- `PYTHONDONTWRITEBYTECODE=1 python3 tools/market_data_documentation_audit.py` — PASS, 6/6 Market Data documentation consistency checks.
- `rg -n -i 'OrderSend|WebRequest|MetaTrader|\bMT5\b|socket|requests|httpx|urllib|broker api|place.?order|live trading' app/market_data --glob '*.py'` — the sole match is the `FutureXMDemoProvider` docstring explicitly stating that MetaTrader import, terminal initialization and connection are absent. No matching network or execution call was found.

One early draft invocation of an inline documentation consistency probe exited 1 because its literal expected `does not erase` while the source text said `do not erase`, and it checked for finding rows that were subsequently added to the audit. The checker was corrected into `tools/market_data_documentation_audit.py`; its final 6/6 run passed. This was a verification-script wording failure, not a test or implementation failure. The repository-level `tools/documentation_audit.py` targets APEX Revision 4.3 deliverables and was not used as evidence for this Market Data task.

## Reproduction and safety boundaries

From the extracted project root, install only declared test dependency as needed (`python3 -m pip install -r requirements.txt`), then run the exact focused and full application commands above. Run harness v0.1.2 in a disposable copy as above. No test depends on network, terminal, account access, broker credentials or execution. Do not interpret passing tests as strategy, live-trading, or production authorization.
