# Market Data MD-21–MD-27 change summary

Baseline for this comparison: `APEX-1M-Foundation-Remediated-v1.0.3.zip`, SHA-256 `3e6d26cecf589ea466dea1398eea21a24d6e9af651f789e494dad77f5c0a99f5`. Hashes are recorded in `MARKET_DATA_V104_SHA256.txt` as before/after pairs for every modified baseline file and final SHA-256 for additions.

## Modified files

- `app/market_data/__init__.py`
- `app/market_data/engine.py`
- `app/market_data/models.py`
- `app/market_data/providers.py`
- `app/market_data/repository.py`
- `tests/test_market_data_engine.py`
- `tests/test_market_data_v101_remediation.py`
- `tests/test_market_data_v102_remediation.py`
- `tests/test_market_data_v103_remediation.py`
- `MARKET_DATA_ARCHITECTURE.md`
- `MARKET_DATA_CONFIGURATION.md`
- `MARKET_DATA_FINAL_COMPLETENESS_AUDIT.md`
- `MARKET_DATA_HANDOVER.md`
- `MARKET_DATA_QUALITY_RULES.md`
- `MARKET_DATA_SOURCE_FORMAT.md`
- `MARKET_DATA_TEST_REPORT.md`

## Added files

- `tests/test_market_data_v104_remediation.py`
- `MARKET_DATA_MD21_MD27_BASELINE_ASSESSMENT.md`
- `MARKET_DATA_CHANGE_SUMMARY.md`
- `MARKET_DATA_V104_SHA256.txt`
- `MARKET_DATA_V104_PACKAGE_SHA256.txt`
- `MARKET_DATA_MD27_MANIFEST_CLASSIFICATION.md`
- `MARKET_DATA_MD27_EVIDENCE_V101_PYTEST.txt`
- `tools/market_data_documentation_audit.py`
- `APEX-1M-Market-Data-Engine-v1.0.3-MD21-27.zip`

The external outer-package digest sidecar `MARKET_DATA_V104_PACKAGE_SHA256.txt` is delivered adjacent to the archive because a ZIP cannot embed its own checksum without changing that checksum.

## Deleted files and schema changes

- Deleted files: none.
- APEX core schema (`app/db.py`): unchanged.
- Market Data-owned schema: versioned migration v2 adds nullable `broker_symbol` to `market_symbol_metadata_versions` for reliable history lookup/corruption identification and creates `market_data_schema_version`. Existing rows are backfilled from readable payloads. Migration is tested against the prior table shape, idempotent on reopen, and uses the caller's connection/transaction. No explicit metadata effective-to column was introduced; interval ends derive from the next effective-from timestamp.

## Finding closure

| Finding | Severity | Status | Changed source/files | Public regression tests |
|---|---|---|---|---|
| MD-21 | HIGH | FIXED | `app/market_data/engine.py`, `models.py` | `test_md21_custom_clock_controls_live_legacy_and_spread_apis`; `test_md21_future_caller_completion_rejected_and_replay_does_not_change_live_clock`; `test_md21_future_tick_within_ingest_skew_is_not_used_by_live_quality` |
| MD-22 | HIGH | FIXED | `app/market_data/models.py`, `engine.py` | `test_md22_valid_public_snapshot_and_explicit_m5_policy`; `test_md22_rejects_wrong_or_incomplete_timeframe_fields`; `test_md22_rejects_future_completed_candle_and_invalid_evaluation_times`; `test_md22_quality_rejections_gaps_and_provenance_must_match_evidence` |
| MD-23 | MEDIUM | FIXED | `app/market_data/providers.py` | `test_md23_csv_sequence_state_survives_missing_values_and_rejections`; `test_md23_csv_accepts_increment_after_missing_but_rejects_duplicate_sequence`; `test_md23_csv_sequence_and_timestamp_state_isolated_per_symbol` |
| MD-24 | MEDIUM | FIXED | `app/market_data/repository.py`, `__init__.py` | `test_md24_persists_and_reopens_complete_metadata_history_and_replay`; `test_md24_corrupted_history_fails_atomically_and_conflicts_are_rejected`; `test_md24_versioned_migration_adds_broker_index_to_existing_history` |
| MD-25 | MEDIUM | FIXED | `app/market_data/engine.py` | `test_md25_replay_rejects_invalid_symbol_filter_before_processing`; `test_md25_replay_uses_exact_symbol_membership_and_inclusive_utc_boundaries`; `test_md25_replay_rejects_naive_or_reversed_times_before_filtering` |
| MD-26 | LOW | FIXED | `app/market_data/models.py` | `test_md26_tick_size_precision_uses_numeric_significance_without_rounding` |
| MD-27 | MEDIUM | FIXED | `MARKET_DATA_FINAL_COMPLETENESS_AUDIT.md`, `MARKET_DATA_TEST_REPORT.md` | Audit evidence: implementation references, suite outputs, hash manifest and archive integrity record; no runtime code test applies. |

MD-11 through MD-20 are unchanged in requirement and remain covered in their existing remediation tests; compatibility tests were changed only to call the explicitly named replay methods instead of relying on the old caller-time loophole. Their results are included in the 105-test Market Data run.

## Scope boundary

At task start the worktree already had changes outside this v1.0.3 source baseline. These were preserved. `tools/static_audit.py`, parent-level `.DS_Store`/older ZIP, prior v1.0.3 ZIP, and pre-existing Market Data/evidence artifacts were not modified by MD-21–MD-27. Test-generated trust/evidence reports were restored byte-for-byte from the inspected pre-change source ZIP. The full 345-entry protected manifest matches the working-tree baseline; inside the product ZIP, 343 entries are present and hash-matched while the two historical evidence release ZIPs listed in `MARKET_DATA_MD27_MANIFEST_CLASSIFICATION.md` are intentionally omitted. There are zero unexpected missing files and zero included-file hash mismatches. The standalone v1.0.1 suite count is 115 passed, 1 expected skip, and 107 subtests passed; details are retained in the test report and raw output capture.
