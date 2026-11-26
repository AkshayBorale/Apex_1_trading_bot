# APEX-1M Market Data Engine v1.0.3 — MD-21 to MD-27 final handover

**Branch:** `feature/market-data-engine-v1.0.0`  
**Package:** `APEX-1M-Market-Data-Engine-v1.0.3-MD21-27.zip`  
**Audit:** `MARKET_DATA_FINAL_COMPLETENESS_AUDIT.md`  
**Test evidence:** `MARKET_DATA_TEST_REPORT.md`  
**Before/after source hashes:** `MARKET_DATA_V104_SHA256.txt`  
**Outer archive SHA-256:** `MARKET_DATA_V104_PACKAGE_SHA256.txt` (sidecar adjacent to the ZIP; the archive does not contain its own digest).

## Implementation

MD-21 removes clock-class-based trust decisions. Live API names and compatibility wrappers always use the injected engine clock; compatibility wrappers reject caller-supplied times regardless of custom/system clock. Spread has explicit live/replay interfaces and selects tick plus effective metadata at the same evaluation time. Live selection excludes future tick/candle/event data until its observation time is reached.

MD-22 strengthens `MarketSnapshot` as a domain boundary: it validates exact timeframe/status, complete aligned intervals, end/evaluation ordering, explicit `require_m5`, freshness and spread thresholds, metadata price alignment, exact component provenance, coherent quality counters/reasons/gaps/rejections, and derives eligibility from validated healthy evidence.

MD-23 keeps last accepted timestamp and last non-null CSV sequence independently per source/symbol. MD-24 adds all-version, all-or-failure metadata history retrieval, restart reconstruction, explicit corruption/conflict failures and a versioned Market Data-owned SQLite migration. Existing `load_metadata` remains available. MD-25 rejects string/bytes and malformed symbol filters, validates UTC replay bounds before record iteration, uses exact membership and documents inclusive bounds. MD-26 accepts numerically representable tick sizes with insignificant trailing zeros while preserving the original Decimal value. MD-27 replaces the earlier checklist with an implementation/API/dataflow/failure/clock/persistence/concurrency audit and tied test evidence.

## Verification

- Market Data regression suite: 105 passed, 0 failed, 0 skipped.
- Full application suite: 352 passed, 0 failed, 0 skipped.
- Trust validation harness v0.1.0/v0.1.1/v0.1.2: 191/32/90 passed.
- Evidence Interface v1.0.0: 88 passed. Evidence Interface v1.0.1 from a fresh extraction of the final standalone ZIP: 115 passed, 1 expected skip, 0 failed; separate subtest instrumentation counted 107 passed subtests.
- Recursive static/offline audit, application/test/evidence compilation, imports, metadata migration/restart/corruption tests, whitespace check and final ZIP integrity: pass.
- Protected `app/db.py` and `app/risk_engine.py` hashes match their required values. The 345-entry trust/evidence manifest reconciles to the delivered ZIP as 343 included SHA-256 matches plus 2 intentionally excluded historical evidence ZIPs; there are no unexpected missing entries or mismatches. The excluded files' local working-tree hashes also match the manifest, separately from ZIP verification.

Full commands, outputs, warnings/skips, and known coverage boundaries are in `MARKET_DATA_TEST_REPORT.md`. Per-finding source/test traceability is in `MARKET_DATA_FINAL_COMPLETENESS_AUDIT.md` and `MARKET_DATA_CHANGE_SUMMARY.md`.

## MD-27 evidence correction

The previous v1.0.1 count used the full working tree, which includes the historical harness release ZIP and causes the isolation test's skip condition to be false. The distributable ZIP deliberately omits that ZIP; from a fresh extraction, the unchanged suite correctly reports 115 passed and 1 skipped. The exact skip reason, full pytest output, subtest accounting, and per-path protected-manifest classification are retained in `MARKET_DATA_TEST_REPORT.md`, `MARKET_DATA_MD27_EVIDENCE_V101_PYTEST.txt`, and `MARKET_DATA_MD27_MANIFEST_CLASSIFICATION.md`.

## Scope and limitations

Changed files are limited to Market Data code, Market Data tests, and Market Data documentation/evidence reports. The repository-owned metadata history migration adds `broker_symbol` to `market_symbol_metadata_versions` and creates `market_data_schema_version`; no APEX core table or `app/db.py` change was made. No capital-protection, risk engine, baseline EA, trust harness, evidence-interface implementation, deployment, network, XM, MT5 or execution functionality was added.

The system clock is only as trustworthy as its host and does not authenticate broker origin. Provider source IDs are local claims. The engine/replay/provider objects are single-writer or caller-serialized; repository concurrency relies on SQLite/caller transaction control. Explicit `effective_to` is not present in the current metadata model, so intervals end at the next effective-from value. No Strategy Engine consumer exists.

**G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. Execution remains SHADOW_SIM ONLY.** No commit, push or merge was performed. Status is **READY FOR INDEPENDENT REVIEW**; independent acceptance is pending.
