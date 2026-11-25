# Scenario Traceability — v0.1.2

SYNTHETIC TEST DATA — NOT BROKER EVIDENCE.

Every row maps a scenario to its single intended threat, validator, test path, expected outcome and state assertion. The machine-readable actual status/rejection reason is in `reports/test-results.json`; JUnit node IDs establish whether each test executed.

## TVH-121 — Reservation replay (A01–A10)

A01–A10 use `tests/test_reservation_replay.py` and `harness/reservation.py` + `harness/state_store.py`. Positive A01 proves the path remains usable and commits version 0→1. A02/A03/A05/A06 assert exact replay/tampering reasons without advancing state. A04 checks duplicate deal identity against another reservation. A07 asserts validation failure keeps version 0, then valid retry advances to 1. A08 starts two store instances at version 0 behind a thread barrier and asserts exactly one acceptance, one replay, final version 1. A09 restores a version-0 SQLite snapshot while the independent synthetic checkpoint remains at version 1 and expects `REJECT_STATE_ROLLBACK`. A10 tests both foreign account and foreign server and confirms state stays at 0.

## TVH-122 — Account/server/stream binding (B01–B12)

B01–B12 use `tests/test_account_binding.py`, `harness/completeness.py`, `harness/evidence.py`, `harness/ownership.py`, `harness/reservation.py`, and `harness/pnl.py`. Each consumer receives expected account/server/stream from the synthetic state or operation. Foreign completeness records are rehashed so only the identity boundary is wrong. Capture/hash mutation tests prove data changed after validation is not accepted. Validators are read-only; state remains unchanged.

## TVH-123 — Malformed evidence and error accounting (C01–C15)

C01–C14 use `tests/test_malformed_evidence.py` and the completeness, freshness, evidence, and cost validators. Malformed values are placed in otherwise valid synthetic records; assertions check a specific reason and `accepted == False`. C15 creates an isolated temporary pytest test whose setup raises `RuntimeError`; the nested JUnit result must report one error, zero failures, zero skipped, and nonzero exit. This injected programming fault is recorded in `reports/internal-exception-probe.json`, never counted as a passed security rejection.

## TVH-124 — Independent drawdown freshness (D01–D15)

D01–D15 use `tests/test_drawdown_freshness.py`, `harness/freshness.py`, `harness/pnl.py`, and `harness/costs.py`. The injected clock is `2026-01-05T12:00:00+00:00`. Account, position capture and each position, deal capture and each deal, BTC, ETH, XAUUSD, and FX evidence are tested independently. Stale/future/missing cases assert a typed rejection; positive D01 proves complete fresh synthetic evidence remains eligible. No surface inherits another surface's timestamp.

## Retained v0.1.1 scenarios

The original `tests/test_scenarios.py` is retained and adapted to mandatory expected-context, atomic-store, and structured-deal APIs. It continues testing B15, B33, C02_v011, D04_v011, E08, H12, completeness pagination, hedging/netting, cost attribution, sequence persistence, rollover, and drawdown. The v0.1.1 source package and its 32-test suite were not modified.
