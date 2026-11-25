# Remediation report — v0.1.1

All eight targeted findings are addressed within this new package. v0.1.0 remains historical and byte-identical against the recorded 57-file hash inventory.

1. Independent scenario IDs have isolated fixtures and exact decisions; see `SCENARIO_TRACEABILITY.md`.
2. Validation derives trust properties from structured evidence records; evidence APIs have no caller assertions such as `complete=True` or `evidence_valid=True`.
3. Ownership follows the existing model: Magic 2002 is APEX; foreign-only exposure does not block hedging; netting rejects foreign exposure on the target symbol. Unknown ownership and incomplete capture fail closed.
4. Completeness checks stream/account/server identity, requested and returned ranges, expected and received pages, sequence continuity, duplicate pages, marker, final sequence, payload hashes, and snapshot time.
5. Cost components use Decimal and component/source/attribution identities. Distinct IDs with equal values are valid; duplicate IDs reject; execution-price inclusion avoids double counting; FX direction is explicit.
6. B33 persists to a temporary JSON file, stops, creates a new store, restores the high-water state, accepts a higher sequence, restarts again, and rejects the lower replay.
7. Isolation hash checks work independently of Git and do not restore files. Missing inventory is INCOMPLETE. Git status is supplementary and portable.
8. Pytest counts are read from JUnit XML, including total/pass/fail/error/skip and xfail/xpass/not-collected. The runner performs one isolation call and records its result.

## Verification

See `TEST_RESULTS.md` and `reports/test-results.json` for exact commands, exit codes and outputs. Most recent run: 21 harness tests passed; 247 existing application tests passed; both static audits, documentation audit (12/12), arithmetic audit (3 fixtures), isolation (196 protected + 57 historical hashes), and detached manifest checksum passed.

## Limitations

Synthetic acceptance is not broker authenticity, execution readiness, or authorization. No broker root exists. G1 remains BLOCKED; Phase 2.3 NOT AUTHORIZED; execution SHADOW_SIM ONLY.
