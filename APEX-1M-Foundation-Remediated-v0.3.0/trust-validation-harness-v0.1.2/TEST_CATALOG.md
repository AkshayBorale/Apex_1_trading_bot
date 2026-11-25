# Test Catalog — v0.1.2

The versioned scenario registry is `harness/scenario_catalog.py`. IDs are unique within the combined TVH-121..124 and retained v0.1.1 catalog. Coverage is associated with actual pytest JUnit node IDs; the runner reports any registered-but-uncollected scenario as unimplemented/not executed.

- A01–A10: reservation state consumption, exact-once replay, identity conflicts, persistence, CAS concurrency and rollback.
- B01–B12: positive identity binding and account/server/stream mismatches at completeness, position, deal, reservation and drawdown consumers.
- C01–C15: malformed field matrix and injected unexpected exception classification.
- D01–D15: independent account, position, deal, market symbol and FX freshness plus capture-window consistency.
- Retained v0.1.1: B15, B33, C02_v011, D04_v011, E08, H12, HED01–HED05, NET01–NET03, COST01–COST04, SEQ01–SEQ05.

The 32 original v0.1.1 scenario assertions remain in `tests/test_scenarios.py`; no tests were deleted to improve counts. Overall test count is a dynamic execution result, not a quality claim.
