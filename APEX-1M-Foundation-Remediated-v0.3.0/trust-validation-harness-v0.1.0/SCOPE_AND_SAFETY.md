# Scope and Safety

**SYNTHETIC TEST DATA — NOT BROKER EVIDENCE**

## Authorized scope

- Offline deterministic validation of synthetic trust and capital-protection scenarios.
- Read-only inspection of Revision 4.3 project source and documentation for baseline and traceability.
- New files only under `trust-validation-harness-v0.1.0/`.

## Prohibited operations

No XM/MT5 connectivity, terminal initialization, broker/API requests, WebRequest, network calls, account login, demo/live account access, SSH/VPS/Wine/terminal configuration changes, order submission/modification/cancellation/closure, dormant execution adapters, order-management engines, or REAL execution mode. No actual identifiers, account data, credentials, broker history, prices, or proprietary keys are used.

## Protected project scope

All 196 files tracked at Phase 0 are hash-protected by `BASELINE_INVENTORY.md`. Explicitly included are `app/`, existing application tests, application configuration, database/schema/migrations, `tools/static_audit.py`, requirements and Python-version declarations, APEX source/review packages, existing agents/bridges/EAs and Magic Number configuration if present, and `dist/` release artifacts. The baseline search found no `.mq4`, `.mq5`, `.mqh`, XM bridge, or gold-agent file in tracked paths.

If any baseline hash differs, the isolation checker reports failure. It does not restore files. The checker is a static isolation check, not a complete security audit and not proof that all possible behavior is absent.

## Status boundary

G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. Execution remains SHADOW_SIM ONLY. Broker connectivity, MT5/XM integration, live execution, and demo execution remain prohibited/not implemented. Baseline EA and Magic Numbers 1001 and 2002 remain unchanged. Harness status is OFFLINE VALIDATION ONLY.
