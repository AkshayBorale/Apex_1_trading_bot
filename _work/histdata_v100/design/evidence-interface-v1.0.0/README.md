# APEX-1M Evidence Interface v1.0.0

Offline, synthetic-only reference implementation for validating evidence envelopes. This directory is isolated from the trading application. It does not connect to a broker or terminal, authenticate real broker data, or authorize trading.

## Current project gates

- Execution mode: `SHADOW_SIM ONLY`.
- G1: `BLOCKED`.
- Phase 2.3: `NOT AUTHORIZED`.
- Broker integration and order execution: not implemented.
- Release status: `NOT READY FOR INDEPENDENT REVIEW` until the verification record is complete and external trust prerequisites are independently resolved.

## Layout

- `evidence_interface/`: immutable wire model, strict parsing, canonical hashing, identity, completeness, freshness, sequence, provenance, recovery and transactional replay logic.
- `tests/`: offline unit, security, adversarial, generated-property, recovery and integration tests. Ed25519 test keys are ephemeral.
- `fixtures/`: synthetic valid, invalid and adversarial JSON only.
- `tools/`: offline test, AST import/call audit, compile and report helpers.
- `reports/`: baseline inventory and generated verification evidence.

## Run

From the repository root, with the existing Python/pytest environment:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q design/evidence-interface-v1.0.0/tests
python3 design/evidence-interface-v1.0.0/tools/static_audit.py
python3 design/evidence-interface-v1.0.0/tools/compile_check.py
```

`cryptography` is used for Ed25519 and HMAC verification and is available in the implementation environment, but is not declared in existing repository requirements. That dependency gap is a release limitation; no project dependency file was changed.

## Trust boundary

Class A mechanics can verify a signature against a caller-injected, explicitly trusted public key. There is no XM trust root and no broker signing contract. A/B/C successful outcomes are labelled `ACCEPT_FOR_SYNTHETIC_TEST`; no result says `AUTHENTICATED_BROKER_DATA`. Class B accepts only registered synthetic collectors because an OS-authenticated local IPC boundary is absent. Class C accepts only synthetic HMAC keys because production key custody is absent. Class D always fails closed.

Replay persistence requires an independently stored monotonic anchor. Only a protocol and test-only in-memory anchor are supplied. Production storage, anchor custody, recovery authority and operational controls are not provided. See [SECURITY_LIMITATIONS.md](SECURITY_LIMITATIONS.md).

## Verification details

See [SPECIFICATION.md](SPECIFICATION.md), [IMPLEMENTATION_REPORT.md](IMPLEMENTATION_REPORT.md), [TRACEABILITY_MATRIX.csv](TRACEABILITY_MATRIX.csv), and generated reports under `reports/`. Passing synthetic tests do not prove real-source authentication, production durability, or fitness to connect to the trading engine.
