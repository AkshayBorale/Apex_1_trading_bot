# Architecture

**SYNTHETIC TEST DATA — NOT BROKER EVIDENCE**

The harness is an independent reference implementation. Tests import only files beneath this directory; no `app.*` module is imported.

## Components and flow

1. `synthetic_factory.py` supplies fictional IDs, Decimal values, and a fixed UTC clock.
2. Frozen typed records in `models.py` validate basic shape and Decimal fields.
3. `evidence_classifier.py` labels source classes. A-category is only allowed in explicitly hypothetical interface-contract fixtures; default factory evidence is D.
4. Account, freshness, sequence, completeness, reservation, rollover, position, cost, drawdown, and audit validators return decisions.
5. `decision_engine.py` deterministically orders and retains every applicable rejection reason. Validation exceptions become rejection, never acceptance.
6. Parameterized tests in `tests/` execute the catalog. `generate_report.py` writes the JSON and Markdown reports. `verify_isolation.py` compares the Phase 0 hashes and runs a static AST scan over new Python sources.

## Evidence classes

- A: broker-authenticated under a documented broker trust model. No such protocol/root exists here. A test key/verifier fixture is hypothetical and does not establish XM/MT5 signatures.
- B: trusted local observation; not broker-origin proof.
- C: local HMAC-protected; integrity relative to a local key only.
- D: untrusted caller input.

B/C/D do not silently upgrade to A. In the present project, no broker evidence is accepted as A.

## Clock and fixtures

The clock is fixed at 2026-01-05T12:00:00Z. Freshness thresholds are named test parameters (for example, 60 seconds for an account fixture), not production values. Each surface is intended to be validated independently; production thresholds, timestamp semantics, and allowed capture windows remain owner decisions. No actual calendar, terminal, broker, symbol specification, or account information is used. The required fixture taxonomy directories are placeholders; typed fixtures are created in code so Decimal types and immutability are preserved without serialized float coercion.

## Decisions and limitations

Only the declared test outcomes are emitted. A synthetic acceptance is a test result only. Financial values use `Decimal`. Unsupported conversion paths, missing completeness proof, invalid metadata, stale evidence, identity mismatch, replay, conflicts, and audit failures reject. The harness does not implement durable production state, a collector, real signature verification, a trust anchor, broker date service, or order execution.
