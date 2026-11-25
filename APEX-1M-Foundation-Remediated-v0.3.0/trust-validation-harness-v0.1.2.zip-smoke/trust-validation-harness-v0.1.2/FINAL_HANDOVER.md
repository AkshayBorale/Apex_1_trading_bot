# Final Handover — Trust Validation Harness v0.1.2

SYNTHETIC TEST DATA — NOT BROKER EVIDENCE.

## A. Executive summary

Four remaining harness defects were remediated in a separate v0.1.2 directory. The package remains offline and synthetic. Its passing status is readiness for independent review only; broker origin, production durability and owner approval remain unproven.

## B. Four finding resolutions

| Finding | Root cause and pre-fix reproduction | Code correction | New tests, mutation and independent evidence |
|---|---|---|---|
| TVH-121 | Reservation validation checked a token but did not atomically consume its evidence or reject replay. The pre-fix test replayed the same reservation/capture/state and observed both accepted. | SQLite `BEGIN IMMEDIATE` consume with unique capture/payload/reservation/order/deal/position IDs, expected-version compare-and-swap, and persistent high-water rollback detection. | A01–A10; mutation KILLED; actual ZIP extraction suite passed. Storage/sidecar is explicitly test-only. |
| TVH-122 | Completeness accepted records without binding every consumer to expected account, server and stream. Pre-fix foreign-account/server/unknown-stream evidence was accepted. | Completeness and point-of-use validators require expected identity and stream, then validate content hashes and record identity. | B01–B12; mutation KILLED; actual ZIP extraction suite passed. |
| TVH-123 | Validators sorted or did time arithmetic before structural type and required-field checks, allowing `TypeError` and `AttributeError`. Pre-fix malformed fixtures reproduced both. | Validate structure and values before ordering/arithmetic; classify malformed input deterministically. The C15 injected setup `RuntimeError` is counted as pytest ERROR, never PASS. | C01–C15; mutation KILLED; nested error accounting reported one error and zero failures. |
| TVH-124 | Drawdown relied on top-level/account recency and accepted stale position/deal evidence. Pre-fix stale positions and deals were accepted. | Injected-clock age checks independently cover account, positions, deals, each market symbol, and FX evidence. | D01–D15; mutation KILLED; actual ZIP extraction suite passed. |

Pre-fix reproductions: `reports/pre-fix-reproduction.json` and `reports/pre-fix-reproduction.xml`. Mutation copy was disposable; no mutated source remains.

## C. Test results

v0.1.2: 90 collected, 90 passed, 0 failed, 0 errors, 0 skipped, 0 xfailed, 0 xpassed, 0 unimplemented, 0 not executed. Counts came from JUnit XML. See `reports/test-results.json` for each test ID, expected/actual result, rejection reason, and state assertion.

Command: `/Applications/Xcode.app/Contents/Developer/usr/bin/python3 -m pytest -p no:cacheprovider --junitxml=/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/trust-validation-harness-v0.1.2/reports/pytest-v0.1.2.xml /Users/akshayborale/Documents/GitHub/Apex_1_trading_bot/APEX-1M-Foundation-Remediated-v0.3.0/trust-validation-harness-v0.1.2/tests`; exit `0`.

## D. Regression

v0.1.1 suite: exit 0; 32 passed in 0.03s.

Application suite: exit 0; 337 passed in 1.87s. Existing static audit, documentation audit and arithmetic audit results are in `TEST_RESULTS.md`.

## E. Integrity

Protected hash verification: `PASS`; 288 of 288 protected/historical baseline entries matched. Isolation: `PASS`; no restoration was attempted. The final classified SHA-256 manifest is `CHANGE_MANIFEST.md` and `reports/CHANGE_MANIFEST.json` with detached checksum.

## F. Limitations

Synthetic evidence cannot establish broker origin, real query completeness, actual MT5 field semantics, production freshness thresholds, storage durability under host failure, or immunity to an administrator who can replace both DB and sidecar checkpoint. The SQLite/sidecar model is test-only. No broker, network, order, adapter, or execution functionality exists.

## G. Unresolved decisions

The design's owner decisions remain open: OD-01 broker-origin requirement; OD-02 account/server enrollment; OD-03 authoritative broker date; OD-04 day-start equity definition; OD-05 local collector trust; OD-06 query completeness; OD-07 ownership/netting policy; OD-08 retention/privacy; OD-09 local adversary; OD-10 trust anchor; OD-11 rollback recovery authority; OD-12 broker signed snapshots; OD-13 instruments/currencies; OD-14 store topology. No answer is invented here.

## H. Release decision

**READY FOR INDEPENDENT REVIEW**

G1: BLOCKED  
Phase 2.3: NOT AUTHORIZED  
Execution: SHADOW_SIM ONLY  
Broker connectivity: PROHIBITED  
MT5/XM integration: NOT IMPLEMENTED  
Live execution: PROHIBITED  
Demo execution: PROHIBITED  
Baseline EA: UNCHANGED  
Magic Number 1001: UNCHANGED  
APEX Magic Number 2002: UNCHANGED  
Existing application code/tests/static audit/release artifacts: UNCHANGED  
Harness: OFFLINE VALIDATION ONLY

ZIP extraction smoke: the final archive was extracted and its actual test files ran with 90 passed, 0 failed, 0 errors. Hash verification on the extraction matched 288/288 baseline entries; portable isolation returned PASS with Git unavailable, as expected for the extracted package-only environment. Manifest detached checksums also verified.

The final archive SHA-256 is supplied alongside the ZIP in the delivery message; it is not embedded in the archive to avoid a self-referential hash.
